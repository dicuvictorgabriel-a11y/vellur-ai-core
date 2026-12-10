# PROJECT ASCENSION capability inventory before PR 118 merge

This audit describes implementation commit `993ca4003f66867e9cbd81826be6fb04b20acf96`. PR 118 remains open. Capabilities in the checkout become installed in NOVA only after the tested release is installed and the agent image is rebuilt. Production activation has not been confirmed.

## Reproducible source baseline

The remote annotated tag `ascension-pre-118-f8031aa` preserves `f8031aad03715b4b975a2d154249970c86b246b7`, the parent of PR 118 and the merged PR 117. Compare with that SHA using identical task inputs, knowledge records, model route, budget and verification profile.

```bash
git fetch origin tag ascension-pre-118-f8031aa
git worktree add ../nova-before-118 ascension-pre-118-f8031aa
git diff ascension-pre-118-f8031aa 993ca4003f66867e9cbd81826be6fb04b20acf96
```

This preserves source, bundled skills and committed dependency locks. A production database, learned records, secrets, original deployed container digest and historical remote model revision were unavailable. Rebuilding the source may resolve mutable base images or upstream dependencies differently. Source reproducibility and exact production-runtime reproducibility therefore have different limits. The earlier Ascension report used `50488c2` as its own baseline. Its measurements must retain that comparator.

## Skills and executable additions

| Item | Change in PR 118 | Installed knowledge or implementation |
| --- | --- | --- |
| `nova-game-visual` | Existing skill retained, `references/threejs.md` extended | On-demand specialist guidance, no separate new Three.js skill pack |
| `scene-doctor.js` plus MIT license | New, vendored upstream browser hook | Deterministic Three.js renderer/material/animation findings on selected desktop verification |
| `placement.mjs` | New NOVA adapter using the project's Three.js module | Callable transform and support-contact probes |
| `nova-godot4` | New native OpenCode skill registered in both registry copies | Compact entry point with three references, exports, scenes and gameplay |
| `nova-godot4` command | New wrapper around pinned standard Godot 4.7.2 | Native CLI passthrough and single-thread Web export into NOVA preview |
| Godot editor and templates | New image build input independent of Xbox | Official Linux editor, Linux x86_64 release template and single-thread Web release template with checksums |
| Godot verification | New runner/controller/browser integration | Main-scene headless startup, root `tests/run.gd` discovery, Web boot check |
| Preview transport | Updated existing handlers | Bounded streaming of static WASM/PCK up to 256 MiB through existing sandbox |
| `nova-design` | Existing guidance adjusted | Source-port proof precedes presentation polish |

Existing shared skills remain `nova-operability`, `nova-game-visual`, `nova-design`, `frontend-design`, `ui-ux-pro-max`, Playwright and scoped debugging/planning/verification skills. PR 118 adds no standalone terrain, water, combat, ragdoll, navigation or retargeting framework.

## External sources and reuse

| Source | Actual integration |
| --- | --- |
| emiliodominguez/threejs-skills, MIT, `ac4464c88ea395fc7df938de8db912b81d18c768` | Vendored `scene-doctor.js` with license. Animation/loader recipes linked. Other upstream skills and installer are not installed. |
| mrdoob/three.js, MIT | Existing shipped Three.js reused for matrix/raycast regressions. Official GLTFLoader/AnimationMixer and Soldier.glb exercised in a local rendered fixture. Official examples/addons linked by task. No new global Three.js runtime package. |
| Khronos glTF specification | Referenced for coordinate systems, skins and transforms |
| godotengine/godot and godot-builds, MIT, 4.7.2-stable | Official editor and export members pinned by SHA-512/SHA-256. Existing Godot 3 range installer reused at image build. |
| godotengine/godot-demo-projects, MIT, `281a99f02178db944bcddef39aa694e3bfbe354a` | Kinematic Character 3D and Dodge the Creeps downloaded and run as local benchmark fixtures. Targeted links to lighting, sky, IK, ragdoll, navigation and vehicle examples. Demo suite is not bundled. |
| godotengine/godot-docs | Linked official CLI, renderer, import, shader, animation, retargeting, navigation, UI and platform-export references. Pages use the stable documentation channel. |
| ForgeSkills, Apache-2.0, `cefbba0720b58b110a2e8ab36e71e46246ea1e29` | Previously vendored lighting reference retained |
| awesome-gamedev-agent-skills, Apache-2.0, `38c4a0267b7fc7e454a53186992ba30d209f04ac` | Previously vendored art-direction reference retained. Godot entries reviewed as references, no whole skill pack installed. |
| Rapier, Ecctrl and Recast | Existing selective reference recommendations for physics/controllers/navigation. Project adoption remains workload-specific. |
| Terrain3D, LimboAI, GUT, gdUnit4 and Godot Jolt | Investigated or referenced as project-specific options. No blanket plugin installation or advanced subsystem validation. |
| Playwright/Chromium, axe-core, Impeccable, existing asset tooling | Existing executable infrastructure reused |
| glTF Transform and Spector.js | Existing optional locked tool discovery retained. No newly measured optimization or GPU-time result in PR 118. |

cesartevisual/threejs-skills and wolffe/three.js-skills were reviewed without installation. The specified JulienDelquignies candidate returned 404 during the audit. tuomashatakka's candidate lacked a verified root license during review. THREE.js-RayTracing-Renderer, OpenCV, three-perf, ASSETMCP and 3d-asset-server were not added by this PR. No claim is made that every linked repository received a dependency-level security audit or native/Web compatibility test.

## Engine coverage

| Domain | Three.js | Godot 4 |
| --- | --- | --- |
| Rendering | Guidance on WebGL/GLSL versus WebGPU/TSL, color space, HDRI, shadows, materials and profiling. Scene diagnostic executable. | Guidance on Compatibility, Mobile and Forward+, PBR, shaders, shadows and lighting. Compatibility export actually exercised. |
| Environments | Shared composition/readability guidance and original-transform probes | Shared composition plus terrain, vegetation, MultiMesh and atmospheric guidance, with upstream links |
| Assets | GLTF/FBX loaders, compression, SkeletonUtils, hierarchy, pivots, units and original resources covered in reference | GLB/FBX import, inherited scenes, post-import adaptation and original transforms covered in reference |
| Animation | Mixer/crossfade, retargeting prerequisites, root motion, IK and paired-contact guidance. Real Walk clip exercised. | AnimationTree, BoneMap, root motion, SkeletonModifier and ragdoll transition guidance. No advanced animation benchmark performed. |
| Physics and gameplay | Octree/Capsule, Rapier controllers/joints, camera collision, vehicles and Recast references | CharacterBody3D, physics ticks, Jolt, vehicles, NavigationMesh and local AI guidance. Official character movement exercised. |
| UI/mobile | Existing shared signed movement, swipe, simultaneous-input and cancellation QA | Control mouse filtering, independent touches, safe areas and shared control standards described. Full Godot canvas control adapter remains incomplete. |
| Delivery | Existing browser lifecycle plus selected scene diagnostics | New pinned editor, headless startup, Linux release and Web export/boot paths |
| Advanced effects | References and engine freedom | References and renderer limitations. No newly shipped photorealistic terrain/water shader library. |

Knowledge coverage gives the agent a route to implementation. It does not establish mastery or verified completion of each listed subsystem.

## Activation and progressive loading

The existing deterministic workflow selector chooses skills from task text and category. Three.js is suggested for a new 3D browser game with no explicit engine and no detected source-port requirement. Explicit Three.js visual tasks select the existing game skill and desktop diagnostic. This selector uses pattern matching. Complex negation, engine comparisons and unusual wording are not comprehensively resolved.

Godot tasks outside research, infrastructure and Xbox paths select `nova-godot4` and shared skills. Web/browser/Safari terms select Web verification. Other Godot tasks default to native. A root Godot 4 `project.godot` can add the skill in the runner even when task text omits the engine. That fallback does not independently reclassify all controller acceptance checks. Godot 3 Xbox/UWP remains its established route.

The runner exposes selected skill names and descriptions to OpenCode. A skill body is loaded when the model invokes the skill tool. Reference files load when the model reads the relevant file. Automatic selection does not prove that the model read or followed every reference. `nova-capabilities` discovers installed skill metadata and existing optional tools locally.

## Spatial intelligence and visual correction

Implemented spatial probes compare corresponding transforms in chosen frames, including rotation, reflection, scale and shear. A raycast from a named anchor can classify supported, floating, penetrating or unknown. The callable helper requires project integration.

Automatic attachment inspection samples at most 24 named static parent-child glTF transforms, excluding animated targets and skin joints. The controller supplies these to the browser only for a matching mandatory reconstruction/placement requirement, a selected Three.js diagnostic and one identifiable uploaded model. The hook must observe an unambiguous rendered scene. Missing identification yields unavailable evidence. Broader spatial semantics, room accessibility, arbitrary interpenetration, collision clearances and Godot scene-tree reconstruction are guidance rather than a universal analyzer.

The Three.js diagnostic returns warnings and targeted findings. Missing light was detected in a rendered fixture. Landmark mismatches can fail a check. Existing gameplay screenshot brightness, contrast and frame-pacing checks remain. No new general vision critic or autonomous correction model was installed. Diagnostic warnings alone do not force correction. No live DeepSeek session demonstrated an end-to-end detect/fix/recheck artistic improvement.

## Measured overhead

Unicode characters measured from the exact workflow section and selected native skill headers for five fixed requests. Header counts omit an installed external Playwright skill and OpenCode's surrounding serialization. They measure a component of context overhead.

| Request | Workflow before / after | Skill headers before / after |
| --- | --- | --- |
| Three.js 3D browser game with camera movement | 2,222 / 2,222 | 1,850 / 1,850 |
| Godot 4 3D browser game with camera movement | 2,012 / 2,201 | 1,850 / 2,049 |
| Godot 4 native desktop game with camera movement | 1,980 / 1,306 | 1,162 / 1,361 |
| API timeout fix | 1,098 / 1,098 | 534 / 534 |
| Port attached original source and assets | 1,074 / 1,313 | 401 / 401 |

The Three.js reference grew from 3,411 to 6,695 characters when read. Godot's entry is 1,651 characters. Its exports, scenes and gameplay references contain 3,295, 3,201 and 3,907 characters respectively. These bodies are outside default prompt injection.

The owner-brief reminder and typed acceptance add context. Reading the preserved brief can add the full brief and requirements again after compaction. Archive manifest previews were reduced to 12 entries and bounded text, but total attachment/context cost depends on inputs.

No tokenizer-specific or billed token comparison was performed. No measured inference-cost reduction is claimed. The compaction fixture needed three revision requests with recovery versus one incorrect completion. The new Godot editor/templates add about 220 MiB on disk. Static binary streaming uses bounded chunks. No paid inference or additional service was used for these validations.

## Evidence classification and remaining work

| Evidence level | Result |
| --- | --- |
| Installed knowledge in release source | New Godot skill and references, extended Three.js reference, existing shared design/input knowledge |
| Implemented code | Source/attachment guards, owner-brief restoration, selected Three.js diagnostics/landmarks, Godot CLI/startup/export/boot, preview streaming |
| Simulated agent behavior | Real OpenCode 1.19.5 session with scripted model backend and real compaction recovered the required module. This is a protocol/recovery test. |
| Real local engine/browser execution | Three.js Soldier rig/Walk rendering and spatial probes. Two official Godot demos through real runner/controller preview handlers, keyboard motion, touch start and landscape resize. Linux export and 12-tick headless launch. |
| Real model-level validation | No comparative live DeepSeek implementation runs for PR 118. No proof that the inexpensive model consistently chooses and applies the new references. |
| Regression suite | 687 passed, 51 skipped in 134.20 s. Separate Chromium-enabled source/installer run, 15 passed in 5.62 s. This does not mean all skipped browser scenarios ran. |

Partial or open original Ascension requirements include comprehensive mandatory-requirement extraction beyond patterns, runtime equivalence of translated/bundled/native ports, full investigation of the actual Hard Time trace and NOVA-0074 knowledge activation, measured production token/cost/continuation improvements, robust phase-aware retrieval, advanced Three.js/Godot implementation libraries, automatic semantic scene understanding, proven visual self-correction, Godot-native simultaneous-touch/directional validation, physical iPhone Safari, native Windows/macOS and mobile export validation, comparative premium UI/art quality, sophisticated combat/IK/active ragdoll/NPC benchmarks and a fully versioned architecture manifest beyond existing metadata.

Persistent learning and cross-session retrieval infrastructure predate PR 118. Prior scripted tests demonstrated retrieval, not a measured improvement in live creative decisions. Owner feedback #54 surviving into the exact failed production task remains unconfirmed.

The Godot fixtures emitted a sandbox service-worker access warning while continuing to play. Linux main-scene startup and a Web canvas boot do not establish complete gameplay acceptance. The preview adapter rejects unsupported renderer/preset combinations with a diagnostic. Representative gameplay remains a separate required verification step.

PR 118 delivers a focused implementation increment within the larger Ascension objective. The evidence supports its listed mechanisms and fixture outcomes. Overall professional engine mastery, live-model efficiency and premium output quality remain to be demonstrated.
