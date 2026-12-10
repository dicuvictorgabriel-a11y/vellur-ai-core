# Third-party skills in this folder

These skills are installed in the agent image at `/usr/local/share/nova/skills`. The controller chooses a few per task
(`autopilot/app/intelligence/workflow.json`), and the runner exposes only those to OpenCode.

| Folder | Source | Revision | Licence | Changes |
|---|---|---|---|---|
| `systematic-debugging/` | https://github.com/obra/superpowers `skills/systematic-debugging` | `22f0b463e7a5e579904dd6211a520321035526f7` | MIT (`LICENSE`) | none |
| `test-driven-development/` | https://github.com/obra/superpowers `skills/test-driven-development` | `22f0b46…` | MIT (`LICENSE`) | none |
| `verification-before-completion/` | https://github.com/obra/superpowers `skills/verification-before-completion` | `22f0b46…` | MIT (`LICENSE`) | none |
| `writing-plans/` | https://github.com/obra/superpowers `skills/writing-plans` | `22f0b46…` | MIT (`LICENSE`) | none (NOVA's prompt overrides the plan location and the subagent hand-off) |
| `frontend-design/` | https://github.com/anthropics/skills `skills/frontend-design` | `6e83444ffacecd38b93d1be8381967de84a427f6` | Apache-2.0 (`LICENSE.txt`) | none |
| `ui-ux-pro-max/` | https://github.com/nextlevelbuilder/ui-ux-pro-max-skill `.claude/skills/ui-ux-pro-max` | `b37ebc7a00bbc9052216b908d6e6c12e869bc9c2` | MIT (`LICENSE`) | `scripts/tests/` removed |
| `nova-design/` | this repository | — | same as NOVA | original synthesis; sources in docs/intelligence/DESIGN_RULES.md |
| `nova-operability/` | this repository | — | same as NOVA | original synthesis; sources in docs/intelligence/OPERABILITY.md |

`playwright-cli` is not in this folder. It is installed by `@playwright/cli` (Apache-2.0) when the image is built.

Not a skill, but installed beside them: `impeccable@4.13.2` (Apache-2.0, https://github.com/pbakaus/impeccable), whose
detector NOVA runs. Telemetry is disabled with `IMPECCABLE_NO_TELEMETRY=1` and `DO_NOT_TRACK=1`.

`nova-game-visual/references/lighting.md` is unchanged from sekaikx/ForgeSkills
`cefbba0720b58b110a2e8ab36e71e46246ea1e29`, `skills/gamedev-lighting/SKILL.md` (Apache-2.0,
`LICENSE-ForgeSkills`). `art-direction.md` is unchanged from gamedev-skills/awesome-gamedev-agent-skills
`38c4a0267b7fc7e454a53186992ba30d209f04ac`, `skills/disciplines/create-game-assets/references/art-direction.md`
(Apache-2.0, `LICENSE-awesome`, `NOTICE-awesome`). NOVA's adapter skill is original. Upstream engine-specific APIs,
routers, agents, installation scripts and metric thresholds are excluded. Example lighting rigs are optional.

The on-demand Three.js scene diagnostic in `nova-game-visual/tools/scene-doctor.js` is upstream's browser hook at
[ac4464c](https://github.com/emiliodominguez/threejs-skills/blob/ac4464c88ea395fc7df938de8db912b81d18c768/skills/threejs-scene-doctor/assets/scene-doctor.js),
MIT, copyright 2026 Emilio Dominguez. Its license accompanies the file. NOVA runs it inside its existing
Playwright context. The upstream installer, browser launcher and CDN viewer are excluded.
