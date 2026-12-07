// Applies NOVA Game Studio's saved changes in every build, including the Xbox package (docs/GAME-STUDIO.md).
// Added by nova-unity; do not edit. The owner's edits are stored in Assets/Resources/nova-studio.json:
//   { "schema": 1, "revision": 7,
//     "objects":  { "<id>": { "t": { "p": [x,y,z], "r": [x,y,z], "s": [x,y,z] }, "active": true, "props": { "Light.intensity": 1.4 } } },
//     "spawned":  [ { "id": "studio:3", "asset": "<key from nova-studio-defs.json>" | "source": "<id to duplicate>", "parent": "<id>", "name": "Buoy" } ],
//     "deleted":  [ "<id>" ] }
// Transforms are local to the parent (position, Euler rotation, scale). Order per scene: created objects, removed
// objects (deactivated, so ids keep resolving), then transforms, active flags and properties. Values go through the same
// validation as live edits (NovaProps). Ids that do not resolve are reported in Report, never guessed; a path id whose
// scene is not loaded yet waits for that scene.
using System;
using System.Collections.Generic;
using System.Globalization;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Nova
{
    public static class NovaStudioState
    {
        public const int Schema = 1;

        static Dictionary<string, object> state;
        static bool booted;
        static float playTimeScale = 1f;
        static bool paused;

        /// <summary>The last application's outcome: applied counts, ids not found, values refused.</summary>
        public static readonly Dictionary<string, object> Report = new Dictionary<string, object>();

        public static float PlayTimeScale => playTimeScale;

        public static void SetPlayTimeScale(float v)
        {
            playTimeScale = Mathf.Clamp(v, 0f, 4f);
            if (!paused) Time.timeScale = playTimeScale;
        }

        /// <summary>Game Studio's edit mode pauses the game (time scale 0) and restores it afterwards.</summary>
        public static void SetPaused(bool p)
        {
            paused = p;
            Time.timeScale = p ? 0f : playTimeScale;
        }

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.BeforeSceneLoad)]
        static void Boot()
        {
            if (booted) return;
            booted = true;
            var text = Resources.Load<TextAsset>("nova-studio");
            if (text != null)
            {
                try { state = NovaMiniJson.ParseObject(text.text); }
                catch (Exception e) { Debug.LogError("NOVA Game Studio: nova-studio.json is invalid and was not applied: " + e.Message); }
                if (state != null && Num(state, "schema", 1) > Schema)
                {
                    Debug.LogError("NOVA Game Studio: nova-studio.json was saved by a newer NOVA (schema " + Num(state, "schema", 0) + "); not applied");
                    state = null;
                }
            }
            SceneManager.sceneLoaded += (scene, mode) => { if (state != null) Apply(state, scene.name); };
        }

        /// <summary>Replaces the saved state (Game Studio pushes the owner's latest saved version into a running build).</summary>
        public static Dictionary<string, object> Load(Dictionary<string, object> s)
        {
            state = s;
            return Apply(s, null);
        }

        static double Num(Dictionary<string, object> d, string k, double fallback)
        {
            return d.TryGetValue(k, out var v) && v is double n ? n : fallback;
        }

        static bool SceneLoaded(string id)
        {
            int c = id.IndexOf(":/");
            if (c <= 0) return true;
            string name = id.Substring(0, c);
            for (int i = 0; i < SceneManager.sceneCount; i++)
            {
                var s = SceneManager.GetSceneAt(i);
                if (s.isLoaded && s.name == name) return true;
            }
            return name == "runtime" || name == "DontDestroyOnLoad";
        }

        static bool InScene(string id, string scene)
        {
            if (scene == null) return true;
            int c = id.IndexOf(":/");
            return c <= 0 || id.Substring(0, c) == scene;
        }

        /// <summary>Applies a state (all scenes when <paramref name="scene"/> is null). Deterministic for the same input.</summary>
        public static Dictionary<string, object> Apply(Dictionary<string, object> s, string scene)
        {
            int applied = 0, created = 0, removed = 0;
            var missing = new List<object>();
            var refused = new List<object>();
            if (s.TryGetValue("spawned", out var sp) && sp is List<object> spawned)
            {
                foreach (var o in spawned)
                {
                    if (!(o is Dictionary<string, object> e) || !(e.TryGetValue("id", out var idv) && idv is string id)) continue;
                    if (NovaIds.Resolve(id) != null) continue;               // already created (state pushed twice)
                    string source = e.TryGetValue("source", out var sv) ? sv as string : null;
                    string asset = e.TryGetValue("asset", out var av) ? av as string : null;
                    if (!string.IsNullOrEmpty(source) && !InScene(source, scene)) continue;
                    if (!string.IsNullOrEmpty(source) && !SceneLoaded(source)) continue;
                    var go = Create(id, source, asset, e.TryGetValue("parent", out var pv) ? pv as string : null,
                                    e.TryGetValue("name", out var nv) ? nv as string : null, out string why);
                    if (go == null) refused.Add(id + ": " + why);
                    else created++;
                }
            }
            if (s.TryGetValue("deleted", out var dl) && dl is List<object> deleted)
            {
                foreach (var o in deleted)
                {
                    if (!(o is string id) || !InScene(id, scene)) continue;
                    var go = NovaIds.Resolve(id);
                    if (go == null) { if (SceneLoaded(id)) missing.Add(id); continue; }
                    go.SetActive(false);
                    removed++;
                }
            }
            if (s.TryGetValue("objects", out var ob) && ob is Dictionary<string, object> objects)
            {
                foreach (var kv in objects)
                {
                    if (!InScene(kv.Key, scene) || !(kv.Value is Dictionary<string, object> e)) continue;
                    var go = kv.Key == NovaProps.RenderSettingsId ? null : NovaIds.Resolve(kv.Key);
                    if (go == null && kv.Key != NovaProps.RenderSettingsId) { if (SceneLoaded(kv.Key)) missing.Add(kv.Key); continue; }
                    if (go != null && e.TryGetValue("t", out var tv) && tv is Dictionary<string, object> t)
                    {
                        if (!SetTransform(go.transform, t, out string why)) refused.Add(kv.Key + " transform: " + why);
                        else applied++;
                    }
                    if (go != null && e.TryGetValue("active", out var act) && act is bool on) go.SetActive(on);
                    if (e.TryGetValue("props", out var pr) && pr is Dictionary<string, object> props)
                    {
                        foreach (var p in props)
                        {
                            if (NovaProps.Apply(go, p.Key, p.Value, out string why)) applied++;
                            else refused.Add(kv.Key + " " + p.Key + ": " + why);
                        }
                    }
                }
            }
            Report["revision"] = Num(s, "revision", 0);
            Report["scene"] = scene ?? "*";
            Report["applied"] = applied;
            Report["created"] = created;
            Report["removed"] = removed;
            Report["missing"] = missing;
            Report["refused"] = refused;
            if (missing.Count > 0 || refused.Count > 0)
            {
                Debug.LogWarning("NOVA Game Studio: " + missing.Count + " saved object(s) not found, " + refused.Count +
                                 " value(s) refused: " + string.Join("; ", missing) + " " + string.Join("; ", refused));
            }
            return Report;
        }

        static float F(object o) => Convert.ToSingle(o, CultureInfo.InvariantCulture);

        static bool Vec(Dictionary<string, object> t, string k, out Vector3 v)
        {
            v = default;
            if (!t.TryGetValue(k, out var o)) return true;
            if (!(o is List<object> l) || l.Count != 3) return false;
            foreach (var x in l) if (!(x is double d) || double.IsNaN(d) || double.IsInfinity(d)) return false;
            v = new Vector3(F(l[0]), F(l[1]), F(l[2]));
            return true;
        }

        public static bool SetTransform(Transform tr, Dictionary<string, object> t, out string why)
        {
            why = "";
            if (!Vec(t, "p", out var p) || !Vec(t, "r", out var r) || !Vec(t, "s", out var sc)) { why = "three finite numbers per vector are required"; return false; }
            if (t.ContainsKey("p")) tr.localPosition = p;
            if (t.ContainsKey("r")) tr.localRotation = Quaternion.Euler(r);
            if (t.ContainsKey("s")) tr.localScale = sc;
            var body = tr.GetComponent<Rigidbody>();
            if (body != null)
            {
                // A body keeps its own pose (and interpolation writes it back to the transform): move it too.
                body.position = tr.position;
                body.rotation = tr.rotation;
                if (!body.isKinematic)
                {
                    body.linearVelocity = Vector3.zero;
                    body.angularVelocity = Vector3.zero;
                }
                Physics.SyncTransforms();
            }
            return true;
        }

        public static Dictionary<string, object> TransformOf(Transform tr)
        {
            var e = tr.localEulerAngles;
            return new Dictionary<string, object>
            {
                ["p"] = new List<object> { (double)tr.localPosition.x, (double)tr.localPosition.y, (double)tr.localPosition.z },
                ["r"] = new List<object> { (double)e.x, (double)e.y, (double)e.z },
                ["s"] = new List<object> { (double)tr.localScale.x, (double)tr.localScale.y, (double)tr.localScale.z },
            };
        }

        /// <summary>Creates a Game Studio object: a copy of an existing object or an approved asset (nova-studio-defs.json).</summary>
        public static GameObject Create(string id, string source, string asset, string parent, string name, out string why)
        {
            why = "";
            GameObject go = null;
            if (!string.IsNullOrEmpty(source))
            {
                var src = NovaIds.Resolve(source);
                if (src == null) { why = "the object to copy (" + source + ") was not found"; return null; }
                go = UnityEngine.Object.Instantiate(src, src.transform.parent);
                go.SetActive(true);
            }
            else if (!string.IsNullOrEmpty(asset))
            {
                Dictionary<string, object> def = null;
                foreach (var a in NovaProps.Assets) if (a.TryGetValue("key", out var k) && (k as string) == asset) def = a;
                if (def == null) { NovaProps.For(null); foreach (var a in NovaProps.Assets) if ((a["key"] as string) == asset) def = a; }
                if (def == null) { why = "asset " + asset + " is not in nova-studio-defs.json"; return null; }
                var prefab = Resources.Load<GameObject>(def["resource"] as string);
                if (prefab == null) { why = "asset " + asset + " could not be loaded from Resources"; return null; }
                go = UnityEngine.Object.Instantiate(prefab);
            }
            else
            {
                why = "a source object or an asset is required";
                return null;
            }
            if (!string.IsNullOrEmpty(parent))
            {
                var p = NovaIds.Resolve(parent);
                if (p != null) go.transform.SetParent(p.transform, false);
            }
            go.name = string.IsNullOrEmpty(name) ? go.name.Replace("(Clone)", "").Trim() : name;
            NovaIds.Register(id, go);
            return go;
        }
    }
}
