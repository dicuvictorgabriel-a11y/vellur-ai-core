// Small JSON reader/writer for NOVA Game Studio data (docs/GAME-STUDIO.md). Added by nova-unity; do not edit.
// Values map to: Dictionary<string, object>, List<object>, string, double, bool and null. Invariant culture, no
// reflection, no dependencies, so it behaves the same in the Editor, WebGL and the IL2CPP Xbox player.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;

namespace Nova
{
    public static class NovaMiniJson
    {
        public static object Parse(string text)
        {
            if (string.IsNullOrEmpty(text)) return null;
            var p = new Parser(text);
            object v = p.Value();
            p.Space();
            if (!p.End) throw new FormatException("unexpected text after the JSON value at " + p.Pos);
            return v;
        }

        public static Dictionary<string, object> ParseObject(string text)
        {
            return Parse(text) as Dictionary<string, object> ?? throw new FormatException("a JSON object was expected");
        }

        sealed class Parser
        {
            readonly string s;
            int i;
            int depth;

            public Parser(string text) { s = text; }

            public bool End => i >= s.Length;
            public int Pos => i;

            public void Space()
            {
                while (i < s.Length && char.IsWhiteSpace(s[i])) i++;
            }

            public object Value()
            {
                Space();
                if (End) throw new FormatException("unexpected end of JSON");
                char c = s[i];
                if (c == '{') return Obj();
                if (c == '[') return Arr();
                if (c == '"') return Str();
                if (c == 't' && Word("true")) return true;
                if (c == 'f' && Word("false")) return false;
                if (c == 'n' && Word("null")) return null;
                return Num();
            }

            bool Word(string w)
            {
                if (string.CompareOrdinal(s, i, w, 0, w.Length) != 0) throw new FormatException("invalid JSON at " + i);
                i += w.Length;
                return true;
            }

            Dictionary<string, object> Obj()
            {
                if (++depth > 64) throw new FormatException("JSON nested too deeply");
                var d = new Dictionary<string, object>();
                i++;
                Space();
                if (!End && s[i] == '}') { i++; depth--; return d; }
                while (true)
                {
                    Space();
                    if (End || s[i] != '"') throw new FormatException("a key was expected at " + i);
                    string k = Str();
                    Space();
                    if (End || s[i] != ':') throw new FormatException("':' was expected at " + i);
                    i++;
                    d[k] = Value();
                    Space();
                    if (End) throw new FormatException("unexpected end of JSON");
                    if (s[i] == ',') { i++; continue; }
                    if (s[i] == '}') { i++; depth--; return d; }
                    throw new FormatException("',' or '}' was expected at " + i);
                }
            }

            List<object> Arr()
            {
                if (++depth > 64) throw new FormatException("JSON nested too deeply");
                var a = new List<object>();
                i++;
                Space();
                if (!End && s[i] == ']') { i++; depth--; return a; }
                while (true)
                {
                    a.Add(Value());
                    Space();
                    if (End) throw new FormatException("unexpected end of JSON");
                    if (s[i] == ',') { i++; continue; }
                    if (s[i] == ']') { i++; depth--; return a; }
                    throw new FormatException("',' or ']' was expected at " + i);
                }
            }

            string Str()
            {
                var sb = new StringBuilder();
                i++;
                while (i < s.Length)
                {
                    char c = s[i++];
                    if (c == '"') return sb.ToString();
                    if (c != '\\') { sb.Append(c); continue; }
                    if (i >= s.Length) break;
                    char e = s[i++];
                    switch (e)
                    {
                        case 'n': sb.Append('\n'); break;
                        case 'r': sb.Append('\r'); break;
                        case 't': sb.Append('\t'); break;
                        case 'b': sb.Append('\b'); break;
                        case 'f': sb.Append('\f'); break;
                        case 'u':
                            if (i + 4 > s.Length) throw new FormatException("bad \\u escape");
                            sb.Append((char)int.Parse(s.Substring(i, 4), NumberStyles.HexNumber, CultureInfo.InvariantCulture));
                            i += 4;
                            break;
                        default: sb.Append(e); break;
                    }
                }
                throw new FormatException("unterminated string");
            }

            object Num()
            {
                int start = i;
                while (i < s.Length && "+-0123456789.eE".IndexOf(s[i]) >= 0) i++;
                if (start == i) throw new FormatException("invalid JSON at " + i);
                return double.Parse(s.Substring(start, i - start), NumberStyles.Float, CultureInfo.InvariantCulture);
            }
        }

        public static string Serialize(object value)
        {
            var sb = new StringBuilder();
            Write(sb, value, 0);
            return sb.ToString();
        }

        static void Write(StringBuilder sb, object v, int depth)
        {
            if (depth > 64) { sb.Append("null"); return; }
            switch (v)
            {
                case null: sb.Append("null"); break;
                case string str: Quote(sb, str); break;
                case bool b: sb.Append(b ? "true" : "false"); break;
                case double d: Number(sb, d); break;
                case float f: Number(sb, f); break;
                case int n: sb.Append(n.ToString(CultureInfo.InvariantCulture)); break;
                case long l: sb.Append(l.ToString(CultureInfo.InvariantCulture)); break;
                case IDictionary<string, object> dict:
                    sb.Append('{');
                    bool first = true;
                    foreach (var kv in dict)
                    {
                        if (!first) sb.Append(',');
                        first = false;
                        Quote(sb, kv.Key);
                        sb.Append(':');
                        Write(sb, kv.Value, depth + 1);
                    }
                    sb.Append('}');
                    break;
                case System.Collections.IEnumerable list:
                    sb.Append('[');
                    bool f1 = true;
                    foreach (var item in list)
                    {
                        if (!f1) sb.Append(',');
                        f1 = false;
                        Write(sb, item, depth + 1);
                    }
                    sb.Append(']');
                    break;
                default: Quote(sb, Convert.ToString(v, CultureInfo.InvariantCulture)); break;
            }
        }

        static void Number(StringBuilder sb, double d)
        {
            if (double.IsNaN(d) || double.IsInfinity(d)) sb.Append("null");
            else sb.Append(d.ToString("R", CultureInfo.InvariantCulture));
        }

        static void Quote(StringBuilder sb, string s)
        {
            sb.Append('"');
            foreach (char c in s)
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
    }
}
