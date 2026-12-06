// Minimal JSON writer for NOVA's game snapshots (docs/UNITY.md). Added by nova-unity; do not edit.
// NaN and infinity are written as null and flagged ("invalid_numbers": true), like nova_live.gd for Godot games, so
// Live Game and nova-webcheck report them instead of receiving invalid JSON.
using System.Globalization;
using System.Text;
using UnityEngine;

namespace Nova
{
    public sealed class NovaJson
    {
        readonly StringBuilder sb = new StringBuilder("{");
        bool first = true;

        /// <summary>True when a NaN or infinite number was written (as null).</summary>
        public bool Invalid { get; private set; }

        public int Length => sb.Length;

        void Key(string key)
        {
            if (!first) sb.Append(',');
            first = false;
            Str(key);
            sb.Append(':');
        }

        void Str(string s)
        {
            sb.Append('"');
            foreach (char c in s ?? string.Empty)
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < ' ') sb.Append("\\u").Append(((int)c).ToString("x4", CultureInfo.InvariantCulture));
                        else sb.Append(c);
                        break;
                }
            }
            sb.Append('"');
        }

        void Number(double v)
        {
            if (double.IsNaN(v) || double.IsInfinity(v))
            {
                sb.Append("null");
                Invalid = true;
            }
            else
            {
                sb.Append(v.ToString("0.###", CultureInfo.InvariantCulture));
            }
        }

        public NovaJson Num(string key, double value) { Key(key); Number(value); return this; }

        public NovaJson Int(string key, long value) { Key(key); sb.Append(value.ToString(CultureInfo.InvariantCulture)); return this; }

        public NovaJson Bool(string key, bool value) { Key(key); sb.Append(value ? "true" : "false"); return this; }

        public NovaJson Text(string key, string value) { Key(key); Str(value); return this; }

        public NovaJson Vec(string key, Vector3 v)
        {
            Key(key);
            sb.Append('[');
            Number(v.x); sb.Append(',');
            Number(v.y); sb.Append(',');
            Number(v.z);
            sb.Append(']');
            return this;
        }

        /// <summary>Starts a nested object under <paramref name="key"/>; close it with End().</summary>
        public NovaJson Begin(string key) { Key(key); sb.Append('{'); first = true; return this; }

        public NovaJson End() { sb.Append('}'); first = false; return this; }

        public override string ToString()
        {
            if (!Invalid) return sb.ToString() + "}";
            return sb.ToString() + (first ? "" : ",") + "\"invalid_numbers\":true}";
        }
    }
}
