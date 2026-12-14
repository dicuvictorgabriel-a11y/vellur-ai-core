"""Read-only resolution of controller-authorized public dependency artifacts."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re

STORE = Path(os.environ.get('LIBRARY_STORE', '/deps'))
HEX = re.compile(r'[0-9a-f]{64}')


def receipt(artifact_id):
    if not isinstance(artifact_id, str) or not HEX.fullmatch(artifact_id):
        raise ValueError('invalid library artifact')
    root = STORE / artifact_id
    if root.is_symlink():
        raise ValueError('invalid artifact store')
    return json.loads((root / 'receipt.json').read_text())


def alias(value):
    return value['ecosystem'] + '/' + value['name'].replace('/', '~') + '@' + value['version']


def resolve(bindings, name):
    if not isinstance(name, str) or not name.startswith('deps/') or '\\' in name:
        raise ValueError('not an authorized dependency path')
    parts = name.split('/')
    if any(p in ('', '.', '..') or p.startswith('.') for p in parts) or any(ord(c) < 32 for c in name):
        raise ValueError('invalid dependency path')
    for binding in bindings:
        prefix = 'deps/' + binding['alias'] + '/'
        if not name.startswith(prefix):
            continue
        record = receipt(binding['artifact_id'])
        if alias(record) != binding['alias']:
            raise ValueError('dependency binding mismatch')
        key = record['root'] + '/' + name[len(prefix):]
        manifest = json.loads((STORE / binding['artifact_id'] / 'manifest.json').read_text())
        file = manifest.get(key)
        if not file:
            raise ValueError('dependency file is not in the immutable manifest')
        path = STORE / binding['artifact_id']
        for segment in PurePosixPath(key).parts:
            path = path / segment
            if path.is_symlink():
                raise ValueError('dependency link rejected')
        if not path.is_file() or path.stat().st_size != file['bytes']:
            raise ValueError('dependency artifact changed')
        with path.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != file['sha256']:
                raise ValueError('dependency integrity mismatch')
        return path, file
    raise ValueError('dependency is not bound to this project/preview')
