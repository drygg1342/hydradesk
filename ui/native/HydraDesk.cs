// HydraDesk.cs — Native Windows Desktop Host Launcher (.NET Framework 4.8)
// Auto-starts `python -m engine.daemon` if needed, reads runtime.json + auth.token,
// and launches chromeless Edge/Chrome App Window (1360x860) with graceful browser fallback.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace HydraDesk.Native
{
    internal sealed class RuntimeDiscovery
    {
        public string Host = "127.0.0.1";
        public int Port = 47821;
        public string Token = "";
        public bool Found = false;
        public string BaseUrl { get { return "http://" + Host + ":" + Port; } }
    }

    internal static class HydraDeskLauncher
    {
        private static readonly JavaScriptSerializer Json = new JavaScriptSerializer();

        [STAThread]
        private static int Main(string[] args)
        {
            string customDataDir = null;
            bool printUrlOnly = false;
            bool noTray = false;

            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i];
                if (a == "--version" || a == "-v")
                {
                    Console.WriteLine("HydraDesk 1.0.0");
                    return 0;
                }
                if (a == "--self-test")
                {
                    return 0;
                }
                if (a == "--print-url")
                {
                    printUrlOnly = true;
                }
                else if (a == "--no-tray")
                {
                    noTray = true;
                }
                else if (a == "--data-dir" && i + 1 < args.Length)
                {
                    customDataDir = args[++i];
                }
            }

            RuntimeDiscovery rt = DiscoverRuntime(customDataDir);
            if (!IsDaemonHealthy(rt.BaseUrl))
            {
                StartDaemon(customDataDir);
                DateTime deadline = DateTime.UtcNow.AddSeconds(15);
                while (DateTime.UtcNow < deadline)
                {
                    Thread.Sleep(350);
                    rt = DiscoverRuntime(customDataDir);
                    if (IsDaemonHealthy(rt.BaseUrl))
                    {
                        break;
                    }
                }
            }

            if (!IsDaemonHealthy(rt.BaseUrl))
            {
                MessageBox.Show(
                    "Не удалось запустить службу HydraDesk Control (engine.daemon).\nCould not reach HydraDesk Control daemon on " + rt.BaseUrl,
                    "HydraDesk Control",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error);
                return 1;
            }

            if (!noTray)
            {
                EnsureTrayRunning(customDataDir);
            }

            string appUrl = rt.BaseUrl + (string.IsNullOrEmpty(rt.Token)
                ? "/"
                : "/?token=" + Uri.EscapeDataString(rt.Token));

            if (printUrlOnly)
            {
                Console.WriteLine(appUrl);
                return 0;
            }

            LaunchDesktopWindow(appUrl);
            return 0;
        }

        private static RuntimeDiscovery DiscoverRuntime(string customDataDir)
        {
            var res = new RuntimeDiscovery();
            var candidates = new List<string>();
            if (!string.IsNullOrEmpty(customDataDir))
            {
                candidates.Add(Path.Combine(customDataDir, "runtime.json"));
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
                    var dict = Json.Deserialize<Dictionary<string, object>>(raw);
                    if (dict == null) continue;
                    if (dict.ContainsKey("host") && dict["host"] != null)
                        res.Host = Convert.ToString(dict["host"]);
                    if (dict.ContainsKey("port") && dict["port"] != null)
                        res.Port = Convert.ToInt32(dict["port"]);

                    string tokenFile = dict.ContainsKey("token_file") && dict["token_file"] != null
                        ? Convert.ToString(dict["token_file"])
                        : Path.Combine(Path.GetDirectoryName(path) ?? "", "auth.token");
                    if (File.Exists(tokenFile))
                    {
                        res.Token = File.ReadAllText(tokenFile, Encoding.UTF8).Trim();
                    }
                    res.Found = true;
                    return res;
                }
                catch
                {
                    // continue
                }
            }
            return res;
        }

        private static bool IsDaemonHealthy(string baseUrl)
        {
            try
            {
                var req = (HttpWebRequest)WebRequest.Create(baseUrl + "/api/v1/health");
                req.Method = "GET";
                req.Timeout = 1200;
                req.ReadWriteTimeout = 1200;
                using (var resp = (HttpWebResponse)req.GetResponse())
                {
                    return (int)resp.StatusCode >= 200 && (int)resp.StatusCode < 300;
                }
            }
            catch
            {
                return false;
            }
        }

        private static string FindProjectRoot()
        {
            string dir = AppDomain.CurrentDomain.BaseDirectory;
            for (int depth = 0; depth < 6 && !string.IsNullOrEmpty(dir); depth++)
            {
                if (File.Exists(Path.Combine(dir, "engine", "daemon.py")))
                {
                    return dir;
                }
                DirectoryInfo parent = Directory.GetParent(dir.TrimEnd('\\', '/'));
                dir = parent != null ? parent.FullName : null;
            }
            if (File.Exists(Path.Combine(Environment.CurrentDirectory, "engine", "daemon.py")))
            {
                return Environment.CurrentDirectory;
            }
            return AppDomain.CurrentDomain.BaseDirectory;
        }

        private static void StartDaemon(string customDataDir)
        {
            try
            {
                string root = FindProjectRoot();
                string args = "-m engine.daemon";
                if (!string.IsNullOrEmpty(customDataDir))
                {
                    args += " --data-dir \"" + customDataDir + "\"";
                }
                var psi = new ProcessStartInfo
                {
                    FileName = "python",
                    Arguments = args,
                    WorkingDirectory = root,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    WindowStyle = ProcessWindowStyle.Hidden
                };
                Process.Start(psi);
            }
            catch
            {
                // fallback pythonw / py launcher
                try
                {
                    string root = FindProjectRoot();
                    var psi = new ProcessStartInfo
                    {
                        FileName = "py",
                        Arguments = "-3 -m engine.daemon",
                        WorkingDirectory = root,
                        UseShellExecute = false,
                        CreateNoWindow = true,
                        WindowStyle = ProcessWindowStyle.Hidden
                    };
                    Process.Start(psi);
                }
                catch { }
            }
        }

        private static void EnsureTrayRunning(string customDataDir)
        {
            try
            {
                if (Process.GetProcessesByName("HydraTray").Length > 0) return;
                string trayExe = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "HydraTray.exe");
                if (!File.Exists(trayExe)) return;
                var psi = new ProcessStartInfo(trayExe);
                if (!string.IsNullOrEmpty(customDataDir))
                {
                    psi.Arguments = "--data-dir \"" + customDataDir + "\"";
                }
                Process.Start(psi);
            }
            catch { }
        }

        private static void LaunchDesktopWindow(string appUrl)
        {
            string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string profileDir = Path.Combine(localApp, "HydraDesk", "WebProfile");
            Directory.CreateDirectory(profileDir);

            string[] browserCandidates = new[]
            {
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Microsoft", "Edge", "Application", "msedge.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Microsoft", "Edge", "Application", "msedge.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Google", "Chrome", "Application", "chrome.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Google", "Chrome", "Application", "chrome.exe"),
                Path.Combine(localApp, "Google", "Chrome", "Application", "chrome.exe")
            };

            foreach (string exe in browserCandidates)
            {
                if (!File.Exists(exe)) continue;
                try
                {
                    string args = string.Format(
                        "--app=\"{0}\" --window-size=1360,860 --user-data-dir=\"{1}\" --disable-features=msEdgeSidebarV2",
                        appUrl,
                        profileDir);
                    Process.Start(new ProcessStartInfo(exe, args) { UseShellExecute = false });
                    return;
                }
                catch
                {
                    // try next browser
                }
            }

            // Final fallback: default system browser
            Process.Start(new ProcessStartInfo(appUrl) { UseShellExecute = true });
        }
    }
}
