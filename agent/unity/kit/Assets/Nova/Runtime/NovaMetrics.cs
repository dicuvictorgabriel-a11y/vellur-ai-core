// NOVA game metrics (docs/GAME-STUDIO.md, "Agent playtests"). Added by nova-unity; do not edit.
// Measurements a playtest reports to NOVA, which checks them against the project's nova-game.json targets:
//   NovaMetrics.Sample("combat.hitstop_ms", 83f);   // distributions → .count .mean .min .max .p50 .p95 .p99
//   NovaMetrics.Count("npc.stuck");                  // counters (sum)
//   NovaMetrics.Set("ragdoll.getup_ok_ratio", 0.94); // single values (last write wins)
// Enable() (called by NovaPlaytest.Begin) also samples every frame: frame_ms, physics.bodies, physics.max_speed, and
// counts physics.nan (NaN/inf position or velocity), physics.fast (faster than FastSpeed), console.errors and
// console.exceptions. Inert until enabled, so it costs nothing in a normal game. Write() saves
// <project>/Library/NovaPlaytest/metrics.json in the Editor (Application.persistentDataPath/NovaPlaytest in a player).
using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace Nova
{
    public static class NovaMetrics
    {
        public static float FastSpeed = 60f;          // m/s: faster than this is treated as a physics explosion
        public static float BodyScanInterval = 0.25f; // seconds between rigid body scans
        static readonly Dictionary<string, List<float>> samples = new Dictionary<string, List<float>>();
        static readonly Dictionary<string, double> counters = new Dictionary<string, double>();
        static readonly Dictionary<string, double> values = new Dictionary<string, double>();
        const int MaxSamples = 20000;
        static Sampler sampler;

        public static bool Enabled => sampler != null;

        // Entering Play Mode (also with Domain Reload off, as test runners use): start from nothing.
        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.SubsystemRegistration)]
        static void ResetOnPlay()
        {
            Application.logMessageReceived -= OnLog;
            sampler = null;
            Reset();
        }

        public static string Folder
        {
            get
            {
#if UNITY_EDITOR
                return Path.Combine(Path.GetDirectoryName(Application.dataPath), "Library", "NovaPlaytest");
#else
                return Path.Combine(Application.persistentDataPath, "NovaPlaytest");
#endif
            }
        }

        public static void Sample(string key, float value)
        {
            if (string.IsNullOrEmpty(key)) return;
            if (float.IsNaN(value) || float.IsInfinity(value)) { Count(key + ".nan"); return; }
            if (!samples.TryGetValue(key, out var list)) samples[key] = list = new List<float>();
            if (list.Count < MaxSamples) list.Add(value);
        }

        public static void Count(string key, double n = 1)
        {
            if (string.IsNullOrEmpty(key)) return;
            counters.TryGetValue(key, out var v);
            counters[key] = v + n;
        }

        public static void Set(string key, double value)
        {
            if (string.IsNullOrEmpty(key)) return;
            values[key] = value;
        }

        public static void Reset()
        {
            samples.Clear();
            counters.Clear();
            values.Clear();
        }

        /// <summary>Start per-frame sampling (frame time, rigid bodies, Console errors). Survives scene loads.</summary>
        public static void Enable()
        {
            if (sampler != null) return;
            var go = new GameObject("NovaMetrics") { hideFlags = HideFlags.HideInHierarchy };
            UnityEngine.Object.DontDestroyOnLoad(go);
            sampler = go.AddComponent<Sampler>();
            Application.logMessageReceived += OnLog;
        }

        public static void Disable()
        {
            Application.logMessageReceived -= OnLog;
            if (sampler != null) UnityEngine.Object.Destroy(sampler.gameObject);
            sampler = null;
        }

        static void OnLog(string message, string stack, LogType type)
        {
            if (type == LogType.Exception) Count("console.exceptions");
            else if (type == LogType.Error || type == LogType.Assert) Count("console.errors");
        }

        public static Dictionary<string, object> Snapshot()
        {
            var m = new Dictionary<string, object>();
            foreach (var kv in samples)
            {
                var list = kv.Value;
                if (list.Count == 0) continue;
                var sorted = new List<float>(list);
                sorted.Sort();
                double sum = 0;
                foreach (var v in sorted) sum += v;
                m[kv.Key + ".count"] = (double)sorted.Count;
                m[kv.Key + ".mean"] = sum / sorted.Count;
                m[kv.Key + ".min"] = (double)sorted[0];
                m[kv.Key + ".max"] = (double)sorted[sorted.Count - 1];
                m[kv.Key + ".p50"] = (double)Pct(sorted, 0.50);
                m[kv.Key + ".p95"] = (double)Pct(sorted, 0.95);
                m[kv.Key + ".p99"] = (double)Pct(sorted, 0.99);
            }
            foreach (var kv in counters) m[kv.Key] = kv.Value;
            foreach (var kv in values) m[kv.Key] = kv.Value;
            foreach (var k in new[] { "physics.nan", "physics.fast", "console.errors", "console.exceptions" })
                if (Enabled && !m.ContainsKey(k)) m[k] = 0.0;
            return m;
        }

        static float Pct(List<float> sorted, double q)
        {
            int i = (int)Math.Ceiling(q * sorted.Count) - 1;
            return sorted[Mathf.Clamp(i, 0, sorted.Count - 1)];
        }

        /// <summary>Save metrics.json (all values so far). Returns the path, or null when the file could not be written.</summary>
        public static string Write()
        {
            try
            {
                Directory.CreateDirectory(Folder);
                string path = Path.Combine(Folder, "metrics.json");
                var doc = new Dictionary<string, object>
                {
                    ["version"] = 1,
                    ["unity"] = Application.unityVersion,
                    ["scene"] = UnityEngine.SceneManagement.SceneManager.GetActiveScene().path,
                    ["metrics"] = Snapshot(),
                };
                File.WriteAllText(path, NovaMiniJson.Serialize(doc));
                return path;
            }
            catch (Exception e)
            {
                Debug.LogWarning("NovaMetrics: could not write metrics.json: " + e.Message);
                return null;
            }
        }

        sealed class Sampler : MonoBehaviour
        {
            float nextScan;

            void Update()
            {
                float dt = Time.unscaledDeltaTime;
                if (Time.frameCount > 2 && dt > 0f && dt < 5f) Sample("frame_ms", dt * 1000f);
                if (Time.unscaledTime >= nextScan)
                {
                    nextScan = Time.unscaledTime + BodyScanInterval;
                    ScanBodies();
                }
            }

            static void ScanBodies()
            {
                var bodies = UnityEngine.Object.FindObjectsByType<Rigidbody>(FindObjectsSortMode.None);
                float max = 0f;
                int nan = 0, fast = 0;
                foreach (var rb in bodies)
                {
                    if (rb == null || rb.isKinematic) continue;
                    Vector3 p = rb.position, v = rb.linearVelocity;
                    if (Bad(p) || Bad(v)) { nan++; continue; }
                    float s = v.magnitude;
                    if (s > max) max = s;
                    if (s > FastSpeed) fast++;
                }
                Sample("physics.bodies", bodies.Length);
                Sample("physics.max_speed", max);
                if (nan > 0) Count("physics.nan", nan);
                if (fast > 0) Count("physics.fast", fast);
            }

            static bool Bad(Vector3 v)
            {
                return float.IsNaN(v.x) || float.IsNaN(v.y) || float.IsNaN(v.z) ||
                       float.IsInfinity(v.x) || float.IsInfinity(v.y) || float.IsInfinity(v.z);
            }

            void OnDestroy()
            {
                if (sampler == this) Write();       // leaving Play Mode or the end of the test run: keep what was measured
            }
        }
    }
}
