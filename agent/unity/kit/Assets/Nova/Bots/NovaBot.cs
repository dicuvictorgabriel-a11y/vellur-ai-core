// NOVA bot: a virtual Xbox controller for PlayMode tests (docs/GAME-STUDIO.md, "Agent playtests"). Added by nova-unity;
// do not edit. Compiled only when the Input System package is installed (asmdef version define).
//
// It adds a real Input System Gamepad device and feeds it state events, so the game reads it exactly like the owner's
// controller: Gamepad.current, Input Actions bound to <Gamepad>, wasPressedThisFrame. Other gamepads (the owner's
// controller plugged into the PC) are disabled while the bot plays and re-enabled by Remove() or at the end of Play Mode.
//
//   yield return NovaBot.Move(new Vector2(0, 1), 1.5f);                    // left stick forward for 1.5 s
//   yield return NovaBot.MoveTo(player.transform, door.position, 0.6f, 8f, cam.transform, sprint: true);
//   yield return NovaBot.Press(GamepadButton.South);                       // A: jump
//   yield return NovaBot.Combo(0.18f, GamepadButton.West, GamepadButton.West, GamepadButton.North);
//   yield return NovaBot.Hold(GamepadButton.RightShoulder, 0.8f);          // e.g. block
//   NovaBot.Remove();
#if NOVA_INPUT_SYSTEM
using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;

namespace Nova
{
    public static class NovaBot
    {
        static Gamepad pad;
        static GamepadState state;
        static readonly List<InputDevice> disabled = new List<InputDevice>();
        static bool focusForced, oldRunInBackground;
        static InputSettings.BackgroundBehavior oldBackground;
#if UNITY_EDITOR
        static InputSettings.EditorInputBehaviorInPlayMode oldEditorInput;
#endif

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.SubsystemRegistration)]
        static void ResetOnPlay()
        {
            // A run that ended abruptly (Domain Reload off keeps statics): remove its bot and give controllers back.
            foreach (var d in new List<InputDevice>(InputSystem.devices))
            {
                if (d.name.StartsWith("NovaBotGamepad")) InputSystem.RemoveDevice(d);
                else if (d is Gamepad && !d.enabled) InputSystem.EnableDevice(d);
            }
            pad = null;
            state = default;
            disabled.Clear();
            RestoreFocus();
            Application.quitting -= Remove;
        }

        // Batch-mode test runs (GitHub Actions) and an unfocused Editor have no keyboard focus, and the Input System
        // then drops or resets device input by default: the game never saw the bot (task 53, every PlayMode test
        // failed). While the bot plays, input is accepted regardless of focus; Remove() puts the settings back.
        static void ForceFocus()
        {
            if (focusForced) return;
            var s = InputSystem.settings;
            oldRunInBackground = Application.runInBackground;
            oldBackground = s.backgroundBehavior;
            Application.runInBackground = true;
            s.backgroundBehavior = InputSettings.BackgroundBehavior.IgnoreFocus;
#if UNITY_EDITOR
            oldEditorInput = s.editorInputBehaviorInPlayMode;
            s.editorInputBehaviorInPlayMode = InputSettings.EditorInputBehaviorInPlayMode.AllDeviceInputAlwaysGoesToGameView;
#endif
            focusForced = true;
        }

        static void RestoreFocus()
        {
            if (!focusForced) return;
            var s = InputSystem.settings;
            Application.runInBackground = oldRunInBackground;
            s.backgroundBehavior = oldBackground;
#if UNITY_EDITOR
            s.editorInputBehaviorInPlayMode = oldEditorInput;
#endif
            focusForced = false;
        }

        /// <summary>The bot's controller (created on first use and made Gamepad.current).</summary>
        public static Gamepad Pad
        {
            get
            {
                if (pad == null || !pad.added)
                {
                    ForceFocus();
                    pad = InputSystem.AddDevice<Gamepad>("NovaBotGamepad");
                    foreach (var g in Gamepad.all)
                        if (g != pad && g.enabled) { InputSystem.DisableDevice(g); disabled.Add(g); }
                    state = default;
                    Application.quitting -= Remove;
                    Application.quitting += Remove;      // leaving Play Mode: the owner's controller works again
                }
                pad.MakeCurrent();
                return pad;
            }
        }

        static void Send()
        {
            InputSystem.QueueStateEvent(Pad, state);
        }

        /// <summary>Set both sticks and triggers at once (buttons unchanged).</summary>
        public static void Sticks(Vector2 move, Vector2 look = default, float leftTrigger = 0f, float rightTrigger = 0f)
        {
            state.leftStick = Vector2.ClampMagnitude(move, 1f);
            state.rightStick = Vector2.ClampMagnitude(look, 1f);
            state.leftTrigger = Mathf.Clamp01(leftTrigger);
            state.rightTrigger = Mathf.Clamp01(rightTrigger);
            Send();
        }

        public static void Button(GamepadButton button, bool down)
        {
            state = state.WithButton(button, down);
            Send();
        }

        /// <summary>Everything back to rest (sticks centred, no button held).</summary>
        public static void Release()
        {
            state = default;
            if (pad != null && pad.added) Send();
        }

        /// <summary>Remove the bot's controller and give the owner's controllers back.</summary>
        public static void Remove()
        {
            if (pad != null && pad.added) InputSystem.RemoveDevice(pad);
            pad = null;
            foreach (var d in disabled)
                if (d != null && d.added) InputSystem.EnableDevice(d);
            disabled.Clear();
            RestoreFocus();
        }

        public static IEnumerator Frames(int n)
        {
            for (int i = 0; i < n; i++) yield return null;
        }

        /// <summary>Tap a button: down for a few frames, then up.</summary>
        public static IEnumerator Press(GamepadButton button, int frames = 2)
        {
            Button(button, true);
            yield return Frames(Mathf.Max(1, frames));
            Button(button, false);
            yield return null;
        }

        public static IEnumerator Hold(GamepadButton button, float seconds)
        {
            Button(button, true);
            yield return new WaitForSeconds(seconds);
            Button(button, false);
            yield return null;
        }

        /// <summary>Press buttons one after another, `interval` seconds apart (combos).</summary>
        public static IEnumerator Combo(float interval, params GamepadButton[] buttons)
        {
            foreach (var b in buttons)
            {
                yield return Press(b);
                yield return new WaitForSeconds(interval);
            }
        }

        /// <summary>Hold the left stick in a direction for some seconds, then centre it.</summary>
        public static IEnumerator Move(Vector2 stick, float seconds, Vector2 look = default)
        {
            Sticks(stick, look);
            yield return new WaitForSeconds(seconds);
            Sticks(Vector2.zero);
        }

        public static IEnumerator Look(Vector2 stick, float seconds)
        {
            Sticks(state.leftStick, stick);
            yield return new WaitForSeconds(seconds);
            Sticks(state.leftStick, Vector2.zero);
        }

        /// <summary>Steer `actor` to `target` with the left stick, relative to the camera `view` (Camera.main when
        /// null), until it is within `arrive` metres or `timeout` seconds pass. Samples bot.moveto_ms or counts
        /// bot.moveto.timeout; NovaBot.Arrived tells which.</summary>
        public static IEnumerator MoveTo(Transform actor, Vector3 target, float arrive = 0.5f, float timeout = 10f,
                                         Transform view = null, bool sprint = false,
                                         GamepadButton sprintButton = GamepadButton.LeftStick)
        {
            float t0 = Time.time;
            Arrived = false;
            if (sprint) Button(sprintButton, true);
            while (actor != null && Time.time - t0 < timeout)
            {
                Vector3 to = target - actor.position;
                to.y = 0f;
                if (to.magnitude <= arrive) { Arrived = true; break; }
                Transform cam = view != null ? view : (Camera.main != null ? Camera.main.transform : null);
                Vector3 fwd = cam != null ? Vector3.ProjectOnPlane(cam.forward, Vector3.up).normalized : Vector3.forward;
                if (fwd.sqrMagnitude < 0.01f) fwd = Vector3.forward;
                Vector3 right = Vector3.Cross(Vector3.up, fwd);
                Vector3 dir = to.normalized;
                Sticks(new Vector2(Vector3.Dot(dir, right), Vector3.Dot(dir, fwd)).normalized, state.rightStick);
                yield return null;
            }
            if (sprint) Button(sprintButton, false);
            Sticks(Vector2.zero, state.rightStick);
            if (Arrived) NovaMetrics.Sample("bot.moveto_ms", (Time.time - t0) * 1000f);
            else NovaMetrics.Count("bot.moveto.timeout");
        }

        public static bool Arrived { get; private set; }
    }
}
#endif
