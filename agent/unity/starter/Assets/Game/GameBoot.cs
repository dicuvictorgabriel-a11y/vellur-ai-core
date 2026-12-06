// NOVA starter game (nova-unity init). Replace it with the real game; keep the pattern: the world is built from code
// at start-up, so the project needs no hand-written scene, prefab or material files (Unity creates those as binary-ish
// YAML with generated ids that agents cannot write reliably).
using Nova;
using UnityEngine;

namespace Game
{
    public static class GameBoot
    {
        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        static void Boot()
        {
            if (Object.FindAnyObjectByType<PlayerBall>() == null) Build();
        }

        /// <summary>Creates the arena, the player, the pickups, a light and the camera. Returns the player.</summary>
        public static PlayerBall Build()
        {
            var lit = Shader.Find("Standard");

            var ground = GameObject.CreatePrimitive(PrimitiveType.Cube);
            ground.name = "Ground";
            ground.transform.position = new Vector3(0f, -0.5f, 0f);
            ground.transform.localScale = new Vector3(30f, 1f, 30f);
            Paint(ground, lit, new Color(0.17f, 0.19f, 0.24f));

            var ball = GameObject.CreatePrimitive(PrimitiveType.Sphere);
            ball.name = "Player";
            ball.transform.position = new Vector3(0f, 1f, 0f);
            Paint(ball, lit, new Color(1f, 0.48f, 0.72f));
            var body = ball.AddComponent<Rigidbody>();
            body.mass = 1f;
            body.linearDamping = 0.3f;
            body.angularDamping = 0.5f;
            body.interpolation = RigidbodyInterpolation.Interpolate;
            body.collisionDetectionMode = CollisionDetectionMode.ContinuousDynamic;
            ball.AddComponent<NovaProbe>().probeName = "player";
            var player = ball.AddComponent<PlayerBall>();

            for (int i = 0; i < 8; i++)
            {
                float a = i * Mathf.PI * 2f / 8f;
                var pickup = GameObject.CreatePrimitive(PrimitiveType.Cube);
                pickup.name = "Pickup " + (i + 1);
                pickup.transform.position = new Vector3(Mathf.Cos(a) * 8f, 0.6f, Mathf.Sin(a) * 8f);
                pickup.transform.localScale = Vector3.one * 0.6f;
                pickup.GetComponent<Collider>().isTrigger = true;
                Paint(pickup, lit, new Color(1f, 0.85f, 0.3f));
                pickup.AddComponent<Pickup>();
            }

            if (Object.FindAnyObjectByType<Light>() == null)
            {
                var sun = new GameObject("Sun").AddComponent<Light>();
                sun.type = LightType.Directional;
                sun.shadows = LightShadows.Soft;
                sun.transform.rotation = Quaternion.Euler(50f, -30f, 0f);
            }

            var cam = Camera.main;
            if (cam == null)
            {
                var go = new GameObject("Main Camera") { tag = "MainCamera" };
                cam = go.AddComponent<Camera>();
                go.AddComponent<AudioListener>();
            }
            cam.gameObject.AddComponent<FollowCamera>().target = ball.transform;
            return player;
        }

        static void Paint(GameObject go, Shader shader, Color color)
        {
            var renderer = go.GetComponent<Renderer>();
            if (shader != null) renderer.sharedMaterial = new Material(shader);
            renderer.sharedMaterial.color = color;
        }
    }
}
