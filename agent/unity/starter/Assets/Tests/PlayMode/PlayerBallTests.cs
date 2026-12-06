using System.Collections;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

namespace Game.Tests
{
    public class PlayerBallTests
    {
        static PlayerBall Player()
        {
            var p = Object.FindAnyObjectByType<PlayerBall>();
            return p != null ? p : GameBoot.Build();
        }

        [UnityTest]
        public IEnumerator BallRollsWhereItIsDriven()
        {
            var player = Player();
            yield return new WaitForFixedUpdate();
            var start = player.transform.position;
            player.Drive(new Vector2(1f, 0f));
            for (int i = 0; i < 60; i++) yield return new WaitForFixedUpdate();
            var now = player.transform.position;
            Assert.IsFalse(float.IsNaN(now.x) || float.IsNaN(now.y) || float.IsNaN(now.z), "position is NaN");
            Assert.Greater(now.x, start.x + 0.5f, "the ball did not roll to the right");
            Assert.Greater(now.y, 0f, "the ball fell through the ground");
        }

        [UnityTest]
        public IEnumerator SnapshotIsValidJson()
        {
            Player();
            yield return null;
            string text = Nova.NovaLive.Snapshot(30, 0.5f, true);
            StringAssert.StartsWith("{\"t_ms\":", text);
            StringAssert.Contains("\"player\":{\"position\":[", text);
            StringAssert.DoesNotContain("invalid_numbers", text);
        }
    }
}
