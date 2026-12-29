using System;
using System.Text;
using System.IO;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

namespace Moonlit {
// A tiny write-ahead journal: only these MBAACC-specific renames are possible.
// Every source and destination is within the same game directory.
internal sealed class Changes {
    internal const string Store = "_MBAACC_Backup";
    internal const string Mark = "installed.v1";
    internal const string Journal = "pending.v1";
    internal const string Owner = "MBAACC HD + CN / 1";
    internal const string Config = "System/_App.ini";
    internal const string Graphics = "MBAACC_HD/settings.ini";
    internal const string Saves = "MBAACC_CN/Saves";
    internal static readonly string[] Parts = { "dinput8.dll", "d3d9.dll", "MBAACC_CN", "MBAACC_HD", Config };
    internal readonly string Root, Box, Session, Work, Staging, Archive, Log, Before, State;
    internal readonly string Kind;
    internal readonly List<string[]> Steps = new List<string[]>();
    internal Changes(string root, string kind, string session) {
        if (!Regex.IsMatch(session, @"^[0-9]{8}_[0-9]{6}_[0-9a-f]{6}$") ||
            !new[] { "install", "restore", "repair", "screen" }.Contains(kind))
            throw new IOException("无法确认上一次操作的记录。");
        Root = root;
        Box = SafeFiles.At(root, Store);
        Kind = kind;
        Session = session;
        Work = SafeFiles.At(Box, "job_" + session);
        Staging = SafeFiles.At(Work, "new");
        Before = SafeFiles.At(Box, "original");
        Archive = SafeFiles.At(Box, "saved_" + session);
        Log = SafeFiles.At(Box, Journal);
        State = SafeFiles.At(Box, Mark);
    }
    internal static Changes Begin(string root, string kind) {
        var x = new Changes(root, kind,
                            DateTime.Now.ToString("yyyyMMdd_HHmmss") + "_" +
                                Guid.NewGuid().ToString("N").Substring(0, 6));
        if (SafeFiles.Exists(x.Work) || SafeFiles.Exists(x.Archive) || SafeFiles.Exists(x.Log))
            throw new IOException("有操作尚未结束，请先恢复上次操作。");
        Directory.CreateDirectory(x.Staging);
        return x;
    }
    internal static void ValidateBox(string root, bool create) {
        string box = SafeFiles.At(root, Store);
        string owner = SafeFiles.At(box, "owner.txt");
        if (!SafeFiles.Exists(box)) {
            if (!create)
                return;
            Directory.CreateDirectory(box);
            SafeFiles.NewText(owner, Owner);
        }
        if (!File.Exists(owner) || SafeFiles.ReadSmall(owner) != Owner)
            throw new IOException("游戏目录中已经存在同名备份文件夹，已停止以保护现有文件。\r\n" + box);
    }
    internal static string Resolve(string root, string code, string session) {
        var tokens = code.Split(':');
        if (tokens.Length != 2)
            throw new IOException("还原记录格式错误。");
        string tag = tokens[0], name = tokens[1];
        bool regular = Parts.Contains(name) || name == Graphics;
        if (!(regular || name == Mark || name == Saves || name == "originalSaves"))
            throw new IOException("还原记录包含未知名称。");
        string prefix;
        switch (tag) {
        case "G":
            if (!regular && name != Saves)
                throw new IOException("记录错误。");
            prefix = "";
            break;
        case "O":
            if (!regular)
                throw new IOException("记录错误。");
            prefix = Store + "/original/";
            break;
        case "A":
            prefix = Store + "/saved_" + session + "/";
            break;
        case "P":
            if (!regular && name != Mark)
                throw new IOException("记录错误。");
            prefix = Store + "/job_" + session + "/new/";
            break;
        case "B":
            if (name != Mark)
                throw new IOException("记录错误。");
            prefix = Store + "/";
            break;
        default:
            throw new IOException("无法确认记录中的目录。");
        }
        return SafeFiles.At(root, prefix + name);
    }
    void ValidatePair(string from, string to) {
        string s = from.Substring(2), t = to.Substring(2);
        if (s == Graphics || t == Graphics) {
            if (Kind == "screen" && s == t &&
                ((from == "G:" + Graphics && to == "A:" + Graphics) ||
                 (from == "P:" + Graphics && to == "G:" + Graphics)))
                return;
            throw new IOException("显示设置记录无效。");
        }
        if (from == "G:" + Saves && to == "A:originalSaves")
            return;
        if (s != t || !new[] { "GO", "GA", "OG", "PG", "PB", "BA", "AG" }.Contains(from.Substring(0, 1) +
                                                                                   to.Substring(0, 1)))
            throw new IOException("文件移动记录与补丁范围不符。");
        if (from.StartsWith("A:") && s != Saves)
            throw new IOException("存档移动记录无效。");
    }
    internal void Start() {
        SafeFiles.NewText(Log, Kind + "\t" + Session + "\n");
    }
    internal void Move(string from, string to) {
        ValidatePair(from, to);
        string f = Resolve(Root, from, Session), t = Resolve(Root, to, Session);
        if (!SafeFiles.Exists(f) || SafeFiles.Exists(t))
            throw new IOException("文件正被改动，请退出其他补丁工具后再试。\r\n" + f + "\r\n" + t);
        using (var log = new FileStream(Log, FileMode.Append, FileAccess.Write, FileShare.Read)) {
            var entry = Encoding.ASCII.GetBytes(from + "\t" + to + "\n");
            log.Write(entry, 0, entry.Length);
            log.Flush(true);
        }
        Steps.Add(new string[] { from, to });
        SafeFiles.Move(f, t);
#if LAB
        if (Environment.GetEnvironmentVariable("MBAACC_TEST_FAIL") == Steps.Count.ToString())
            throw new IOException("TEST: rollback");
        if (Environment.GetEnvironmentVariable("MBAACC_TEST_EXIT") == Steps.Count.ToString())
            Environment.Exit(91);
#endif
    }
    internal void Commit() {
        File.Move(Log, SafeFiles.At(Work, "finished.v1"));
    }
    internal void Undo() {
        for (int i = Steps.Count - 1; i >= 0; i--) {
            var step = Steps[i];
            ValidatePair(step[0], step[1]);
            string f = Resolve(Root, step[0], Session), t = Resolve(Root, step[1], Session);
            if (step[0] == "G:MBAACC_CN" && step[1] == "A:MBAACC_CN" && Directory.Exists(f) &&
                Directory.Exists(t))
                SafeFiles.EmptyOnly(f);
            if (!SafeFiles.Exists(f) && SafeFiles.Exists(t))
                SafeFiles.Move(t, f);
            else if (!SafeFiles.Exists(f) || SafeFiles.Exists(t))
                throw new IOException("检测到文件被外部修改，已保留所有备份。\r\n" + Box);
            // Shrink the intent journal after each reversal, so a subsequent recovery is idempotent.
            Steps.RemoveAt(i);
            string buf =
                Kind + "\t" + Session + "\n" + string.Concat(Steps.Select(r => r[0] + "\t" + r[1] + "\n"));
            string tmp = SafeFiles.At(Work, "undo_" + Guid.NewGuid().ToString("N").Substring(0, 8) + ".txt");
            SafeFiles.NewText(tmp, buf);
            File.Replace(tmp, Log, null);
        }
        File.Move(Log, SafeFiles.At(Work, "rolled-back.v1"));
    }
    internal static Changes Recover(string root) {
        ValidateBox(root, false);
        string log = SafeFiles.At(root, Store + "/" + Journal);
        if (!SafeFiles.Exists(log))
            throw new IOException("没有待恢复的文件操作。");
        string raw = SafeFiles.ReadSmall(log);
        string[] lines = raw.Split(new[] { '\n' }, StringSplitOptions.RemoveEmptyEntries);
        if (lines.Length < 1 || lines.Length > 16)
            throw new IOException("缺少有效的还原记录。");
        string[] head = lines[0].Split('\t');
        if (head.Length != 2)
            throw new IOException("没有可读的操作记录。");
        var tx = new Changes(root, head[0], head[1]);
        if (!Directory.Exists(tx.Work))
            throw new IOException("缺少对应的恢复目录。");
        for (int i = 1; i < lines.Length; i++) {
            string[] pair = lines[i].Split('\t');
            if (pair.Length != 2)
                throw new IOException("操作记录不完整。");
            tx.ValidatePair(pair[0], pair[1]);
            Resolve(root, pair[0], tx.Session);
            Resolve(root, pair[1], tx.Session);
            tx.Steps.Add(pair);
        }
        tx.Undo();
        return tx;
    }
    internal void DiscardEmpty() {
        try {
            foreach (string p in new[] { Staging, Before, Archive }) {
                if (!Directory.Exists(p))
                    continue;
                SafeFiles.EmptyOnly(SafeFiles.At(p, "System"));
                if (Kind == "screen" && p != Before)
                    SafeFiles.EmptyOnly(SafeFiles.At(p, "MBAACC_HD"));
                SafeFiles.EmptyOnly(p);
            }
            foreach (string r in new[] { "finished.v1", "rolled-back.v1" }) {
                string file = SafeFiles.At(Work, r);
                if (File.Exists(file))
                    File.Delete(file);
            }
            SafeFiles.EmptyOnly(Work);
        } catch (IOException) {
        } catch (UnauthorizedAccessException) {
        }
    }
}
}
