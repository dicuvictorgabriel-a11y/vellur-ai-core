// Stable object identifiers for NOVA Game Studio (docs/GAME-STUDIO.md). Added by nova-unity; do not edit.
// An object's id is its NovaId component's value when it has one, otherwise its scene path:
//   "<scene>:/Root/Child~1/Leaf"   (~k = the k-th sibling with the same name, counted from 0; ~0 is omitted)
// Path ids need no change to existing scenes or prefabs (imported projects keep every file and GUID); a NovaId pins an
// object whose name or place may change. Objects created by Game Studio get "studio:<n>" ids. Saved changes for an id
// that no longer resolves are reported, never guessed.
using System.Collections.Generic;
using System.Text;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Nova
{
    [DisallowMultipleComponent]
    public sealed class NovaId : MonoBehaviour
    {
        [Tooltip("Stable id used by NOVA Game Studio's saved changes. Leave empty to use the scene path.")]
        public string id = "";
    }

    public static class NovaIds
    {
        static readonly Dictionary<string, GameObject> runtime = new Dictionary<string, GameObject>();

        /// <summary>Registers an object created at run time (Game Studio duplicate / spawn).</summary>
        public static void Register(string id, GameObject go)
        {
            if (string.IsNullOrEmpty(id) || go == null) return;
            runtime[id] = go;
            var tag = go.GetComponent<NovaId>() ?? go.AddComponent<NovaId>();
            tag.id = id;
        }

        public static void Forget(string id)
        {
            if (!string.IsNullOrEmpty(id)) runtime.Remove(id);
        }

        public static string IdOf(GameObject go)
        {
            if (go == null) return "";
            var tag = go.GetComponent<NovaId>();
            if (tag != null && !string.IsNullOrEmpty(tag.id)) return tag.id;
            return PathOf(go.transform);
        }

        public static string PathOf(Transform t)
        {
            var parts = new List<string>();
            for (var cur = t; cur != null; cur = cur.parent) parts.Add(Segment(cur));
            parts.Reverse();
            var sb = new StringBuilder(t.gameObject.scene.IsValid() ? t.gameObject.scene.name : "runtime");
            sb.Append(':');
            foreach (var p in parts) sb.Append('/').Append(p);
            return sb.ToString();
        }

        static string Segment(Transform t)
        {
            int k = 0;
            if (t.parent != null)
            {
                for (int i = 0; i < t.parent.childCount; i++)
                {
                    var s = t.parent.GetChild(i);
                    if (s == t) break;
                    if (s.name == t.name) k++;
                }
            }
            else if (t.gameObject.scene.IsValid())
            {
                foreach (var r in t.gameObject.scene.GetRootGameObjects())
                {
                    if (r.transform == t) break;
                    if (r.name == t.name) k++;
                }
            }
            string name = t.name.Replace("/", "_").Replace("~", "-");
            return k == 0 ? name : name + "~" + k;
        }

        /// <summary>Finds the object for an id (NovaId components first, then the scene path), or null.</summary>
        public static GameObject Resolve(string id)
        {
            if (string.IsNullOrEmpty(id)) return null;
            if (runtime.TryGetValue(id, out var go) && go != null) return go;
            foreach (var tag in Object.FindObjectsByType<NovaId>(FindObjectsInactive.Include, FindObjectsSortMode.None))
            {
                if (tag.id == id) return tag.gameObject;
            }
            int colon = id.IndexOf(":/");
            if (colon <= 0) return null;
            string sceneName = id.Substring(0, colon);
            string[] segs = id.Substring(colon + 2).Split('/');
            for (int si = 0; si < SceneManager.sceneCount; si++)
            {
                var scene = SceneManager.GetSceneAt(si);
                if (!scene.isLoaded || scene.name != sceneName) continue;
                Transform cur = null;
                var roots = scene.GetRootGameObjects();
                for (int d = 0; d < segs.Length; d++)
                {
                    ParseSegment(segs[d], out string name, out int k);
                    Transform found = null;
                    int seen = 0;
                    if (d == 0)
                    {
                        foreach (var r in roots)
                        {
                            if (Clean(r.name) != name) continue;
                            if (seen++ == k) { found = r.transform; break; }
                        }
                    }
                    else
                    {
                        for (int i = 0; i < cur.childCount; i++)
                        {
                            var c = cur.GetChild(i);
                            if (Clean(c.name) != name) continue;
                            if (seen++ == k) { found = c; break; }
                        }
                    }
                    if (found == null) { cur = null; break; }
                    cur = found;
                }
                if (cur != null) return cur.gameObject;
            }
            return null;
        }

        static string Clean(string n) => n.Replace("/", "_").Replace("~", "-");

        static void ParseSegment(string seg, out string name, out int k)
        {
            int t = seg.LastIndexOf('~');
            k = 0;
            name = seg;
            if (t > 0 && int.TryParse(seg.Substring(t + 1), out int n))
            {
                k = n;
                name = seg.Substring(0, t);
            }
        }
    }
}
