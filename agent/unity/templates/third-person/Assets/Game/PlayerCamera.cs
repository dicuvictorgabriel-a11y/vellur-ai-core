using Nova;
using Unity.Cinemachine;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Game
{
    /// <summary>
    /// Third-person orbit camera built on Cinemachine 3 (CinemachineCamera + OrbitalFollow + RotationComposer), created
    /// from code. Right stick (or mouse with the right button held) orbits; the camera keeps out of walls with a sphere
    /// cast from the target. Yaw/pitch are read from the Cinemachine axes, so tests can set them.
    /// </summary>
    public sealed class PlayerCamera : MonoBehaviour
    {
        [NovaTunable("camera", 1.5f, 12f, 0.1f, Label = "Distance")] public float distance = 4.6f;
        [NovaTunable("camera", 30f, 400f, 5f, Label = "Stick yaw speed")] public float yawSpeed = 170f;
        [NovaTunable("camera", 20f, 300f, 5f, Label = "Stick pitch speed")] public float pitchSpeed = 110f;
        [NovaTunable("camera", 0.02f, 1f, 0.01f, Label = "Mouse sensitivity")] public float mouseSensitivity = 0.15f;
        [NovaTunable("camera", 30f, 90f, 1f, Label = "Field of view")] public float fieldOfView = 55f;

        public CinemachineCamera Virtual { get; private set; }
        public CinemachineOrbitalFollow Orbit { get; private set; }
        public Camera Output { get; private set; }

        /// <summary>Creates the output camera (with a CinemachineBrain) and the orbit camera following
        /// <paramref name="focus"/> (a child of the player at chest height).</summary>
        public static PlayerCamera Create(Transform focus)
        {
            var cam = Camera.main;
            if (cam == null)
            {
                var go = new GameObject("Main Camera") { tag = "MainCamera" };
                cam = go.AddComponent<Camera>();
                go.AddComponent<AudioListener>();
            }
            cam.nearClipPlane = 0.1f;
            cam.farClipPlane = 600f;
            if (cam.GetComponent<CinemachineBrain>() == null) cam.gameObject.AddComponent<CinemachineBrain>();

            var rig = new GameObject("Player Camera");
            var vcam = rig.AddComponent<CinemachineCamera>();
            vcam.Follow = focus;
            vcam.LookAt = focus;
            var orbit = rig.AddComponent<CinemachineOrbitalFollow>();
            orbit.OrbitStyle = CinemachineOrbitalFollow.OrbitStyles.Sphere;
            orbit.VerticalAxis.Range = new Vector2(-25f, 65f);
            orbit.VerticalAxis.Value = 12f;
            rig.AddComponent<CinemachineRotationComposer>();
            var pc = rig.AddComponent<PlayerCamera>();
            pc.Virtual = vcam;
            pc.Orbit = orbit;
            pc.Output = cam;
            pc.Apply();
            return pc;
        }

        public float Yaw
        {
            get => Orbit.HorizontalAxis.Value;
            set => Orbit.HorizontalAxis.Value = Mathf.Repeat(value + 180f, 360f) - 180f;
        }

        public float Pitch
        {
            get => Orbit.VerticalAxis.Value;
            set => Orbit.VerticalAxis.Value = Mathf.Clamp(value, Orbit.VerticalAxis.Range.x, Orbit.VerticalAxis.Range.y);
        }

        void Apply()
        {
            Virtual.Lens.FieldOfView = fieldOfView;
            Orbit.Radius = AvoidWalls(distance);
        }

        float AvoidWalls(float wanted)
        {
            var focus = Virtual.Follow;
            if (focus == null) return wanted;
            var dir = Quaternion.Euler(Pitch, Yaw, 0f) * Vector3.back;
            var mask = ~(1 << 2);                                   // everything but Ignore Raycast
            foreach (var hit in Physics.SphereCastAll(focus.position, 0.25f, dir, wanted, mask, QueryTriggerInteraction.Ignore))
            {
                if (hit.collider.GetComponentInParent<ThirdPersonPlayer>() != null) continue;
                wanted = Mathf.Min(wanted, Mathf.Max(0.8f, hit.distance));
            }
            return wanted;
        }

        void Update()
        {
            if (Orbit == null) return;
            Vector2 look = Vector2.zero;
            var pad = Gamepad.current;
            if (pad != null) look += pad.rightStick.ReadValue() * new Vector2(yawSpeed, pitchSpeed) * Time.deltaTime;
            var mouse = Mouse.current;
            if (mouse != null && mouse.rightButton.isPressed) look += mouse.delta.ReadValue() * mouseSensitivity;
            Yaw += look.x;
            Pitch -= look.y;
            Apply();
        }
    }
}
