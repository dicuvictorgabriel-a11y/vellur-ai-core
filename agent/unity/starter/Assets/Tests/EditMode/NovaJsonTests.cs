using Nova;
using NUnit.Framework;
using UnityEngine;

namespace Game.Tests
{
    public class NovaJsonTests
    {
        [Test]
        public void WritesFieldsAndFlagsInvalidNumbers()
        {
            var j = new NovaJson().Int("score", 3).Num("speed", float.NaN).Vec("p", new Vector3(1f, 2f, 3f));
            string text = j.ToString();
            Assert.AreEqual("{\"score\":3,\"speed\":null,\"p\":[1,2,3],\"invalid_numbers\":true}", text);
        }

        [Test]
        public void NestedObjects()
        {
            var j = new NovaJson().Begin("probes").Begin("player").Int("score", 1).End().End().Bool("paused", false);
            Assert.AreEqual("{\"probes\":{\"player\":{\"score\":1}},\"paused\":false}", j.ToString());
        }
    }
}
