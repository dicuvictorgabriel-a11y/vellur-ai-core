# Flax Engine: feasibility for NOVA (2026-12-06)

Verdict: **not integrated**. Flax is a capable engine, but the Xbox route NOVA has (UWP in Developer Mode, built on Linux)
was not found for Flax. Its repository notes point to the GDK for Xbox: a restricted SDK for licensed developers,
which NOVA never accepts for the owner. Per the brief, NOVA stopped here and documented the blocker instead of porting.

| Question | Finding | Source / confidence |
|---|---|---|
| Latest version | 1.13.7014.1 (GitHub releases) | github.com, read here |
| Linux editor | Supported. Needs the Vulkan SDK, .NET (10 for 1.13) and Clang (14+); a GPU with Vulkan for the editor | Flax repository build notes, read here |
| Headless | No documented headless export mode comparable to Godot's `--export`; cooking runs from the editor | not verified (docs.flaxengine.com blocked here) |
| Scripting | C# and C++ (visual scripting too) | well known; docs not re-read |
| Physics / ragdoll | NVIDIA PhysX: rigid bodies, joints, character controller, ragdolls | Flax docs (not re-read here) |
| Animation / IK | Animation graph with IK nodes (two-bone, aim) | Flax docs (not re-read here) |
| Controller | Gamepad input through its input system | Flax docs (not re-read here) |
| Testing | No headless gameplay-test harness like NOVA's `nova-xbox test` / `playtest` | not verified |
| **Xbox** | Repository notes refer to the GDK for Xbox (platform code not public). No UWP / Developer Mode export and no public statement about one were found | repository notes, read here; **blocker** until Flax says otherwise |
| Licence | Flax EULA: source available, with royalty terms above a revenue threshold. Exact current terms not verified (flaxengine.com blocked here) | to verify before any use |
| Resources | The editor needs a GPU and several GB of disk. It cannot run on the 4 GB VPS without a GPU; the agent image would grow by GBs | measured constraints of NOVA's servers |
| flax-engine-mcp | MIT, an MCP server for the Flax editor; needs Flax 1.13.7012+ and Node 20; only useful with a running editor (GPU) | github.com, read here |

## Platform states

| State | Status |
|---|---|
| engine installed | no |
| agent integration verified | no |
| dev runtime verified | no |
| Xbox export available | **no: GDK only (restricted)** |
| Xbox package generated | no |
| physical Xbox execution verified | no |

## Revisit when

- Flax publishes a UWP or Developer Mode export; or
- the owner joins the Xbox developer program and asks for GDK work. The SDK licence is then the owner's own decision,
  accepted by the owner and never by an agent. A Windows build worker would also be needed.

Until then, Godot 3.6 (`godot3`) stays NOVA's full 3D engine for Xbox. Its Bullet physics, glTF skeletons and
AnimationPlayer cover ragdoll-style physics and animation (docs/XBOX-ENGINES.md).
