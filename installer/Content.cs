using System;
using System.Text;
using System.Linq;
using System.Reflection;
using System.IO;
using System.IO.Compression;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Diagnostics;
using System.Text.RegularExpressions;

namespace Moonlit {
internal static class SafeFiles {
    internal static readonly StringComparison CI = StringComparison.OrdinalIgnoreCase;
    internal static bool Exists(string path) {
        try {
            return Guard(path).HasValue;
        } catch (DirectoryNotFoundException) {
            return false;
        }
    }
    static FileAttributes? Guard(string path) {
        FileAttributes a;
        try {
            a = File.GetAttributes(path);
        } catch (FileNotFoundException) {
            return null;
        } catch (DirectoryNotFoundException) {
            return null;
        }
        if ((a & FileAttributes.ReparsePoint) != 0)
            throw new IOException("为保护原文件，无法操作链接或重定向目录。\r\n" + path);
        return a;
    }
    internal static string FullRoot(string path) {
        path = (path ?? "").Trim().Trim('"');
        if (!Regex.IsMatch(path, @"^[A-Za-z]:[\\/]"))
            throw new IOException("请选择本机的 MBAA.exe。");
        string full = Path.GetFullPath(path).TrimEnd('\\');
        if (string.Equals(Path.GetFileName(full), "MBAA.exe", CI))
            full = Path.GetDirectoryName(full);
        if (full.Length < 4 || full.Length > 119 || !Directory.Exists(full))
            throw new IOException("游戏目录无效或路径过长，请选择较短的本地游戏目录。");
        for (DirectoryInfo d = new DirectoryInfo(full); d != null; d = d.Parent)
            Guard(d.FullName);
        return full;
    }
    internal static void Validate(string rel) {
        if (string.IsNullOrEmpty(rel) ||
            rel.IndexOfAny(new char[] { '\\', ':', '*', '?', '"', '<', '>', '|', '\0' }) >= 0)
            throw new IOException("不支持的相对路径。");
        foreach (string seg in rel.Split('/')) {
            if (seg == "" || seg == "." || seg == ".." || seg.Trim() != seg || seg.EndsWith(".") ||
                seg.Any(c => char.IsControl(c)))
                throw new IOException("相对路径异常。");
        }
    }
    internal static string At(string root, string rel) {
        Validate(rel);
        string target = Path.GetFullPath(Path.Combine(root, rel.Replace('/', '\\')));
        if (!target.StartsWith(root.TrimEnd('\\') + "\\", CI) || target.Length > 255)
            throw new IOException("文件路径超出补丁可用范围。\r\n" + target);
        string p = root;
        Guard(p);
        foreach (string seg in rel.Split('/')) {
            p = Path.Combine(p, seg);
            if (!Guard(p).HasValue)
                break;
        }
        return target;
    }
    internal static void Tree(string dir, Action<string> visitor) {
        Guard(dir);
        foreach (string f in Directory.EnumerateFileSystemEntries(dir)) {
            var a = Guard(f);
            if (!a.HasValue)
                throw new IOException("目录正在变化，请退出游戏后重试。");
            if ((a.Value & FileAttributes.Directory) != 0)
                Tree(f, visitor);
            else
                visitor(f);
        }
    }
    internal static void CopySaves(string src, string dest) {
        if (!Directory.Exists(src))
            return;
        Guard(src);
        Directory.CreateDirectory(dest);
        Tree(src, delegate(string f) {
            string key = f.Substring(src.Length + 1).Replace('\\', '/');
            string target = At(dest, key);
            Directory.CreateDirectory(Path.GetDirectoryName(target));
            File.Copy(f, target, false);
            if (Content.ShaFile(f) != Content.ShaFile(target))
                throw new IOException("存档副本校验未通过，原存档已保留。");
        });
    }
    internal static void NewText(string path, string data) {
        using (var f = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
            byte[] raw = new UTF8Encoding(false).GetBytes(data);
            f.Write(raw, 0, raw.Length);
            f.Flush(true);
        }
    }
    internal static void EmptyOnly(string dir) {
        if (Directory.Exists(dir) && Guard(dir).HasValue && !Directory.EnumerateFileSystemEntries(dir).Any())
            Directory.Delete(dir, false);
    }
    internal static void Move(string src, string dst) {
        if (!Exists(src) || Exists(dst))
            throw new IOException("文件状态已变化，无法安全移动。\r\n" + src + "\r\n" + dst);
        Directory.CreateDirectory(Path.GetDirectoryName(dst));
        if (Directory.Exists(src))
            Directory.Move(src, dst);
        else
            File.Move(src, dst);
    }
    internal static string ReadSmall(string path) {
        if (!Exists(path) || new FileInfo(path).Length > 32768)
            throw new IOException("找不到有效的安装或还原记录。\r\n" + path);
        return File.ReadAllText(path, Encoding.UTF8);
    }
}
internal sealed class Item {
    public string Category, Key, Sha;
    public long Length;
    public Item(string line) {
        var col = line.Split('\t');
        if (col.Length != 4)
            throw new InvalidDataException("校验表已损坏。");
        Category = col[0];
        Key = col[1];
        Length = long.Parse(col[2]);
        Sha = col[3];
        SafeFiles.Validate(Key);
        if (Sha.Length != 64 || Length < 0 || Length > Int32.MaxValue)
            throw new InvalidDataException("校验表数值不正确。");
    }
}
internal sealed class Content {
    public readonly List<Item> Game = new List<Item>();
    public readonly List<Item> HD = new List<Item>();
    public readonly Dictionary<string, Item> CN =
        new Dictionary<string, Item>(StringComparer.OrdinalIgnoreCase);
    public Item Archive;
    public string Data;
    public Action<int, string> Progress;
    public Action Check;
    readonly byte[] buffer = new byte[524288];
    readonly Stopwatch timer = Stopwatch.StartNew();
    int last = -1;
    public Content(string data, Action<int, string> progress) {
        Data = data;
        Progress = progress;
        Check = delegate {};
        using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("content.idx")) using (
            var sr = new StreamReader(s, Encoding.UTF8)) {
            string line;
            while ((line = sr.ReadLine()) != null) {
                Item r = new Item(line);
                switch (r.Category) {
                case "STOCK":
                    Game.Add(r);
                    break;
                case "HD":
                    HD.Add(r);
                    break;
                case "CN":
                    CN.Add(r.Key, r);
                    break;
                case "BUNDLE":
                    Archive = r;
                    break;
                default:
                    throw new InvalidDataException("未知的校验表项目。");
                }
            }
        }
        var allowed = new HashSet<string>(
            new[] { "d3d9.dll", "MBAACC_HD/settings.ini", "MBAACC_HD/artwork.mbh", "MBAACC_HD/muji.mbv",
                    "MBAACC_HD/mbac.mbv", "MBAACC_HD/mbaa.mbv", "MBAACC_HD/ttl.mbv", "MBAACC_HD/vs.mbv" });
        foreach (Item t in HD)
            if (!allowed.Remove(t.Key))
                throw new InvalidDataException("高清清单项目异常。");
        if (Archive == null || Game.Count != 11 || CN.Count != 9841 || allowed.Contains("d3d9.dll") ||
            allowed.Contains("MBAACC_HD/settings.ini"))
            throw new InvalidDataException("补丁清单不完整。");
    }
    public static string Hex(byte[] bytes) {
        return BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant();
    }
    public static string ShaFile(string path) {
        using (var f = File.OpenRead(path)) using (var sha = SHA256.Create()) return Hex(sha.ComputeHash(f));
    }
    public void Show(int percent, string caption, bool force) {
        if (!force && percent == last && timer.ElapsedMilliseconds < 180)
            return;
        timer.Restart();
        last = percent;
        Progress(percent, caption);
    }
    public void Process(Stream src, Item r, string target, Action<long> step) {
        using (var hash = SHA256.Create()) {
            long n = 0;
            FileStream to = null;
            try {
                if (target != null) {
                    Directory.CreateDirectory(Path.GetDirectoryName(target));
                    to = new FileStream(target, FileMode.CreateNew, FileAccess.Write, FileShare.None, 65536,
                                        FileOptions.SequentialScan);
                }
                int m;
                while ((m = src.Read(buffer, 0, buffer.Length)) > 0) {
                    Check();
                    n += m;
                    if (n > r.Length)
                        throw new InvalidDataException("文件超出预期大小。\r\n" + r.Key);
                    hash.TransformBlock(buffer, 0, m, null, 0);
                    if (to != null)
                        to.Write(buffer, 0, m);
                    if (step != null)
                        step(m);
                }
                hash.TransformFinalBlock(buffer, 0, 0);
                if (n != r.Length || !string.Equals(r.Sha, Hex(hash.Hash), StringComparison.Ordinal))
                    throw new InvalidDataException("文件与此补丁的版本不符或内容已损坏。\r\n" + r.Key);
            } finally {
                if (to != null)
                    to.Dispose();
            }
        }
    }
    public void CheckItems(string root, IEnumerable<Item> entries, string title, int lo, int hi, string dest) {
        long total = entries.Sum(v => v.Length), completed = 0;
        Show(lo, title, true);
        foreach (Item r in entries) {
            Check();
            string p = SafeFiles.At(root, r.Key);
            if (!File.Exists(p) || new FileInfo(p).Length != r.Length)
                throw new IOException("文件不存在或版本不匹配。\r\n" + p);
            using (var stream = new FileStream(p, FileMode.Open, FileAccess.Read, FileShare.Read, 131072,
                                               FileOptions.SequentialScan)) {
                Process(stream, r, dest == null ? null : SafeFiles.At(dest, r.Key), delegate(long b) {
                    completed += b;
                    Show(lo + (int)((hi - lo) * completed / Math.Max(total, 1)), title, false);
                });
            }
        }
        Show(hi, title, true);
    }
    public void Package(string dest, int start, int end) {
        string p = SafeFiles.At(Data, Archive.Key);
        if (!File.Exists(p) || new FileInfo(p).Length != Archive.Length)
            throw new IOException("请保留完整的 Data 文件夹。\r\n" + p);
        int split = start + (end - start) * (dest == null ? 40 : 22) / 100;
        int next = dest == null ? split : start + (end - start) * 70 / 100;
        using (var file = new FileStream(p, FileMode.Open, FileAccess.Read, FileShare.Read, 131072,
                                         FileOptions.SequentialScan)) {
            long done = 0;
            Show(start, "正在校验汉化包", true);
            Process(file, Archive, null, delegate(long bytes) {
                done += bytes;
                Show(start + (int)((split - start) * done / Archive.Length), "正在校验汉化包", false);
            });
            if (dest != null) {
                file.Position = 0;
                using (var zip = new ZipArchive(file, ZipArchiveMode.Read, true, Encoding.UTF8)) {
                    var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                    if (zip.Entries.Count != CN.Count)
                        throw new InvalidDataException("汉化资源数量不匹配。");
                    string status = "正在解包并校验汉化资源";
                    Show(split, status, true);
                    foreach (var member in zip.Entries) {
                        Check();
                        Item r;
                        if (!CN.TryGetValue(member.FullName, out r) || r.Key != member.FullName ||
                            !seen.Add(r.Key) || r.Length != member.Length)
                            throw new InvalidDataException("汉化包文件清单不一致。");
                        string output = SafeFiles.At(dest, r.Key);
                        using (var source = member.Open()) Process(source, r, output, null);
                        if (seen.Count % 25 == 0)
                            Show(split + (next - split) * seen.Count / CN.Count,
                                 status + "    " + seen.Count.ToString("N0") + " / 9,841", false);
                    }
                }
            }
        }
        CheckItems(Data, HD, dest == null ? "正在校验高清素材" : "正在写入并校验高清素材", next, end, dest);
    }
    public void CheckInstalled(string root, int lo, int hi) {
        CheckItems(root, CN.Values, "正在校验已安装的汉化资源", lo, (lo + hi) / 2, null);
        CheckItems(root, HD.Where(t => !t.Key.EndsWith("settings.ini")), "正在校验高清资源与显示组件",
                   (lo + hi) / 2, hi, null);
        string settings = SafeFiles.At(root, "MBAACC_HD/settings.ini");
        if (!File.Exists(settings) || new FileInfo(settings).Length > 65536 ||
            !Regex.IsMatch(File.ReadAllText(settings), @"(?im)^[ \t]*Enabled[ \t]*=[ \t]*[01]\s*$"))
            throw new IOException("高清配置已缺失或格式无效，请检查 MBAACC_HD\\settings.ini。");
    }
    public bool Enabled(string root) {
        return Regex.IsMatch(File.ReadAllText(SafeFiles.At(root, "MBAACC_HD/settings.ini")),
                             @"(?im)^[ \t]*Enabled[ \t]*=[ \t]*1\s*$");
    }
    // Confine cleanup to the inactive files just detached by a successful transaction.
    // Skip all changed content, saves, logs and any unlisted files.
    public int Reclaim(string dir, bool show) {
        if (!Directory.Exists(dir))
            return 0;
        var parents = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        int count = 0, k = 0;
        foreach (var r in HD.Concat(CN.Values)) {
            try {
                string f = SafeFiles.At(dir, r.Key);
                k++;
                if (show && k % 100 == 0)
                    Show(18 + 80 * k / (CN.Count + HD.Count), "正在释放可安全移除的补丁文件", false);
                if (!File.Exists(f) || new FileInfo(f).Length != r.Length || ShaFile(f) != r.Sha)
                    continue;
                File.Delete(f);
                count++;
                for (string d = Path.GetDirectoryName(f); d.Length > dir.Length; d = Path.GetDirectoryName(d))
                    parents.Add(d);
            } catch (IOException) {
            } catch (UnauthorizedAccessException) {
            }
        }
        foreach (string d in parents.OrderByDescending(x => x.Length)) {
            try {
                SafeFiles.EmptyOnly(d);
            } catch (IOException) {
            } catch (UnauthorizedAccessException) {
            }
        }
        SafeFiles.EmptyOnly(dir);
        return count;
    }
}
}
