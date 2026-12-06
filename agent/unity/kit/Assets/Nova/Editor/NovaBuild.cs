// NOVA build entry points for Unity 6 (docs/UNITY.md in vellur-ai-core). Added and kept current by `nova-unity`;
// do not edit: game settings live in nova-xbox.json. The project's GitHub Actions workflow (.github/workflows/
// nova-unity.yml, game-ci) calls them in batch mode:
//   Nova.EditorTools.NovaBuild.BuildWeb  WebGL build for NOVA Live Game (flat files, no compression, Nova template)
//   Nova.EditorTools.NovaBuild.BuildUWP  Universal Windows Platform Visual Studio solution (IL2CPP, x64, D3D) that the
//                                        workflow packages with msbuild; NOVA signs the package and deploys it
// Each build writes nova-build.json (result, errors, size, versions) next to its output. A successful build proves
// that Unity compiled and exported the game; it never proves that it runs on the console.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Nova.EditorTools
{
    public static class NovaBuild
    {
        public const string Publisher = "CN=NOVA-Xbox-Developer";
        static readonly string[] DefaultShaders = { "Standard", "Unlit/Color", "Unlit/Texture", "Sprites/Default", "Particles/Standard Unlit" };

        [Serializable]
        class UnitySection
        {
            public string[] scenes;
            public string[] always_include_shaders;
        }

        [Serializable]
        class Config
        {
            public string name;
            public string identity;
            public string version;
            public string display_name;
            public string description;
            public UnitySection unity;
        }

        public static void BuildWeb()
        {
            var cfg = Load();
            Configure(cfg);
            PlayerSettings.WebGL.compressionFormat = WebGLCompressionFormat.Disabled;
            PlayerSettings.WebGL.decompressionFallback = false;
            PlayerSettings.WebGL.nameFilesAsHashes = false;
            PlayerSettings.WebGL.dataCaching = false;
            PlayerSettings.WebGL.template = "PROJECT:Nova";
            PlayerSettings.WebGL.exceptionSupport = WebGLExceptionSupport.ExplicitlyThrownExceptionsOnly;
            Build(cfg, BuildTarget.WebGL, Arg("-customBuildPath", "build/WebGL/web"));
        }

        public static void BuildUWP()
        {
            var cfg = Load();
            Configure(cfg);
            PlayerSettings.SetScriptingBackend(NamedBuildTarget.WindowsStoreApps, ScriptingImplementation.IL2CPP);
            EditorUserBuildSettings.wsaUWPBuildType = WSAUWPBuildType.D3D;
            EditorUserBuildSettings.wsaArchitecture = "x64";
            PlayerSettings.WSA.packageName = cfg.identity;
            PlayerSettings.WSA.packageVersion = PackageVersion(cfg);
            PlayerSettings.WSA.applicationDescription = string.IsNullOrEmpty(cfg.description) ? cfg.name : cfg.description;
            Build(cfg, BuildTarget.WSAPlayer, Arg("-customBuildPath", "build/WSAPlayer/uwp"));
        }

        static Config Load()
        {
            foreach (var path in new[] { "nova-xbox.json", Path.Combine("..", "nova-xbox.json") })
            {
                if (!File.Exists(path)) continue;
                var cfg = JsonUtility.FromJson<Config>(File.ReadAllText(path));
                if (cfg == null || string.IsNullOrEmpty(cfg.name)) throw new Exception(path + " has no \"name\"");
                if (string.IsNullOrEmpty(cfg.identity)) cfg.identity = "Nova." + cfg.name;
                if (string.IsNullOrEmpty(cfg.version)) cfg.version = "1.0.0";
                return cfg;
            }
            throw new Exception("nova-xbox.json was not found in the Unity project folder or its parent");
        }

        static string Arg(string name, string fallback)
        {
            var args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (args[i] == name && !string.IsNullOrEmpty(args[i + 1])) return args[i + 1];
            }
            return fallback;
        }

        static int BuildNumber()
        {
            int n;
            return int.TryParse(Arg("-novaBuildNumber", "0"), out n) && n > 0 && n < 65536 ? n : 0;
        }

        static Version PackageVersion(Config cfg)
        {
            var parts = cfg.version.Split('.').Select(p => { int n; return int.TryParse(p, out n) ? n : 0; }).ToArray();
            return new Version(parts.Length > 0 ? parts[0] : 1, parts.Length > 1 ? parts[1] : 0, parts.Length > 2 ? parts[2] : 0, BuildNumber());
        }

        static void Configure(Config cfg)
        {
            PlayerSettings.companyName = "NOVA";
            PlayerSettings.productName = string.IsNullOrEmpty(cfg.display_name) ? cfg.name : cfg.display_name;
            PlayerSettings.bundleVersion = cfg.version;
            PlayerSettings.runInBackground = true;
            SetProjectSetting("activeInputHandler", 2);   // Input System and the old Input Manager (both)
            IncludeShaders(cfg.unity != null && cfg.unity.always_include_shaders != null && cfg.unity.always_include_shaders.Length > 0
                ? cfg.unity.always_include_shaders : DefaultShaders);
            AssetDatabase.SaveAssets();
        }

        static void SetProjectSetting(string property, int value)
        {
            var assets = AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/ProjectSettings.asset");
            if (assets == null || assets.Length == 0) return;
            var so = new SerializedObject(assets[0]);
            var p = so.FindProperty(property);
            if (p == null || p.intValue == value) return;
            p.intValue = value;
            so.ApplyModifiedPropertiesWithoutUndo();
            Debug.Log("NOVA: " + property + " = " + value);
        }

        // Shaders created from code (new Material(Shader.Find(...))) are stripped from players unless something
        // references them: keep the ones the game uses in Graphics Settings → Always Included Shaders.
        static void IncludeShaders(IEnumerable<string> names)
        {
            var assets = AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/GraphicsSettings.asset");
            if (assets == null || assets.Length == 0) return;
            var so = new SerializedObject(assets[0]);
            var list = so.FindProperty("m_AlwaysIncludedShaders");
            if (list == null) return;
            var have = new HashSet<Shader>();
            for (int i = 0; i < list.arraySize; i++)
            {
                var s = list.GetArrayElementAtIndex(i).objectReferenceValue as Shader;
                if (s != null) have.Add(s);
            }
            foreach (var name in names)
            {
                var shader = Shader.Find(name);
                if (shader == null) { Debug.LogWarning("NOVA: shader not found: " + name); continue; }
                if (!have.Add(shader)) continue;
                list.InsertArrayElementAtIndex(list.arraySize);
                list.GetArrayElementAtIndex(list.arraySize - 1).objectReferenceValue = shader;
            }
            so.ApplyModifiedPropertiesWithoutUndo();
        }

        // The scenes to build: nova-xbox.json "unity.scenes", else the enabled scenes in Build Settings, else a new
        // Assets/Scenes/Main.unity (camera + light) for games that build their world from code.
        static string[] Scenes(Config cfg)
        {
            if (cfg.unity != null && cfg.unity.scenes != null && cfg.unity.scenes.Length > 0)
            {
                var missing = cfg.unity.scenes.Where(s => !File.Exists(s)).ToArray();
                if (missing.Length > 0) throw new Exception("scenes listed in nova-xbox.json do not exist: " + string.Join(", ", missing));
                return cfg.unity.scenes;
            }
            var enabled = EditorBuildSettings.scenes.Where(s => s.enabled && File.Exists(s.path)).Select(s => s.path).ToArray();
            if (enabled.Length > 0) return enabled;
            const string main = "Assets/Scenes/Main.unity";
            if (!File.Exists(main))
            {
                Directory.CreateDirectory("Assets/Scenes");
                var scene = EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single);
                if (!EditorSceneManager.SaveScene(scene, main)) throw new Exception("could not create " + main);
                Debug.Log("NOVA: created " + main);
            }
            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(main, true) };
            return new[] { main };
        }

        static void Build(Config cfg, BuildTarget target, string path)
        {
            var scenes = Scenes(cfg);
            var started = DateTime.UtcNow;
            var report = BuildPipeline.BuildPlayer(new BuildPlayerOptions
            {
                scenes = scenes,
                locationPathName = path,
                target = target,
                options = BuildOptions.None,
            });
            var s = report.summary;
            bool ok = s.result == BuildResult.Succeeded;
            Debug.Log("NOVA build " + target + ": " + s.result + ", " + s.totalErrors + " errors, " + s.totalWarnings + " warnings, " + s.totalSize + " bytes");
            WriteFacts(cfg, target, path, scenes, report, ok, (DateTime.UtcNow - started).TotalSeconds);
            if (Application.isBatchMode) EditorApplication.Exit(ok ? 0 : 101);
            else if (!ok) throw new Exception("NOVA build failed: " + s.result);
        }

        static string J(string s)
        {
            return "\"" + (s ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\n", "\\n").Replace("\r", "") + "\"";
        }

        static void WriteFacts(Config cfg, BuildTarget target, string path, string[] scenes, BuildReport report, bool ok, double seconds)
        {
            var s = report.summary;
            var errors = report.steps.SelectMany(st => st.messages)
                .Where(m => m.type == LogType.Error || m.type == LogType.Exception)
                .Select(m => J(m.content.Length > 400 ? m.content.Substring(0, 400) : m.content)).Take(20);
            string dir = target == BuildTarget.WebGL ? path : Directory.Exists(path) ? path : Path.GetDirectoryName(path);
            if (string.IsNullOrEmpty(dir)) dir = ".";
            Directory.CreateDirectory(dir);
            string json = "{\n" +
                " \"tool\": \"NovaBuild\",\n" +
                " \"engine\": \"unity6\",\n" +
                " \"unity\": " + J(Application.unityVersion) + ",\n" +
                " \"target\": " + J(target.ToString()) + ",\n" +
                " \"ok\": " + (ok ? "true" : "false") + ",\n" +
                " \"result\": " + J(s.result.ToString()) + ",\n" +
                " \"name\": " + J(cfg.name) + ",\n" +
                " \"identity\": " + J(cfg.identity) + ",\n" +
                " \"version\": " + J(PackageVersion(cfg).ToString()) + ",\n" +
                " \"publisher\": " + J(Publisher) + ",\n" +
                " \"commit\": " + J(Environment.GetEnvironmentVariable("GITHUB_SHA") ?? "") + ",\n" +
                " \"scenes\": [" + string.Join(", ", scenes.Select(J)) + "],\n" +
                " \"errors\": " + s.totalErrors + ",\n" +
                " \"warnings\": " + s.totalWarnings + ",\n" +
                " \"bytes\": " + s.totalSize + ",\n" +
                " \"seconds\": " + ((int)seconds) + ",\n" +
                " \"messages\": [" + string.Join(", ", errors) + "]\n" +
                "}\n";
            File.WriteAllText(Path.Combine(dir, "nova-build.json"), json);
        }
    }

    // Unity writes the Visual Studio project's Package.appxmanifest with its own publisher; NOVA signs packages with
    // its certificate (subject CN=NOVA-Xbox-Developer) and refuses a package whose publisher differs.
    class NovaUwpManifest : IPostprocessBuildWithReport
    {
        public int callbackOrder => 100;

        public void OnPostprocessBuild(BuildReport report)
        {
            if (report.summary.platform != BuildTarget.WSAPlayer) return;
            string root = report.summary.outputPath;
            if (!Directory.Exists(root)) root = Path.GetDirectoryName(root);
            if (string.IsNullOrEmpty(root) || !Directory.Exists(root)) return;
            foreach (var file in Directory.GetFiles(root, "Package.appxmanifest", SearchOption.AllDirectories))
            {
                string text = File.ReadAllText(file);
                string updated = Regex.Replace(text, "(<Identity\\b[^>]*?\\bPublisher=\")[^\"]*(\")", "${1}" + NovaBuild.Publisher + "${2}");
                if (updated != text)
                {
                    File.WriteAllText(file, updated);
                    Debug.Log("NOVA: publisher set to " + NovaBuild.Publisher + " in " + file);
                }
            }
        }
    }
}
