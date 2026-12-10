// AndroidTV_Installer — нативный GUI-инсталлятор «Мой ТВ бокс».
// WinForms (.NET Framework 4). Сборка: csc /codepage:65001 /target:winexe.
// Запускает deploy_new_box.py через python; умеет спаривать Wi-Fi ADB.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace AndroidTvInstaller
{
    static class Program
    {
        [STAThread]
        static void Main(string[] args)
        {
            bool selftest = false, dryRun = false, adbTest = false;
            foreach (string a in args)
            {
                if (a == "--selftest") selftest = true;
                if (a == "--dry-run") dryRun = true;
                if (a == "--adb-test") adbTest = true;
            }
            if (selftest) { SelfTest(); return; }
            if (adbTest) { AdbTest(); return; }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new InstallerForm(dryRun));
        }

        public static string AppDir { get { return AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar); } }

        static string FindOnPath(string exe)
        {
            string path = Environment.GetEnvironmentVariable("PATH") ?? "";
            foreach (string part in path.Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries))
            {
                try { string candidate = Path.Combine(part.Trim('"'), exe); if (File.Exists(candidate)) return candidate; }
                catch { }
            }
            return null;
        }

        public static string FindAdb()
        {
            string local = Path.Combine(AppDir, "platform-tools", "adb.exe");
            if (File.Exists(local)) return local;
            string onPath = FindOnPath("adb.exe");
            if (onPath != null) return onPath;
            string sdk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Android\Sdk\platform-tools\adb.exe");
            if (File.Exists(sdk)) return sdk;
            return "adb";
        }

        public static string FindPython()
        {
            string local = Path.Combine(AppDir, "python", "python.exe");
            if (File.Exists(local)) return local;
            string onPath = FindOnPath("python.exe");
            if (onPath != null) return onPath;
            string[] dirs = {
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\Python\Python313"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\Python\Python312"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\Python\Python311"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\Python\Python310"),
                @"C:\Python310", @"C:\Python311", @"C:\Python312", @"C:\Python313",
            };
            foreach (string dir in dirs)
            {
                string exe = Path.Combine(dir, "python.exe");
                if (File.Exists(exe)) return exe;
            }
            return null;
        }

        public static List<string> Devices(out string error)
        {
            error = null;
            string output;
            RunAdb("devices", 20, out output);
            List<string> list = ParseDevices(output);
            if (list.Count == 0)
            {
                string low = (output ?? "").ToLowerInvariant();
                if (low.Contains("adb.log") || low.Contains("permission denied") || low.Contains("cannot connect to daemon"))
                {
                    EnsureRestartBat();
                    string oBat; RunCmd("\"\"" + RestartBatPath + "\" \"" + FindAdb() + "\"\"", 40, out oBat);
                    string outRetry; RunAdb("devices", 20, out outRetry);
                    list = ParseDevices(outRetry);
                    if (list.Count > 0) return list;
                    output = outRetry;
                }
                if (low.Contains("adb.log") || low.Contains("permission denied"))
                {
                    string adbTmp = AdbTmpDir();
                    string adb = FindAdb();
                    string cmd = "set \"TEMP=" + adbTmp + "\" && set \"TMP=" + adbTmp + "\" && set \"ADB_TRACE=\" && \"" + adb + "\" devices";
                    string out2; RunCmd(cmd, 25, out out2);
                    output = out2;
                    list = ParseDevices(output);
                }
            }
            if (list.Count == 0 && !string.IsNullOrEmpty(output))
            {
                string low = output.ToLowerInvariant();
                if (low.Contains("cannot") || low.Contains("error") || low.Contains("permission")) error = output;
            }
            return list;
        }

        static List<string> ParseDevices(string output)
        {
            List<string> list = new List<string>();
            if (string.IsNullOrEmpty(output)) return list;
            foreach (string raw in output.Split('\n'))
            {
                string line = raw.Trim();
                if (line.Length == 0 || line.StartsWith("List of")) continue;
                string[] parts = line.Split('\t');
                if (parts.Length >= 2 && parts[1].Trim() == "device") list.Add(parts[0].Trim());
            }
            return list;
        }

        /// Запускает adb с аргументами, собирает stdout+stderr. Возвращает exit code (-1 — таймаут).
        public static int RunAdb(string arguments, int timeoutSeconds, out string output, bool noAdbTrace = true)
        {
            output = "";
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(FindAdb(), arguments);
                psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
                psi.UseShellExecute = false; psi.CreateNoWindow = true;
                psi.StandardOutputEncoding = Encoding.UTF8; psi.StandardErrorEncoding = Encoding.UTF8;
                // ADB_TRACE включает запись %TEMP%\adb.log; залоченный файл валит adb на Windows.
                if (noAdbTrace)
                {
                    try { psi.EnvironmentVariables.Remove("ADB_TRACE"); } catch { }
                    // Отдельный TEMP: залоченный %TEMP%\adb.log не мешает запуску демона.
                    try
                    {
                        string adbTmp = AdbTmpDir();
                        psi.EnvironmentVariables["TMP"] = adbTmp;
                        psi.EnvironmentVariables["TEMP"] = adbTmp;
                    }
                    catch { }
                }
                StringBuilder sb = new StringBuilder();
                using (Process p = Process.Start(psi))
                {
                    p.OutputDataReceived += delegate (object s, DataReceivedEventArgs e) { if (e.Data != null) { lock (sb) sb.AppendLine(e.Data); } };
                    p.ErrorDataReceived += delegate (object s, DataReceivedEventArgs e) { if (e.Data != null) { lock (sb) sb.AppendLine(e.Data); } };
                    p.BeginOutputReadLine(); p.BeginErrorReadLine();
                    bool exited = p.WaitForExit(timeoutSeconds * 1000);
                    if (!exited) { try { p.Kill(); } catch { } }
                    try { p.WaitForExit(3000); } catch { }
                    lock (sb) output = sb.ToString().Trim();
                    return exited ? p.ExitCode : -1;
                }
            }
            catch (Exception ex) { output = ex.Message; return -1; }
        }

        public static string AdbTmpDir()
        {
            string d = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MyTVBox", "adb-tmp");
            try { Directory.CreateDirectory(d); return d; } catch { }
            d = Path.Combine(Path.GetTempPath(), "MyTVBox", "adb-tmp");
            try { Directory.CreateDirectory(d); } catch { }
            return d;
        }

        public static string RestartBatPath { get { return Path.Combine(AppDir, "restart_adb.bat"); } }

        const string RestartBatBody =
            "@echo off\r\n" +
            "setlocal\r\n" +
            "set \"ADB=%~1\"\r\n" +
            "if \"%ADB%\"==\"\" set \"ADB=adb\"\r\n" +
            "taskkill /F /IM adb.exe /T >nul 2>&1\r\n" +
            "del /F /Q \"%TEMP%\\adb.log\" >nul 2>&1\r\n" +
            "\"%ADB%\" kill-server >nul 2>&1\r\n" +
            "\"%ADB%\" start-server\r\n" +
            "set \"RC=%ERRORLEVEL%\"\r\n" +
            "\"%ADB%\" devices\r\n" +
            "exit /b %RC%\r\n";

        public static void EnsureRestartBat()
        {
            try { File.WriteAllText(RestartBatPath, RestartBatBody, Encoding.ASCII); } catch { }
        }

        static int RunCmd(string arguments, int timeoutSeconds, out string output)
        {
            output = "";
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo("cmd.exe", "/c " + arguments);
                psi.UseShellExecute = false; psi.CreateNoWindow = true;
                psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
                psi.StandardOutputEncoding = Encoding.UTF8; psi.StandardErrorEncoding = Encoding.UTF8;
                StringBuilder sb = new StringBuilder();
                using (Process p = Process.Start(psi))
                {
                    p.OutputDataReceived += delegate (object o, DataReceivedEventArgs e) { if (e.Data != null) { lock (sb) sb.AppendLine(e.Data); } };
                    p.ErrorDataReceived += delegate (object o, DataReceivedEventArgs e) { if (e.Data != null) { lock (sb) sb.AppendLine(e.Data); } };
                    p.BeginOutputReadLine(); p.BeginErrorReadLine();
                    bool exited = p.WaitForExit(timeoutSeconds * 1000);
                    if (!exited) { try { p.Kill(); } catch { } }
                    try { p.WaitForExit(3000); } catch { }
                    lock (sb) output = sb.ToString().Trim();
                    return exited ? p.ExitCode : -1;
                }
            }
            catch (Exception ex) { output = ex.Message; return -1; }
        }

        // Жёсткий перезапуск: taskkill adb.exe -> удалить adb.log -> kill/start через cmd с set TEMP/TMP.
        // Самый надёжный путь: отдельный .bat, как ручной запуск в PowerShell.
        public static bool RestartAdbCore(out string output)
        {
            output = "";
            EnsureRestartBat();
            string adb = FindAdb();
            // cmd /c снимает первую и последнюю кавычку: нужен двойной слой.
            string args = "\"\"" + RestartBatPath + "\" \"" + adb + "\"\"";
            StringBuilder all = new StringBuilder();
            int rc = -1;
            for (int attempt = 1; attempt <= 2; attempt++)
            {
                string o; rc = RunCmd(args, 60, out o);
                all.AppendLine("attempt " + attempt + ": bat_rc=" + rc);
                all.AppendLine(o);
                if (rc == 0) break;
                Thread.Sleep(700);
            }
            if (rc != 0)
            {
                // Если bat не смог (лок не снимается) — уводим TEMP в свою папку.
                string oFallback; int rcFallback = RunAdb("start-server", 30, out oFallback);
                all.AppendLine("fallback: private TEMP start_rc=" + rcFallback);
                all.AppendLine(oFallback);
                if (rcFallback == 0) rc = 0;
            }
            output = all.ToString().Trim();
            return rc == 0;
        }

        static void AdbTest()
        {
            string output; bool ok = RestartAdbCore(out output);
            string ads; RunAdb("devices", 20, out ads);
            try { Console.OutputEncoding = Encoding.UTF8; } catch { }
            Console.WriteLine("ok=" + ok);
            Console.WriteLine("out=" + output.Replace("\r", " ").Replace("\n", " | "));
            Console.WriteLine("devices=" + ads.Replace("\r", " ").Replace("\n", " | "));
            Environment.Exit(ok ? 0 : 1);
        }

        static void SelfTest()
        {
            string err; List<string> devs = Devices(out err);
            string adb = FindAdb(); string py = FindPython();
            string root = AppDir.Replace("\\", "\\\\");
            StringBuilder sb = new StringBuilder();
            sb.Append("{\"ok\":").Append(py != null && devs.Count > 0 ? "true" : "false");
            sb.Append(",\"root\":\"").Append(root).Append("\"");
            sb.Append(",\"adb\":\"").Append(adb.Replace("\\", "\\\\")).Append("\"");
            sb.Append(",\"python\":").Append(py == null ? "null" : "\"" + py.Replace("\\", "\\\\") + "\"");
            sb.Append(",\"devices\":[");
            for (int i = 0; i < devs.Count; i++) { if (i > 0) sb.Append(","); sb.Append("\"").Append(devs[i]).Append("\""); }
            sb.Append("]");
            if (err != null) sb.Append(",\"error\":\"").Append(err.Replace("\\", "\\\\").Replace("\n", " ").Replace("\"", "'")).Append("\"");
            sb.Append("}");
            try { Console.OutputEncoding = Encoding.UTF8; Console.WriteLine(sb.ToString()); } catch { }
            try { File.WriteAllText(Path.Combine(AppDir, "selftest_result.json"), sb.ToString(), Encoding.UTF8); } catch { }
            Environment.Exit(py != null && devs.Count > 0 ? 0 : 1);
        }
    }

    /// Кружок-индикатор для блока «Подключение».
    class Dot : Control
    {
        public Color Fill = Color.Gray;
        public Dot()
        {
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint |
                     ControlStyles.OptimizedDoubleBuffer | ControlStyles.SupportsTransparentBackColor, true);
            Size = new Size(18, 18); BackColor = Color.Transparent;
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            using (SolidBrush b = new SolidBrush(Fill)) e.Graphics.FillEllipse(b, 2, 2, 14, 14);
            using (Pen p = new Pen(Color.FromArgb(70, 70, 70))) e.Graphics.DrawEllipse(p, 2, 2, 14, 14);
        }
    }

    class InstallerForm : Form
    {
        static readonly Color Bg = Color.FromArgb(21, 21, 21);
        static readonly Color CardBg = Color.FromArgb(32, 32, 32);
        static readonly Color Accent = Color.FromArgb(196, 43, 28);
        static readonly Color Fg = Color.FromArgb(232, 232, 232);
        static readonly Color Dim = Color.FromArgb(150, 150, 150);
        static readonly Color Green = Color.FromArgb(46, 160, 67);
        static readonly Color Red = Color.FromArgb(192, 57, 43);

        readonly bool dryRun;
        ComboBox devices;
        Label deviceInfo;
        RichTextBox log;
        ProgressBar progress;
        Button install;
        Process running;

        // «Подключение»
        Dot usbDot, wifiDot;
        Label usbText, wifiText;
        TextBox ipBox, portBox, codeBox;
        Button pairButton;
        bool pairing;
        Button restartAdb;
        bool restartingAdb;

        // фон-опрос adb devices
        System.Windows.Forms.Timer poll;
        bool pollBusy;
        string lastSerialInfo = "";

        public InstallerForm(bool dryRun)
        {
            this.dryRun = dryRun;
            Text = "AndroidTV Installer — Мой ТВ бокс";
            ClientSize = new Size(900, 720);
            MinimumSize = new Size(840, 660);
            BackColor = Bg; ForeColor = Fg;
            Font = new Font("Segoe UI", 9.5f);
            StartPosition = FormStartPosition.CenterScreen;
            BuildUi();
            Shown += delegate { PollConnections(); };
            poll = new System.Windows.Forms.Timer();
            poll.Interval = 3000;
            poll.Tick += delegate { PollConnections(); };
            poll.Start();
        }

        void BuildUi()
        {
            Label title = new Label();
            title.Text = "МОЙ ТВ БОКС";
            title.Font = new Font("Segoe UI Semibold", 20f, FontStyle.Bold);
            title.ForeColor = Accent; title.AutoSize = true; title.Location = new Point(24, 12);

            Label subtitle = new Label();
            subtitle.Text = "AndroidTV Installer · подключение приставки (USB или Wi-Fi ADB) и установка системы";
            subtitle.ForeColor = Dim; subtitle.AutoSize = true; subtitle.Location = new Point(27, 54);

            // ---------- Блок «Подключение» ----------
            Panel conn = Card(24, 84, 852, 152, "ПОДКЛЮЧЕНИЕ");

            usbDot = new Dot(); usbDot.Location = new Point(16, 40); usbDot.Fill = Red;
            wifiDot = new Dot(); wifiDot.Location = new Point(150, 40); wifiDot.Fill = Red;
            conn.Controls.Add(usbDot); conn.Controls.Add(wifiDot);

            usbText = new Label();
            usbText.Text = "USB: нет"; usbText.ForeColor = Fg; usbText.AutoSize = true;
            usbText.Location = new Point(40, 41); usbText.Font = new Font("Segoe UI Semibold", 9.5f);
            conn.Controls.Add(usbText);

            wifiText = new Label();
            wifiText.Text = "Wi-Fi ADB: нет"; wifiText.ForeColor = Fg; wifiText.AutoSize = true;
            wifiText.Location = new Point(174, 41); wifiText.Font = new Font("Segoe UI Semibold", 9.5f);
            conn.Controls.Add(wifiText);

            Label hint = new Label();
            hint.Text = "ADB по Wi-Fi: включите «Отладку по сети» и спарьте приставку.";
            hint.ForeColor = Dim; hint.AutoSize = true; hint.Location = new Point(340, 43);
            conn.Controls.Add(hint);

            Label ipLbl = FieldLabel("IP-адрес"); ipLbl.Location = new Point(16, 78);
            ipBox = Field(); ipBox.Location = new Point(16, 96); ipBox.Width = 190;
            ipBox.Text = "192.168.1.";

            Label portLbl = FieldLabel("Порт спаривания"); portLbl.Location = new Point(220, 78);
            portBox = Field(); portBox.Location = new Point(220, 96); portBox.Width = 90;

            Label codeLbl = FieldLabel("Код спаривания"); codeLbl.Location = new Point(324, 78);
            codeBox = Field(); codeBox.Location = new Point(324, 96); codeBox.Width = 110;

            pairButton = MakeButton("Спарить и подключиться", true);
            pairButton.Location = new Point(452, 94); pairButton.Size = new Size(300, 32);
            pairButton.Click += delegate { PairAndConnect(); };

            conn.Controls.Add(ipLbl); conn.Controls.Add(ipBox);
            conn.Controls.Add(portLbl); conn.Controls.Add(portBox);
            conn.Controls.Add(codeLbl); conn.Controls.Add(codeBox);
            conn.Controls.Add(pairButton);
            codeBox.KeyDown += delegate (object s, KeyEventArgs e) { if (e.KeyCode == Keys.Enter) { e.SuppressKeyPress = true; PairAndConnect(); } };

            // ---------- Список устройств ----------
            Panel devCard = Card(24, 248, 852, 64, "");
            devices = new ComboBox();
            devices.DropDownStyle = ComboBoxStyle.DropDownList;
            devices.BackColor = CardBg; devices.ForeColor = Fg; devices.FlatStyle = FlatStyle.Flat;
            devices.Font = new Font("Segoe UI", 10f);
            devices.Location = new Point(14, 18); devices.Width = 300;

            Button refresh = MakeButton("Обновить устройства", false);
            refresh.Location = new Point(316, 15); refresh.Size = new Size(150, 30);
            refresh.Click += delegate { PollConnections(); };

            restartAdb = MakeButton("Перезапустить ADB", false);
            restartAdb.Location = new Point(474, 15); restartAdb.Size = new Size(180, 30);
            restartAdb.Click += delegate { RestartAdb(); };

            deviceInfo = new Label();
            deviceInfo.Text = "поиск устройств…"; deviceInfo.ForeColor = Dim; deviceInfo.AutoSize = true;
            deviceInfo.Location = new Point(664, 24);

            devCard.Controls.Add(devices); devCard.Controls.Add(refresh); devCard.Controls.Add(restartAdb); devCard.Controls.Add(deviceInfo);

            // ---------- Лог ----------
            log = new RichTextBox();
            log.BackColor = Color.FromArgb(14, 14, 14); log.ForeColor = Color.FromArgb(200, 214, 200);
            log.BorderStyle = BorderStyle.None; log.ReadOnly = true;
            log.Font = new Font("Consolas", 9f);
            log.Location = new Point(24, 328); log.Size = new Size(852, 302);
            log.Anchor = AnchorStyles.Top | AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            log.DetectUrls = false;

            progress = new ProgressBar();
            progress.Style = ProgressBarStyle.Marquee; progress.Visible = false;
            progress.Location = new Point(24, 646); progress.Size = new Size(852, 6);
            progress.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;

            install = MakeButton("Установить систему", true);
            install.Location = new Point(24, 662); install.Size = new Size(240, 40);
            install.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
            install.Click += delegate { Install(); };

            Controls.Add(title); Controls.Add(subtitle);
            Controls.Add(conn); Controls.Add(devCard);
            Controls.Add(log); Controls.Add(progress); Controls.Add(install);
        }

        Panel Card(int x, int y, int w, int h, string caption)
        {
            Panel card = new Panel();
            card.BackColor = CardBg;
            card.Location = new Point(x, y); card.Size = new Size(w, h);
            card.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            Panel self = card;
            card.Paint += delegate (object s, PaintEventArgs e)
            {
                using (Pen p = new Pen(Color.FromArgb(50, 50, 50))) e.Graphics.DrawRectangle(p, 0, 0, self.Width - 1, self.Height - 1);
            };
            if (caption != "")
            {
                Label c = new Label();
                c.Text = caption; c.ForeColor = Dim; c.AutoSize = true;
                c.Font = new Font("Segoe UI Semibold", 8f, FontStyle.Bold);
                c.Location = new Point(14, 10);
                card.Controls.Add(c);
            }
            return card;
        }

        static Label FieldLabel(string text)
        {
            Label l = new Label();
            l.Text = text; l.ForeColor = Dim; l.AutoSize = true;
            l.Font = new Font("Segoe UI", 8.5f);
            return l;
        }

        static TextBox Field()
        {
            TextBox t = new TextBox();
            t.BackColor = Color.FromArgb(24, 24, 24); t.ForeColor = Fg;
            t.BorderStyle = BorderStyle.FixedSingle;
            t.Font = new Font("Consolas", 10f);
            t.Height = 28;
            return t;
        }

        static Button MakeButton(string text, bool primary)
        {
            Button b = new Button();
            b.Text = text; b.FlatStyle = FlatStyle.Flat;
            b.BackColor = primary ? Accent : Color.FromArgb(45, 45, 45);
            b.ForeColor = Color.White; b.Font = new Font("Segoe UI Semibold", 9.5f);
            b.FlatAppearance.BorderSize = 0;
            b.Cursor = Cursors.Hand;
            return b;
        }

        static string Short(string s, int max)
        {
            s = s.Replace("\r", " ").Replace("\n", " ").Trim();
            return s.Length <= max ? s : s.Substring(0, max) + "…";
        }

        // ---------- опрос adb devices раз в 3 секунды ----------
        void PollConnections()
        {
            if (pollBusy) return;
            pollBusy = true;
            ThreadPool.QueueUserWorkItem(delegate
            {
                string err = null;
                List<string> list = null;
                bool usb = false, wifi = false;
                try
                {
                    list = Program.Devices(out err);
                    foreach (string s in list)
                    {
                        if (s.IndexOf(':') >= 0) wifi = true; else usb = true;
                    }
                }
                catch (Exception ex) { err = ex.Message; }
                try
                {
                    Invoke((MethodInvoker)delegate
                    {
                        pollBusy = false;
                        ApplyConnections(list, usb, wifi, err);
                    });
                }
                catch { pollBusy = false; }
            });
        }

        void ApplyConnections(List<string> list, bool usb, bool wifi, string err)
        {
            if (list == null) list = new List<string>();
            usbDot.Fill = usb ? Green : Red; usbDot.Invalidate();
            wifiDot.Fill = wifi ? Green : Red; wifiDot.Invalidate();
            usbText.Text = "USB: " + (usb ? "найден" : "нет");
            usbText.ForeColor = usb ? Green : Fg;
            wifiText.Text = "Wi-Fi ADB: " + (wifi ? "подключён" : "нет");
            wifiText.ForeColor = wifi ? Green : Fg;

            string sel = devices.SelectedItem as string;
            string sig = string.Join("|", list.ToArray());
            if (sig != lastSerialInfo)
            {
                lastSerialInfo = sig;
                devices.Items.Clear();
                foreach (string s in list) devices.Items.Add(s);
            }
            if (sel != null && list.Contains(sel)) devices.SelectedItem = sel;
            else if (list.Count > 0) devices.SelectedIndex = 0;

            if (list.Count == 0)
                deviceInfo.Text = err != null ? "adb: " + Short(err, 48) : "устройства не найдены";
            else
                deviceInfo.Text = "найдено: " + list.Count;
        }

        // ---------- Wi-Fi ADB: спаривание и подключение ----------
        void RestartAdb()
        {
            if (restartingAdb) return;
            restartingAdb = true; restartAdb.Enabled = false;
            string adbLog = Path.Combine(Path.GetTempPath(), "adb.log");
            try { File.Delete(adbLog); } catch { }
            Append("▶ adb kill-server / start-server (ADB_TRACE off)", true);
            Thread t = new Thread(delegate ()
            {
                string o2; bool ok = Program.RestartAdbCore(out o2);
                AppendUi(ok ? "✓ ADB перезапущен" : "✗ ADB: " + Short(o2, 140), !ok);
                try
                {
                    Invoke((MethodInvoker)delegate
                    {
                        restartingAdb = false; restartAdb.Enabled = true;
                        PollConnections();
                    });
                }
                catch { restartingAdb = false; }
            });
            t.IsBackground = true; t.Start();
        }

        void PairAndConnect()
        {
            if (pairing) return;
            string ip = ipBox.Text.Trim();
            string port = portBox.Text.Trim();
            string code = codeBox.Text.Trim();
            if (ip.Length == 0 || port.Length == 0 || code.Length == 0)
            {
                Append("Заполните IP, порт спаривания и код.", true);
                return;
            }
            pairing = true; pairButton.Enabled = false;
            Append("▶ adb pair " + ip + ":" + port, true);
            Thread t = new Thread(delegate ()
            {
                string out1;
                int rc = Program.RunAdb("pair \"" + ip + ":" + port + "\" \"" + code + "\"", 25, out out1);
                AppendUi(rc == 0 ? "✓ pair: " + out1 : "✗ pair: " + out1, rc != 0);

                bool connected = false;
                string[] targets = new string[] { ip + ":" + port, ip + ":5555" };
                foreach (string target in targets)
                {
                    string out2;
                    int rc2 = Program.RunAdb("connect \"" + target + "\"", 15, out out2);
                    bool ok = out2.IndexOf("connected", StringComparison.OrdinalIgnoreCase) >= 0;
                    AppendUi((ok ? "✓ connect " : "✗ connect ") + target + " → " + out2, !ok && rc2 != 0);
                    if (ok) { connected = true; break; }
                }

                try
                {
                    Invoke((MethodInvoker)delegate
                    {
                        pairing = false; pairButton.Enabled = true;
                        if (connected) { Append("✓ устройство доступно по Wi-Fi ADB", false); PollConnections(); }
                        else Append("Не удалось подключиться. Проверьте «Отладку по сети» и повторите pairing.", true);
                    });
                }
                catch { pairing = false; }
            });
            t.IsBackground = true; t.Start();
        }

        // ---------- установка ----------
        void Install()
        {
            if (running != null) return;
            if (devices.SelectedItem == null) { Append("Сначала выберите устройство (USB или Wi-Fi).", true); return; }
            string serial = devices.SelectedItem.ToString();
            string python = Program.FindPython();
            if (python == null)
            {
                Append("Python не найден. Положите python в папку python\\ рядом с EXE или установите Python 3.", true);
                return;
            }
            string script = Path.Combine(Program.AppDir, "deploy_new_box.py");
            if (!File.Exists(script)) { Append("deploy_new_box.py не найден рядом с EXE.", true); return; }

            StringBuilder args = new StringBuilder();
            args.Append("-u \"").Append(script).Append("\" --serial ").Append(serial);
            string apks = Path.Combine(Program.AppDir, "apks");
            string walls = Path.Combine(Program.AppDir, "wallpapers");
            if (Directory.Exists(apks)) args.Append(" --apks \"").Append(apks).Append("\"");
            if (Directory.Exists(walls)) args.Append(" --wallpapers \"").Append(walls).Append("\"");
            if (dryRun) args.Append(" --dry-run");

            Append("▶ Установка на " + serial + (dryRun ? " (dry-run)" : ""), true);
            install.Enabled = false; pairButton.Enabled = false; progress.Visible = true;
            Thread t = new Thread(delegate () { RunDeploy(python, args.ToString()); });
            t.IsBackground = true; t.Start();
        }

        void RunDeploy(string python, string args)
        {
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(python, args);
                psi.WorkingDirectory = Program.AppDir;
                psi.UseShellExecute = false; psi.CreateNoWindow = true;
                psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
                psi.StandardOutputEncoding = Encoding.UTF8; psi.StandardErrorEncoding = Encoding.UTF8;
                psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                psi.EnvironmentVariables["PYTHONUTF8"] = "1";
                Process p = new Process();
                p.StartInfo = psi;
                p.OutputDataReceived += delegate (object s, DataReceivedEventArgs e) { if (e.Data != null) AppendUi(e.Data, false); };
                p.ErrorDataReceived += delegate (object s, DataReceivedEventArgs e) { if (e.Data != null) AppendUi(e.Data, true); };
                running = p;
                p.Start();
                p.BeginOutputReadLine(); p.BeginErrorReadLine();
                p.WaitForExit();
                int code = p.ExitCode;
                AppendUi(code == 0 ? "✓ Готово. Устройство подготовлено." : "✗ Скрипт завершился с кодом " + code, code != 0);
            }
            catch (Exception ex)
            {
                AppendUi("✗ Ошибка запуска: " + ex.Message, true);
            }
            finally
            {
                running = null;
                try
                {
                    Invoke((MethodInvoker)delegate
                    {
                        install.Enabled = true; pairButton.Enabled = true; progress.Visible = false;
                    });
                }
                catch { }
            }
        }

        void Append(string text, bool bad) { AppendUi(text, bad); }

        void AppendUi(string text, bool bad)
        {
            if (InvokeRequired) { try { Invoke((MethodInvoker)delegate { AppendUi(text, bad); }); } catch { } return; }
            if (log.TextLength > 400000) log.Clear();
            log.SelectionStart = log.TextLength;
            log.SelectionLength = 0;
            log.SelectionColor = bad ? Color.FromArgb(235, 130, 100) : Color.FromArgb(200, 214, 200);
            log.AppendText(text + "\n");
            log.SelectionStart = log.TextLength;
            log.ScrollToCaret();
        }
    }
}
