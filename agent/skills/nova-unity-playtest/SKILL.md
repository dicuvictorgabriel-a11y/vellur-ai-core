---
name: nova-unity-playtest
description: Use for every Unity game change you want proven by play: write PlayMode playtests with NovaBot (virtual Xbox controller), NovaPlaytest (named captures + image checks, waits) and NovaMetrics (frame time, physics stability, your own feel numbers), declare targets in nova-game.json, run them in the owner's real Unity Editor with `nova-director playtest`, and iterate until the targets hold.
---

# Play-test Unity games in the owner's real Editor

You cannot run Unity in your workspace. When the owner switched on **Autonomous mode** (Game Studio → Live Director),
`nova-director playtest` sends your current change to the owner's PC: Unity compiles it, runs your EditMode and
PlayMode tests there and gives you back the test results, Console errors, `metrics.json` and up to six captures. Use it
as your inner loop: change → playtest → read → fix. Without the switch, NOVA's GitHub Actions still compile and run the
same tests after your run (captures and the PC metrics are then missing).

## 1. Write a playtest (Assets/Tests/PlayMode)
The test assembly references `Game`, `Nova.Runtime`, `Nova.Bots`, `Unity.InputSystem`, `UnityEngine.TestRunner` and
`nunit.framework.dll` (`overrideReferences: true`). Build the world exactly as the game does (call your boot code or
load the scene), then drive it like a player:

```csharp
[UnityTest] public IEnumerator HeavyPunchKnocksDownAndTheNpcGetsUp() {
    NovaPlaytest.Begin("knockdown");                       // starts frame/physics/Console sampling
    var world = GameBoot.BuildArena();                     // your code, same as in the game
    yield return new WaitForSeconds(0.5f);                 // let physics settle
    yield return NovaPlaytest.Capture("arena-start");
    yield return NovaBot.MoveTo(world.Player.transform, world.Npc.transform.position, 1.2f, 6f);
    Assert.IsTrue(NovaBot.Arrived, "the player could not reach the NPC");
    yield return NovaBot.Hold(GamepadButton.West, 0.4f);   // X held: heavy punch (your binding)
    yield return NovaPlaytest.WaitUntil(() => world.Npc.IsDown, 1.5f, "ragdoll.knockdown_ms");
    Assert.IsTrue(NovaPlaytest.LastWaitOk, "a heavy punch did not knock the NPC down");
    yield return NovaPlaytest.Capture("npc-down");
    yield return NovaPlaytest.WaitUntil(() => world.Npc.IsStanding, 6f, "ragdoll.getup_ms");
    Assert.IsTrue(NovaPlaytest.LastWaitOk, "the NPC never got up");
    NovaPlaytest.Finish();
    NovaBot.Remove();                                       // always: gives the owner's controller back
}
```
- `NovaBot` (namespace `Nova`, assembly `Nova.Bots`, needs `com.unity.inputsystem`): `Press`, `Hold`, `Combo`, `Move`,
  `Look`, `Sticks`, `MoveTo(actor, target, arrive, timeout, view, sprint)`, `Release`, `Remove`. The game reads it as
  a real `Gamepad` (`Gamepad.current`, Input Actions bound to `<Gamepad>`). `GamepadButton` needs
  `using UnityEngine.InputSystem.LowLevel;`. Read input in `Update`, not only in UI callbacks. **In GitHub Actions
  (batch mode) the bot's input does not reach the game yet** (NOVA kit limit): prove movement there through your
  own drive method (`player.Drive(...)`), and start NovaBot tests with
  `if (Application.isBatchMode) Assert.Ignore("virtual controller: owner's Editor only");` — they run in
  `nova-director playtest`.
- `NovaPlaytest.Capture("name")`: Game view PNG + `shot.<name>.black/.white/.magenta/.mean/.contrast/.frozen`.
  Take few, meaningful captures (start, the key moment, the result); NOVA keeps the first six.
  In GitHub Actions (batch mode, no graphics) Capture returns at once (`shot.skipped`); never use
  `WaitForEndOfFrame` yourself in tests: it never resumes there and the test hangs until Unity's timeout.
- `NovaMetrics.Sample/Count/Set`: your feel numbers (`combat.hitstop_ms`, `npc.stuck`, `ragdoll.getup_ok_ratio`).
  Samples give `.count .mean .min .max .p50 .p95 .p99`.
- Assert real effects (moved, fell, got up, took damage, broke) with timeouts; never `Assert.Pass` or an empty test.
- Keep each test under ~60 s of game time; a whole run must fit the playtest timeout (default 900 s).

## 2. Declare targets (nova-game.json, next to Assets/)
```json
{"targets": {"frame_ms.p95": {"max": 20}, "ragdoll.getup_ms.p50": {"max": 3500},
             "ragdoll.getup_ms.timeout": {"max": 0}, "combat.hitstop_ms.p50": {"min": 40, "max": 120},
             "bot.moveto.timeout": {"max": 0}},
 "playtest": {"modes": ["EditMode", "PlayMode"], "timeout": 900}}
```
NOVA always adds its defaults: no exceptions, no NaN or exploding bodies, no black/white/magenta/frozen captures.
Targets come from the request's acceptance criteria; never loosen a target to make a run pass — fix the game. A target
that your tests never measure is reported as missing.

## 3. Run and read
- `nova-director playtest` (all tests), `--class Game.Tests.CombatTests`, `--regex "Knock|GetUp"`,
  `--modes PlayMode`. It prints each failed test with file:line, Console errors, every target as ok/FAILED/missing,
  and saves captures in `.nova/playtest/<job>/` (`last.json` has the raw result).
- Compile errors come back first: fix them before anything else.
- `nova-director shots JOB` re-reads an earlier run. At most 12 playtests per hour: batch your fixes, filter to the
  tests you changed while iterating, run everything once before you finish.
- Refused because the owner is playing: do other work and try again later; never ask the owner to stop.

## 4. Look at the captures
If your model accepts images (the prompt says so), open the PNGs in `.nova/playtest/` with the read tool and compare
them with what the request describes: framing, readable silhouettes, lighting, nothing pink/black, UI legible at TV
distance. That look is **advisory**: write what you saw in your report, never call it proof. If your model cannot see
images, rely on the image metrics and say the visual review is the owner's.

## 5. Report honestly
"Playtest job N on the owner's PC: X/Y tests passed, targets ok/failed …". NOVA's verification runs its own playtest
and judges only that; the console (Xbox) is confirmed only by the owner.
