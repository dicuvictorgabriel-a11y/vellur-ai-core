using Nova;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Game
{
    /// <summary>
    /// Third-person player: camera-relative movement with a CharacterController, sprint, jump with coyote time and
    /// buffering, a punch, and animation through <see cref="HumanoidAnimator"/>. Xbox controller first (left stick move,
    /// A jump, left stick click or LB sprint, X punch), then keyboard (WASD, Space, Shift, F / left mouse).
    /// Feel values are [NovaTunable] so the owner can tune them in Game Studio.
    /// </summary>
    [RequireComponent(typeof(CharacterController))]
    public sealed class ThirdPersonPlayer : MonoBehaviour, INovaState
    {
        [NovaTunable("movement", 0f, 10f, 0.1f, Label = "Walk speed")] public float walkSpeed = 2.2f;
        [NovaTunable("movement", 0f, 14f, 0.1f, Label = "Run speed")] public float runSpeed = 4.6f;
        [NovaTunable("movement", 0f, 20f, 0.1f, Label = "Sprint speed")] public float sprintSpeed = 7.2f;
        [NovaTunable("movement", 1f, 80f, 0.5f, Label = "Acceleration")] public float acceleration = 24f;
        [NovaTunable("movement", 90f, 1440f, 10f, Label = "Turn speed (deg/s)")] public float turnSpeed = 720f;
        [NovaTunable("jump", 0f, 4f, 0.05f, Label = "Jump height")] public float jumpHeight = 1.25f;
        [NovaTunable("jump", -60f, -5f, 0.5f, Label = "Gravity")] public float gravity = -22f;
        [NovaTunable("jump", 0f, 0.4f, 0.01f, Label = "Coyote time")] public float coyoteTime = 0.12f;
        [NovaTunable("jump", 0f, 0.4f, 0.01f, Label = "Jump buffer")] public float jumpBuffer = 0.12f;

        public Transform cameraTransform;
        public HumanoidAnimator Anim { get; set; }
        public bool Grounded { get; private set; }
        public float Speed { get; private set; }
        public int Jumps { get; private set; }
        public int Punches { get; private set; }

        CharacterController body;
        Vector3 velocity;
        Vector2 move;
        bool driven, sprint, jumpQueued, punchQueued;
        float lastGrounded = -10f, lastJumpPress = -10f, punchUntil;
        bool wasGrounded = true;
        float airTime;
        Vector3 spawn, afterMove;

        void Awake()
        {
            body = GetComponent<CharacterController>();
            spawn = afterMove = transform.position;
        }

        void Update()
        {
            // Moved from outside (Game Studio, a test, a respawn): the CharacterController must see the new position.
            if ((transform.position - afterMove).sqrMagnitude > 1e-6f) { Physics.SyncTransforms(); velocity = Vector3.zero; }
            if (!driven) ReadInput();
            if (jumpQueued) { lastJumpPress = Time.time; jumpQueued = false; }

            // Camera-relative direction on the ground plane.
            Transform cam = cameraTransform != null ? cameraTransform : (Camera.main != null ? Camera.main.transform : null);
            Vector3 fwd = cam != null ? Vector3.ProjectOnPlane(cam.forward, Vector3.up).normalized : Vector3.forward;
            if (fwd.sqrMagnitude < 0.01f) fwd = Vector3.forward;
            Vector3 right = Vector3.Cross(Vector3.up, fwd);
            Vector3 wish = fwd * move.y + right * move.x;
            float amount = Mathf.Clamp01(wish.magnitude);
            float target = amount < 0.05f ? 0f : (sprint ? sprintSpeed : Mathf.Lerp(walkSpeed, runSpeed, Mathf.InverseLerp(0.5f, 1f, amount)));
            if (Time.time < punchUntil) target *= 0.3f;

            Vector3 flat = new Vector3(velocity.x, 0f, velocity.z);
            Vector3 desired = amount > 0.05f ? wish.normalized * target : Vector3.zero;
            flat = Vector3.MoveTowards(flat, desired, acceleration * Time.deltaTime);
            if (amount > 0.05f)
            {
                var look = Quaternion.LookRotation(wish.normalized, Vector3.up);
                transform.rotation = Quaternion.RotateTowards(transform.rotation, look, turnSpeed * Time.deltaTime);
            }

            Grounded = body.isGrounded;
            if (Grounded) lastGrounded = Time.time;
            if (Grounded && velocity.y < 0f) velocity.y = -2f;
            if (Time.time - lastJumpPress <= jumpBuffer && Time.time - lastGrounded <= coyoteTime)
            {
                velocity.y = Mathf.Sqrt(2f * jumpHeight * -gravity);
                lastJumpPress = lastGrounded = -10f;
                Jumps++;
                NovaMetrics.Count("player.jump");
                if (Anim != null) Anim.Play(0.05f, true, "Jump_Start", "Jump");
            }
            velocity.y += gravity * Time.deltaTime;
            velocity.x = flat.x;
            velocity.z = flat.z;
            body.Move(velocity * Time.deltaTime);
            afterMove = transform.position;
            Speed = new Vector3(body.velocity.x, 0f, body.velocity.z).magnitude;

            if (punchQueued)
            {
                punchQueued = false;
                if (Time.time >= punchUntil)
                {
                    Punches++;
                    punchUntil = Time.time + 0.45f;
                    NovaMetrics.Count("player.punch");
                    if (Anim != null) Anim.Play(0.06f, true, Punches % 2 == 1 ? "Punch_Jab" : "Punch_Cross", "Punch");
                }
            }

            Animate();
            if (transform.position.y < -20f) Respawn();
        }

        void Animate()
        {
            // CharacterController.isGrounded flickers for a frame on slopes and edges: only a real time in the air counts.
            airTime = body.isGrounded ? 0f : airTime + Time.deltaTime;
            bool grounded = airTime < 0.12f;
            if (Anim != null && Anim.ClipCount > 0)
            {
                if (Time.time < punchUntil) { /* the punch clip plays out */ }
                else if (Anim.Current.EndsWith("Jump_Start") && !Anim.Finished) { /* take-off plays out */ }
                else if (!grounded) Anim.Play(0.15f, false, "Jump_Loop", "Fall", "Jump");
                else if (!wasGrounded)
                {
                    Anim.Play(0.05f, true, "Jump_Land", "Land");
                }
                else if (Anim.Current.EndsWith("Jump_Land") && !Anim.Finished && Speed < 0.5f) { }
                else if (Speed < 0.15f) Anim.Play(0.2f, false, "Idle_Loop", "Idle");
                else if (Speed < (walkSpeed + runSpeed) * 0.5f)
                {
                    Anim.Play(0.2f, false, "Walk_Loop", "Walk");
                    Anim.SetSpeed(Mathf.Clamp(Speed / Mathf.Max(0.1f, walkSpeed), 0.5f, 1.6f));
                }
                else if (Speed < (runSpeed + sprintSpeed) * 0.5f)
                {
                    Anim.Play(0.2f, false, "Jog_Fwd_Loop", "Jog", "Run");
                    Anim.SetSpeed(Mathf.Clamp(Speed / Mathf.Max(0.1f, runSpeed), 0.6f, 1.5f));
                }
                else
                {
                    Anim.Play(0.2f, false, "Sprint_Loop", "Sprint", "Run");
                    Anim.SetSpeed(Mathf.Clamp(Speed / Mathf.Max(0.1f, sprintSpeed), 0.7f, 1.4f));
                }
            }
            wasGrounded = grounded;
        }

        void ReadInput()
        {
            var v = Vector2.zero;
            bool run = false;
            var pad = Gamepad.current;
            if (pad != null)
            {
                v = pad.leftStick.ReadValue();
                run |= pad.leftStickButton.isPressed || pad.leftShoulder.isPressed;
                jumpQueued |= pad.buttonSouth.wasPressedThisFrame;
                punchQueued |= pad.buttonWest.wasPressedThisFrame;
            }
            var kb = Keyboard.current;
            if (kb != null)
            {
                if (kb.wKey.isPressed || kb.upArrowKey.isPressed) v.y += 1f;
                if (kb.sKey.isPressed || kb.downArrowKey.isPressed) v.y -= 1f;
                if (kb.dKey.isPressed || kb.rightArrowKey.isPressed) v.x += 1f;
                if (kb.aKey.isPressed || kb.leftArrowKey.isPressed) v.x -= 1f;
                run |= kb.leftShiftKey.isPressed;
                jumpQueued |= kb.spaceKey.wasPressedThisFrame;
                punchQueued |= kb.fKey.wasPressedThisFrame;
            }
            var mouse = Mouse.current;
            if (mouse != null) punchQueued |= mouse.leftButton.wasPressedThisFrame;
            move = Vector2.ClampMagnitude(v, 1f);
            sprint = run;
        }

        /// <summary>Drives the player from code (tests, demos) instead of the controller.</summary>
        public void Drive(Vector2 input, bool sprinting = false)
        {
            driven = true;
            move = Vector2.ClampMagnitude(input, 1f);
            sprint = sprinting;
        }

        /// <summary>Gives control back to the controller / keyboard.</summary>
        public void Release()
        {
            driven = false;
            move = Vector2.zero;
            sprint = false;
        }

        public void Jump() { jumpQueued = true; }
        public void Punch() { punchQueued = true; }

        public void Respawn()
        {
            body.enabled = false;
            transform.position = spawn;
            body.enabled = true;
            velocity = Vector3.zero;
        }

        public void NovaState(NovaJson json)
        {
            json.Num("speed", Speed);
            json.Bool("grounded", Grounded);
            json.Int("jumps", Jumps);
            json.Text("animation", Anim != null ? Anim.Current : "");
        }
    }
}
