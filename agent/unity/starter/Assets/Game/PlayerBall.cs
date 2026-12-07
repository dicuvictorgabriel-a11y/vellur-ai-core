using Nova;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Game
{
    /// <summary>The player: a ball rolled with the left stick (or WASD / arrow keys). Reports its score to NOVA.</summary>
    [RequireComponent(typeof(Rigidbody))]
    public sealed class PlayerBall : MonoBehaviour, INovaState
    {
        [NovaTunable("gameplay", 0f, 60f, 0.5f, Label = "Acceleration")]
        public float acceleration = 14f;
        public int Score { get; private set; }

        Rigidbody body;
        Vector2 move;
        bool driven;
        Vector3 spawn;

        void Awake()
        {
            body = GetComponent<Rigidbody>();
            spawn = transform.position;
        }

        void Update()
        {
            if (!driven) move = ReadMove();
        }

        void FixedUpdate()
        {
            body.AddForce(new Vector3(move.x, 0f, move.y) * acceleration, ForceMode.Acceleration);
            if (transform.position.y < -10f) Respawn();
        }

        /// <summary>Controller first, then keyboard. Clamped to length 1.</summary>
        public static Vector2 ReadMove()
        {
            var v = Vector2.zero;
            var pad = Gamepad.current;
            if (pad != null) v = pad.leftStick.ReadValue();
            var kb = Keyboard.current;
            if (kb != null)
            {
                if (kb.wKey.isPressed || kb.upArrowKey.isPressed) v.y += 1f;
                if (kb.sKey.isPressed || kb.downArrowKey.isPressed) v.y -= 1f;
                if (kb.dKey.isPressed || kb.rightArrowKey.isPressed) v.x += 1f;
                if (kb.aKey.isPressed || kb.leftArrowKey.isPressed) v.x -= 1f;
            }
            return Vector2.ClampMagnitude(v, 1f);
        }

        /// <summary>Drives the ball from code (tests, demos) instead of the controller.</summary>
        public void Drive(Vector2 input)
        {
            driven = true;
            move = Vector2.ClampMagnitude(input, 1f);
        }

        public void Collect()
        {
            Score++;
        }

        void Respawn()
        {
            body.linearVelocity = Vector3.zero;
            body.angularVelocity = Vector3.zero;
            transform.position = spawn;
        }

        public void NovaState(NovaJson json)
        {
            json.Int("score", Score);
        }
    }
}
