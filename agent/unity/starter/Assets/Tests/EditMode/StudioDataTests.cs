using System.Collections.Generic;
using Nova;
using NUnit.Framework;

namespace Game.Tests
{
    /// <summary>NOVA Game Studio data (docs/GAME-STUDIO.md): JSON round trip and value validation.</summary>
    public class StudioDataTests
    {
        [Test]
        public void JsonRoundTripKeepsTypes()
        {
            var o = NovaMiniJson.ParseObject("{\"a\":1.5,\"b\":[1,2,3],\"c\":{\"d\":true,\"e\":null},\"s\":\"x\\\"y\\u00e9\"}");
            Assert.AreEqual(1.5, (double)o["a"]);
            Assert.AreEqual(3, ((List<object>)o["b"]).Count);
            Assert.AreEqual(true, ((Dictionary<string, object>)o["c"])["d"]);
            Assert.AreEqual("x\"yé", o["s"]);
            var again = NovaMiniJson.ParseObject(NovaMiniJson.Serialize(o));
            Assert.AreEqual("x\"yé", again["s"]);
            Assert.Throws<System.FormatException>(() => NovaMiniJson.Parse("{\"a\":"));
        }

        [Test]
        public void ValuesAreValidatedAndClamped()
        {
            var def = new NovaPropDef { key = "k", type = "float", min = 0, max = 10 };
            Assert.IsTrue(NovaProps.Validate(def, 42.0, out var v, out _));
            Assert.AreEqual(10.0, v);
            Assert.IsFalse(NovaProps.Validate(def, "7", out _, out _));
            Assert.IsFalse(NovaProps.Validate(def, double.NaN, out _, out _));
            var en = new NovaPropDef { key = "e", type = "enum", options = new[] { "None", "Hard" } };
            Assert.IsTrue(NovaProps.Validate(en, "Hard", out _, out _));
            Assert.IsFalse(NovaProps.Validate(en, "Soft", out _, out _));
            var col = new NovaPropDef { key = "c", type = "color", min = 0 };
            Assert.IsTrue(NovaProps.Validate(col, new List<object> { 1.0, 0.5, 0.0 }, out var c, out _));
            Assert.AreEqual(4, ((List<object>)c).Count);
        }
    }
}
