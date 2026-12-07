// NOVA kit (never edit in a game; `nova-unity adopt` rewrites it). Import settings for humanoid characters, applied by
// folder so no hand-written .meta file is needed: every model inside a folder named "Humanoid" is imported as a Mecanim
// Humanoid (avatar created from the model, axis conversion baked: what Quaternius' Universal Animation Library asks
// for), clips whose name ends in "_Loop" (or Idle/Walk/Jog/Run/Sprint) loop, and the root motion is baked into the pose
// (the game moves the character with a CharacterController). Clips ending in "_RM" keep their horizontal root motion.
using UnityEditor;

namespace Nova.EditorTools
{
    public sealed class NovaHumanoidImport : AssetPostprocessor
    {
        public static bool IsHumanoidPath(string path)
        {
            return ("/" + path.Replace('\\', '/') + "/").Contains("/Humanoid/");
        }

        public static bool Loops(string clip)
        {
            string n = clip.ToLowerInvariant();
            if (n.EndsWith("_loop")) return true;
            int bar = n.LastIndexOf('|');
            if (bar >= 0) n = n.Substring(bar + 1);
            return n == "idle" || n == "walk" || n == "jog" || n == "run" || n == "sprint";
        }

        void OnPreprocessModel()
        {
            if (!IsHumanoidPath(assetPath)) return;
            var mi = (ModelImporter)assetImporter;
            mi.animationType = ModelImporterAnimationType.Human;
            mi.avatarSetup = ModelImporterAvatarSetup.CreateFromThisModel;
            mi.bakeAxisConversion = true;
            mi.importAnimation = true;
        }

        void OnPreprocessAnimation()
        {
            if (!IsHumanoidPath(assetPath)) return;
            var mi = (ModelImporter)assetImporter;
            var clips = mi.defaultClipAnimations;
            foreach (var c in clips)
            {
                bool rootMotion = c.name.EndsWith("_RM");
                c.loopTime = Loops(c.name);
                c.lockRootRotation = true;
                c.keepOriginalOrientation = true;
                c.lockRootHeightY = true;
                c.keepOriginalPositionY = true;
                c.lockRootPositionXZ = !rootMotion;
                c.keepOriginalPositionXZ = true;
            }
            mi.clipAnimations = clips;
        }
    }
}
