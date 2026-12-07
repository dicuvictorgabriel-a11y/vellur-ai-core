// NOVA Game Studio build step (docs/GAME-STUDIO.md). Added by nova-unity; do not edit.
// Unity only loads prefabs at run time from Resources, and Runtime Inspector's prefab lives in its package: copy it
// into Assets/Resources/NovaStudio before every WebGL or desktop build (and when the Editor loads, for PlayMode tests).
// Universal Windows Platform (Xbox) builds get nothing: Game Studio's edit tools are not part of the console game.
using System.IO;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEngine;

namespace Nova.EditorTools
{
    [InitializeOnLoad]
    public sealed class NovaStudioAssets : IPreprocessBuildWithReport
    {
        public const string Source = "Packages/com.yasirkula.runtimeinspector/Plugins/RuntimeInspector/RuntimeInspector.prefab";
        public const string Target = "Assets/Resources/NovaStudio/RuntimeInspector.prefab";
        public int callbackOrder => 0;

        static NovaStudioAssets() { EditorApplication.delayCall += Ensure; }

        public void OnPreprocessBuild(BuildReport report)
        {
            if (report.summary.platform == BuildTarget.WSAPlayer)
            {
                if (AssetDatabase.DeleteAsset(Target)) Debug.Log("NOVA: Game Studio inspector left out of the Xbox build");
                return;
            }
            Ensure();
        }

        public static void Ensure()
        {
            if (EditorUserBuildSettings.activeBuildTarget == BuildTarget.WSAPlayer) return;
            if (AssetDatabase.LoadMainAssetAtPath(Target) != null) return;
            if (AssetDatabase.LoadMainAssetAtPath(Source) == null)
            {
                Debug.LogWarning("NOVA: Runtime Inspector is not installed (run `nova-unity adopt .`); Game Studio's in-game inspector is unavailable");
                return;
            }
            Directory.CreateDirectory(Path.GetDirectoryName(Target));
            if (!AssetDatabase.CopyAsset(Source, Target)) Debug.LogWarning("NOVA: could not copy " + Source);
        }
    }
}
