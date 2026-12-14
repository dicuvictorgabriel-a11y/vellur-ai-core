"""Granular execution in the existing worker image; no model, host mounts or Docker API.

Supervisor has only SETUID/SETGID/CHOWN. Commands run under a different, per-project
uid with a clean environment. A project cannot read another project's files or
the supervisor's root-only credential. Container egress is disabled by deployment.
"""
import contextlib
import hashlib
from library_store import resolve as library_asset, receipt as library_receipt
import base64
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.server import SimpleHTTPRequestHandler
import functools
import json
import os
from pathlib import Path
import resource
import signal
import socket
from socketserver import ThreadingUnixStreamServer
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from urllib.parse import unquote, urlsplit

ROOT = Path(os.environ.get("CONVERGENCE_WORK", "/work"))
SECRET = None
PROCESSES = {}
LOCK = threading.Lock()
PROJECT_LOCKS = {}


def kill_project_processes(uid):
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():
            continue
        try:
            if path.stat().st_uid == uid:
                os.kill(int(path.name), signal.SIGKILL)
        except (ProcessLookupError, FileNotFoundError):
            pass


def workspace(project):
    if type(project) is not int or not 1 <= project <= 100000:
        raise ValueError("invalid project")
    uid = 100000 + project
    path = ROOT / str(project)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chown(path, uid, uid)
    return path, uid


def target(root, name):
    if not isinstance(name, str) or not name or len(name) > 400 or "\x00" in name:
        raise ValueError("invalid path")
    path = (root / name).resolve()
    if path == root or not path.is_relative_to(root):
        raise ValueError("path outside project")
    # Commands may create symlinks. Never let privileged file operations follow them.
    at = root
    for part in path.relative_to(root).parts:
        at = at / part
        if at.is_symlink():
            raise ValueError("symlinks are not accepted")
    return path


def identity(uid, root, browser=False):
    def drop():
        os.setsid()
        os.setgroups([])
        os.setgid(uid)
        os.setuid(uid)
        os.chdir(root)
        os.umask(0o077)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024**2, 64 * 1024**2))
        # Chromium needs more descriptors/threads than a build command. Both remain bounded.
        files, processes = (1024, 128) if browser else (128, 64)
        resource.setrlimit(resource.RLIMIT_NOFILE, (files, files))
        resource.setrlimit(resource.RLIMIT_NPROC, (processes, processes))
    return drop


def execute(project, run, argv, timeout=60, budget_bytes=None, bindings=None):
    root, uid = workspace(project)
    if not isinstance(argv, list) or not argv or len(argv) > 40 or any(not isinstance(a, str) or len(a) > 4000 for a in argv):
        raise ValueError("argv must be a bounded string array")
    if type(timeout) is not int or not 1 <= timeout <= 120:
        raise ValueError("invalid timeout")
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(root), "TMPDIR": str(root),
           "LANG": "C.UTF-8", "CI": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    python_paths=[];node_paths=[]
    for binding in bindings or []:
        value=library_receipt(binding['artifact_id'])
        if value['ecosystem']=='pypi':python_paths.append('/deps/'+binding['artifact_id']+'/'+value['root'])
        if value['ecosystem']=='npm':node_paths.append('/deps/'+binding['artifact_id']+'/node_modules')
    if python_paths:env['PYTHONPATH']=os.pathsep.join(python_paths)
    if node_paths:env['NODE_PATH']=os.pathsep.join(node_paths)
    # Output goes to a bounded regular file, avoiding unbounded PIPE accumulation.
    fd, filename = tempfile.mkstemp(prefix='cv-output-')
    os.close(fd)
    output = Path(filename)
    with output.open("wb") as stream:
        p = subprocess.Popen(argv, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=stream,
                             stderr=subprocess.STDOUT, preexec_fn=identity(uid, root))
        with LOCK:
            if run in PROCESSES:
                os.killpg(p.pid, signal.SIGKILL)
                raise ValueError("run already executing")
            PROCESSES[run] = p
        timed_out = False;quota_exceeded=False;deadline=time.monotonic()+timeout
        try:
            while True:
                try:
                    p.wait(timeout=min(.5,max(.01,deadline-time.monotonic())));break
                except subprocess.TimeoutExpired:
                    if time.monotonic()>=deadline:timed_out=True;break
                    if budget_bytes:
                        try:
                            check=subprocess.run([sys.executable,__file__,'--files',str(root)],
                                input=b'{"action":"usage"}',capture_output=True,timeout=2,
                                env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},preexec_fn=identity(uid,root))
                            usage=json.loads(check.stdout)
                            if check.returncode or usage['bytes']>budget_bytes or usage['files']>2000:quota_exceeded=True;break
                        except (subprocess.TimeoutExpired,ValueError,KeyError):quota_exceeded=True;break
        finally:
            # Also kill detached descendants in the original group after normal exit.
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
            kill_project_processes(uid)
            with LOCK:
                PROCESSES.pop(run, None)
    text = output.read_bytes()[:24000].decode("utf-8", "replace")
    output.unlink(missing_ok=True)
    return {"exit_code": p.returncode, "timed_out": timed_out, "quota_exceeded":quota_exceeded,"output": text}


def file_operation(root, body):
    # This function runs ONLY after dropping to the project's uid/gid.
    action = body['action']
    if action=='usage':
        total=0;count=0
        for path in root.rglob('*'):
            if path.is_file() and not path.is_symlink():
                total+=path.stat().st_size;count+=1
                if count>5000:raise ValueError('workspace file count limit')
        return {'bytes':total,'files':count}
    if action=='asset_chunk':
        path=target(root,body.get('path',''));stat=path.stat()
        if not path.is_file() or stat.st_size>64*1024**2:raise ValueError('asset size limit')
        offset=body.get('offset',0)
        if type(offset) is not int or not 0<=offset<=stat.st_size:raise ValueError('invalid asset offset')
        tag=[stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns]
        if body.get('tag') is not None and body['tag']!=tag:raise ValueError('asset changed')
        result={'total':stat.st_size,'tag':tag}
        with path.open('rb') as stream:
            if offset==0:
                result['sha256']=hashlib.file_digest(stream,'sha256').hexdigest();stream.seek(0)
            stream.seek(offset);raw=stream.read(512*1024)
        after=path.stat()
        if [after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns]!=tag:raise ValueError('asset changed')
        return {**result,'base64':base64.b64encode(raw).decode(),'bytes':len(raw)}
    if action=='fingerprint':
        hashes={};total=0
        for path in root.rglob('*'):
            rel=path.relative_to(root)
            if any(p.startswith('.') or p=='attachments' for p in rel.parts) or not path.is_file() or path.is_symlink():continue
            total+=path.stat().st_size
            if len(hashes)>=500 or total>256*1024**2:raise ValueError('fingerprint limits exceeded')
            h=hashlib.sha256()
            with path.open('rb') as stream:
                for chunk in iter(lambda:stream.read(65536),b''):h.update(chunk)
            hashes[str(rel)]=h.hexdigest()
        return {'files':hashes,'fingerprint':hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()}
    if action == "list":
        return {"files": [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and not p.is_symlink()][:400]}
    path = target(root, body.get("path", ""))
    if action in ('write', 'write_binary'):
        if body.get('create_only') and path.exists():raise ValueError('file already exists; read and provide its hash')
        if body.get('expected_sha256') is not None:
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=body['expected_sha256']:
                raise ValueError('file changed; read before editing')
        content = body.get("content")
        if action == 'write_binary':
            raw = base64.b64decode(body.get('base64',''), validate=True)
        elif isinstance(content,str):
            raw = content.encode('utf-8')
        else:
            raise ValueError('invalid file content')
        if len(raw) > 1024**2:
            raise ValueError("file too large or invalid")
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Atomic: write a hidden temp file beside the target, fsync, then rename over it.
        # A failure at any point leaves the previous file intact. The caller already holds
        # this project's lock, so the hash check above and the rename cannot interleave.
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.nova-write-')
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
        return {"path": body["path"], "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    if action in ("read", "artifact"):
        raw = path.read_bytes()
        if len(raw) > 1024**2:
            raise ValueError("file too large")
        result={"path": body["path"], "sha256": hashlib.sha256(raw).hexdigest()}
        try:
            result['content']=raw.decode('utf-8')
        except UnicodeDecodeError:
            result['binary']=True
            if action=='artifact':result['base64']=base64.b64encode(raw).decode()
        return result
    raise ValueError("unsupported operation")


def verify_project(root, bindings=None):
    bindings = bindings or []
    """Existing NOVA browser gate, under the project uid, with no agent process running."""
    index=target(root,'index.html')
    if not index.is_file():
        return {'verified':False,'unavailable':'No index.html; this verifier only covers web previews'}
    seen={}
    class Preview(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.js':'text/javascript', '.mjs':'text/javascript', '.wasm':'application/wasm'}
        def translate_path(self, path):
            name=unquote(urlsplit(path).path).lstrip('/')
            if name.startswith('deps/'):
                try:return str(library_asset(bindings,name)[0])
                except (ValueError,OSError):return str(root/'.nova-library-not-found')
            return super().translate_path(path)
        def log_message(self,*_):pass
        def do_GET(self):
            name=unquote(urlsplit(self.path).path).lstrip('/') or 'index.html'
            try:
                path=library_asset(bindings,name)[0] if name.startswith('deps/') else target(root,name)
                if any(p.startswith('.') or p=='attachments' for p in Path(name).parts):raise ValueError()
                if path.suffix.lower() not in {'.html','.css','.js','.mjs','.json','.png','.jpg','.jpeg','.svg','.webp','.gif','.woff','.woff2','.wasm','.data','.pck','.ogg','.mp3','.wav','.ico'}:raise ValueError()
                if not path.is_file():raise ValueError()
                with path.open('rb') as stream:seen[name]=hashlib.file_digest(stream,'sha256').hexdigest()
            except (ValueError,OSError):
                self.send_error(404);return
            super().do_GET()
        def end_headers(self):
            # Local verifier serves only project assets, with no owner session/API and no egress.
            self.send_header('Content-Security-Policy',"sandbox allow-scripts allow-same-origin allow-pointer-lock; default-src 'self' data: blob:; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; connect-src 'self'")
            super().end_headers()
    server=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Preview,directory=str(root)))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    out=root/'.nova'/'verification'/uuid.uuid4().hex;out.mkdir(parents=True,mode=0o700)
    options={'url':f'http://127.0.0.1:{server.server_port}/index.html','outdir':str(out),'prefix':'independent',
        'interact':True,'controls':['mobile'],'viewports':[{'name':'mobile','width':390,'height':844,'mobile':True}],
        'wait_ms':5000 if (root/'project.godot').is_file() and (root/'index.wasm').is_file() else 250,'workspace':False,'orientation':False,'touch':False}
    env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':str(root),'TMPDIR':str(out),'LANG':'C.UTF-8',
         'NODE_PATH':'/usr/local/lib/node_modules','PLAYWRIGHT_BROWSERS_PATH':'/opt/pw-browsers'}
    try:
        result=subprocess.run(['/usr/local/bin/nova-browser-check',json.dumps(options)],cwd=root,env=env,
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=100)
        report=json.loads(result.stdout)
        unchanged=all(hashlib.sha256((library_asset(bindings,name)[0] if name.startswith('deps/') else target(root,name)).read_bytes()).hexdigest()==sha for name,sha in seen.items())
        image=next(iter(out.glob('*mobile*.png')),None) or next(iter(out.glob('*.png')),None)
        return {'verified':bool(report.get('ok') and unchanged),'source_unchanged':unchanged,'manifest':seen,
            'report':report,'screenshot_base64':base64.b64encode(image.read_bytes()).decode() if image else None}
    finally:
        server.shutdown();server.server_close()


def operate(body):
    root, uid = workspace(body["project"])
    action = body['action']
    if action == 'cancel':
        kill_project_processes(uid)
        return {'cancelled': True}
    if action == 'command':
        return execute(body['project'], body['run'], body['argv'], body.get('timeout', 60),body.get('budget_bytes'),body.get('library_bindings'))
    if action not in {'read', 'artifact', 'asset_chunk', 'usage', 'write', 'write_binary', 'list', 'verify', 'fingerprint'}:
        raise ValueError('unsupported operation')
    if action=='verify':kill_project_processes(uid)
    result = subprocess.run([sys.executable, __file__, '--files', str(root)], cwd=ROOT,
        input=json.dumps(body).encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={'PATH': '/usr/local/bin:/usr/bin:/bin', 'LANG': 'C.UTF-8'},
        preexec_fn=identity(uid, root, browser=action=='verify'), timeout=115 if action=='verify' else 15)
    if result.returncode:
        raise ValueError('file operation denied')
    return json.loads(result.stdout)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.reply(200 if self.path == "/healthz" else 404, {"ok": self.path == "/healthz"})

    def reply(self, status, value):
        raw = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if not hmac.compare_digest(self.headers.get("X-Convergence-Key", ""), SECRET):
            return self.reply(401, {"error": "unauthorized"})
        if self.path != "/operate":
            return self.reply(404, {"error": "not_found"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 2*1024**2:
                raise ValueError("invalid body size")
            body = json.loads(self.rfile.read(size))
            # Serialize file operations with commands. Cancel must bypass this lock.
            if body.get('action') == 'cancel':
                value = operate(body)
            else:
                with LOCK:
                    project_lock = PROJECT_LOCKS.setdefault(str(body.get('project')), threading.Lock())
                with project_lock:
                    value = operate(body)
            self.reply(200, value)
        except (ValueError, KeyError, OSError, TypeError):
            self.reply(400, {"error": "invalid_operation"})


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == '--health':
        # Override the base image's TCP probe: this worker has no network interface.
        # Root deliberately lacks DAC override; probe with the socket owner's identity.
        if os.geteuid() == 0:
            os.setgroups([])
            os.setgid(10001)
            os.setuid(10001)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(3)
            probe.connect('/run/executor/api.sock')
            probe.sendall(b'GET /healthz HTTP/1.0\r\nHost: executor\r\n\r\n')
            response = probe.recv(4096)
        raise SystemExit(0 if response.startswith(b'HTTP/1.0 200 ') else 1)
    if len(sys.argv) > 1 and sys.argv[1] == '--files':
        # No supervisor credential is loaded in the unprivileged helper.
        body=json.load(sys.stdin)
        print(json.dumps(verify_project(Path(sys.argv[2]),body.get('library_bindings')) if body.get('action')=='verify' else file_operation(Path(sys.argv[2]),body)))
        raise SystemExit(0)
    SECRET = Path(os.environ.get("CONVERGENCE_KEY_FILE", "/run/secrets/tool_key")).read_text().strip()
    ROOT.mkdir(exist_ok=True, mode=0o711)
    os.chown(ROOT, 0, 0)
    os.chmod(ROOT, 0o711)
    # No execution network: the controller alone can open this dedicated socket.
    ipc=Path('/run/executor');ipc.mkdir(exist_ok=True)
    os.chown(ipc,0,0);os.chmod(ipc,0o711)
    socket_path=ipc/'api.sock';socket_path.unlink(missing_ok=True)
    server=ThreadingUnixStreamServer(str(socket_path),Handler)
    os.chmod(socket_path,0o600);os.chown(socket_path,10001,10001)
    server.serve_forever()
