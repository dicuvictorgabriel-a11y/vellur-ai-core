// NOVA Game Studio command bridge (docs/GAME-STUDIO.md). Added by nova-unity; do not edit.
// Development tool only: the Nova.Studio assembly is excluded from Universal Windows Platform (Xbox) builds by its
// asmdef. The bridge is one hidden object with no Update loop; the edit tools (NovaStudioTools) exist only while the
// owner is editing, so a build with Game Studio switched off renders exactly as without it.
//
// The Game Studio page sends {rid, cmd, args} through nova-live.js → unityInstance.SendMessage("NovaStudioBridge",
// "Command", json); the answer goes back through NovaStudio.jslib. Edits the owner makes in the scene (a handle drag,
// a tap that selects an object) arrive at the page as events. Every value is validated by NovaProps / NovaStudioState.
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.SceneManagement;
#if UNITY_WEBGL && !UNITY_EDITOR
using System.Runtime.InteropServices;
#endif

namespace Nova.Studio
{
    public sealed class NovaStudioBridge : MonoBehaviour
    {
        public const int MaxNodes = 4000;
        public const string ObjectName = "NovaStudioBridge";

#if UNITY_WEBGL && !UNITY_EDITOR
        [DllImport("__Internal")] static extern void NovaStudioReply(string json);
        [DllImport("__Internal")] static extern void NovaStudioEvent(string json);
#endif

        static NovaStudioBridge instance;

        /// <summary>Events raised in the scene (for PlayMode tests; the page receives them through the jslib).</summary>
        public static event Action<Dictionary<string, object>> Raised;

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        static void Boot()
        {
#if UNITY_WEBGL || UNITY_EDITOR || UNITY_STANDALONE
            if (instance != null) return;
            var go = new GameObject(ObjectName) { hideFlags = HideFlags.HideInHierarchy };
            DontDestroyOnLoad(go);
            instance = go.AddComponent<NovaStudioBridge>();
#endif
#if UNITY_EDITOR
            NovaEditorLink.Attach(go);      // Live Director: values from the phone while the owner plays in the Editor
#endif
        }

        /// <summary>Called by nova-live.js with {"rid": n, "cmd": "...", "args": [...]}.</summary>
        public void Command(string json)
        {
            object rid = null;
            var reply = new Dictionary<string, object>();
            try
            {
                var m = NovaMiniJson.ParseObject(json);
                m.TryGetValue("rid", out rid);
                string cmd = m.TryGetValue("cmd", out var c) ? c as string : "";
                var args = m.TryGetValue("args", out var a) && a is List<object> l ? l : new List<object>();
                reply["result"] = Handle(cmd, args);
                reply["ok"] = true;
            }
            catch (Exception e)
            {
                reply["ok"] = false;
                reply["error"] = e.Message;
            }
            reply["rid"] = rid;
#if UNITY_WEBGL && !UNITY_EDITOR
            NovaStudioReply(NovaMiniJson.Serialize(reply));
#endif
        }

        public static void Emit(string kind, Dictionary<string, object> data)
        {
            data["kind"] = kind;
            Raised?.Invoke(data);
#if UNITY_WEBGL && !UNITY_EDITOR
            NovaStudioEvent(NovaMiniJson.Serialize(data));
#endif
        }

        static string S(List<object> a, int i) => i < a.Count ? a[i] as string ?? "" : "";

        static GameObject Need(string id)
        {
            var go = NovaIds.Resolve(id);
            if (go == null) throw new Exception("object not found: " + id);
            return go;
        }

        /// <summary>One command. Public so PlayMode tests can drive Game Studio without a browser.</summary>
        public static object Handle(string cmd, List<object> a)
        {
            switch (cmd)
            {
                case "hello":
                    return Hello();
                case "enable":
                    NovaStudioTools.Ensure().SetEditing(true);
                    return Hello();
                case "disable":
                    NovaStudioTools.Shutdown();
                    return Hello();
                case "mode":
                    NovaStudioTools.Ensure().SetEditing(S(a, 0) != "play");
                    return Hello();
                case "hierarchy":
                    return Hierarchy();
                case "inspect":
                    return Inspect(S(a, 0));
                case "select":
                    return NovaStudioTools.Ensure().Select(S(a, 0) == "" ? null : Need(S(a, 0)));
                case "focus":
                    NovaStudioTools.Ensure().Focus(Need(S(a, 0)));
                    return true;
                case "tool":
                    NovaStudioTools.Ensure().SetTool(S(a, 0));
                    return S(a, 0);
                case "space":
                    NovaStudioTools.Ensure().SetSpace(S(a, 0) == "local");
                    return S(a, 0);
                case "set":
                {
                    string id = S(a, 0), key = S(a, 1);
                    var go = id == NovaProps.RenderSettingsId ? null : Need(id);
                    var def = NovaProps.Find(go, key) ?? throw new Exception("no editable property " + key);
                    object previous = def.get(go);
                    if (a.Count < 3) throw new Exception("a value is required");
                    if (!NovaProps.Apply(go, key, a[2], out string why)) throw new Exception(why);
                    return new Dictionary<string, object> { ["previous"] = previous, ["value"] = def.get(go) };
                }
                case "transform":
                {
                    var go = Need(S(a, 0));
                    var previous = NovaStudioState.TransformOf(go.transform);
                    if (a.Count < 2 || !(a[1] is Dictionary<string, object> t)) throw new Exception("a transform is required");
                    if (!NovaStudioState.SetTransform(go.transform, t, out string why)) throw new Exception(why);
                    return new Dictionary<string, object> { ["previous"] = previous, ["value"] = NovaStudioState.TransformOf(go.transform) };
                }
                case "active":
                {
                    var go = Need(S(a, 0));
                    bool on = a.Count > 1 && a[1] is bool b && b;
                    bool previous = go.activeSelf;
                    go.SetActive(on);
                    return new Dictionary<string, object> { ["previous"] = previous, ["value"] = go.activeSelf };
                }
                case "duplicate":
                {
                    string newId = S(a, 1);
                    if (!newId.StartsWith("studio:")) throw new Exception("new objects need a studio: id");
                    var go = NovaStudioState.Create(newId, S(a, 0), null, null, null, out string why) ?? throw new Exception(why);
                    go.transform.localPosition += go.transform.parent != null ? Vector3.right : Vector3.right;
                    return Node(go, 0);
                }
                case "spawn":
                {
                    string newId = S(a, 1);
                    if (!newId.StartsWith("studio:")) throw new Exception("new objects need a studio: id");
                    var go = NovaStudioState.Create(newId, null, S(a, 0), null, null, out string why) ?? throw new Exception(why);
                    var tools = NovaStudioTools.Current;
                    if (tools != null) go.transform.position = tools.PlacementPoint();
                    return Node(go, 0);
                }
                case "delete":
                {
                    var go = Need(S(a, 0));
                    if (NovaStudioTools.Current != null && NovaStudioTools.Current.Selected == go) NovaStudioTools.Current.Select(null);
                    go.SetActive(false);
                    return true;
                }
                case "restore":
                    Need(S(a, 0)).SetActive(true);
                    return true;
                case "destroy":
                {
                    string id = S(a, 0);
                    if (!id.StartsWith("studio:")) throw new Exception("only objects created in Game Studio can be destroyed");
                    var go = Need(id);
                    if (NovaStudioTools.Current != null && NovaStudioTools.Current.Selected == go) NovaStudioTools.Current.Select(null);
                    NovaIds.Forget(id);
                    Destroy(go);
                    return true;
                }
                case "assets":
                    NovaProps.For(null);
                    return new List<object>(NovaProps.Assets);
                case "load":
                    if (a.Count < 1 || !(a[0] is Dictionary<string, object> st)) throw new Exception("a saved state is required");
                    return new Dictionary<string, object>(NovaStudioState.Load(st));
                case "report":
                    return new Dictionary<string, object>(NovaStudioState.Report);
                case "tunables":
                    return Tunables();
                case "inspector":
                    return NovaStudioTools.Ensure().ShowInspector(a.Count > 0 && a[0] is bool show && show);
            }
            throw new Exception("unknown Game Studio command: " + cmd);
        }

        static Dictionary<string, object> Hello()
        {
            var t = NovaStudioTools.Current;
            return new Dictionary<string, object>
            {
                ["studio"] = 1,
                ["schema"] = NovaStudioState.Schema,
                ["editing"] = t != null && t.Editing,
                ["scene"] = SceneManager.GetActiveScene().name,
                ["selected"] = t != null && t.Selected != null ? NovaIds.IdOf(t.Selected) : "",
                ["tool"] = t != null ? t.Tool : "move",
                ["categories"] = new List<object>(NovaProps.Categories),
                ["report"] = new Dictionary<string, object>(NovaStudioState.Report),
            };
        }

        static Dictionary<string, object> Node(GameObject go, int depth)
        {
            var kinds = new List<object>();
            if (go.GetComponent<Camera>() != null) kinds.Add("camera");
            if (go.GetComponent<Light>() != null) kinds.Add("light");
            if (go.GetComponent<Rigidbody>() != null) kinds.Add("physics");
            if (go.GetComponent<Renderer>() != null) kinds.Add("mesh");
            if (go.GetComponent<Terrain>() != null) kinds.Add("terrain");
            var p = go.transform.parent;
            return new Dictionary<string, object>
            {
                ["id"] = NovaIds.IdOf(go),
                ["name"] = go.name,
                ["parent"] = p != null ? NovaIds.IdOf(p.gameObject) : "",
                ["depth"] = depth,
                ["active"] = go.activeSelf,
                ["kinds"] = kinds,
                ["children"] = go.transform.childCount,
            };
        }

        static List<object> Hierarchy()
        {
            var list = new List<object>
            {
                new Dictionary<string, object> { ["id"] = NovaProps.RenderSettingsId, ["name"] = "Scene lighting & environment", ["parent"] = "",
                                                 ["depth"] = 0, ["active"] = true, ["kinds"] = new List<object> { "environment" }, ["children"] = 0 },
            };
            var tools = NovaStudioTools.Current;
            void Walk(Transform t, int depth)
            {
                if (list.Count >= MaxNodes) return;
                if (tools != null && tools.Owns(t.gameObject)) return;
                if ((t.gameObject.hideFlags & HideFlags.HideInHierarchy) != 0) return;
                list.Add(Node(t.gameObject, depth));
                for (int i = 0; i < t.childCount; i++) Walk(t.GetChild(i), depth + 1);
            }
            for (int s = 0; s < SceneManager.sceneCount; s++)
            {
                var scene = SceneManager.GetSceneAt(s);
                if (!scene.isLoaded) continue;
                foreach (var root in scene.GetRootGameObjects()) Walk(root.transform, 0);
            }
            return list;
        }

        public const int MaxTunables = 300;

        /// <summary>Every editable value in the loaded scenes ([NovaTunable] members first, then lights, cameras,
        /// physics and the environment), for Live Director: NOVA picks the values an instruction refers to.</summary>
        static List<object> Tunables()
        {
            var game = new List<object>();
            var builtIn = new List<object>();
            void Add(GameObject go, string id, string name)
            {
                foreach (var d in NovaProps.For(go))
                {
                    if (game.Count + builtIn.Count >= MaxTunables) return;
                    if (d.type != "float" && d.type != "int" && d.type != "bool" && d.type != "color" && d.type != "enum") continue;
                    var e = d.Describe(go);
                    e["id"] = id;
                    e["object"] = name;
                    (d.category == "gameplay" || d.category == "character" ? game : builtIn).Add(e);
                }
            }
            Add(null, NovaProps.RenderSettingsId, "Scene lighting & environment");
            foreach (var n in Hierarchy())
            {
                if (game.Count + builtIn.Count >= MaxTunables) break;
                var node = (Dictionary<string, object>)n;
                var id = node["id"] as string;
                if (id == NovaProps.RenderSettingsId) continue;
                var go = NovaIds.Resolve(id);
                if (go != null && go.activeInHierarchy) Add(go, id, go.name);
            }
            game.AddRange(builtIn);
            return game;
        }

        static Dictionary<string, object> Inspect(string id)
        {
            var go = id == NovaProps.RenderSettingsId ? null : Need(id);
            var props = new List<object>();
            foreach (var d in NovaProps.For(go)) props.Add(d.Describe(go));
            var r = new Dictionary<string, object> { ["id"] = id, ["props"] = props };
            if (go == null)
            {
                r["name"] = "Scene lighting & environment";
                return r;
            }
            var comps = new List<object>();
            foreach (var c in go.GetComponents<Component>()) if (c != null) comps.Add(c.GetType().Name);
            r["name"] = go.name;
            r["active"] = go.activeSelf;
            r["transform"] = NovaStudioState.TransformOf(go.transform);
            var w = go.transform.position;
            r["world"] = new List<object> { (double)w.x, (double)w.y, (double)w.z };
            r["components"] = comps;
            r["created"] = NovaIds.IdOf(go).StartsWith("studio:");
            return r;
        }
    }
}
