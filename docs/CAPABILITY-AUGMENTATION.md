# Capability augmentation — 2026-12-09

NOVA keeps its configured model and existing workflow, Knowledge, Context Bridge, asset ledger and contextual QA.
No new service, database, inference call or default npm dependency is introduced. This is a bounded addition to those
capabilities, suitable for the Self-Knowledge Manifest roadmap. No separate manifest roadmap file exists in this
checkout. `nova-capabilities` is a local discovery view of installed skill metadata and a small tool catalog, not a
claim that an optional tool or real-device benchmark has run. Existing engine registry and QA remain authoritative.

## Upstream review

GitHub metadata, source trees, licences, selected skill bodies, READMEs and package manifests were inspected at these
revisions. Dates are last repository pushes, not guarantees of support. No upstream installers or agents were run.

| Resource | Reviewed revision / last push | Licence | Decision and compatibility/security considerations |
| --- | --- | --- | --- |
| [ForgeSkills](https://github.com/sekaikx/ForgeSkills) | cefbba0720b5 / Oct 29 | Apache-2.0 | Vendor only engine-neutral lighting reference, unchanged, licence retained. Rigs are examples. External Python tooling, full orchestration, fixed visual thresholds and engine-specific advice excluded. |
| [awesome-gamedev-agent-skills](https://github.com/gamedev-skills/awesome-gamedev-agent-skills) | 38c4a0267b7f / Dec 7 | Apache-2.0 | Vendor art-direction reference with licence/NOTICE. Camera and profiling guides reviewed, but Godot 4.7 APIs conflict with NOVA's Godot 3.6 route. Engine-neutral adaptation in NOVA's skill. |
| [setcodes/gamedev-skills](https://github.com/setcodes/gamedev-skills) | 096c224aa498 / Oct 20 | MIT | Game-design/Blender/Godot skills overlap existing planning and chosen references. No additional pack installed. |
| [funplay-skill](https://github.com/FunplayAI/funplay-skill) | a34905cae1d2 / Jun 15 | MIT | Router and playable flow reviewed. Existing NOVA routing, ffmpeg and validation cover much of it. Unity MCP/Cocos/commercial workflows add unrelated context. |
| [Spector.js](https://github.com/BabylonJS/Spector.js) | 0e8d1fc6d127 / Dec 7 | MIT | Optional locked npm 0.9.33, WebGL only. Existing Playwright can inject it for one frame. Captures contain private scene/shader data and distort timings. No remote MCP or shipped instrumentation. |
| [three-perf](https://github.com/theatre-js/three-perf) | supplied URL returned GitHub 404 | unverified | Not integrated. Ownership/licence/version cannot be verified from that URL. Existing rAF/Long Animation Frame measurements remain. |
| [glTF Transform](https://github.com/donmccurdy/glTF-Transform) | 8e2a94a2616d / Dec 8 | MIT | Optional locked CLI 4.5.1, Node >=20. Actual inspect/dedup exercised on an existing CC0 GLB. Output must be separately reviewed. No engine dependency. |
| [OpenCV](https://github.com/opencv/opencv) | c6499f7941de / Dec 9 | Apache-2.0 | Maintained but large native/image stack for this need. Existing PNG/luminance/axe pipeline handles current severe darkness and contrast checks. Defer until a measured image-analysis gap requires it. |
| [ASSETMCP](https://github.com/evonar543/ASSETMCP) | 30942211216d / Jul 3 | MIT | Alpha 0.3.0, Python >=3.11, MCP, numpy, Pillow, trimesh, lxml etc. Overlaps nova-assets, adds provider/archive and dependency surface. Retain existing CC0/hash ledger. |
| [3d-asset-server](https://github.com/arielshad/3d-asset-server) | c67e565306a0 / Dec 8 | Apache-2.0 | 0.1.0, Node >=20, HTTP/MCP, free/paid providers. Adds server/provider credentials and licensing surface already handled by nova-assets. No service installed. |

Optional tools share `agent/tools/game/package-lock.json`. `npm ci --ignore-scripts` installs them into a task-local
folder on demand, reusing npm's cache. Never install into the product or the controller. Initial audit found four
moderate findings through caporal's glob/minimatch tree. Scoped override of caporal's glob to 15.0.3 removed them;
inspect/dedup were re-tested, and `npm audit --omit=dev` reported zero known vulnerabilities. This snapshot is not a
complete source audit. Use explicit local files, avoid untrusted batch/glob input, and keep normal container limits.
No dependency install scripts execute. Texture operations need platform-supported sharp binaries and remain unverified
here; no automatic blanket optimize command is recommended.

## Operational learning

The first prompt now searches authoritative Knowledge by the actual request instead of injecting ten most recent
Context Bridge memory records. It includes workspace owner decisions, filters deprecated advice, preserves repository
boundaries and caps retrieval at six records / 6,000 characters. Existing record ids and source fields remain.
Verified history now includes NOVA's QA summary and refuses explicit failed/unverified QA. Legacy records without
quality metadata retain their previous test-based behavior. Owner ticket revisions become searchable project-scoped
`proposed` observations with ticket/revision provenance, never silently promoted to proven causes. Secret screening,
owner locks and edit versions are reused. Global transferable rules require reviewed workspace knowledge or shipped
skills, keeping private project details out of other repositories.

Gameplay requests discover `nova-game-visual` alongside existing input standards in any task category. OpenCode loads
the skill body only when invoked. Its art/lighting references are separate files. Additional skills and tool recipes
can be searched during a run with `nova-capabilities search WORDS` and inspected with `show ID`; discovery executes
nothing. Cameras, game feel, environment readability and optimization remain adaptable to the product and engine.

## Measurements and limits

Local measurements in Cloud, Node 24, software Chromium; no paid inference or physical device used.

- Optional diagnostics first install took 2.98 s and about 196 MiB peak child RSS before the audit override. After the
  override, cached install took about 2 s and removed 23 packages. The stack is 68 MiB after the override and
  is never part of idle controller memory. Registry/network times vary.
- Locked glTF CLI after the override: inspect 287 ms, dedup 315 ms, second inspect 254 ms. Existing forest GLB grew
  from 189,784 to 199,628 bytes (+5.2%). The original was preserved; this change would be rejected as a size optimization.
- Real Chromium/Spector single-frame capture returned one GL clear command. Capture validates the integration recipe,
  not GPU timing or production-game performance. No game runtime depends on Spector.
- Synthetic retrieval with 1,001 project records returned the relevant older benchmark in 0.275 ms median /
  0.471 ms p95 over 100 queries, with a 354-character block. Recent-only retrieval would miss that older record.
- Tests cover gameplay/backend skill selection, bounded discovery, relevant memory after 12 unrelated newer records,
  deprecated memory exclusion, workspace decisions, repository privacy, feedback idempotency and QA-backed history.
- Added paid AI calls and tokens from extra model invocations: zero. Skill metadata has a small per-game listing
  cost. The skill body is 4,279 characters, separate references total 10,401 characters; local discovery took 45 ms
  and returned 872 bytes. Body/reference and retrieved-memory token totals depend on what the agent loads. These counts are
  reproducible; they are not tokenizer measurements.
- These changes improve available guidance and retrieval. A controlled DeepSeek before/after creative benchmark has
  not been run, so no numerical artistic-quality or model-token savings claim is made. The existing contextual QA
  can catch severe darkness and contrast failures; composition and game feel still need gameplay observation.
