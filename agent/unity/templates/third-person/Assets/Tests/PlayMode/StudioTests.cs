using System.Collections;
using System.Collections.Generic;
using Nova;
using Nova.Studio;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

namespace Game.Tests
{
    /// <summary>NOVA Game Studio in a real player loop (docs/GAME-STUDIO.md): the same commands the Game Studio page
    /// sends through the browser bridge, on the starter game.</summary>
    public class StudioTests
    {
        static List<object> A(params object[] a) => new List<object>(a);

        static string PlayerId()
        {
            var p = Object.FindAnyObjectByType<ThirdPersonPlayer>();
            if (p == null) p = GameBoot.Build();
            return NovaIds.IdOf(p.gameObject);
        }

        [TearDown]
        public void Off()
        {
            NovaStudioTools.Shutdown();
        }

        [UnityTest]
        public IEnumerator HierarchyInspectAndValidatedEdits()
        {
            string id = PlayerId();
            yield return null;
            Assert.IsNotNull(NovaIds.Resolve(id), "the path id resolves back to the player");
            var nodes = (List<object>)NovaStudioBridge.Handle("hierarchy", A());
            Assert.IsTrue(nodes.Exists(n => (string)((Dictionary<string, object>)n)["id"] == id), "the player is in the hierarchy");
            var info = (Dictionary<string, object>)NovaStudioBridge.Handle("inspect", A(id));
            var keys = ((List<object>)info["props"]).ConvertAll(p => (string)((Dictionary<string, object>)p)["key"]);
            CollectionAssert.Contains(keys, "ThirdPersonPlayer.acceleration");
            var r = (Dictionary<string, object>)NovaStudioBridge.Handle("set", A(id, "ThirdPersonPlayer.acceleration", 99.0));
            Assert.AreEqual(80.0, (double)r["value"], 0.001, "values are clamped to the definition's range");
            Assert.AreEqual(80f, Object.FindAnyObjectByType<ThirdPersonPlayer>().acceleration, 0.001f);
            Assert.Throws<System.Exception>(() => NovaStudioBridge.Handle("set", A(id, "ThirdPersonPlayer.jumpHeight", "heavy")));
            Assert.Throws<System.Exception>(() => NovaStudioBridge.Handle("set", A(id, "Transform.nonexistent", 1.0)));
            var t = new Dictionary<string, object> { ["p"] = A(2.0, 3.0, 4.0) };
            NovaStudioBridge.Handle("transform", A(id, t));
            yield return null;
            // The player is a CharacterController under gravity: it may fall a little in the frame after the move.
            var moved = NovaIds.Resolve(id).transform.localPosition;
            Assert.Less(Vector3.Distance(new Vector3(2, 3, 4), moved), 0.25f, "the object moved to " + moved);
        }

        [UnityTest]
        public IEnumerator DuplicateDeleteRestoreDestroy()
        {
            string id = PlayerId();
            yield return null;
            var node = (Dictionary<string, object>)NovaStudioBridge.Handle("duplicate", A(id, "studio:900"));
            Assert.AreEqual("studio:900", node["id"]);
            var copy = NovaIds.Resolve("studio:900");
            Assert.IsNotNull(copy);
            NovaStudioBridge.Handle("delete", A("studio:900"));
            Assert.IsFalse(copy.activeSelf);
            NovaStudioBridge.Handle("restore", A("studio:900"));
            Assert.IsTrue(copy.activeSelf);
            Assert.Throws<System.Exception>(() => NovaStudioBridge.Handle("destroy", A(id)), "scene objects are never destroyed");
            NovaStudioBridge.Handle("destroy", A("studio:900"));
            yield return null;
            Assert.IsNull(NovaIds.Resolve("studio:900"));
        }

        [UnityTest]
        public IEnumerator EditModePausesSelectsAndRestores()
        {
            string id = PlayerId();
            yield return null;
            var hello = (Dictionary<string, object>)NovaStudioBridge.Handle("enable", A());
            Assert.AreEqual(true, hello["editing"]);
            Assert.AreEqual(0f, Time.timeScale, "edit mode pauses the game");
            NovaStudioBridge.Handle("select", A(id));
            yield return null;
            Assert.AreEqual(NovaIds.Resolve(id), NovaStudioTools.Current.Selected);
            Assert.IsNotNull(Object.FindAnyObjectByType<TransformHandles.Handle>(), "a transform handle is attached");
            NovaStudioBridge.Handle("tool", A("rotate"));
            Assert.AreEqual("rotate", NovaStudioTools.Current.Tool);
            NovaStudioBridge.Handle("mode", A("play"));
            Assert.AreEqual(1f, Time.timeScale, "play mode restores the game's speed");
            NovaStudioBridge.Handle("disable", A());
            Assert.IsNull(NovaStudioTools.Current);
        }

        [UnityTest]
        public IEnumerator SavedStateIsAppliedAndUnknownIdsReported()
        {
            string id = PlayerId();
            yield return null;
            var state = new Dictionary<string, object>
            {
                ["schema"] = 1.0,
                ["revision"] = 3.0,
                ["spawned"] = A(new Dictionary<string, object> { ["id"] = "studio:901", ["source"] = id, ["name"] = "Second player" }),
                ["objects"] = new Dictionary<string, object>
                {
                    [id] = new Dictionary<string, object> { ["props"] = new Dictionary<string, object> { ["ThirdPersonPlayer.jumpHeight"] = 2.5 } },
                    ["studio:901"] = new Dictionary<string, object> { ["t"] = new Dictionary<string, object> { ["p"] = A(-3.0, 1.0, 0.0) } },
                    [NovaProps.RenderSettingsId] = new Dictionary<string, object> { ["props"] = new Dictionary<string, object> { ["Render.fog"] = true } },
                    ["SampleScene:/Nothing here"] = new Dictionary<string, object> { ["active"] = false },
                },
            };
            var report = NovaStudioState.Load(state);
            Assert.AreEqual(1, report["created"]);
            Assert.AreEqual(2.5f, NovaIds.Resolve(id).GetComponent<ThirdPersonPlayer>().jumpHeight, 0.001f);
            Assert.AreEqual(new Vector3(-3, 1, 0), NovaIds.Resolve("studio:901").transform.localPosition);
            Assert.IsTrue(RenderSettings.fog);
            var missing = (List<object>)report["missing"];
            Assert.IsTrue(missing.Count <= 1, "only the unknown object is reported");
            var again = NovaStudioState.Load(state);
            Assert.AreEqual(0, again["created"], "applying the same state twice creates nothing new");
            NovaStudioBridge.Handle("destroy", A("studio:901"));
            RenderSettings.fog = false;
        }
    }
}
