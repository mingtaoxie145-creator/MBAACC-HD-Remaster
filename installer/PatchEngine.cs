using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

namespace Moonlit {
internal sealed class PatchEngine {
    internal static string Store {
        get { return Changes.Store; }
    }
    public readonly string Root, Box, Data;
    public readonly Content Assets;
    public int ScreenWidth = 2560, ScreenHeight = 1440;
    public DisplayChoice Mode = DisplayChoice.Items[0];
    public int AntiAlias = 2;
    public bool MovieHD = true;
    public bool AcceptBackup = false;
    public volatile bool Cancel = false;
    public volatile bool Committing = false;
    private readonly string gameFile;
    internal PatchEngine(string path, string data, Action<int, string> callback) {
        Root = SafeFiles.FullRoot(path);
        Box = SafeFiles.At(Root, Store);
        gameFile = SafeFiles.At(Root, "MBAA.exe");
        if (!File.Exists(gameFile))
            throw new IOException("此文件夹没有 MBAA.exe，请选择 Steam 版游戏程序。");
        Data = Path.GetFullPath(data).TrimEnd('\\');
        if ((Data + "\\").StartsWith(Root + "\\", SafeFiles.CI) ||
            (Root + "\\").StartsWith(Data + "\\", SafeFiles.CI))
            throw new IOException("请将整个安装包放在游戏目录之外，再从补丁文件夹启动安装器。");
        Assets = new Content(Data, callback);
        Assets.Check = delegate {
            if (!Committing && Cancel)
                throw new OperationCanceledException("操作已取消，现有文件保持不变。");
        };
    }
    public bool Pending {
        get { return File.Exists(SafeFiles.At(Box, Changes.Journal)); }
    }
    public bool Installed {
        get { return File.Exists(SafeFiles.At(Box, Changes.Mark)); }
    }
    public string[] Conflicts() {
        return Changes.Parts.Where(s => s != Changes.Config && SafeFiles.Exists(SafeFiles.At(Root, s)))
            .ToArray();
    }
    static void Closed() {
        foreach (Process p in Process.GetProcessesByName("MBAA")) {
            using (p) {
                if (!p.HasExited)
                    throw new IOException("请先完全退出游戏，再执行本操作。");
            }
        }
    }
    static void ValidateType(string path, string key) {
        bool folder = key == "MBAACC_CN" || key == "MBAACC_HD";
        if (SafeFiles.Exists(path) && Directory.Exists(path) != folder)
            throw new IOException("现有文件类型冲突，请先检查。\r\n" + path);
    }
    public string Info() {
        string path = SafeFiles.At(Root, Changes.Config);
        return File.Exists(path) ? new GameConfig(SmallIni(path)).Summary : "首次启动时读取显示设置";
    }
    static byte[] SmallIni(string p) {
        if (!SafeFiles.Exists(p))
            return new byte[0];
        if (new FileInfo(p).Length > 1048576)
            throw new InvalidDataException("窗口配置文件过大，请先检查 _App.ini。");
        return File.ReadAllBytes(p);
    }
    bool StageGraphics(Changes tx, bool full) {
        string output = SafeFiles.At(tx.Staging, Changes.Graphics);
        string source = full ? output : SafeFiles.At(Root, Changes.Graphics);
        if (!File.Exists(source) || new FileInfo(source).Length > 65536)
            throw new IOException("高清配置缺失或过大，请先修复补丁。");
        var original = File.ReadAllBytes(source);
        var ini = new GameConfig(original, "HD");
        byte[] updated = ini.ApplyGraphics(AntiAlias, MovieHD);
        if (original.SequenceEqual(updated))
            return false;
        Directory.CreateDirectory(Path.GetDirectoryName(output));
        using (var file = new FileStream(output, full ? FileMode.Truncate : FileMode.CreateNew,
                                         FileAccess.Write, FileShare.None)) {
            file.Write(updated, 0, updated.Length);
            file.Flush(true);
        }
        var result = new GameConfig(File.ReadAllBytes(output), "HD");
        if (result.Get("AntiAlias", -1) != AntiAlias || result.Get("OpeningHD", -1) != (MovieHD ? 1 : 0))
            throw new IOException("画面选项写入后校验失败。");
        return true;
    }
    string BuildConfig(Changes tx, bool lang) {
        string p = SafeFiles.At(Root, Changes.Config);
        byte[] old = SmallIni(p);
        var config = new GameConfig(old);
        byte[] final = config.Apply(Mode, lang, ScreenWidth, ScreenHeight);
        string path = SafeFiles.At(tx.Staging, Changes.Config);
        Directory.CreateDirectory(Path.GetDirectoryName(path));
        using (var f = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
            f.Write(final, 0, final.Length);
            f.Flush(true);
        }
        var now = new GameConfig(File.ReadAllBytes(path));
        if (now.Get("ScreenW", 0) != Mode.W || now.Get("ScreenH", 0) != Mode.H || now.Get("Windowed", 0) != 1 ||
            now.Get("Borderless", 0) != (Mode.Borderless ? 1 : 0) || (lang && now.Get("Language", -1) != 2))
            throw new InvalidDataException("窗口配置验证失败，已中止。");
        return now.Summary;
    }
    string Receipt(IEnumerable<string> originals) {
        return Changes.Owner + "\n" + string.Join("\n", originals.Select(delegate(string key) {
            string path = SafeFiles.At(Root, key);
            return key + "\t" + (File.Exists(path) ? Content.ShaFile(path) : "DIR");
        })) + "\n";
    }
    void VerifyReceipt() {
        string s = SafeFiles.ReadSmall(SafeFiles.At(Box, Changes.Mark));
        string[] lines = s.Split(new[] { '\n' }, StringSplitOptions.RemoveEmptyEntries);
        if (lines.Length == 0 || lines[0] != Changes.Owner)
            throw new IOException("本目录的安装记录与此工具不匹配。");
        Dictionary<string, string> old = new Dictionary<string, string>();
        foreach (string row in lines.Skip(1)) {
            string[] cells = row.Split('\t');
            if (cells.Length != 2 || !Changes.Parts.Contains(cells[0]) || old.ContainsKey(cells[0]))
                throw new IOException("备份清单不完整，已停止。");
            old.Add(cells[0], cells[1]);
        }
        foreach (string k in Changes.Parts) {
            string f = SafeFiles.At(Box, "original/" + k);
            if (SafeFiles.Exists(f) != old.ContainsKey(k))
                throw new IOException("原文件备份不完整，已保留现状。\r\n" + f);
            if (!old.ContainsKey(k))
                continue;
            ValidateType(f, k);
            if (Directory.Exists(f) ? old[k] != "DIR" : Content.ShaFile(f) != old[k])
                throw new IOException("原文件备份已变化，已停止以保护旧文件。\r\n" + f);
        }
    }
    void CheckRoom() {
        long bytes = Assets.HD.Sum(r => r.Length) + Assets.CN.Values.Sum(r => r.Length) + 160L * 1024 * 1024;
        string folder = SafeFiles.At(Root, Changes.Saves);
        if (Directory.Exists(folder))
            SafeFiles.Tree(folder, delegate(string p) { bytes += new FileInfo(p).Length; });
        if (new DriveInfo(Path.GetPathRoot(Root)).AvailableFreeSpace < bytes)
            throw new IOException("可用空间不足，请为游戏所在磁盘预留至少 " +
                                  Math.Ceiling(bytes / 1073741824.0) + " GB。");
    }
    static void ScanBeforeMove(string p, string k) {
        ValidateType(p, k);
        if (Directory.Exists(p))
            SafeFiles.Tree(p, delegate(string f) {});
    }
    void CheckManaged() {
        string gameSystem = SafeFiles.At(Root, "System");
        if (!Directory.Exists(gameSystem))
            throw new IOException("未找到游戏的 System 文件夹。");
        foreach (string key in Changes.Parts)
            ScanBeforeMove(SafeFiles.At(Root, key), key);
        if (Installed) {
            VerifyReceipt();
            foreach (string key in Changes.Parts)
                ScanBeforeMove(SafeFiles.At(Box, "original/" + key), key);
        }
    }
    public string Run(string command) {
        bool acquired = false;
#if LAB
        using (var mutex = new Mutex(false, @"Local\MBAACC_HD_CN_disposable_tests")) {
#else
        using (var mutex = new Mutex(false, @"Local\MBAACC_HD_CN_Patch_v1_session")) {
#endif
            try {
                try {
                    acquired = mutex.WaitOne(0);
                } catch (AbandonedMutexException) {
                    acquired = true;
                }
                if (!acquired)
                    throw new IOException("另一项安装或校验尚未结束。");
                return Execute(command);
            } finally {
                if (acquired)
                    mutex.ReleaseMutex();
            }
        }
    }
    string Execute(string command) {
        if (command == "bundle") {
            Assets.Package(null, 0, 100);
            return "整合包校验通过。";
        }
        Changes.ValidateBox(Root, false);
        if (command == "recover") {
            Closed();
            Committing = true;
            Assets.Show(5, "正在恢复上次未完成的操作", true);
            var t = Changes.Recover(Root);
            Cleanup(t, false);
            Assets.Show(100, "恢复完成", true);
            return "已回到上次操作之前的状态，请重新选择所需操作。";
        }
        if (Pending)
            throw new IOException("上次操作未完成，请先点击“恢复上次操作”。");
        if (command == "verify") {
            Assets.CheckItems(Root, Assets.Game, "正在校验 Steam 版本与原始资源", 0, 32, null);
            Assets.Package(null, 32, Installed ? 60 : 100);
            if (Installed) {
                VerifyReceipt();
                Assets.CheckInstalled(Root, 60, 100);
                return "原版和补丁文件校验通过。高清" + (Assets.Enabled(Root) ? "已开启" : "已关闭") + "，" +
                       Info() + "。";
            }
            return "Steam 版游戏与整合包校验通过，可以安装。";
        }
        if (!new[] { "install", "repair", "restore", "screen" }.Contains(command))
            throw new IOException("不支持此操作。");
        Closed();
        bool installed = Installed;
        bool upgrading = installed && command == "repair" && !File.Exists(SafeFiles.At(Root, Changes.Graphics));
        if (installed == (command == "install"))
            throw new IOException(installed ? "已安装，请选择应用窗口设置或修复。"
                                            : "本目录尚未安装此整合包。");
        if (!installed && !AcceptBackup && Conflicts().Length > 0)
            throw new IOException("检测到原有同名文件，未获得备份并替换的确认。");
        CheckManaged();
        if (!installed && SafeFiles.Exists(SafeFiles.At(Box, "original")))
            throw new IOException("已存在一份不明来源的原始备份，已停止。");
        if (command == "install" || command == "repair") {
            CheckRoom();
            Assets.CheckItems(Root, Assets.Game, "正在校验 Steam 游戏版本与原始资源", 0, 14, null);
        } else if (command == "screen") {
            Assets.CheckItems(Root, Assets.Game.Where(r => r.Key == "MBAA.exe"), "正在检查游戏版本", 0, 10,
                              null);
        }
        Assets.Check();
        Changes.ValidateBox(Root, true);
        var tx = Changes.Begin(Root, command);
        bool active = false, committed = false, graphicsChanged = false;
        string status = "";
        try {
            if (command == "install" || command == "repair") {
                Assets.Package(tx.Staging, 14, 90);
                Assets.Show(91, "正在备份设置并核对汉化存档", true);
                SafeFiles.CopySaves(SafeFiles.At(Root, Changes.Saves), SafeFiles.At(tx.Staging, Changes.Saves));
                status = BuildConfig(tx, true);
                StageGraphics(tx, true);
                if (!installed)
                    SafeFiles.NewText(
                        SafeFiles.At(tx.Staging, Changes.Mark),
                        Receipt(Changes.Parts.Where(k => SafeFiles.Exists(SafeFiles.At(Root, k)))));
            } else if (command == "screen") {
                status = BuildConfig(tx, false);
                graphicsChanged = StageGraphics(tx, false);
            } else
                Assets.Show(10, "正在核对原文件备份", true);
            Closed();
            Assets.Check();
            Committing = true;
            Assets.Show(command == "restore" ? 15 : 95, "正在切换文件，请勿关闭工具", true);
            tx.Start();
            active = true;
            if (command == "restore") {
                foreach (string k in Changes.Parts)
                    if (SafeFiles.Exists(SafeFiles.At(Root, k)))
                        tx.Move("G:" + k, "A:" + k);
                foreach (string k in Changes.Parts)
                    if (SafeFiles.Exists(SafeFiles.At(tx.Before, k)))
                        tx.Move("O:" + k, "G:" + k);
                if (Directory.Exists(SafeFiles.At(tx.Archive, Changes.Saves))) {
                    if (Directory.Exists(SafeFiles.At(Root, Changes.Saves)))
                        tx.Move("G:" + Changes.Saves, "A:originalSaves");
                    tx.Move("A:" + Changes.Saves, "G:" + Changes.Saves);
                }
                tx.Move("B:" + Changes.Mark, "A:" + Changes.Mark);
            } else if (command == "screen") {
                if (SafeFiles.Exists(SafeFiles.At(Root, Changes.Config)))
                    tx.Move("G:" + Changes.Config, "A:" + Changes.Config);
                tx.Move("P:" + Changes.Config, "G:" + Changes.Config);
                if (graphicsChanged) {
                    tx.Move("G:" + Changes.Graphics, "A:" + Changes.Graphics);
                    tx.Move("P:" + Changes.Graphics, "G:" + Changes.Graphics);
                }
            } else {
                foreach (string k in Changes.Parts)
                    if (SafeFiles.Exists(SafeFiles.At(Root, k)))
                        tx.Move("G:" + k, (!installed ? "O:" : "A:") + k);
                foreach (string k in new[] { "MBAACC_CN", "MBAACC_HD", Changes.Config, "d3d9.dll",
                                             "dinput8.dll" })
                    tx.Move("P:" + k, "G:" + k);
                if (!installed)
                    tx.Move("P:" + Changes.Mark, "B:" + Changes.Mark);
            }
            tx.Commit();
            active = false;
            committed = true;
        } catch (Exception first) {
            if (active) {
                try {
                    tx.Undo();
                } catch (Exception second) {
                    throw new IOException(
                        "无法自动回退，请保留下列备份并关闭占用的程序，然后点击恢复上次操作。\r\n" + tx.Box +
                        "\r\n" + first.Message + "\r\n" + second.Message);
                }
            }
            Cleanup(tx, false);
            throw;
        }
        if (committed)
            Cleanup(tx, true);
        Assets.Show(100, "操作完成", true);
        if (command == "restore")
            return "已还原原文件和窗口设置。最新汉化存档保留在 MBAACC_CN\\Saves，变动文件备份在 " + Store +
                   "。";
        if (command == "screen")
            return "已应用 " + status + "。请重新启动游戏。";
        return (upgrading   ? "已更新显示组件。"
                : installed ? "补丁修复完成。"
                            : "安装完成。") +
               status + "。请从 Steam 启动游戏。";
    }
    void Cleanup(Changes tx, bool done) {
        try {
            if (!done && Directory.Exists(tx.Staging) && (tx.Kind == "install" || tx.Kind == "repair"))
                Assets.Reclaim(tx.Staging, false);
            if (done && (tx.Kind == "restore" || tx.Kind == "repair") && Directory.Exists(tx.Archive))
                Assets.Reclaim(tx.Archive, tx.Kind == "restore");
            tx.DiscardEmpty();
        } catch (IOException) {
        } catch (UnauthorizedAccessException) {
        }
    }
}
}
