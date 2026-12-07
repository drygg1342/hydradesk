// HydraTray.cs — Native Windows System Tray Applet (.NET Framework 4.8)
// Compiles with: csc.exe /target:winexe /optimize+ /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.Web.Extensions.dll HydraTray.cs

using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace HydraDesk.Native
{
    internal sealed class DaemonEndpoint
    {
        public string Host = "127.0.0.1";
        public int Port = 47821;
        public string Token = "";
        public string BaseUrl { get { return "http://" + Host + ":" + Port; } }
    }

    internal sealed class HydraTrayContext : ApplicationContext
    {
        [DllImport("user32.dll", CharSet = CharSet.Auto)]
        private static extern bool DestroyIcon(IntPtr handle);

        private readonly NotifyIcon _trayIcon;
        private readonly ContextMenuStrip _menu;
        private readonly Timer _pollTimer;
        private readonly JavaScriptSerializer _json = new JavaScriptSerializer();
        private readonly string _customDataDir;

        private string _lang = "ru";
        private bool _hydraEnabled = true;
        private bool _workplacesRunning = false;
        private bool _requiresReboot = false;
        private bool _secondaryLocked = false;
        private int _seatCount = 2;
        private Icon _currentIcon;

        public HydraTrayContext(string customDataDir)
        {
            _customDataDir = customDataDir;
            _menu = new ContextMenuStrip();
            _currentIcon = RenderHydraIcon(true, false, false);

            _trayIcon = new NotifyIcon
            {
                Icon = _currentIcon,
                Text = "HydraDesk Control",
                Visible = true,
                ContextMenuStrip = _menu
            };
            _trayIcon.DoubleClick += delegate { LaunchControlGui(); };

            RebuildMenu();
            PollStatusSafe();

            _pollTimer = new Timer { Interval = 5000 };
            _pollTimer.Tick += delegate { PollStatusSafe(); };
            _pollTimer.Start();
        }

        private bool IsRu { get { return string.Equals(_lang, "ru", StringComparison.OrdinalIgnoreCase); } }

        private string L(string ru, string en)
        {
            return IsRu ? ru : en;
        }

        private DaemonEndpoint DiscoverDaemon()
        {
            var ep = new DaemonEndpoint();
            var candidates = new List<string>();
            if (!string.IsNullOrEmpty(_customDataDir))
            {
                candidates.Add(Path.Combine(_customDataDir, "runtime.json"));
            }
            string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string progData = Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData);
            candidates.Add(Path.Combine(localApp, "HydraDesk", "runtime.json"));
            candidates.Add(Path.Combine(progData, "HydraDesk", "runtime.json"));

            foreach (string path in candidates)
            {
                try
                {
                    if (!File.Exists(path)) continue;
                    string raw = File.ReadAllText(path, Encoding.UTF8);
                    var dict = _json.Deserialize<Dictionary<string, object>>(raw);
                    if (dict == null) continue;
                    if (dict.ContainsKey("host") && dict["host"] != null)
                        ep.Host = Convert.ToString(dict["host"]);
                    if (dict.ContainsKey("port") && dict["port"] != null)
                        ep.Port = Convert.ToInt32(dict["port"]);

                    string tokenFile = dict.ContainsKey("token_file") && dict["token_file"] != null
                        ? Convert.ToString(dict["token_file"])
                        : Path.Combine(Path.GetDirectoryName(path) ?? "", "auth.token");
                    if (File.Exists(tokenFile))
                    {
                        ep.Token = File.ReadAllText(tokenFile, Encoding.UTF8).Trim();
                    }
                    return ep;
                }
                catch
                {
                    // try next candidate
                }
            }
            return ep;
        }

        private Dictionary<string, object> ApiCall(string method, string path, object body)
        {
            DaemonEndpoint ep = DiscoverDaemon();
            var req = (HttpWebRequest)WebRequest.Create(ep.BaseUrl + path);
            req.Method = method;
            req.Timeout = 4000;
            req.ReadWriteTimeout = 4000;
            req.ContentType = "application/json";
            if (!string.IsNullOrEmpty(ep.Token))
            {
                req.Headers["Authorization"] = "Bearer " + ep.Token;
            }
            if (body != null && (method == "POST" || method == "PUT" || method == "PATCH"))
            {
                byte[] bytes = Encoding.UTF8.GetBytes(_json.Serialize(body));
                req.ContentLength = bytes.Length;
                using (Stream s = req.GetRequestStream())
                {
                    s.Write(bytes, 0, bytes.Length);
                }
            }
            using (var resp = (HttpWebResponse)req.GetResponse())
            using (var reader = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
            {
                string txt = reader.ReadToEnd();
                return _json.Deserialize<Dictionary<string, object>>(txt);
            }
        }

        private void PollStatusSafe()
        {
            try
            {
                var resp = ApiCall("GET", "/api/v1/status", null);
                if (resp != null && resp.ContainsKey("data") && resp["data"] is Dictionary<string, object>)
                {
                    var d = (Dictionary<string, object>)resp["data"];
                    bool nextEnabled = d.ContainsKey("hydra_enabled") && Convert.ToBoolean(d["hydra_enabled"]);
                    bool nextRunning = d.ContainsKey("workplaces_running") && Convert.ToBoolean(d["workplaces_running"]);
                    bool nextReboot = d.ContainsKey("requires_reboot") && Convert.ToBoolean(d["requires_reboot"]);
                    int nextSeats = d.ContainsKey("seat_count") ? Math.Max(2, Math.Min(12, Convert.ToInt32(d["seat_count"]))) : 2;

                    bool changed = nextEnabled != _hydraEnabled || nextRunning != _workplacesRunning ||
                                   nextReboot != _requiresReboot || nextSeats != _seatCount;
                    _hydraEnabled = nextEnabled;
                    _workplacesRunning = nextRunning;
                    _requiresReboot = nextReboot;
                    _seatCount = nextSeats;

                    if (changed)
                    {
                        UpdateTrayVisuals();
                        RebuildMenu();
                    }
                }
            }
            catch
            {
                // Daemon may be starting or stopped
            }
        }

        private void UpdateTrayVisuals()
        {
            Icon nextIcon = RenderHydraIcon(_hydraEnabled, _workplacesRunning, _requiresReboot);
            Icon oldIcon = _currentIcon;
            _currentIcon = nextIcon;
            _trayIcon.Icon = nextIcon;
            if (oldIcon != null)
            {
                IntPtr h = oldIcon.Handle;
                oldIcon.Dispose();
                DestroyIcon(h);
            }

            string state = !_hydraEnabled
                ? L("Выключен", "Disabled")
                : (_workplacesRunning ? L("Места запущены", "Workplaces Running") : L("Включён", "Enabled"));
            string tip = "HydraDesk Control — " + state;
            _trayIcon.Text = tip.Length > 63 ? tip.Substring(0, 63) : tip;
        }

        private static Icon RenderHydraIcon(bool enabled, bool running, bool warning)
        {
            using (var bmp = new Bitmap(32, 32))
            using (var g = Graphics.FromImage(bmp))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.Clear(Color.Transparent);

                // Clean dark slate rounded tile background
                using (var bgBrush = new SolidBrush(Color.FromArgb(245, 15, 23, 42)))
                using (var borderPen = new Pen(Color.FromArgb(220, 51, 65, 85), 1.2f))
                {
                    g.FillRectangle(bgBrush, 1, 1, 29, 29);
                    g.DrawRectangle(borderPen, 1, 1, 29, 29);
                }

                // HydraDesk multi-head crest (cyan/emerald/violet when enabled, slate when disabled)
                Color stemColor = enabled ? Color.FromArgb(2, 132, 199) : Color.FromArgb(148, 163, 184);
                Color headTop = enabled ? Color.FromArgb(6, 182, 212) : Color.FromArgb(148, 163, 184);
                Color headLeft = enabled ? Color.FromArgb(16, 185, 129) : Color.FromArgb(148, 163, 184);
                Color headRight = enabled ? Color.FromArgb(139, 92, 246) : Color.FromArgb(148, 163, 184);
                using (var stemPen = new Pen(stemColor, 2.2f))
                {
                    g.DrawLine(stemPen, 15, 24, 15, 14);
                    g.DrawLine(stemPen, 15, 14, 7, 9);
                    g.DrawLine(stemPen, 15, 14, 23, 9);
                    g.DrawLine(stemPen, 15, 14, 15, 6);
                }
                using (var bTop = new SolidBrush(headTop))
                using (var bLeft = new SolidBrush(headLeft))
                using (var bRight = new SolidBrush(headRight))
                using (var bBase = new SolidBrush(stemColor))
                {
                    g.FillEllipse(bTop, 12, 3, 6, 6);
                    g.FillEllipse(bLeft, 4, 6, 6, 6);
                    g.FillEllipse(bRight, 20, 6, 6, 6);
                    g.FillRectangle(bBase, 11, 22, 8, 4);
                }

                // Status LED dot in bottom-right corner
                Color dotColor = warning
                    ? Color.FromArgb(239, 68, 68)
                    : !enabled
                        ? Color.FromArgb(156, 163, 175)
                        : running
                            ? Color.FromArgb(34, 197, 94)
                            : Color.FromArgb(245, 158, 11);

                using (var dotBrush = new SolidBrush(dotColor))
                using (var whitePen = new Pen(Color.White, 1.5f))
                {
                    g.FillEllipse(dotBrush, 20, 20, 10, 10);
                    g.DrawEllipse(whitePen, 20, 20, 10, 10);
                }

                IntPtr hIcon = bmp.GetHicon();
                return (Icon)Icon.FromHandle(hIcon).Clone();
            }
        }

        private void RebuildMenu()
        {
            _menu.Items.Clear();

            // 1. Open HydraDesk Control (Bold default)
            var openItem = new ToolStripMenuItem(L("Открыть Пульт HydraDesk", "Open HydraDesk Control"));
            openItem.Font = new Font(openItem.Font, FontStyle.Bold);
            openItem.Click += delegate { LaunchControlGui(); };
            _menu.Items.Add(openItem);

            _menu.Items.Add(new ToolStripSeparator());

            // 2. Start / Stop Workplaces
            var startStopItem = new ToolStripMenuItem(
                _workplacesRunning
                    ? L("Остановить рабочие места", "Stop HydraDesk workplaces")
                    : L("Запустить рабочие места HydraDesk", "Launch HydraDesk workplaces"));
            startStopItem.Enabled = _hydraEnabled;
            startStopItem.Click += delegate
            {
                RunApiAction(
                    _workplacesRunning ? "/api/v1/workplaces/stop" : "/api/v1/workplaces/start",
                    new Dictionary<string, object>(),
                    _workplacesRunning ? L("Рабочие места остановлены", "Workplaces stopped") : L("Рабочие места запущены", "Workplaces started"));
            };
            _menu.Items.Add(startStopItem);

            // 3. Enable / Disable HydraDesk Services
            var toggleSvcItem = new ToolStripMenuItem(
                _hydraEnabled
                    ? L("Выключить службы HydraDesk", "Disable HydraDesk services")
                    : L("Включить службы HydraDesk", "Enable HydraDesk services"));
            toggleSvcItem.Click += delegate
            {
                bool target = !_hydraEnabled;
                var body = new Dictionary<string, object> { { "enabled", target } };
                RunApiAction("/api/v1/service/enable", body,
                    target ? L("Службы HydraDesk включены", "HydraDesk services enabled") : L("Службы HydraDesk выключены", "HydraDesk services disabled"));
            };
            _menu.Items.Add(toggleSvcItem);

            _menu.Items.Add(new ToolStripSeparator());

            // 4. Identify Monitors
            var identifyItem = new ToolStripMenuItem(L("Определить мониторы (1.1, 1.2...)", "Identify Monitors (1.1, 1.2...)"));
            identifyItem.Click += delegate
            {
                RunApiAction("/api/v1/displays/identify", new Dictionary<string, object> { { "duration_s", 4 } },
                    L("Индикация мониторов запущена", "Monitor identification triggered"));
            };
            _menu.Items.Add(identifyItem);

            // 5. Switch Input (Ctrl+F12)
            var switchItem = new ToolStripMenuItem(L("Переключить ввод (Ctrl+F12)", "Switch Input Devices (Ctrl+F12)"));
            switchItem.Click += delegate
            {
                RunApiAction("/api/v1/input/switch", new Dictionary<string, object>(),
                    L("Устройства ввода переключены", "Input devices switched"));
            };
            _menu.Items.Add(switchItem);

            // 6. Lock / Unlock Inputs
            var lockItem = new ToolStripMenuItem(
                _secondaryLocked
                    ? L("Разблокировать ввод", "Unlock Inputs")
                    : L("Блокировать ввод", "Lock Inputs"));
            lockItem.Click += delegate
            {
                _secondaryLocked = !_secondaryLocked;
                RunApiAction("/api/v1/workplaces/2/lock", new Dictionary<string, object> { { "locked", _secondaryLocked } },
                    _secondaryLocked ? L("Ввод заблокирован", "Inputs locked") : L("Ввод разблокирован", "Inputs unlocked"));
            };
            _menu.Items.Add(lockItem);

            // 7. Workplaces 1..N Submenu
            var wpMenu = new ToolStripMenuItem(L("Рабочие места", "Workplaces"));
            for (int i = 1; i <= _seatCount; i++)
            {
                int seatId = i;
                var seatNode = new ToolStripMenuItem(L("Место ", "Workplace ") + seatId);

                var sStart = new ToolStripMenuItem(L("Запустить", "Start"));
                sStart.Click += delegate
                {
                    RunApiAction("/api/v1/workplaces/" + seatId + "/start", new Dictionary<string, object>(),
                        L("Запущено место ", "Started workplace ") + seatId);
                };
                seatNode.DropDownItems.Add(sStart);

                var sRelogin = new ToolStripMenuItem(L("Релогин", "Force Relogin"));
                sRelogin.Click += delegate
                {
                    RunApiAction("/api/v1/workplaces/" + seatId + "/relogin", new Dictionary<string, object>(),
                        L("Релогин места ", "Relogin workplace ") + seatId);
                };
                seatNode.DropDownItems.Add(sRelogin);

                var sLock = new ToolStripMenuItem(L("Блокировать ввод", "Lock Input"));
                sLock.Click += delegate
                {
                    RunApiAction("/api/v1/workplaces/" + seatId + "/lock", new Dictionary<string, object> { { "locked", true } },
                        L("Ввод заблокирован: Место ", "Input locked: Workplace ") + seatId);
                };
                seatNode.DropDownItems.Add(sLock);

                wpMenu.DropDownItems.Add(seatNode);
            }
            _menu.Items.Add(wpMenu);

            _menu.Items.Add(new ToolStripSeparator());

            // 8. Diagnostics Report
            var diagItem = new ToolStripMenuItem(L("Собрать диагностический отчёт...", "Generate Diagnostics Report..."));
            diagItem.Click += delegate
            {
                var body = new Dictionary<string, object>
                {
                    { "request_type", "other" },
                    { "email", "" },
                    { "description", "Generated from HydraTray" },
                    { "level", 3 },
                    { "include_basic_hydra", true },
                    { "include_license_info", true },
                    { "include_basic_sysinfo", true },
                    { "include_detailed_sysinfo", false },
                    { "include_debug_minidumps", false },
                    { "attachments", new ArrayList() }
                };
                RunApiAction("/api/v1/diagnostics/report", body, L("Диагностический отчёт сформирован", "Diagnostics ZIP report created"));
            };
            _menu.Items.Add(diagItem);

            // 9. Switch Language (RU / EN)
            var langItem = new ToolStripMenuItem(L("Переключить язык (RU / EN)", "Switch Language (RU / EN)"));
            langItem.Click += delegate
            {
                _lang = IsRu ? "en" : "ru";
                RebuildMenu();
                try
                {
                    var gen = new Dictionary<string, object> { { "language", _lang } };
                    ApiCall("PATCH", "/api/v1/config/draft", new Dictionary<string, object> { { "general", gen } });
                }
                catch { }
            };
            _menu.Items.Add(langItem);

            _menu.Items.Add(new ToolStripSeparator());

            // 10. Quit
            var exitItem = new ToolStripMenuItem(L("Выход", "Quit"));
            exitItem.Click += delegate { ExitThread(); };
            _menu.Items.Add(exitItem);
        }

        private void RunApiAction(string path, object body, string successBalloon)
        {
            try
            {
                ApiCall("POST", path, body);
                ShowBalloon("HydraDesk Control", successBalloon, ToolTipIcon.Info);
                PollStatusSafe();
                RebuildMenu();
            }
            catch (Exception ex)
            {
                ShowBalloon("HydraDesk Control", L("Ошибка связи со службой: ", "Daemon communication error: ") + ex.Message, ToolTipIcon.Warning);
            }
        }

        private void ShowBalloon(string title, string text, ToolTipIcon icon)
        {
            _trayIcon.BalloonTipTitle = title;
            _trayIcon.BalloonTipText = text;
            _trayIcon.BalloonTipIcon = icon;
            _trayIcon.ShowBalloonTip(3000);
        }

        private void LaunchControlGui()
        {
            try
            {
                string exeDir = AppDomain.CurrentDomain.BaseDirectory;
                string controlExe = Path.Combine(exeDir, "HydraDesk.exe");
                if (File.Exists(controlExe))
                {
                    var psi = new ProcessStartInfo(controlExe);
                    if (!string.IsNullOrEmpty(_customDataDir))
                    {
                        psi.Arguments = "--data-dir \"" + _customDataDir + "\"";
                    }
                    Process.Start(psi);
                    return;
                }
                DaemonEndpoint ep = DiscoverDaemon();
                string url = ep.BaseUrl + (string.IsNullOrEmpty(ep.Token) ? "/" : "/?token=" + Uri.EscapeDataString(ep.Token));
                Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
            }
            catch (Exception ex)
            {
                ShowBalloon("HydraDesk Control", ex.Message, ToolTipIcon.Error);
            }
        }

        protected override void ExitThreadCore()
        {
            _pollTimer.Stop();
            _trayIcon.Visible = false;
            _trayIcon.Dispose();
            if (_currentIcon != null)
            {
                IntPtr h = _currentIcon.Handle;
                _currentIcon.Dispose();
                DestroyIcon(h);
            }
            base.ExitThreadCore();
        }
    }

    internal static class HydraTrayProgram
    {
        [STAThread]
        private static int Main(string[] args)
        {
            string dataDir = null;
            for (int i = 0; i < args.Length; i++)
            {
                if (args[i] == "--version" || args[i] == "-v")
                {
                    Console.WriteLine("HydraTray 1.0.0");
                    return 0;
                }
                if (args[i] == "--self-test")
                {
                    return 0;
                }
                if (args[i] == "--data-dir" && i + 1 < args.Length)
                {
                    dataDir = args[++i];
                }
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new HydraTrayContext(dataDir));
            return 0;
        }
    }
}
