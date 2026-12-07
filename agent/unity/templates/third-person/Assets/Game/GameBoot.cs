// NOVA third-person template (nova-unity init --template third-person). Build the real game on it; keep the pattern:
// the world is built from code at start-up from imported models (Assets/Resources/Models, recorded in
// assets.lock.json), so the project needs no hand-written scene, prefab or material files.
using Nova;
using UnityEngine;

namespace Game
{
    public static class GameBoot
    {
        public const string Character = "Models/Characters/Humanoid/AnimationLibrary_Unity_Standard";
        public const string Props = "Models/Props/";

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        static void Boot()
        {
            if (Object.FindAnyObjectByType<ThirdPersonPlayer>() == null) Build();
        }

        /// <summary>Creates the ground, light, props, the player (animated Humanoid) and the camera. Returns the player.</summary>
        public static ThirdPersonPlayer Build()
        {
            var lit = Shader.Find("Standard");
            RenderSettings.ambientMode = UnityEngine.Rendering.AmbientMode.Trilight;
            RenderSettings.ambientSkyColor = new Color(0.62f, 0.72f, 0.86f);
            RenderSettings.ambientEquatorColor = new Color(0.46f, 0.50f, 0.46f);
            RenderSettings.ambientGroundColor = new Color(0.24f, 0.22f, 0.20f);
            RenderSettings.fog = true;
            RenderSettings.fogMode = FogMode.Linear;
            RenderSettings.fogColor = new Color(0.70f, 0.78f, 0.86f);
            RenderSettings.fogStartDistance = 35f;
            RenderSettings.fogEndDistance = 140f;

            var ground = GameObject.CreatePrimitive(PrimitiveType.Plane);
            ground.name = "Ground";
            ground.transform.localScale = new Vector3(12f, 1f, 12f);
            var groundMat = new Material(lit) { mainTexture = Checker(new Color(0.36f, 0.52f, 0.30f), new Color(0.32f, 0.47f, 0.27f)) };
            groundMat.mainTextureScale = new Vector2(30f, 30f);
            groundMat.SetFloat("_Glossiness", 0.05f);
            ground.GetComponent<Renderer>().sharedMaterial = groundMat;

            if (Object.FindAnyObjectByType<Light>() == null)
            {
                var sun = new GameObject("Sun").AddComponent<Light>();
                sun.type = LightType.Directional;
                sun.color = new Color(1f, 0.95f, 0.86f);
                sun.intensity = 1.15f;
                sun.shadows = LightShadows.Soft;
                sun.transform.rotation = Quaternion.Euler(48f, -35f, 0f);
            }

            var rng = new System.Random(7);
            Scatter("tree_oak", 10, 22f, 50f, 5.5f, rng);
            Scatter("tree_default", 10, 18f, 50f, 5f, rng);
            Scatter("tree_pineDefaultA", 12, 26f, 55f, 7f, rng);
            Scatter("rock_largeA", 6, 9f, 40f, 1.6f, rng);
            Scatter("rock_largeC", 6, 9f, 40f, 1.2f, rng);
            Scatter("plant_bushLarge", 14, 6f, 40f, 1.1f, rng);
            Place("campfire_stones", new Vector3(3.5f, 0f, 4f), 0.9f, 0f);
            Place("log_large", new Vector3(5.2f, 0f, 3.2f), 0.5f, 70f);

            var player = SpawnPlayer(Vector3.zero);
            var cam = PlayerCamera.Create(player.transform.Find("Camera Focus"));
            player.cameraTransform = cam.Output.transform;
            return player;
        }

        /// <summary>The player: CharacterController + the Humanoid model (Mannequin) scaled to 1.8 m, animated by
        /// <see cref="HumanoidAnimator"/>. Falls back to a visible stand-in only when the model was not imported.</summary>
        public static ThirdPersonPlayer SpawnPlayer(Vector3 at)
        {
            var root = new GameObject("Player") { tag = "Player" };
            root.transform.position = at;
            var cc = root.AddComponent<CharacterController>();
            cc.height = 1.8f;
            cc.radius = 0.32f;
            cc.center = new Vector3(0f, 0.9f, 0f);
            cc.stepOffset = 0.35f;
            cc.skinWidth = 0.04f;
            var focus = new GameObject("Camera Focus").transform;
            focus.SetParent(root.transform, false);
            focus.localPosition = new Vector3(0f, 1.45f, 0f);
            root.AddComponent<NovaProbe>().probeName = "player";
            var player = root.AddComponent<ThirdPersonPlayer>();

            var prefab = Resources.Load<GameObject>(Character);
            if (prefab != null)
            {
                var model = Object.Instantiate(prefab, root.transform);
                model.name = "Model";
                model.transform.localPosition = Vector3.zero;
                model.transform.localRotation = Quaternion.identity;
                FitHeight(model, 1.8f);
                if (model.GetComponent<Animator>() == null) model.AddComponent<Animator>();
                player.Anim = model.AddComponent<HumanoidAnimator>();
            }
            else
            {
                Debug.LogWarning("NOVA template: " + Character + " is missing; run the nova-assets import from template.json. Using a stand-in.");
                var stand = GameObject.CreatePrimitive(PrimitiveType.Capsule);
                Object.Destroy(stand.GetComponent<Collider>());
                stand.transform.SetParent(root.transform, false);
                stand.transform.localPosition = new Vector3(0f, 0.9f, 0f);
            }
            return player;
        }

        /// <summary>Instantiates Resources/Models/Props/<paramref name="name"/> scaled to <paramref name="height"/> metres,
        /// standing on the ground, with a collider fitted to its bounds. Returns null when the model is missing.</summary>
        public static GameObject Place(string name, Vector3 at, float height, float yaw)
        {
            var prefab = Resources.Load<GameObject>(Props + name);
            if (prefab == null) return null;
            var go = Object.Instantiate(prefab, at, Quaternion.Euler(0f, yaw, 0f));
            go.name = name;
            FitHeight(go, height);
            var b = Bounds(go);
            go.transform.position += new Vector3(0f, at.y - b.min.y, 0f);
            b = Bounds(go);
            if (go.GetComponentInChildren<Collider>() == null)
            {
                // A world-aligned child collider: imported models are often rotated (FBX axis conversion), so a box in the
                // model's own space would be wrong. Trees block only at the trunk.
                var col = new GameObject("Collider");
                col.transform.SetPositionAndRotation(b.center, Quaternion.identity);
                col.transform.SetParent(go.transform, true);
                var box = col.AddComponent<BoxCollider>();
                var size = b.size;
                if (name.StartsWith("tree")) size = new Vector3(Mathf.Max(0.3f, size.x * 0.12f), size.y, Mathf.Max(0.3f, size.z * 0.12f));
                var s = col.transform.lossyScale;
                box.size = new Vector3(size.x / Mathf.Max(1e-4f, s.x), size.y / Mathf.Max(1e-4f, s.y), size.z / Mathf.Max(1e-4f, s.z));
            }
            go.isStatic = true;
            return go;
        }

        static void Scatter(string name, int count, float minRadius, float maxRadius, float height, System.Random rng)
        {
            for (int i = 0; i < count; i++)
            {
                float a = (float)rng.NextDouble() * Mathf.PI * 2f;
                float r = Mathf.Lerp(minRadius, maxRadius, (float)rng.NextDouble());
                float h = height * Mathf.Lerp(0.8f, 1.25f, (float)rng.NextDouble());
                Place(name, new Vector3(Mathf.Cos(a) * r, 0f, Mathf.Sin(a) * r), h, (float)rng.NextDouble() * 360f);
            }
        }

        public static void FitHeight(GameObject go, float height)
        {
            var b = Bounds(go);
            if (b.size.y > 1e-4f) go.transform.localScale *= height / b.size.y;
        }

        public static Bounds Bounds(GameObject go)
        {
            var rs = go.GetComponentsInChildren<Renderer>();
            if (rs.Length == 0) return new Bounds(go.transform.position, Vector3.zero);
            var b = rs[0].bounds;
            for (int i = 1; i < rs.Length; i++) b.Encapsulate(rs[i].bounds);
            return b;
        }

        static Texture2D Checker(Color a, Color b)
        {
            var t = new Texture2D(2, 2) { filterMode = FilterMode.Point, wrapMode = TextureWrapMode.Repeat };
            t.SetPixels(new[] { a, b, b, a });
            t.Apply();
            return t;
        }
    }
}
