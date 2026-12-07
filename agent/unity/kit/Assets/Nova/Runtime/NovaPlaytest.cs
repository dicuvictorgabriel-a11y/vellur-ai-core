// NOVA playtest helpers (docs/GAME-STUDIO.md, "Agent playtests"). Added by nova-unity; do not edit.
// Use them in PlayMode tests that NOVA runs in the owner's real Unity Editor (`nova-director playtest`):
//
//   [UnityTest] public IEnumerator HeavyHitKnocksDownAndRecovers() {
//       NovaPlaytest.Begin("ragdoll");
//       ... build or load the arena, spawn the player and an NPC ...
//       yield return NovaPlaytest.Capture("ragdoll-before");             // named capture + image checks
//       yield return NovaBot.Press(GamepadButton.West);                  // Nova.Bots: a virtual Xbox controller
//       yield return NovaPlaytest.WaitUntil(() => npc.IsDown, 1f, "ragdoll.knockdown_ms");
//       yield return NovaPlaytest.WaitUntil(() => npc.IsStanding, 5f, "ragdoll.getup_ms");
//       Assert.IsTrue(NovaPlaytest.LastWaitOk, "the NPC never got up");
//       yield return NovaPlaytest.Capture("ragdoll-after");
//       NovaPlaytest.Finish();                                            // writes metrics.json
//   }
//
// Capture(name) saves Library/NovaPlaytest/shots/<name>.png (≤ 960 px wide) and measures it: shot.<name>.black,
// .white, .magenta (missing shaders), .mean, .contrast and .frozen (identical to the previous capture although time
// passed). NOVA brings back the first six captures of a run. Names: lowercase letters, digits, - and _.
// In batch-mode CI (no graphics) Capture returns at once and counts shot.skipped.
using System;
using System.Collections;
using System.IO;
using System.Text;
using UnityEngine;

namespace Nova
{
    public static class NovaPlaytest
    {
        public const int MaxWidth = 960;
        static byte[] lastThumb;
        static float lastThumbTime = -1f;

        /// <summary>Captures need a rendering Editor or player (the owner's PC); batch-mode CI has none.</summary>
        public static bool CanCapture =>
            !Application.isBatchMode && SystemInfo.graphicsDeviceType != UnityEngine.Rendering.GraphicsDeviceType.Null;

        /// <summary>The result of the last WaitUntil: true when the condition held before the timeout.</summary>
        public static bool LastWaitOk { get; private set; }
        /// <summary>Seconds the last WaitUntil waited.</summary>
        public static float LastWaitSeconds { get; private set; }

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.SubsystemRegistration)]
        static void ResetOnPlay()
        {
            lastThumb = null;
            lastThumbTime = -1f;
        }

        /// <summary>Start measuring (frame time, physics stability, Console errors) for a scenario.</summary>
        public static void Begin(string scenario)
        {
            NovaMetrics.Enable();
            NovaMetrics.Count("playtest.scenarios");
            if (!string.IsNullOrEmpty(scenario)) NovaMetrics.Count("scenario." + Safe(scenario) + ".runs");
        }

        /// <summary>Write metrics.json now (it is also written when Play Mode ends).</summary>
        public static string Finish()
        {
            return NovaMetrics.Write();
        }

        /// <summary>Wait until the condition holds or the timeout passes (game time). With a metric key, the time it
        /// took is sampled in milliseconds, and a timeout is counted as &lt;key&gt;.timeout.</summary>
        public static IEnumerator WaitUntil(Func<bool> condition, float timeoutSeconds, string metricKey = null)
        {
            float t0 = Time.time;
            bool ok = condition();
            while (!ok && Time.time - t0 < timeoutSeconds)
            {
                yield return null;
                ok = condition();
            }
            LastWaitOk = ok;
            LastWaitSeconds = Time.time - t0;
            if (!string.IsNullOrEmpty(metricKey))
            {
                if (ok) NovaMetrics.Sample(metricKey, LastWaitSeconds * 1000f);
                else NovaMetrics.Count(metricKey + ".timeout");
            }
        }

        /// <summary>Capture the Game view at the end of this frame, save it and measure it.</summary>
        public static IEnumerator Capture(string name)
        {
            name = Safe(name);
            if (!CanCapture)
            {
                // GitHub Actions runs tests with -batchmode -nographics: there is no Game view, and WaitForEndOfFrame
                // never resumes there, so waiting would hang the test until Unity's timeout. Skip, never fail.
                NovaMetrics.Count("shot.skipped");
                yield break;
            }
            yield return new WaitForEndOfFrame();
            Texture2D full = ScreenCapture.CaptureScreenshotAsTexture();
            Texture2D small = null;
            try
            {
                if (full == null || full.width < 8 || full.height < 8)
                {
                    NovaMetrics.Count("shot.failed");
                    Debug.LogWarning("NovaPlaytest: no Game view image for " + name + " (is the Game view open?)");
                    yield break;
                }
                Color32[] src = full.GetPixels32();
                int sw = full.width, sh = full.height;
                int step = Mathf.Max(1, Mathf.CeilToInt(sw / (float)MaxWidth));
                int w = sw / step, h = sh / step;
                var px = new Color32[w * h];
                for (int y = 0; y < h; y++)
                    for (int x = 0; x < w; x++)
                        px[y * w + x] = src[(y * step) * sw + x * step];
                Measure(name, px, w, h);
                small = new Texture2D(w, h, TextureFormat.RGB24, false);
                small.SetPixels32(px);
                small.Apply(false);
                string dir = Path.Combine(NovaMetrics.Folder, "shots");
                Directory.CreateDirectory(dir);
                File.WriteAllBytes(Path.Combine(dir, name + ".png"), small.EncodeToPNG());
            }
            finally
            {
                if (full != null) UnityEngine.Object.Destroy(full);
                if (small != null) UnityEngine.Object.Destroy(small);
            }
        }

        static void Measure(string name, Color32[] px, int w, int h)
        {
            long black = 0, white = 0, magenta = 0;
            double sum = 0, sum2 = 0;
            foreach (var c in px)
            {
                double l = 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b;
                sum += l;
                sum2 += l * l;
                if (l < 8) black++;
                else if (l > 247) white++;
                if (c.r > 230 && c.g < 30 && c.b > 230) magenta++;
            }
            double n = Math.Max(1, px.Length);
            double mean = sum / n;
            string k = "shot." + name + ".";
            NovaMetrics.Set(k + "black", black / n);
            NovaMetrics.Set(k + "white", white / n);
            NovaMetrics.Set(k + "magenta", magenta / n);
            NovaMetrics.Set(k + "mean", mean / 255.0);
            NovaMetrics.Set(k + "contrast", Math.Sqrt(Math.Max(0, sum2 / n - mean * mean)) / 255.0);
            byte[] thumb = Thumb(px, w, h);
            bool frozen = false;
            if (lastThumb != null && Time.time - lastThumbTime > 0.2f)
            {
                double diff = 0;
                for (int i = 0; i < thumb.Length; i++) diff += Math.Abs(thumb[i] - lastThumb[i]);
                frozen = diff / thumb.Length < 0.5;            // identical within rounding: nothing moved or rendered
            }
            NovaMetrics.Set(k + "frozen", frozen ? 1 : 0);
            lastThumb = thumb;
            lastThumbTime = Time.time;
        }

        static byte[] Thumb(Color32[] px, int w, int h)
        {
            const int tw = 32, th = 18;
            var t = new byte[tw * th];
            for (int y = 0; y < th; y++)
                for (int x = 0; x < tw; x++)
                {
                    var c = px[(y * h / th) * w + x * w / tw];
                    t[y * tw + x] = (byte)((c.r * 54 + c.g * 183 + c.b * 19) >> 8);
                }
            return t;
        }

        public static string Safe(string name)
        {
            var sb = new StringBuilder();
            foreach (char ch in (name ?? "").ToLowerInvariant())
            {
                if ((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9')) sb.Append(ch);
                else if ((ch == '-' || ch == '_' || ch == ' ' || ch == '.') && sb.Length > 0) sb.Append(ch == ' ' || ch == '.' ? '-' : ch);
                if (sb.Length >= 40) break;
            }
            return sb.Length > 0 ? sb.ToString() : "shot";
        }
    }
}
