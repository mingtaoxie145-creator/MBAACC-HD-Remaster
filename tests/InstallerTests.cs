using System;
using System.IO;
using System.Linq;
using System.Text;

namespace Moonlit {
internal static class InstallerTests {
    static void Require(bool result, string name) {
        if (!result)
            throw new Exception(name);
    }
    static void Reject(Action action) {
        try {
            action();
        } catch (IOException) {
            return;
        } catch (InvalidDataException) {
            return;
        }
        throw new Exception("Expected rejection");
    }
    static void DisplayTests() {
        foreach (Encoding encoding in new Encoding[] { new UTF8Encoding(true), new UnicodeEncoding(false, true),
                                                       new UnicodeEncoding(true, true),
                                                       Encoding.GetEncoding(28591) }) {
            var input = "[System]\r\nLanguage=1\r\n ScreenW = 800 ; keep\r\n[Input]\r\nScreenW=82\r\nKey=ÿ\r\n";
            var bytes = encoding.GetPreamble().Concat(encoding.GetBytes(input)).ToArray();
            var changed = new GameConfig(bytes).Apply(DisplayChoice.Items[0], false, 2560, 1440);
            var config = new GameConfig(changed);
            Require(config.Get("ScreenW", 0) == 2560 && config.Get("ScreenH", 0) == 1440, "1440p");
            Require(config.Get("Borderless", 0) == 1 && config.Get("Language", 0) == 1, "Language preserved");
            string text = encoding.GetString(changed);
            Require(text.Contains("ScreenW = 2560 ; keep"), "Inline comments");
            Require(text.EndsWith("[Input]\r\nScreenW=82\r\nKey=ÿ\r\n"), "Input mapping preserved");
            Require(changed.SequenceEqual(config.Apply(DisplayChoice.Items[0], false, 2560, 1440)),
                    "Idempotent");
            var chinese = new GameConfig(config.Apply(DisplayChoice.Items[2], true, 2560, 1440));
            Require(chinese.Get("Language", 0) == 2 && chinese.Get("Borderless", 1) == 0,
                    "Language and window");
        }
        Reject(delegate { new GameConfig(Encoding.ASCII.GetBytes("[System]\n[system]\n")); });
        Reject(delegate { new GameConfig(new byte[1048577]); });
        var graphics = new GameConfig(Encoding.ASCII.GetBytes("[HD]\nEnabled=1\n"), "HD");
        Reject(delegate { graphics.ApplyGraphics(3, true); });
        var updated = new GameConfig(graphics.ApplyGraphics(2, false), "HD");
        Require(updated.Get("AntiAlias", 0) == 2 && updated.Get("OpeningHD", 1) == 0, "Graphics");
    }
    static void JournalTests(string root) {
        string name = "System/_App.ini";
        Directory.CreateDirectory(Path.Combine(root, "System"));
        string file = SafeFiles.At(root, name);
        File.WriteAllText(file, "initial");
        Changes.ValidateBox(root, true);
        var tx = Changes.Begin(root, "screen");
        Directory.CreateDirectory(SafeFiles.At(tx.Staging, "System"));
        SafeFiles.NewText(SafeFiles.At(tx.Staging, name), "changed");
        tx.Start();
        tx.Move("G:" + name, "A:" + name);
        tx.Move("P:" + name, "G:" + name);
        Require(File.ReadAllText(file) == "changed", "Staged switch");
        var recovered = Changes.Recover(root);
        Require(File.ReadAllText(file) == "initial" && !File.Exists(recovered.Log), "Journal recovery");
        Reject(delegate { Changes.Recover(root); });
        Reject(delegate { Changes.Resolve(root, "G:other.dll", tx.Session); });
        foreach (string key in new[] { "../secret", "/absolute", "X:/outside", "a\\b", "a/./b", "new/..", "x:y",
                                       "a//b", "a./b" })
            Reject(delegate { SafeFiles.At(root, key); });
        string old = Path.Combine(root, "old"), copy = Path.Combine(root, "new");
        Directory.CreateDirectory(old);
        File.WriteAllText(Path.Combine(old, "save.txt"), "only synthetic data");
        SafeFiles.CopySaves(old, copy);
        Require(File.ReadAllText(Path.Combine(copy, "save.txt")) == "only synthetic data", "Save copy");
        Reject(delegate { SafeFiles.CopySaves(old, copy); });
    }
    public static int Main() {
        try {
            return RunTests();
        } catch (Exception ex) {
            Console.Error.WriteLine(ex.GetType().Name);
            Console.Error.WriteLine(ex.Message);
            return 1;
        }
    }
    static int RunTests() {
        string root = Path.Combine(Path.GetTempPath(), "mbaacc-hd-test-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try {
            Console.WriteLine("Testing display options");
            DisplayTests();
            Console.WriteLine("Testing journal recovery");
            JournalTests(root);
            Console.WriteLine(
                "PASS: INI, display settings, save preservation, path checks and interrupted update");
            return 0;
        } finally {
            // This GUID directory is created by this process and contains synthetic files only.
            SafeFiles.Tree(root, delegate(string f) {});
            Directory.Delete(root, true);
        }
    }
}
}
