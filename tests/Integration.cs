using System;
using System.IO;
using System.Text;

namespace Moonlit {
// Compiled only inside a fresh test directory by integration.py.
// Neither the installation path nor the operation comes from a command-line argument.
internal static class Integration {
    static void Require(bool ok, string message) {
        if (!ok)
            throw new Exception(message);
    }
    static int Main() {
        try {
            Console.OutputEncoding = new UTF8Encoding(false);
            var host = new DirectoryInfo(AppDomain.CurrentDomain.BaseDirectory);
            Require(host.Name.StartsWith("hd-integration-") && host.Parent.Name == "build",
                    "Invalid test location");
            string root = Path.Combine(host.FullName, "fixture");
            Require(File.ReadAllText(Path.Combine(root, "temporary-test")) == host.Name,
                    "Missing disposable fixture");
            string data = Path.Combine(host.Parent.Parent.FullName, "dist", "installer", "Data");
            var engine = new PatchEngine(root, data, delegate {});
            string ini = Path.Combine(root, "System", "_App.ini");
            string save = Path.Combine(root, "MBAACC_CN", "Saves", "roundtrip.txt");
            string plugin = Path.Combine(root, "d3d9.dll");
            var before = File.ReadAllText(ini);
            Require(!engine.Installed && !engine.Pending && engine.Conflicts().Length == 2,
                    "Unexpected initial state");
            engine.AcceptBackup = true;
            engine.MovieHD = engine.Assets.HD.Exists(item => item.Key.EndsWith(".mbv"));
            Console.WriteLine(engine.Run("install"));
            Require(engine.Installed && File.ReadAllText(save) == "old save", "Existing save not preserved");
            Require(File.ReadAllText(ini).Contains("ScreenW=2560"), "Missing 2K configuration");
            File.WriteAllText(save, "new save");
            Console.WriteLine(engine.Run("verify"));
            string original = File.ReadAllText(ini);
            engine.Mode = DisplayChoice.Items[3];
            engine.AntiAlias = 1;
            Environment.SetEnvironmentVariable("MBAACC_TEST_FAIL", "2");
            bool rolledBack = false;
            try {
                engine.Run("screen");
            } catch (IOException ex) {
                rolledBack = ex.Message == "TEST: rollback";
            } finally {
                Environment.SetEnvironmentVariable("MBAACC_TEST_FAIL", null);
            }
            Require(rolledBack && !engine.Pending && File.ReadAllText(ini) == original, "Rollback failed");
            Console.WriteLine(engine.Run("screen"));
            Require(File.ReadAllText(ini).Contains("ScreenW=1280"), "720p update failed");
            Console.WriteLine(engine.Run("restore"));
            Require(!engine.Installed && !engine.Pending, "Restore not complete");
            Require(File.ReadAllText(ini) == before && File.ReadAllText(plugin) == "old plugin",
                    "Old files lost");
            Require(File.ReadAllText(save) == "new save", "Latest save lost");
            Require(!File.Exists(Path.Combine(root, "dinput8.dll")), "Translation still installed");
            Console.WriteLine("PASS: installation, verification, rollback, display change, restore and saves");
            return 0;
        } catch (Exception e) {
            Console.Error.WriteLine(e.GetType().Name + " " + e.Message);
            return 1;
        }
    }
}
}
