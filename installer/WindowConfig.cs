using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Linq;

namespace Moonlit {
public sealed class DisplayChoice {
    public readonly int W, H;
    public readonly bool Borderless;
    public readonly string Caption;
    DisplayChoice(int w, int h, bool b, string title) {
        W = w;
        H = h;
        Borderless = b;
        Caption = title;
    }
    public static readonly DisplayChoice[] Items =
        new DisplayChoice[] { new DisplayChoice(2560, 1440, true, "2560 × 1440    无边框窗口（推荐）"),
                              new DisplayChoice(2560, 1440, false, "2560 × 1440    普通窗口"),
                              new DisplayChoice(1920, 1080, false, "1920 × 1080    普通窗口"),
                              new DisplayChoice(1280, 720, false, "1280 × 720      普通窗口") };
    public override string ToString() {
        return Caption;
    }
    public string ShortName {
        get { return W + " × " + H + " " + (Borderless ? "无边框窗口" : "普通窗口"); }
    }
    public KeyValuePair<string, int>[] Values(bool language, int sw, int sh) {
        var pairs = new List<KeyValuePair<string, int>>();
        Action<string, int> add = delegate(string k, int v) {
            pairs.Add(new KeyValuePair<string, int>(k, v));
        };
        if (language)
            add("Language", 2);
        add("Windowed", 1);
        add("ScreenW", W);
        add("ScreenH", H);
        add("Bpp", 32);
        add("PosX", Borderless ? 0 : Math.Max(0, (sw - W) / 2));
        add("PosY", Borderless ? 0 : Math.Max(0, (sh - H - 44) / 2));
        add("AspectRatio", 0);
        add("Borderless", Borderless ? 1 : 0);
        return pairs.ToArray();
    }
}

// Edit just the video and language keys. Single byte INI contents must round-trip
// even if they are Japanese, Chinese or a mixture of code pages.
public sealed class GameConfig {
    Encoding enc;
    byte[] prefix;
    string eol;
    List<string> lines;
    int start, end;
    bool newline;
    static readonly Regex Section = new Regex(@"^[ \t]*\[([^\]]+)\]");
    public GameConfig(byte[] input, string sectionName = "System") {
        if (input.Length > 1024 * 1024)
            throw new InvalidDataException("_App.ini 异常过大，已停止修改。");
        enc = Encoding.GetEncoding(28591);
        prefix = new byte[0];
        foreach (Encoding v in new Encoding[] { new UTF8Encoding(true, true),
                                                new UnicodeEncoding(false, true, true),
                                                new UnicodeEncoding(true, true, true) }) {
            var bom = v.GetPreamble();
            if (input.Take(bom.Length).SequenceEqual(bom)) {
                prefix = bom;
                enc = v;
                break;
            }
        }
        string text = enc.GetString(input, prefix.Length, input.Length - prefix.Length);
        if (text.IndexOf('\0') >= 0)
            throw new InvalidDataException("_App.ini 编码无法识别，已中止。");
        eol = text.Contains("\r\n") ? "\r\n"
                                    : (text.Contains("\n") ? "\n" : (text.Contains("\r") ? "\r" : "\r\n"));
        newline = text.Length == 0 || text.EndsWith("\n") || text.EndsWith("\r");
        lines = new List<string>(Regex.Split(text, "\r\n|\r|\n"));
        if (lines.Count > 0 && lines[lines.Count - 1] == "")
            lines.RemoveAt(lines.Count - 1);
        start = -1;
        end = -1;
        for (int i = 0; i < lines.Count; i++) {
            Match s = Section.Match(lines[i]);
            if (!s.Success)
                continue;
            if (start >= 0 && end < 0)
                end = i;
            if (s.Groups[1].Value.Trim().Equals(sectionName, StringComparison.OrdinalIgnoreCase)) {
                if (start >= 0)
                    throw new InvalidDataException("配置中有多个 [" + sectionName + "]，请先检查配置。");
                start = i + 1;
            }
        }
        if (start < 0) {
            lines.Add("[" + sectionName + "]");
            start = lines.Count;
        }
        if (end < 0)
            end = lines.Count;
    }
    static Regex KeyPattern(string key) {
        return new Regex(@"^([ \t]*" + Regex.Escape(key) + @"[ \t]*=[ \t]*)([^;#]*?)([ \t]*(?:[;#].*)?)$",
                         RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
    }
    public int Get(string key, int fallback) {
        var pat = KeyPattern(key);
        for (int i = start; i < end; i++) {
            Match m = pat.Match(lines[i]);
            int val;
            if (m.Success && int.TryParse(m.Groups[2].Value.Trim(), out val))
                return val;
        }
        return fallback;
    }
    void Set(string key, int value) {
        int found = 0;
        Regex pat = KeyPattern(key);
        for (int i = start; i < end; i++) {
            Match m = pat.Match(lines[i]);
            if (!m.Success)
                continue;
            lines[i] = m.Groups[1].Value + value.ToString(System.Globalization.CultureInfo.InvariantCulture) +
                       m.Groups[3].Value;
            found++;
        }
        if (found == 0) {
            lines.Insert(end, key + "=" + value);
            end++;
        }
    }
    public byte[] Apply(DisplayChoice mode, bool language, int sw, int sh) {
        foreach (var p in mode.Values(language, sw, sh))
            Set(p.Key, p.Value);
        if (Get("Language", -1) < 0)
            Set("Language", 2);
        return prefix.Concat(enc.GetBytes(string.Join(eol, lines) + (newline ? eol : ""))).ToArray();
    }
    public byte[] ApplyGraphics(int antialias, bool movie) {
        if (antialias < 0 || antialias > 2)
            throw new InvalidDataException("无效的平滑选项。");
        Set("AntiAlias", antialias);
        Set("OpeningHD", movie ? 1 : 0);
        return prefix.Concat(enc.GetBytes(string.Join(eol, lines) + (newline ? eol : ""))).ToArray();
    }
    public string Summary {
        get {
            int lang = Get("Language", 0);
            return Get("ScreenW", 0) + " × " + Get("ScreenH", 0) + "  " +
                   (Get("Borderless", 0) == 1 ? "无边框窗口"
                                              : (Get("Windowed", 1) == 1 ? "普通窗口" : "全屏")) +
                   "  ·  " + (lang == 2 ? "简体中文" : "语言编号 " + lang);
        }
    }
}
}
