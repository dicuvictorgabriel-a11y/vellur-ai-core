"""In-memory agent protocol for preview journeys. No shell, model or external network."""
import json
import time
import httpx


# What the real runner reports for REA, marked as a simulation. The preview never starts REA.
DEMO_REA = {
    'id': 'rea', 'name': 'REA — Reverse Engineer Anything', 'installed': True, 'version': '6.9.0 (preview simulation)',
    'transport': 'simulated in the preview: no REA process', 'doctor': None, 'catalog_size': 57,
    'capabilities': [
        {'id': 'javascript', 'label': 'JavaScript, Electron (ASAR) and compiled web bundles — static', 'status': 'available', 'missing': '', 'dynamic': False},
        {'id': 'artifacts', 'label': 'Archives and packages (ZIP, npm, wheels, VSIX, OCI layouts) — static', 'status': 'available', 'missing': '', 'dynamic': False},
        {'id': 'web', 'label': 'Authorized web pages in an isolated browser — runs the page', 'status': 'available', 'missing': '', 'dynamic': True},
        {'id': 'native', 'label': 'Native binaries (ELF/PE/Mach-O decompilation)', 'status': 'unavailable', 'missing': 'Ghidra, IDA, Hopper or Kuna — not installed (optional)', 'dynamic': False},
        {'id': 'android', 'label': 'Android APK code', 'status': 'unavailable', 'missing': 'JADX and Java — not installed (optional)', 'dynamic': False},
    ],
    'offered_static': ['analyze_javascript_application'] * 31, 'offered_web_extra': ['analyze_web_bundle'] * 7,
    'never_offered': ['capture_process_scenario'] * 12,
    'resources': 'shares the agent container limits (memory, CPU); Node heap 1 GB; CPU time and file size capped per run; one agent task at a time',
}


# What the real runner reports for its browser verification, marked as a simulation (the preview starts no browser).
DEMO_BROWSER = {
    'id': 'browser', 'name': 'Browser verification', 'installed': True, 'version': 'chromium (preview simulation)',
    'transport': 'simulated in the preview: no browser process', 'doctor': None,
    'capabilities': [
        {'id': 'verify', 'label': 'NOVA verification: pages, WebGL2, screenshots, every control on desktop and phone, rotation, touch', 'status': 'available', 'missing': '', 'dynamic': False},
        {'id': 'cli', 'label': 'playwright-cli for the agent (skill: playwright-cli)', 'status': 'available', 'missing': '', 'dynamic': False},
        {'id': 'axe', 'label': 'Accessibility checks (axe-core)', 'status': 'available', 'missing': '', 'dynamic': False},
    ],
}


def demo_verify(t, spec):
    """Facts in the shape agent/runner.py verify_task returns. Nothing is executed in the preview."""
    return {'run': t.get('run', 1), 'fingerprints': {}, 'reused': [], 'changed': [], 'seconds': 0.1,
            'cites': [{**c, 'exists': False, 'found': False} for c in spec.get('cites') or []],
            'todos': {'recorded': False, 'total': 0, 'open': []},
            'syntax': {'files': 0, 'results': []},
            'tests': {'ran': False, 'reason': 'preview simulation: nothing was executed'},
            'browser': {'ran': False, 'unavailable': True, 'reason': 'preview simulation: no browser was started'}
            if spec.get('browser') else {'ran': False, 'reason': 'not needed'},
            'tools': {'rea_calls': 0, 'rea_completed': 0, 'evidence': False, 'evidence_problems': []},
            **({'design': {'ran': False, 'reason': 'preview simulation: the design detector was not run'}}
               if spec.get('design') else {})}


DEMO_PAGE = (b'<!doctype html><meta charset="utf-8"><title>Demo preview</title>'
             b'<body style="font:16px system-ui;margin:2rem"><h1 id="demo-preview">Demo project preview</h1>'
             b'<p>Task %d. A preview simulation: the real runner serves the files of the task workspace.</p></body>')


def demo_evidence(t):
    out = {'evidence': None, 'problems': [], 'documents': [], 'files': [], 'calls': []}
    if 'rea' not in t.get('tools', []) or t.get('state') == 'created':
        return out
    out['calls'] = [{'run': 1, 'tool': 'analyze_javascript_application', 'status': 'completed', 'ms': 812, 'output_chars': 6025,
                     'error': '', 'input': '{"input_path": "/work/t1/repo/.vellur/attachments/app.asar", "detail": "summary"}'}]
    out['evidence'] = {
        'question': 'How does the target implement its material editor? (preview simulation)',
        'summary': 'Preview simulation: no REA process ran. This shows how a real analysis is presented.',
        'target': {'kind': 'electron-asar', 'ref': '.vellur/attachments/app.asar'},
        'findings': [
            {'id': 'F1', 'kind': 'observed', 'title': 'Renderer entry point', 'detail': 'The inventory lists dist/renderer.js as the renderer bundle.',
             'evidence': [{'tool': 'rea_analyze_javascript_application', 'ref': 'inventory', 'excerpt': 'dist/renderer.js (renderer bundle)'}]},
            {'id': 'F2', 'kind': 'recovered', 'title': 'Material presets module', 'detail': 'A module exporting PRESETS and materialStyle was reconstructed.',
             'evidence': [{'tool': 'rea_trace_application_feature', 'ref': 'module 14', 'excerpt': 'export const PRESETS = …'}]},
            {'id': 'F3', 'kind': 'inferred', 'title': 'Sliders update the preview live', 'detail': 'Input handlers call materialStyle on every change.', 'evidence': []},
            {'id': 'F4', 'kind': 'assumption', 'title': 'Presets are not persisted', 'detail': 'No storage call was seen; not established.', 'evidence': []},
            {'id': 'F5', 'kind': 'decision', 'title': 'Original implementation', 'detail': 'Build a new editor with NOVA components; copy no code.', 'evidence': []},
        ],
        'limitations': ['Preview simulation'], 'unknowns': ['Whether presets sync between windows'],
        'recommendations': ['Implement an original editor using the observed structure only as a reference.'], 'tests': [],
    }
    out['documents'] = [{'name': 'REPORT.md', 'text': '# Analysis report (preview simulation)\n\nNo REA process ran in the preview.'}]
    out['files'] = [{'name': 'evidence.json', 'size': 2048}, {'name': 'REPORT.md', 'size': 80}]
    return out


class DemoRunner:
    def __init__(self):
        self.tasks = {}
        self.doctor = None
        self.browser_doctor = None

    def handler(self, req):
        path = req.url.path.split('/')
        if req.url.path == '/tools':
            return httpx.Response(200, json={'tools': [{**DEMO_REA, 'doctor': self.doctor},
                                                       {**DEMO_BROWSER, 'doctor': self.browser_doctor}]})
        if req.url.path == '/tools/browser/doctor':
            self.browser_doctor = {'healthy': False, 'checked_at': time.time(), 'version': 'simulation', 'rendered': False,
                                   'webgl2': None, 'screenshots': [], 'clicked': 0, 'axe': True, 'playwright_cli': 'simulation',
                                   'error': 'preview simulation: no browser was started'}
            return httpx.Response(200, json=self.browser_doctor)
        if req.url.path == '/tools/rea/doctor':
            self.doctor = {'healthy': True, 'version': 'demo', 'tools': 0, 'checked_at': time.time(),
                           'checks': [{'name': 'Demo simulation: no REA process was started', 'ok': True}]}
            return httpx.Response(200, json=self.doctor)
        if req.url.path == '/tasks' and req.method == 'POST':
            data = json.loads(req.content)
            self.tasks[data['id']] = {'state': 'created', 'run': 0, 'events': [], 'changed': 0,
                                      'tools': list(data.get('tools') or [])}
            return httpx.Response(200, json={'ok': True})
        tid = int(path[2])
        t = self.tasks.setdefault(tid, {'state': 'done', 'run': 1, 'events': [], 'changed': 0})
        action = path[3] if len(path) > 3 else ''
        if action == 'evidence':
            return httpx.Response(200, json=demo_evidence(t))
        if action == 'verify':
            return httpx.Response(200, json=demo_verify(t, json.loads(req.content or b'{}')))
        if action in ('start', 'message'):
            t.update(state='running', started=time.time(), run=t['run'] + 1)
            t['events'].extend([
                {'type': 'text', 'run': t['run'], 'part': {'text': 'Demo simulation: inspecting the workspace. No commands are executed.'}},
                {'type': 'tool_use', 'run': t['run'], 'part': {'tool': 'read', 'state': {'status': 'completed', 'input': {'filePath': 'demo/index.html'}, 'output': 'Demo content'}}},
            ])
        elif action == 'cancel':
            t['state'] = 'cancelled'
        elif action == 'events':
            return httpx.Response(200, json={'events': t['events'][int(req.url.params.get('after', 0)):], 'state': t['state']})
        elif action in ('shots', 'summary', 'models', 'checkpoints'):
            return httpx.Response(200, json={'shots': [], 'files': [], 'models': [], 'checkpoints': []})
        elif action == 'diff':
            return httpx.Response(200, json={'diff': '', 'stat': ''})
        elif action == 'preview-info':      # the same shape as agent/runner.py preview_info for a static project
            return httpx.Response(200, json={'mode': 'static', 'why': '', 'root': '.', 'command': '', 'running': False,
                                             'log': '', 'models': [], 'model': '', 'blender': False})
        elif action == 'preview':
            return httpx.Response(200, headers={'content-type': 'text/html; charset=utf-8'}, content=DEMO_PAGE % tid)
        elif not action:
            if t['state'] == 'running' and time.time() - t['started'] > 8:
                t['state'] = 'done'
                t['events'].append({'type': 'text', 'run': t['run'], 'part': {'text': 'Demo simulation finished. No files changed and no checks were run. STATUS: PARTIAL'}})
            return httpx.Response(200, json={**t, 'exit': 0, 'log': 'Simulated runner: no commands executed.', 'session': 'demo'})
        return httpx.Response(200, json={'ok': True})
