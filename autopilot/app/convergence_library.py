"""Minimal deterministic library adapter over existing authenticated workspace ops."""
import json
import time
import httpx
from fastapi import HTTPException
from .library_store import alias, receipt

ACTIONS = {'library_status', 'deps_add', 'deps_list', 'github_inspect', 'github_import'}
FIELDS = {'deps_add': {'ecosystem', 'name', 'version'}, 'github_import': {'name', 'version'},
          'github_inspect': {'name', 'ref'}}


class Library:
    def __init__(self, service):
        self.service = service
        self.db = service.db
        self.db.x('CREATE TABLE IF NOT EXISTS cv_project_dependencies(project INTEGER NOT NULL,alias TEXT NOT NULL,artifact TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(project,alias))')
        self.client = httpx.AsyncClient(timeout=140, transport=httpx.AsyncHTTPTransport(uds='/run/library/api.sock'))

    def bindings(self, project):
        return [{'alias': row['alias'], 'artifact_id': row['artifact']}
                for row in self.db.all('SELECT alias,artifact FROM cv_project_dependencies WHERE project=? ORDER BY alias', (project,))]

    async def request(self, path, body):
        try:
            response = await self.client.post('http://library/'+path, json=body)
            value = response.json()
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, {'code':'library_unavailable','message':'Controlled retrieval unavailable; no dependency installation is confirmed. Retry once after checking library_status; do not use unrestricted networking.'}) from None
        if response.status_code != 200:
            raise HTTPException(422, value)
        return value

    def summary(self, binding):
        value = receipt(binding['artifact_id'])
        prefix = './deps/' + binding['alias'] + '/'
        imports = {}
        if value['ecosystem'] == 'npm':
            if value.get('entrypoint'):
                imports[value['name']] = prefix + value['entrypoint']
            imports[value['name'] + '/'] = prefix
            if value['name'] == 'three':
                imports['three/addons/'] = prefix + 'examples/jsm/'
        return {key: value[key] for key in ('schema', 'ecosystem', 'name', 'version', 'artifact_id', 'file_count', 'bytes', 'license_report', 'scripts_policy')} | {
            'preview_prefix': prefix, 'importmap': {'imports': imports},
            'runtime_path': '/deps/' + binding['artifact_id'] + '/' + value['root'],
            'storage': 'shared immutable store; no files copied into project'}

    async def operate(self, project, run, body):
        action = body['action']
        if action == 'library_status':
            return {'schema': 'nova.library.v1', 'operations': sorted(ACTIONS), 'ecosystems': ['npm', 'pypi', 'github'],
                    'network': 'dedicated registry proxy; project egress remains disabled',
                    'installation': 'server-side; source write 1 MiB limit does not apply',
                    'limits': {'max_packages': 160, 'max_artifact_expanded_mib': 128, 'max_file_mib': 32,
                               'max_compressed_mib': 48, 'max_project_bindings': 24, 'retrieval_seconds': 120},
                    'policy': ['exact versions / immutable commits', 'no lifecycle scripts or PyPI source builds',
                               'mandatory license report; review_required is not publication approval'],
                    'examples': [{'action': 'deps_add', 'ecosystem': 'npm', 'name': 'three', 'version': '0.180.0'},
                                 {'action': 'deps_add', 'ecosystem': 'pypi', 'name': 'typing_extensions', 'version': '4.12.2'},
                                 {'action': 'github_inspect', 'name': 'd3/d3-ease', 'ref': 'v3.0.1'}]}
        if action == 'deps_list':
            return {'dependencies': [self.summary(binding) for binding in self.bindings(project)]}
        if action == 'github_inspect':
            return await self.request('inspect', {'name': body.get('name'), 'ref': body.get('ref', 'HEAD')})
        request = {key: body.get(key) for key in ('ecosystem', 'name', 'version')}
        if action == 'github_import':
            request['ecosystem'] = 'github'
        if request['ecosystem'] not in ('npm', 'pypi', 'github'):
            raise HTTPException(400, 'ecosystem must be npm, pypi or github')
        bindings = self.bindings(project)
        if len(bindings) >= 24:
            raise HTTPException(413, 'project dependency binding limit; owner cleanup required')
        value = await self.request('retrieve', request)
        binding = {'alias': alias(value), 'artifact_id': value['artifact_id']}
        # Binding authority lives only in the controller DB, never a project file.
        self.db.x('INSERT OR IGNORE INTO cv_project_dependencies VALUES(?,?,?,?)',
                  (project, binding['alias'], binding['artifact_id'], time.time()))
        self.service.event(run, 'dependency_bound', {'project': project, **binding, 'cache_hit': value['cache_hit']})
        return {**self.summary(binding), 'cache_hit': value['cache_hit']}
