"""Package the complete reviewed checkout plus the separately built UI; no runtime secrets."""
from pathlib import Path
import subprocess,sys,tarfile

root=Path(__file__).resolve().parents[1]
names=subprocess.check_output(['git','ls-files','-co','--exclude-standard'],cwd=root,text=True).splitlines()
names += [str(p.relative_to(root)).replace('\\','/') for p in (root/'autopilot/app/static/react').rglob('*') if p.is_file()]
with tarfile.open(sys.argv[1],'w:gz') as archive:
    for name in sorted(set(names)):
        p=root/name
        if not p.is_file() or p.is_symlink():continue
        if any(part in {'.git','node_modules','.venv','secrets','__pycache__','.pytest_cache','test-results','playwright-report'} for part in p.relative_to(root).parts):continue
        if p.name.startswith('.env') or p.suffix in {'.pyc','.tsbuildinfo'}:continue
        with p.open('rb') as stream:
            mode=0o755 if stream.read(2)==b'#!' or p.suffix=='.sh' else 0o644
            stream.seek(0);info=archive.gettarinfo(str(p),arcname=name);info.mode=mode;info.uid=info.gid=0;info.uname=info.gname='root'
            archive.addfile(info,stream)
print('Full source package created:',Path(sys.argv[1]).stat().st_size,'bytes')
