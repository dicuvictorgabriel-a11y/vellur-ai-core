// NOVA Live Game bridge for Unity (docs/UNITY.md). Added by nova-unity; do not edit.
// Only in WebGL players: twice a second it hands nova-live.js a small snapshot of the running game with the same
// field names as NOVA's Godot bridge (nova_live.gd): t_ms, fps, frame_ms, nodes, objects, physics_objects, static_mb,
// heap_mb, scene, paused and the NovaProbe states. Errors need nothing here: Unity's WebGL player writes Debug.LogError
// and exceptions to the browser console, which nova-live.js already collects. Never part of the Xbox package's logic.
using UnityEngine;
using UnityEngine.Profiling;
using UnityEngine.SceneManagement;
#if UNITY_WEBGL && !UNITY_EDITOR
using System.Runtime.InteropServices;
#endif

namespace Nova
{
    public sealed class NovaLive : MonoBehaviour
    {
        const float Period = 0.5f;
        const int MaxJson = 6000;

#if UNITY_WEBGL && !UNITY_EDITOR
        [DllImport("__Internal")]
        static extern void NovaLiveState(string json);
#endif

        static NovaLive instance;
        float elapsed, sampled;
        int frames;

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        static void Boot()
        {
#if UNITY_WEBGL && !UNITY_EDITOR
            if (instance != null) return;
            var go = new GameObject("NovaLive") { hideFlags = HideFlags.HideInHierarchy };
            DontDestroyOnLoad(go);
            instance = go.AddComponent<NovaLive>();
#endif
        }

        void Update()
        {
            frames++;
            sampled += Time.unscaledDeltaTime;
            elapsed += Time.unscaledDeltaTime;
            if (elapsed < Period) return;
            string text = Snapshot(frames, sampled, true);
            if (text.Length > MaxJson) text = Snapshot(frames, sampled, false);
            elapsed = 0f;
            sampled = 0f;
            frames = 0;
#if UNITY_WEBGL && !UNITY_EDITOR
            NovaLiveState(text);
#endif
        }

        /// <summary>The snapshot as JSON (public for PlayMode tests).</summary>
        public static string Snapshot(int frames, float seconds, bool probes)
        {
            var j = new NovaJson();
            j.Num("t_ms", Time.realtimeSinceStartupAsDouble * 1000.0);
            j.Num("fps", seconds > 0f ? frames / seconds : 0f);
            j.Num("frame_ms", frames > 0 ? seconds * 1000f / frames : 0f);
            int nodes = Object.FindObjectsByType<Transform>(FindObjectsSortMode.None).Length;
            j.Int("nodes", nodes);
            j.Int("objects", nodes);
            int awake = 0;
            foreach (var body in Object.FindObjectsByType<Rigidbody>(FindObjectsSortMode.None))
            {
                if (!body.IsSleeping()) awake++;
            }
            j.Int("physics_objects", awake);
            j.Num("static_mb", Profiler.GetTotalAllocatedMemoryLong() / 1048576.0);
            j.Num("heap_mb", Profiler.GetMonoUsedSizeLong() / 1048576.0);
            j.Text("scene", SceneManager.GetActiveScene().name);
            j.Bool("paused", Time.timeScale == 0f);
            if (probes)
            {
                j.Begin("probes");
                foreach (var p in NovaProbe.Active)
                {
                    p.Write(j);
                }
                j.End();
            }
            else
            {
                j.Bool("probes_truncated", true);
            }
            return j.ToString();
        }
    }
}
