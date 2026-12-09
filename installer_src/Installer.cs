// AndroidTV_Installer — нативный GUI-инсталлятор «Мой ТВ бокс».
// Собран csc.exe (WinForms, .NET Framework 4). Запускает deploy_new_box.py через python.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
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
            bool selftest = false, dryRun = false;
            foreach (string a in args)
            {
                if (a == "--selftest") selftest = true;
                if (a == "--dry-run") dryRun = true;
            }
            if (selftest) { SelfTest(); return; }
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
            List<string> list = new List<string>();
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(FindAdb(), "devices");
                psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
                psi.UseShellExecute = false; psi.CreateNoWindow = true;
                psi.StandardOutputEncoding = Encoding.UTF8;
                using (Process p = Process.Start(psi))
                {
                    StringBuilder output = new StringBuilder();
                    DateTime deadline = DateTime.Now.AddSeconds(20);
                    while (DateTime.Now < deadline && !p.HasExited)
                    {
                        string line = p.StandardOutput.ReadLine();
                        if (line == null) break;
                        output.AppendLine(line);
                    }
                    if (!p.HasExited) { try { p.Kill(); } catch { } }
                    p.WaitForExit(3000);
                    error = p.StandardError.ReadToEnd();
                    foreach (string raw in output.ToString().Split('\n'))
                    {
                        string line = raw.Trim();
                        if (line.Length == 0 || line.StartsWith("List of")) continue;
                        string[] parts = line.Split('\t');
                        if (parts.Length >= 2 && parts[1].Trim() == "device") list.Add(parts[0].Trim());
                    }
                }
            }
            catch (Exception ex) { error = ex.Message; }
            return list;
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

    class InstallerForm : Form
    {
        static readonly Color Bg = Color.FromArgb(21, 21, 21);
        static readonly Color Panel = Color.FromArgb(32, 32, 32);
        static readonly Color Accent = Color.FromArgb(196, 43, 28);
        static readonly Color Fg = Color.FromArgb(232, 232, 232);
        static readonly Color Dim = Color.FromArgb(150, 150, 150);

        readonly bool dryRun;
        ComboBox devices;
        Label deviceInfo;
        RichTextBox log;
        ProgressBar progress;
        Button install;
        Process running;

        public InstallerForm(bool dryRun)
        {
            this.dryRun = dryRun;
            Text = "AndroidTV Installer — Мой ТВ бокс";
            ClientSize = new Size(760, 560);
            MinimumSize = new Size(680, 500);
            BackColor = Bg; ForeColor = Fg;
            Font = new Font("Segoe UI", 9.5f);
            StartPosition = FormStartPosition.CenterScreen;
            BuildUi();
            Shown += delegate { RefreshDevices(); };
        }

        void BuildUi()
        {
            Label title = new Label();
            title.Text = "МОЙ ТВ БОКС";
            title.Font = new Font("Segoe UI Semibold", 20f, FontStyle.Bold);
            title.ForeColor = Accent; title.AutoSize = true; title.Location = new Point(24, 16);

            Label subtitle = new Label();
            subtitle.Text = "AndroidTV Installer · подготовка приставки к работе (лаунчер, скрипт, обои, браузер)";
            subtitle.ForeColor = Dim; subtitle.AutoSize = true; subtitle.Location = new Point(27, 58);

            Panel card = new Panel();
            card.BackColor = Panel; card.Location = new Point(24, 88); card.Size = new Size(712, 64);
            card.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;

            devices = new ComboBox();
            devices.DropDownStyle = ComboBoxStyle.DropDownList;
            devices.BackColor = Panel; devices.ForeColor = Fg; devices.FlatStyle = FlatStyle.Flat;
            devices.Font = new Font("Segoe UI", 10f);
            devices.Location = new Point(14, 18); devices.Width = 300;

            Button refresh = MakeButton("Обновить устройства", false);
            refresh.Location = new Point(326, 15); refresh.Width = 180;
            refresh.Click += delegate { RefreshDevices(); };

            deviceInfo = new Label();
            deviceInfo.Text = "поиск устройств…"; deviceInfo.ForeColor = Dim; deviceInfo.AutoSize = true;
            deviceInfo.Location = new Point(520, 22);

            card.Controls.Add(devices); card.Controls.Add(refresh); card.Controls.Add(deviceInfo);

            log = new RichTextBox();
            log.BackColor = Color.FromArgb(14, 14, 14); log.ForeColor = Color.FromArgb(200, 214, 200);
            log.BorderStyle = BorderStyle.None; log.ReadOnly = true;
            log.Font = new Font("Consolas", 9f);
            log.Location = new Point(24, 168); log.Size = new Size(712, 310);
            log.Anchor = AnchorStyles.Top | AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            log.DetectUrls = false;

            progress = new ProgressBar();
            progress.Style = ProgressBarStyle.Marquee; progress.Visible = false;
            progress.Location = new Point(24, 490); progress.Size = new Size(712, 6);
            progress.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;

            install = MakeButton("Установить систему", true);
            install.Location = new Point(24, 506); install.Size = new Size(220, 40);
            install.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
            install.Click += delegate { Install(); };

            Controls.Add(title); Controls.Add(subtitle); Controls.Add(card);
            Controls.Add(log); Controls.Add(progress); Controls.Add(install);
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

        void RefreshDevices()
        {
            deviceInfo.Text = "поиск устройств…";
            devices.Items.Clear();
            string err;
            List<string> list = Program.Devices(out err);
            if (list.Count == 0)
            {
                deviceInfo.Text = err != null ? "adb: " + Short(err, 40) : "устройства не найдены";
                Append("Устройства не найдены. Подключите приставку по ADB и нажмите «Обновить устройства».", true);
            }
            else
            {
                foreach (string d in list) devices.Items.Add(d);
                devices.SelectedIndex = 0;
                deviceInfo.Text = "найдено: " + list.Count;
            }
        }

        static string Short(string s, int max)
        {
            s = s.Replace("\r", " ").Replace("\n", " ").Trim();
            return s.Length <= max ? s : s.Substring(0, max) + "…";
        }

        void Install()
        {
            if (running != null) return;
            if (devices.SelectedItem == null) { Append("Сначала выберите устройство.", true); return; }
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
            install.Enabled = false; progress.Visible = true;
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
                AppendUi(code == 0 ? "✔ Готово. Устройство подготовлено." : "✖ Скрипт завершился с кодом " + code, code != 0);
            }
            catch (Exception ex)
            {
                AppendUi("Ошибка запуска: " + ex.Message, true);
            }
            finally
            {
                running = null;
                try { BeginInvoke((Action)delegate { install.Enabled = true; progress.Visible = false; }); } catch { }
            }
        }

        void AppendUi(string text, bool error)
        {
            try { BeginInvoke((Action)delegate { Append(text, error); }); } catch { }
        }

        void Append(string text, bool error)
        {
            log.SelectionStart = log.TextLength;
            log.SelectionLength = 0;
            log.SelectionColor = error ? Color.FromArgb(255, 120, 110) : Color.FromArgb(200, 214, 200);
            log.AppendText(text + Environment.NewLine);
            log.ScrollToCaret();
        }
    }
}
