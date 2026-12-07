// NOVA Live Director link (docs/GAME-STUDIO.md, "Live values"). Added by nova-unity; do not edit.
// Unity Editor only. While the owner plays the game in the Editor, the home relay (nova_unity_host.py) drops commands
// as JSON files in Library/NovaLive/inbox and reads the answers from Library/NovaLive/outbox: no network, no port, and
// Library is local and untracked. Only value commands are accepted (the same validated commands Game Studio's browser
// preview uses). Every second while Play Mode runs it also writes Library/NovaLive/state.json, so the relay knows the
// owner is playing and never interrupts the game (no automatic checkout, compile, Play or Stop meanwhile).
// When NOVA's "Start game" button started Play Mode with "fill the screen" (Library/NovaLive/play.json), the Game view
// is maximized and focused (so a controller drives the game, e.g. on a TV) and restored when Play Mode ends.
#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Nova.Studio
{
    public sealed class NovaEditorLink : MonoBehaviour
    {
        static readonly HashSet<string> Allowed = new HashSet<string> { "hello", "hierarchy", "inspect", "tunables", "set", "transform", "active", "report" };
        const int MaxFile = 64 * 1024;
        const int MaxPerPoll = 20;
        string dir;
        float nextState, nextPoll;
        UnityEditor.EditorWindow maximized;

        public static void Attach(GameObject host)
        {
            if (host.GetComponent<NovaEditorLink>() == null) host.AddComponent<NovaEditorLink>();
        }

        void Awake()
        {
            dir = Path.Combine(Path.GetDirectoryName(Application.dataPath), "Library", "NovaLive");
            try
            {
                Directory.CreateDirectory(Path.Combine(dir, "inbox"));
                Directory.CreateDirectory(Path.Combine(dir, "outbox"));
            }
            catch (Exception)
            {
                enabled = false;
                return;
            }
            Fill();
        }

        void Fill()
        {
            string p = Path.Combine(dir, "play.json");
            try
            {
                if (!File.Exists(p)) return;
                string text = File.ReadAllText(p);
                File.Delete(p);
                if (!text.Replace(" ", "").Contains("\"maximize\":true")) return;
                Type t = Type.GetType("UnityEditor.GameView,UnityEditor");
                if (t == null) return;
                var w = UnityEditor.EditorWindow.GetWindow(t);
                if (!w.maximized)
                {
                    w.maximized = true;
                    maximized = w;
                }
                w.Focus();
            }
            catch (Exception) { }
        }

        void Update()
        {
            float t = Time.unscaledTime;
            if (t >= nextState)
            {
                nextState = t + 1f;
                WriteState();
            }
            if (t >= nextPoll)
            {
                nextPoll = t + 0.2f;
                Poll();
            }
        }

        void WriteState()
        {
            var s = new Dictionary<string, object>
            {
                ["playing"] = true,
                ["scene"] = SceneManager.GetActiveScene().path,
                ["time"] = (double)DateTimeOffset.UtcNow.ToUnixTimeSeconds(),
                ["link"] = 1,
            };
            try { File.WriteAllText(Path.Combine(dir, "state.json"), NovaMiniJson.Serialize(s)); } catch (Exception) { }
        }

        void Poll()
        {
            string[] files;
            try { files = Directory.GetFiles(Path.Combine(dir, "inbox"), "*.json"); } catch (Exception) { return; }
            Array.Sort(files, StringComparer.Ordinal);
            int n = 0;
            foreach (var f in files)
            {
                if (n++ >= MaxPerPoll) break;
                string rid = Safe(Path.GetFileNameWithoutExtension(f));
                var reply = new Dictionary<string, object> { ["rid"] = rid };
                try
                {
                    if (new FileInfo(f).Length > MaxFile) throw new Exception("command too large");
                    var m = NovaMiniJson.ParseObject(File.ReadAllText(f));
                    string cmd = m.TryGetValue("cmd", out var c) ? c as string ?? "" : "";
                    if (!Allowed.Contains(cmd)) throw new Exception("command not allowed from the relay: " + cmd);
                    var args = m.TryGetValue("args", out var a) && a is List<object> l ? l : new List<object>();
                    reply["result"] = NovaStudioBridge.Handle(cmd, args);
                    reply["ok"] = true;
                }
                catch (Exception e)
                {
                    reply["ok"] = false;
                    reply["error"] = e.Message;
                }
                try
                {
                    File.Delete(f);
                    File.WriteAllText(Path.Combine(dir, "outbox", rid + ".json"), NovaMiniJson.Serialize(reply));
                }
                catch (Exception) { }
            }
        }

        static string Safe(string s)
        {
            var b = new StringBuilder();
            foreach (char ch in s ?? "")
            {
                if (b.Length >= 40) break;
                if (char.IsLetterOrDigit(ch) || ch == '-' || ch == '_') b.Append(ch);
            }
            return b.Length > 0 ? b.ToString() : "unnamed";
        }

        void OnDestroy()
        {
            try { File.Delete(Path.Combine(dir, "state.json")); } catch (Exception) { }
            try { if (maximized != null) maximized.maximized = false; } catch (Exception) { }
        }
    }
}
#endif
