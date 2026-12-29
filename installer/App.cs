using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text;
using System.Diagnostics;
using System.Text.RegularExpressions;
using System.Reflection;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.Windows.Forms;
using System.Collections.Generic;
using System.Threading.Tasks;
using Microsoft.Win32;

[assembly:AssemblyTitle("MBAACC 高清汉化补丁")]
[assembly:AssemblyDescription("MBAACC Steam 版 · 2K 渲染与简体中文")]
[assembly:AssemblyVersion("2.0.1.0")]
[assembly:AssemblyFileVersion("2.0.1.0")]
[assembly:AssemblyProduct("MBAACC HD + CN")]
namespace Moonlit {
internal static class Program {
    public static string Data {
        get { return Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "Data"); }
    }
    public const string Game = "MELTY BLOOD Actress Again Current Code";
    static List<string> Libraries() {
        var roots = new List<string>();
        Action<string> add = delegate(string p) {
            if (!String.IsNullOrWhiteSpace(p) && Regex.IsMatch(p, @"^[a-zA-Z]:[\\/]") &&
                !roots.Contains(p, StringComparer.OrdinalIgnoreCase))
                roots.Add(p.Replace('/', '\\'));
        };
        try {
            add(Registry.GetValue(@"HKEY_CURRENT_USER\Software\Valve\Steam", "SteamPath", "") as string);
            add(Registry.GetValue(@"HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath", "")
                    as string);
            add(Registry.GetValue(@"HKEY_LOCAL_MACHINE\SOFTWARE\Valve\Steam", "InstallPath", "") as string);
        } catch (Exception) {
        }
        add(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Steam"));
        foreach (string basePath in roots.ToArray()) {
            try {
                string f = Path.Combine(basePath, @"steamapps\libraryfolders.vdf");
                if (File.Exists(f) && new FileInfo(f).Length < 2000000)
                    foreach (Match m in Regex.Matches(File.ReadAllText(f), "\"path\"\\s*\"([^\"]+)\"",
                                                      RegexOptions.IgnoreCase))
                        add(m.Groups[1].Value.Replace(@"\\", @"\"));
            } catch (Exception) {
            }
        }
        foreach (var drive in DriveInfo.GetDrives()) {
            try {
                if (drive.DriveType != DriveType.Fixed || !drive.IsReady)
                    continue;
                foreach (string sub in new[] { @"SteamLibrary", @"Steam", @"apps\Steam" })
                    add(Path.Combine(drive.Name, sub));
            } catch (IOException) {
            }
        }
        return roots;
    }
    public static string Locate() {
        foreach (string library in Libraries()) {
            try {
                string dir = Path.Combine(library, @"steamapps\common", Game);
                if (File.Exists(Path.Combine(dir, "MBAA.exe")) && File.Exists(Path.Combine(dir, "0000.p")))
                    return Path.GetFullPath(dir);
            } catch (Exception) {
            }
        }
        return "";
    }
    [STAThread]
    public static int Main(string[] args) {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        try {
            if (args.Length != 0) {
                // Read-only self-test of the published executable. Installation is always interactive.
                if (args.Length == 1 && args[0] == "--verify-payload") {
                    new Content(Data, delegate {}).Package(null, 0, 100);
                    return 0;
                }
                if (args.Length == 1 && args[0] == "--check-game") {
                    new PatchEngine(Locate(), Data, delegate {}).Run("verify");
                    return 0;
                }
                if (args.Length != 2 || args[0] != "--path")
                    return 2;
            }
            Application.Run(new InstallerWindow(args.Length == 2 ? args[1] : Locate()));
            return 0;
        } catch (Exception e) {
            if (args.Length == 0 || args[0] == "--path")
                MessageBox.Show(e.Message, "无法打开补丁工具", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
internal sealed class Banner : Panel {
    public Banner() {
        DoubleBuffered = true;
    }
    static void LabelText(Graphics g, string text, Font font, Color color, float x, float y) {
        using (font) using (var br = new SolidBrush(color))
            g.DrawString(text, font, br, x, y, StringFormat.GenericTypographic);
    }
    static Font TitleFont(string face, float px, FontStyle style) {
        return new Font(face, px, style, GraphicsUnit.Pixel);
    }
    protected override void OnPaint(PaintEventArgs ev) {
        Graphics g = ev.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.InterpolationMode = InterpolationMode.HighQualityBicubic;
        g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
        g.ScaleTransform(Width / 768f, Height / 201f);
        using (var bg = new LinearGradientBrush(new Rectangle(0, 0, 768, 201), Color.FromArgb(15, 18, 43),
                                                Color.FromArgb(57, 60, 114), -18f))
            g.FillRectangle(bg, 0, 0, 768, 201);
        using (var p = new Pen(Color.FromArgb(75, 197, 202, 255), .75f)) {
            for (int i = 0; i < 3; i++)
                g.DrawEllipse(p, 435 - i * 17, -64 - i * 17, 392 + i * 34, 392 + i * 34);
            g.DrawLine(p, 34, 158, 386, 158);
        }
        using (var b = new SolidBrush(Color.FromArgb(200, 230, 227, 230))) g.FillEllipse(b, 493, -29, 258, 258);
        using (var b = new SolidBrush(Color.FromArgb(149, 243, 240, 235))) g.FillEllipse(b, 508, -14, 228, 228);
        using (var b = new SolidBrush(Color.FromArgb(113, 165, 183, 240))) {
            for (int i = 0; i < 23; i++)
                g.FillEllipse(b, 398 + ((i * 53) % 370), 5 + ((i * 119) % 191), i % 3 + 1, i % 3 + 1);
        }
        using (var disk = new LinearGradientBrush(new Rectangle(502, -36, 235, 230), Color.FromArgb(26, 30, 64),
                                                  Color.FromArgb(53, 60, 113), 50f))
            g.FillEllipse(disk, 524, -49, 233, 235);
        using (var pen = new Pen(Color.FromArgb(108, 188, 217, 255), 1.3f))
            g.DrawArc(pen, 480, -40, 282, 282, 98, 134);
        using (var b = new SolidBrush(Color.FromArgb(246, 249, 255))) {
            g.FillPolygon(b, new PointF[] { new PointF(620, 44), new PointF(624, 76), new PointF(646, 81),
                                            new PointF(624, 86), new PointF(620, 118), new PointF(616, 86),
                                            new PointF(594, 81), new PointF(616, 76) });
            g.FillEllipse(b, 688, 46, 5, 5);
            g.FillEllipse(b, 561, 94, 3, 3);
        }
        LabelText(g, "MELTY  BLOOD     /     ACTRESS  AGAIN  CURRENT  CODE",
                  TitleFont("Segoe UI", 12.0f, FontStyle.Bold), Color.FromArgb(197, 205, 246), 35, 22);
        LabelText(g, "MBAACC", TitleFont("Georgia", 39, FontStyle.Bold), Color.White, 33, 51);
        LabelText(g, "高清汉化补丁", TitleFont("Microsoft YaHei UI", 28, FontStyle.Bold), Color.White, 33, 100);
        LabelText(g, "STEAM    /    2K 渲染    /    全画面平滑    /    简体中文",
                  TitleFont("Microsoft YaHei UI", 13, FontStyle.Regular), Color.FromArgb(213, 217, 251), 35,
                  167);
    }
}
internal sealed class InstallerWindow : Form {
    readonly Color Ink = Color.FromArgb(30, 35, 63), Muted = Color.FromArgb(85, 95, 126),
                   Accent = Color.FromArgb(63, 70, 161), Light = Color.FromArgb(239, 241, 250);
    readonly bool hasMovies;
    readonly TextBox folder = new TextBox();
    readonly ComboBox mode = new ComboBox();
    readonly ComboBox aa = new ComboBox();
    readonly CheckBox movie = new CheckBox();
    readonly Label state = new Label(), info = new Label(), message = new Label(), pct = new Label();
    readonly ProgressBar meter = new ProgressBar();
    readonly Button browse = new Button(), main = new Button(), verify = new Button(), repair = new Button(),
                    restore = new Button();
    readonly ToolTip tip = new ToolTip();
    float unit;
    bool busy, hasPatch, recovery, upgrade;
    PatchEngine active;
    int px(int value) {
        return (int)Math.Round(value * unit);
    }
    Font Face(float v, bool bold) {
        return new Font("Microsoft YaHei UI", v * unit, bold ? FontStyle.Bold : FontStyle.Regular,
                        GraphicsUnit.Pixel);
    }
    T Add<T>(T item, int x, int y, int w, int h)
        where T : Control {
        item.SetBounds(px(x), px(y), px(w), px(h));
        Controls.Add(item);
        return item;
    }
    Label TextAt(Label l, string s, int x, int y, int w, int h, float font, bool bold, Color colour) {
        l.Text = s;
        l.AutoSize = false;
        l.UseMnemonic = false;
        l.TextAlign = ContentAlignment.MiddleLeft;
        l.Font = Face(font, bold);
        l.ForeColor = colour;
        return Add(l, x, y, w, h);
    }
    Button ActionButton(Button b, string text, int x, int y, int w, int h, bool primary, EventHandler click) {
        b.Text = text;
        b.Font = Face(14, true);
        b.FlatStyle = FlatStyle.Flat;
        b.FlatAppearance.BorderSize = 0;
        b.BackColor = primary ? Accent : Light;
        b.ForeColor = primary ? Color.White : Ink;
        b.FlatAppearance.MouseOverBackColor =
            primary ? Color.FromArgb(49, 53, 135) : Color.FromArgb(218, 222, 244);
        b.Cursor = Cursors.Hand;
        b.Click += click;
        return Add(b, x, y, w, h);
    }
    public InstallerWindow(string path) {
        AutoScaleMode = AutoScaleMode.None;
        using (Graphics g = CreateGraphics()) {
            unit = Math.Max(1f, g.DpiX / 96f);
        }
        var space = Screen.PrimaryScreen.WorkingArea;
        unit = Math.Min(unit, Math.Min((space.Width - 45f) / 768f, (space.Height - 78f) / 648f));
        unit = Math.Max(.85f, unit);
        Text = "MBAACC  ·  高清汉化补丁  2.0.1";
        BackColor = Color.White;
        ForeColor = Ink;
        Font = Face(14, false);
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        MinimizeBox = true;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(px(768), px(648));
        DoubleBuffered = true;
        Add(new Banner(), 0, 0, 768, 201);
        TextAt(new Label(), "游戏目录", 34, 217, 129, 30, 15, true, Ink);
        TextAt(state, "", 184, 217, 550, 30, 13, true, Accent).TextAlign = ContentAlignment.MiddleRight;
        var field = Add(new Panel(), 34, 254, 593, 40);
        field.BackColor = Color.FromArgb(244, 246, 251);
        folder.Font = Face(13, false);
        folder.BackColor = field.BackColor;
        folder.ForeColor = Ink;
        folder.BorderStyle = BorderStyle.None;
        folder.SetBounds(px(11), px(10), px(571), px(22));
        field.Controls.Add(folder);
        folder.Text = (path ?? "");
        folder.MaxLength = 180;
        folder.TextChanged += delegate {
            RefreshPath(true);
        };
        ActionButton(browse, "浏览…", 637, 254, 97, 40, false, Browse);
        TextAt(new Label(), "游戏窗口", 34, 303, 140, 28, 15, true, Ink);
        mode.DropDownStyle = ComboBoxStyle.DropDownList;
        mode.Font = Face(15, false);
        mode.IntegralHeight = true;
        mode.ForeColor = Ink;
        mode.FlatStyle = FlatStyle.Standard;
        mode.Items.AddRange(DisplayChoice.Items);
        mode.SelectedIndex = 0;
        Add(mode, 34, 337, 318, 34);
        TextAt(new Label(), "抗锯齿", 372, 303, 140, 28, 15, true, Ink);
        aa.DropDownStyle = ComboBoxStyle.DropDownList;
        aa.Font = Face(15, false);
        aa.ForeColor = Ink;
        aa.Items.AddRange(new string[] { "关闭", "轻度平滑", "全画面平滑（推荐）" });
        aa.SelectedIndex = 2;
        Add(aa, 372, 337, 199, 34);
        movie.Text = "高清片头";
        movie.Font = Face(15, true);
        movie.ForeColor = Ink;
        movie.Checked = true;
        Add(movie, 603, 333, 130, 35);
        var assets = new Content(Program.Data, delegate {});
        hasMovies = assets.HD.Any(t => t.Key.EndsWith(".mbv"));
        movie.Checked = movie.Enabled = hasMovies;
        tip.SetToolTip(aa, "全画面平滑会处理角色轮廓、场景和界面。关闭抗锯齿仍保留高清素材与内部渲染。");
        tip.SetToolTip(movie, "对已提供高清文件的片段生效。其他片段沿用原视频。");
        TextAt(info, "", 34, 369, 700, 27, 12.5f, false, Muted);
        mode.SelectedIndexChanged += delegate {
            ModeHint();
        };
        ModeHint();
        var rule = Add(new Panel(), 34, 402, 700, 1);
        rule.BackColor = Color.FromArgb(222, 226, 237);
        TextAt(message, "", 34, 411, 639, 52, 14, false, Muted);
        TextAt(pct, "", 676, 411, 58, 52, 13, true, Accent).TextAlign = ContentAlignment.MiddleRight;
        Add(meter, 34, 468, 700, 7);
        meter.Minimum = 0;
        meter.Maximum = 100;
        meter.Style = ProgressBarStyle.Continuous;
        ActionButton(verify, "校验文件", 34, 497, 110, 45, false, delegate { Start("verify"); });
        ActionButton(repair, "修复补丁", 155, 497, 110, 45, false, delegate { Start("repair"); });
        ActionButton(restore, "还原原版", 276, 497, 110, 45, false, delegate { Start("restore"); });
        ActionButton(main, "安装补丁", 516, 497, 218, 45, true, delegate {
            if (busy) {
                if (active != null && !active.Committing) {
                    active.Cancel = true;
                    main.Enabled = false;
                }
            } else
                Start(recovery ? "recover" : upgrade ? "repair" : hasPatch ? "screen" : "install");
        });
        TextAt(new Label(), "安装前请退出游戏。工具会备份同名文件和原有窗口设置，保留存档。", 34, 555, 700, 26,
               12.5f, false, Muted);
        var credits = Add(new LinkLabel(), 34, 581, 700, 24);
        credits.Text = "汉化文本来自 Cloud2333 的 MBAACC-Story-All-In-One v2.2（点击查看原项目）";
        credits.Font = Face(12.5f, false);
        credits.LinkColor = Accent;
        credits.LinkBehavior = LinkBehavior.HoverUnderline;
        credits.LinkClicked += delegate {
            OpenLink("https://github.com/Cloud2333/MBAACC-Story-All-In-One/releases/tag/v2.2");
        };
        var rights = Add(new LinkLabel(), 34, 606, 700, 25);
        rights.Text = "如原作者或权利人认为涉及侵权，请点击联系维护者，核实后将删除相关内容或链接。";
        rights.Font = Face(12.5f, false);
        rights.LinkColor = Muted;
        rights.LinkBehavior = LinkBehavior.HoverUnderline;
        rights.LinkClicked += delegate {
            OpenLink("https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/issues/new");
        };
        tip.SetToolTip(verify, "核对游戏版本、汉化包和高清资源的 SHA-256。");
        tip.SetToolTip(restore, "还原到安装本补丁之前的状态，保留最新的汉化存档。");
        tip.SetToolTip(repair, "重新部署完整补丁，保留汉化存档，使用当前所选窗口和简体中文。");
        FormClosing += delegate(object s, FormClosingEventArgs e) {
            if (busy && e.CloseReason == CloseReason.UserClosing) {
                e.Cancel = true;
                System.Media.SystemSounds.Beep.Play();
            }
        };
        Shown += delegate {
            RefreshPath(true);
            mode.Focus();
        };
    }
    void OpenLink(string url) {
        try {
            Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
        } catch (Exception) {
            MessageBox.Show(this, url, "请在浏览器中打开", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
    }
    void Browse(object sender, EventArgs ev) {
        using (var d = new OpenFileDialog()) {
            d.Title = "请选择 Steam 游戏目录中的 MBAA.exe";
            d.CheckFileExists = true;
            d.RestoreDirectory = true;
            d.Filter = "MBAA.exe|MBAA.exe";
            d.FileName = "MBAA.exe";
            if (Directory.Exists(folder.Text))
                d.InitialDirectory = folder.Text;
            if (d.ShowDialog(this) == DialogResult.OK)
                folder.Text = Path.GetDirectoryName(d.FileName);
        }
    }
    void ModeHint() {
        DisplayChoice c = (DisplayChoice)mode.SelectedItem;
        if (c.Borderless)
            info.Text = "无边框模式覆盖整个桌面，保留原画比例和两侧信息栏。";
        else if (c.W >= Screen.PrimaryScreen.Bounds.Width || c.H >= Screen.PrimaryScreen.WorkingArea.Height)
            info.Text = "普通窗口需要额外的标题栏空间。这台屏幕用 2K 无边框可完整显示。";
        else
            info.Text = "普通窗口可以拖动，方便同时使用桌面上的其他程序。";
    }
    void RefreshPath(bool reset) {
        if (busy)
            return;
        bool valid = false;
        hasPatch = false;
        recovery = false;
        upgrade = false;
        string ready = "请点击“浏览”，选择游戏目录里的 MBAA.exe。";
        state.ForeColor = Muted;
        state.Text = "等待选择游戏";
        try {
            string path = folder.Text.Trim().Trim('"');
            if (File.Exists(path) &&
                Path.GetFileName(path).Equals("MBAA.exe", StringComparison.OrdinalIgnoreCase))
                path = Path.GetDirectoryName(path);
            valid = File.Exists(Path.Combine(path, "MBAA.exe"));
            if (valid) {
                string box = Path.Combine(path, Changes.Store);
                recovery = File.Exists(Path.Combine(box, Changes.Journal));
                hasPatch = File.Exists(Path.Combine(box, Changes.Mark));
                upgrade =
                    hasPatch && !recovery && !File.Exists(Path.Combine(path, "MBAACC_HD", "settings.ini"));
                state.Text = recovery   ? "上次操作未完成"
                             : upgrade  ? "可更新显示组件"
                             : hasPatch ? "补丁已安装"
                                        : "已找到 Steam 版游戏";
                state.ForeColor = recovery ? Color.DarkOrange : Color.FromArgb(26, 117, 98);
                ready = recovery   ? "请恢复上次操作，完成后再继续安装。"
                        : hasPatch ? "可更改窗口设置、校验或还原补丁。修改窗口设置不会更改语言。"
                                   : "将安装 2K 渲染与简体中文。可选图片和片头取决于本地打包内容。";
            }
        } catch (Exception) {
            valid = false;
        }
        folder.Enabled = browse.Enabled = true;
        mode.Enabled = aa.Enabled = !recovery;
        movie.Enabled = hasMovies && !recovery;
        verify.Enabled = valid && !recovery;
        restore.Enabled = repair.Enabled = valid && hasPatch && !recovery;
        if (upgrade)
            repair.Enabled = verify.Enabled = false;
        foreach (Button secondary in new[] { verify, repair, restore }) {
            secondary.BackColor = secondary.Enabled ? Light : Color.FromArgb(247, 248, 251);
            secondary.ForeColor = secondary.Enabled ? Ink : Color.FromArgb(163, 171, 186);
        }
        main.Enabled = valid;
        main.Text = recovery ? "恢复上次操作" : upgrade ? "升级补丁" : hasPatch ? "应用画面设置" : "安装补丁";
        if (reset) {
            aa.SelectedIndex = 2;
            movie.Checked = hasMovies;
        }
        if (reset && hasPatch && !recovery) {
            try {
                var selected = new PatchEngine(folder.Text, Program.Data, delegate {});
                string settings = SafeFiles.At(selected.Root, Changes.Graphics);
                if (!upgrade && File.Exists(settings) && new FileInfo(settings).Length <= 65536) {
                    var gfx = new GameConfig(File.ReadAllBytes(settings), "HD");
                    aa.SelectedIndex = Math.Max(0, Math.Min(2, gfx.Get("AntiAlias", 2)));
                    movie.Checked = hasMovies && gfx.Get("OpeningHD", 1) != 0;
                }
                string cfg = SafeFiles.At(selected.Root, Changes.Config);
                if (File.Exists(cfg) && new FileInfo(cfg).Length <= 1048576) {
                    var c = new GameConfig(File.ReadAllBytes(cfg));
                    int hit = Array.FindIndex(DisplayChoice.Items,
                                              v => v.W == c.Get("ScreenW", -1) && v.H == c.Get("ScreenH", -1) &&
                                                   v.Borderless == (c.Get("Borderless", 0) == 1));
                    if (hit >= 0)
                        mode.SelectedIndex = hit;
                    ready = "当前为 " + c.Summary + "。应用画面设置会保留现有语言。";
                }
            } catch (Exception) {
            }
        }
        if (upgrade)
            ready = "可更新显示组件和本地素材。会保留原始备份与存档。";
        if (reset) {
            message.ForeColor = Muted;
            message.Text = ready;
            meter.Value = 0;
            pct.Text = "";
        }
        tip.SetToolTip(folder, folder.Text);
    }
    void ShowProgress(int percent, string text) {
        if (!busy || IsDisposed)
            return;
        if (InvokeRequired) {
            BeginInvoke(new Action<int, string>(ShowProgress), percent, text);
            return;
        }
        if (!busy)
            return;
        meter.Value = Math.Max(0, Math.Min(100, percent));
        pct.Text = percent + "%";
        message.Text = text;
        message.ForeColor = Ink;
        if (active != null && active.Committing) {
            main.Enabled = false;
            main.Text = "正在处理…";
        }
    }
    bool Agree(string text) {
        return MessageBox.Show(this, text, "请确认", MessageBoxButtons.OKCancel, MessageBoxIcon.Information,
                               MessageBoxDefaultButton.Button2) == DialogResult.OK;
    }
    async void Start(string cmd) {
        if (busy)
            return;
        try {
            var service = new PatchEngine(folder.Text, Program.Data, ShowProgress);
            service.Mode = (DisplayChoice)mode.SelectedItem;
            service.AntiAlias = aa.SelectedIndex;
            service.MovieHD = movie.Checked;
            service.ScreenWidth = Screen.PrimaryScreen.Bounds.Width;
            service.ScreenHeight = Screen.PrimaryScreen.Bounds.Height;
            if (cmd == "install") {
                string[] old = service.Conflicts();
                if (old.Length > 0 &&
                    !Agree("已有下列同名项目\r\n\r\n" + string.Join("、", old) +
                           ("\r\n\r\n工具会将它们移至 _MBAACC_Backup\\original " +
                            "并安装本补丁，旧插件将暂时停用。当前汉化存档会复制到新版本。是否继续？")))
                    return;
                service.AcceptBackup = old.Length > 0;
            }
            if (cmd == "restore" && !Agree("将还原到安装前的配置和文件，保留最新汉化进度。修改过的文件会保存" +
                                           "在 _MBAACC_Backup。\r\n\r\n是否继续？"))
                return;
            if (cmd == "repair" &&
                !Agree((upgrade ? "将更新显示组件" : "将修复高清资源和汉化包") +
                       "，设为简体中文并应用所选窗口模式。存档和安装前的原始备份将保留。是否继续？"))
                return;
            if ((cmd == "screen" || cmd == "install" || cmd == "repair") && !service.Mode.Borderless &&
                (service.Mode.W >= service.ScreenWidth ||
                 service.Mode.H >= Screen.PrimaryScreen.WorkingArea.Height) &&
                !Agree("普通窗口加上标题栏会超过屏幕工作区，建议使用无边框模式。仍要选用普通窗口吗？"))
                return;
            active = service;
            busy = true;
            folder.Enabled = mode.Enabled = aa.Enabled = movie.Enabled = browse.Enabled = restore.Enabled =
                verify.Enabled = repair.Enabled = false;
            main.Text = "取消";
            main.Enabled = true;
            ShowProgress(0, "正在准备，请稍候…");
            string result = await Task.Run(() => service.Run(cmd));
            meter.Value = 100;
            pct.Text = "100%";
            message.ForeColor = Color.FromArgb(21, 106, 86);
            message.Text = result;
        } catch (OperationCanceledException e) {
            message.ForeColor = Muted;
            message.Text = e.Message;
            pct.Text = "";
            meter.Value = 0;
        } catch (Exception e) {
            message.ForeColor = Color.FromArgb(164, 53, 58);
            message.Text = "操作未完成。请检查提示信息后再试。";
            pct.Text = "";
            MessageBox.Show(this, e.Message, "补丁工具", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        } finally {
            if (busy) {
                busy = false;
                active = null;
                RefreshPath(false);
            }
        }
    }
}
}
