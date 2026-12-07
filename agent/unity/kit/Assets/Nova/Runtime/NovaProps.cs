// Editable properties for NOVA Game Studio (docs/GAME-STUDIO.md). Added by nova-unity; do not edit.
// Only properties defined here can be edited and saved. There is no general reflection over components:
//   * built-in definitions for Light, Camera, Rigidbody, renderer materials and the scene's lighting (RenderSettings);
//   * fields or properties a game marks with [NovaTunable("category", min, max)];
//   * members listed in Resources/nova-studio-defs.json ("members": type + member), for imported projects whose
//     scripts should stay untouched.
// Every value is validated (type, range, enum names) before it is applied. Categories match the protection groups the
// owner can lock against AI changes: world, visual, materials, character, physics, camera, gameplay, ui.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Reflection;
using UnityEngine;

namespace Nova
{
    /// <summary>Marks a field or property as editable in NOVA Game Studio.</summary>
    [AttributeUsage(AttributeTargets.Field | AttributeTargets.Property)]
    public sealed class NovaTunableAttribute : Attribute
    {
        public readonly string Category;
        public readonly float Min, Max, Step;
        public string Label = "";

        public NovaTunableAttribute(string category, float min = float.NaN, float max = float.NaN, float step = 0f)
        {
            Category = category;
            Min = min;
            Max = max;
            Step = step;
        }
    }

    public sealed class NovaPropDef
    {
        public string key, label, category, type;
        public double min = double.NaN, max = double.NaN, step;
        public string[] options;
        public Func<GameObject, object> get;
        public Action<GameObject, object> set;

        public Dictionary<string, object> Describe(GameObject go)
        {
            var d = new Dictionary<string, object>
            {
                ["key"] = key, ["label"] = label, ["category"] = category, ["type"] = type,
            };
            if (!double.IsNaN(min)) d["min"] = min;
            if (!double.IsNaN(max)) d["max"] = max;
            if (step > 0) d["step"] = step;
            if (options != null) d["options"] = new List<object>(options);
            try { d["value"] = get(go); } catch (Exception e) { d["value"] = null; d["error"] = e.Message; }
            return d;
        }
    }

    public static class NovaProps
    {
        public static readonly string[] Categories = { "world", "visual", "materials", "character", "physics", "camera", "gameplay", "ui" };

        public const string RenderSettingsId = "@render";

        sealed class MemberDef
        {
            public string type, member, category, label;
            public double min = double.NaN, max = double.NaN, step;
        }

        static List<MemberDef> listed;
        static readonly Dictionary<Type, List<KeyValuePair<MemberInfo, NovaTunableAttribute>>> tunables =
            new Dictionary<Type, List<KeyValuePair<MemberInfo, NovaTunableAttribute>>>();
        static readonly MaterialPropertyBlock block = new MaterialPropertyBlock();

        /// <summary>Asset list from nova-studio-defs.json ("assets": key, resource, label).</summary>
        public static List<Dictionary<string, object>> Assets { get; private set; } = new List<Dictionary<string, object>>();

        static void LoadListed()
        {
            if (listed != null) return;
            listed = new List<MemberDef>();
            var text = Resources.Load<TextAsset>("nova-studio-defs");
            if (text == null) return;
            try
            {
                var root = NovaMiniJson.ParseObject(text.text);
                if (root.TryGetValue("members", out var m) && m is List<object> members)
                {
                    foreach (var o in members)
                    {
                        if (!(o is Dictionary<string, object> d)) continue;
                        var md = new MemberDef
                        {
                            type = Str(d, "type"), member = Str(d, "member"), category = Str(d, "category", "gameplay"),
                            label = Str(d, "label"),
                        };
                        if (d.TryGetValue("min", out var mn) && mn is double a) md.min = a;
                        if (d.TryGetValue("max", out var mx) && mx is double b) md.max = b;
                        if (d.TryGetValue("step", out var st) && st is double c) md.step = c;
                        if (md.type.Length > 0 && md.member.Length > 0) listed.Add(md);
                    }
                }
                if (root.TryGetValue("assets", out var a2) && a2 is List<object> assets)
                {
                    foreach (var o in assets)
                    {
                        if (o is Dictionary<string, object> d && Str(d, "key").Length > 0 && Str(d, "resource").Length > 0) Assets.Add(d);
                    }
                }
            }
            catch (Exception e)
            {
                Debug.LogWarning("NOVA Game Studio: nova-studio-defs.json is invalid: " + e.Message);
            }
        }

        static string Str(Dictionary<string, object> d, string k, string fallback = "")
        {
            return d.TryGetValue(k, out var v) && v is string s ? s : fallback;
        }

        /// <summary>All editable properties of one object (or of the scene lighting for "@render").</summary>
        public static List<NovaPropDef> For(GameObject go)
        {
            LoadListed();
            var list = new List<NovaPropDef>();
            if (go == null) { AddRenderSettings(list); return list; }
            var light = go.GetComponent<Light>();
            if (light != null) AddLight(list);
            var cam = go.GetComponent<Camera>();
            if (cam != null) AddCamera(list);
            var body = go.GetComponent<Rigidbody>();
            if (body != null) AddBody(list);
            var renderer = go.GetComponent<Renderer>();
            if (renderer != null && renderer.sharedMaterial != null) AddMaterial(list, renderer.sharedMaterial);
            foreach (var mb in go.GetComponents<MonoBehaviour>())
            {
                if (mb == null) continue;
                AddTunables(list, mb.GetType());
            }
            return list;
        }

        public static NovaPropDef Find(GameObject go, string key)
        {
            foreach (var d in For(go)) if (d.key == key) return d;
            return null;
        }

        // ── validation ──────────────────────────────────────────────────────────────────────────────────────────
        public static bool Validate(NovaPropDef def, object raw, out object value, out string error)
        {
            value = null;
            error = "";
            switch (def.type)
            {
                case "float":
                case "int":
                    if (!(raw is double d) || double.IsNaN(d) || double.IsInfinity(d)) { error = "a number is required"; return false; }
                    if (!double.IsNaN(def.min) && d < def.min) d = def.min;
                    if (!double.IsNaN(def.max) && d > def.max) d = def.max;
                    value = def.type == "int" ? Math.Round(d) : d;
                    return true;
                case "bool":
                    if (!(raw is bool)) { error = "true or false is required"; return false; }
                    value = raw;
                    return true;
                case "color":
                case "vec3":
                    int n = def.type == "color" ? 4 : 3;
                    if (!(raw is List<object> l) || (l.Count != n && !(def.type == "color" && l.Count == 3))) { error = $"{n} numbers are required"; return false; }
                    var outList = new List<object>();
                    foreach (var x in l)
                    {
                        if (!(x is double v) || double.IsNaN(v) || double.IsInfinity(v)) { error = "every component must be a number"; return false; }
                        double c = v;
                        if (!double.IsNaN(def.min) && c < def.min) c = def.min;
                        if (!double.IsNaN(def.max) && c > def.max) c = def.max;
                        outList.Add(c);
                    }
                    if (def.type == "color" && outList.Count == 3) outList.Add(1.0);
                    value = outList;
                    return true;
                case "enum":
                    if (!(raw is string s) || def.options == null || Array.IndexOf(def.options, s) < 0) { error = "one of the listed options is required"; return false; }
                    value = s;
                    return true;
            }
            error = "unsupported type " + def.type;
            return false;
        }

        /// <summary>Validates and applies one value. Returns false (with the reason) when it was refused.</summary>
        public static bool Apply(GameObject go, string key, object raw, out string error)
        {
            var def = Find(go, key);
            if (def == null) { error = "no editable property " + key; return false; }
            if (!Validate(def, raw, out var v, out error)) return false;
            try { def.set(go, v); }
            catch (Exception e) { error = e.Message; return false; }
            return true;
        }

        // ── value helpers ───────────────────────────────────────────────────────────────────────────────────────
        static List<object> V(Color c) => new List<object> { (double)c.r, (double)c.g, (double)c.b, (double)c.a };
        static List<object> V(Vector3 v) => new List<object> { (double)v.x, (double)v.y, (double)v.z };
        static float F(object o) => Convert.ToSingle(o, CultureInfo.InvariantCulture);
        static Color C(object o) { var l = (List<object>)o; return new Color(F(l[0]), F(l[1]), F(l[2]), l.Count > 3 ? F(l[3]) : 1f); }
        static Vector3 Vec(object o) { var l = (List<object>)o; return new Vector3(F(l[0]), F(l[1]), F(l[2])); }

        static NovaPropDef P(string key, string label, string category, string type, double min, double max, double step,
                             Func<GameObject, object> get, Action<GameObject, object> set, string[] options = null)
        {
            return new NovaPropDef { key = key, label = label, category = category, type = type, min = min, max = max, step = step,
                                     get = get, set = set, options = options };
        }

        static void AddLight(List<NovaPropDef> l)
        {
            l.Add(P("Light.enabled", "Light on", "visual", "bool", double.NaN, double.NaN, 0,
                g => g.GetComponent<Light>().enabled, (g, v) => g.GetComponent<Light>().enabled = (bool)v));
            l.Add(P("Light.color", "Light colour", "visual", "color", 0, double.NaN, 0,
                g => V(g.GetComponent<Light>().color), (g, v) => g.GetComponent<Light>().color = C(v)));
            l.Add(P("Light.intensity", "Intensity", "visual", "float", 0, 100, 0.01,
                g => (double)g.GetComponent<Light>().intensity, (g, v) => g.GetComponent<Light>().intensity = F(v)));
            l.Add(P("Light.range", "Range", "visual", "float", 0, 1000, 0.1,
                g => (double)g.GetComponent<Light>().range, (g, v) => g.GetComponent<Light>().range = F(v)));
            l.Add(P("Light.spotAngle", "Spot angle", "visual", "float", 1, 179, 0.5,
                g => (double)g.GetComponent<Light>().spotAngle, (g, v) => g.GetComponent<Light>().spotAngle = F(v)));
            l.Add(P("Light.shadows", "Shadows", "visual", "enum", double.NaN, double.NaN, 0,
                g => g.GetComponent<Light>().shadows.ToString(),
                (g, v) => g.GetComponent<Light>().shadows = (LightShadows)Enum.Parse(typeof(LightShadows), (string)v),
                Enum.GetNames(typeof(LightShadows))));
            l.Add(P("Light.shadowStrength", "Shadow strength", "visual", "float", 0, 1, 0.01,
                g => (double)g.GetComponent<Light>().shadowStrength, (g, v) => g.GetComponent<Light>().shadowStrength = F(v)));
        }

        static void AddCamera(List<NovaPropDef> l)
        {
            l.Add(P("Camera.fieldOfView", "Field of view", "camera", "float", 1, 179, 0.5,
                g => (double)g.GetComponent<Camera>().fieldOfView, (g, v) => g.GetComponent<Camera>().fieldOfView = F(v)));
            l.Add(P("Camera.nearClipPlane", "Near clip", "camera", "float", 0.01, 100, 0.01,
                g => (double)g.GetComponent<Camera>().nearClipPlane, (g, v) => g.GetComponent<Camera>().nearClipPlane = F(v)));
            l.Add(P("Camera.farClipPlane", "Far clip", "camera", "float", 1, 100000, 1,
                g => (double)g.GetComponent<Camera>().farClipPlane, (g, v) => g.GetComponent<Camera>().farClipPlane = F(v)));
            l.Add(P("Camera.backgroundColor", "Background", "camera", "color", 0, double.NaN, 0,
                g => V(g.GetComponent<Camera>().backgroundColor), (g, v) => g.GetComponent<Camera>().backgroundColor = C(v)));
        }

        static void AddBody(List<NovaPropDef> l)
        {
            l.Add(P("Rigidbody.mass", "Mass", "physics", "float", 0.0001, 100000, 0.1,
                g => (double)g.GetComponent<Rigidbody>().mass, (g, v) => g.GetComponent<Rigidbody>().mass = F(v)));
            l.Add(P("Rigidbody.linearDamping", "Linear damping", "physics", "float", 0, 100, 0.01,
                g => (double)g.GetComponent<Rigidbody>().linearDamping, (g, v) => g.GetComponent<Rigidbody>().linearDamping = F(v)));
            l.Add(P("Rigidbody.angularDamping", "Angular damping", "physics", "float", 0, 100, 0.01,
                g => (double)g.GetComponent<Rigidbody>().angularDamping, (g, v) => g.GetComponent<Rigidbody>().angularDamping = F(v)));
            l.Add(P("Rigidbody.useGravity", "Gravity", "physics", "bool", double.NaN, double.NaN, 0,
                g => g.GetComponent<Rigidbody>().useGravity, (g, v) => g.GetComponent<Rigidbody>().useGravity = (bool)v));
            l.Add(P("Rigidbody.isKinematic", "Kinematic", "physics", "bool", double.NaN, double.NaN, 0,
                g => g.GetComponent<Rigidbody>().isKinematic, (g, v) => g.GetComponent<Rigidbody>().isKinematic = (bool)v));
        }

        // Material edits use a MaterialPropertyBlock on this renderer: the shared material asset is never changed.
        static void AddMaterial(List<NovaPropDef> l, Material m)
        {
            void AddColor(string key, string label, params string[] names)
            {
                foreach (var name in names)
                {
                    if (!m.HasProperty(name)) continue;
                    int id = Shader.PropertyToID(name);
                    l.Add(P(key, label, "materials", "color", 0, name.Contains("Emission") ? 16 : double.NaN, 0,
                        g => { var r = g.GetComponent<Renderer>(); r.GetPropertyBlock(block); return V(block.HasColor(id) ? block.GetColor(id) : r.sharedMaterial.GetColor(id)); },
                        (g, v) => { var r = g.GetComponent<Renderer>(); r.GetPropertyBlock(block); block.SetColor(id, C(v)); r.SetPropertyBlock(block); }));
                    return;
                }
            }
            void AddFloat(string key, string label, double min, double max, params string[] names)
            {
                foreach (var name in names)
                {
                    if (!m.HasProperty(name)) continue;
                    int id = Shader.PropertyToID(name);
                    l.Add(P(key, label, "materials", "float", min, max, 0.01,
                        g => { var r = g.GetComponent<Renderer>(); r.GetPropertyBlock(block); return (double)(block.HasFloat(id) ? block.GetFloat(id) : r.sharedMaterial.GetFloat(id)); },
                        (g, v) => { var r = g.GetComponent<Renderer>(); r.GetPropertyBlock(block); block.SetFloat(id, F(v)); r.SetPropertyBlock(block); }));
                    return;
                }
            }
            AddColor("Material.baseColor", "Base colour", "_BaseColor", "_Color");
            AddColor("Material.emission", "Emission", "_EmissionColor");
            AddFloat("Material.smoothness", "Smoothness", 0, 1, "_Smoothness", "_Glossiness");
            AddFloat("Material.metallic", "Metallic", 0, 1, "_Metallic");
            l.Add(P("Renderer.enabled", "Visible", "visual", "bool", double.NaN, double.NaN, 0,
                g => g.GetComponent<Renderer>().enabled, (g, v) => g.GetComponent<Renderer>().enabled = (bool)v));
        }

        static void AddRenderSettings(List<NovaPropDef> l)
        {
            l.Add(P("Render.ambientLight", "Ambient colour", "visual", "color", 0, 8, 0,
                g => V(RenderSettings.ambientLight), (g, v) => RenderSettings.ambientLight = C(v)));
            l.Add(P("Render.ambientIntensity", "Ambient intensity", "visual", "float", 0, 8, 0.01,
                g => (double)RenderSettings.ambientIntensity, (g, v) => RenderSettings.ambientIntensity = F(v)));
            l.Add(P("Render.reflectionIntensity", "Reflection intensity", "visual", "float", 0, 1, 0.01,
                g => (double)RenderSettings.reflectionIntensity, (g, v) => RenderSettings.reflectionIntensity = F(v)));
            l.Add(P("Render.fog", "Fog", "visual", "bool", double.NaN, double.NaN, 0,
                g => RenderSettings.fog, (g, v) => RenderSettings.fog = (bool)v));
            l.Add(P("Render.fogColor", "Fog colour", "visual", "color", 0, double.NaN, 0,
                g => V(RenderSettings.fogColor), (g, v) => RenderSettings.fogColor = C(v)));
            l.Add(P("Render.fogDensity", "Fog density", "visual", "float", 0, 1, 0.0005,
                g => (double)RenderSettings.fogDensity, (g, v) => RenderSettings.fogDensity = F(v)));
            l.Add(P("Time.timeScale", "Game speed", "gameplay", "float", 0, 4, 0.05,
                g => (double)NovaStudioState.PlayTimeScale, (g, v) => NovaStudioState.SetPlayTimeScale(F(v))));
            l.Add(P("Physics.gravity", "Gravity", "physics", "vec3", -100, 100, 0.1,
                g => V(Physics.gravity), (g, v) => Physics.gravity = Vec(v)));
        }

        // ── game-defined members ([NovaTunable] or nova-studio-defs.json) ─────────────────────────────────────────
        static void AddTunables(List<NovaPropDef> l, Type t)
        {
            if (!tunables.TryGetValue(t, out var members))
            {
                members = new List<KeyValuePair<MemberInfo, NovaTunableAttribute>>();
                const BindingFlags flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
                foreach (var f in t.GetFields(flags))
                {
                    var a = f.GetCustomAttribute<NovaTunableAttribute>();
                    if (a != null) members.Add(new KeyValuePair<MemberInfo, NovaTunableAttribute>(f, a));
                }
                foreach (var p in t.GetProperties(flags))
                {
                    var a = p.GetCustomAttribute<NovaTunableAttribute>();
                    if (a != null && p.CanRead && p.CanWrite) members.Add(new KeyValuePair<MemberInfo, NovaTunableAttribute>(p, a));
                }
                foreach (var md in listed)
                {
                    if (md.type != t.FullName && md.type != t.Name) continue;
                    MemberInfo mi = (MemberInfo)t.GetField(md.member, flags) ?? t.GetProperty(md.member, flags);
                    if (mi == null) { Debug.LogWarning("NOVA Game Studio: " + t.Name + " has no member " + md.member); continue; }
                    var a = new NovaTunableAttribute(md.category, (float)md.min, (float)md.max, (float)md.step) { Label = md.label };
                    members.Add(new KeyValuePair<MemberInfo, NovaTunableAttribute>(mi, a));
                }
                tunables[t] = members;
            }
            foreach (var kv in members)
            {
                var def = Member(t, kv.Key, kv.Value);
                if (def != null) l.Add(def);
            }
        }

        static NovaPropDef Member(Type owner, MemberInfo mi, NovaTunableAttribute a)
        {
            Type vt = mi is FieldInfo fi ? fi.FieldType : ((PropertyInfo)mi).PropertyType;
            object Read(Component c) => mi is FieldInfo f ? f.GetValue(c) : ((PropertyInfo)mi).GetValue(c);
            void Write(Component c, object v) { if (mi is FieldInfo f) f.SetValue(c, v); else ((PropertyInfo)mi).SetValue(c, v); }
            Component Comp(GameObject g) => g.GetComponent(owner);
            string type;
            Func<object, object> toJson;
            Func<object, object> fromJson;
            string[] options = null;
            if (vt == typeof(float)) { type = "float"; toJson = o => (double)(float)o; fromJson = o => F(o); }
            else if (vt == typeof(double)) { type = "float"; toJson = o => o; fromJson = o => Convert.ToDouble(o, CultureInfo.InvariantCulture); }
            else if (vt == typeof(int)) { type = "int"; toJson = o => (double)(int)o; fromJson = o => Convert.ToInt32(o, CultureInfo.InvariantCulture); }
            else if (vt == typeof(bool)) { type = "bool"; toJson = o => o; fromJson = o => (bool)o; }
            else if (vt == typeof(Color)) { type = "color"; toJson = o => V((Color)o); fromJson = o => C(o); }
            else if (vt == typeof(Vector3)) { type = "vec3"; toJson = o => V((Vector3)o); fromJson = o => Vec(o); }
            else if (vt.IsEnum) { type = "enum"; options = Enum.GetNames(vt); toJson = o => o.ToString(); fromJson = o => Enum.Parse(vt, (string)o); }
            else { Debug.LogWarning("NOVA Game Studio: unsupported tunable type " + vt.Name + " for " + owner.Name + "." + mi.Name); return null; }
            string cat = Array.IndexOf(Categories, a.Category) >= 0 ? a.Category : "gameplay";
            return P(owner.Name + "." + mi.Name, string.IsNullOrEmpty(a.Label) ? Nice(mi.Name) : a.Label, cat, type,
                float.IsNaN(a.Min) ? double.NaN : a.Min, float.IsNaN(a.Max) ? double.NaN : a.Max, a.Step,
                g => toJson(Read(Comp(g))), (g, v) => Write(Comp(g), fromJson(v)), options);
        }

        static string Nice(string member)
        {
            var sb = new System.Text.StringBuilder();
            foreach (char c in (member.StartsWith("m_") ? member.Substring(2) : member).TrimStart('_'))
            {
                if (char.IsUpper(c) && sb.Length > 0) sb.Append(' ');
                sb.Append(sb.Length == 0 ? char.ToUpperInvariant(c) : char.ToLowerInvariant(c));
            }
            return sb.ToString();
        }
    }
}
