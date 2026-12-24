// Built as AnyCPU. Only uv, CPython and its extensions run as x64 on both hosts.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

static class StartupPolicy
{
    internal static string Host(ushort machine, int build)
    {
        if (machine == 0x8664) return "x64";
        if (machine == 0xAA64 && build >= 22000) return "ARM64";
        return null;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool IsWow64Process2(IntPtr process, out ushort guest, out ushort native);

    internal static string DetectHost()
    {
        ushort guest, native;
        if (!IsWow64Process2(new IntPtr(-1), out guest, out native))
            throw new Win32Exception(Marshal.GetLastWin32Error());
        int build = Convert.ToInt32(Registry.GetValue(
            @"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion",
            "CurrentBuildNumber", "0"));
        string host = Host(native, build);
        if (host == null)
            throw new PlatformNotSupportedException("需要 Windows x64 或 Windows 11 ARM64（x64 仿真）。不支持 32 位系统。");
        return host;
    }

    internal static string WebViewVersion(params string[] versions)
    {
        foreach (string value in versions)
        {
            Version v;
            if (Version.TryParse(value, out v) && v > new Version(0, 0, 0, 0)) return value;
        }
        return null;
    }

    internal static string InstalledWebView()
    {
        const string key = @"\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}";
        return WebViewVersion(
            Registry.GetValue(@"HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node" + key, "pv", null) as string,
            Registry.GetValue(@"HKEY_CURRENT_USER\Software" + key, "pv", null) as string);
    }
}

sealed class Startup
{
    readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    readonly string system = Environment.SystemDirectory;
    readonly Action<string> report;
    readonly object sync = new object();
    internal readonly string log;
    internal volatile bool cancelled;

    internal Startup(Action<string> report)
    {
        this.report = report;
        string local = Environment.GetEnvironmentVariable("LOCALAPPDATA");
        if (String.IsNullOrEmpty(local) || !Directory.Exists(local))
            throw new DirectoryNotFoundException("Windows 用户目录 LOCALAPPDATA 不可用。");
        log = Path.Combine(local, @"DataLab\logs\startup.log");
        Directory.CreateDirectory(Path.GetDirectoryName(log));
    }

    internal void Log(string text)
    {
        if (String.IsNullOrWhiteSpace(text)) return;
        text = Regex.Replace(text, @"(?i)(https?://)[^/\s]+@", "$1***@");
        lock (sync)
        {
            // Never let an asynchronous pipe callback crash the launcher if
            // another instance has opened the log or the disk becomes full.
            try { File.AppendAllText(log, DateTime.Now.ToString("HH:mm:ss  ") + text + Environment.NewLine); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }

    void Step(string text)
    {
        if (cancelled) throw new OperationCanceledException();
        Log(text);
        report(text);
    }

    ProcessStartInfo Command(string file, string args)
    {
        var info = new ProcessStartInfo(file, args) {
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true
        };
        var env = info.EnvironmentVariables;
        env["PATH"] = String.Join(";", Path.Combine(root, "tools"), system,
            Path.GetDirectoryName(system), Path.Combine(system, @"WindowsPowerShell\v1.0"));
        env["PSModulePath"] = Path.Combine(system, @"WindowsPowerShell\v1.0\Modules");
        env["NoDefaultCurrentDirectoryInExePath"] = "1";
        env["ComSpec"] = Path.Combine(system, "cmd.exe");
        // The GUI child does not inherit setlocal changes from the batch process.
        foreach (string key in new System.Collections.ArrayList(env.Keys))
            if (key.StartsWith("UV_", StringComparison.OrdinalIgnoreCase) ||
                key.StartsWith("PYTHON", StringComparison.OrdinalIgnoreCase) ||
                key.Equals("VIRTUAL_ENV", StringComparison.OrdinalIgnoreCase))
                env.Remove(key);
        env["PYTHONUTF8"] = "1";
        return info;
    }

    void Prepare(bool check)
    {
        var info = Command(Path.Combine(system, "cmd.exe"),
            "/d /c call \".\\Start DataLab.cmd\" " + (check ? "--check" : "--prepare"));
        info.RedirectStandardOutput = info.RedirectStandardError = true;
        info.StandardOutputEncoding = info.StandardErrorEncoding = Encoding.UTF8;
        using (var proc = new Process { StartInfo = info })
        {
            proc.OutputDataReceived += (sender, line) => {
                if (line.Data == null) return;
                Log(line.Data);
                if (line.Data.StartsWith("正在")) report(line.Data);
            };
            proc.ErrorDataReceived += (sender, line) => {
                Log(line.Data);
                if (line.Data != null && line.Data.TrimStart().StartsWith("Downloading "))
                    report("正在下载 " + line.Data.TrimStart().Substring(12));
            };
            proc.Start();
            proc.BeginOutputReadLine();
            proc.BeginErrorReadLine();
            proc.WaitForExit();
            if (proc.ExitCode != 0)
                throw new InvalidOperationException("环境准备失败。请查看日志，检查安装文件、网络及目录写入权限。");
        }
    }

    internal void VerifyWebViewInstaller(string file)
    {
        var verify = Command(Path.Combine(system, @"WindowsPowerShell\v1.0\powershell.exe"),
            "-NoProfile -NonInteractive -Command \"$ErrorActionPreference='Stop'; " +
            "$s=Get-AuthenticodeSignature -LiteralPath $env:DATALAB_WEBVIEW_SETUP; " +
            "if ($s.Status -ne 'Valid' -or $s.SignerCertificate.GetNameInfo('SimpleName',$false) " +
            "-ne 'Microsoft Corporation' -or [Diagnostics.FileVersionInfo]::GetVersionInfo(" +
            "$env:DATALAB_WEBVIEW_SETUP).OriginalFilename -ne 'MicrosoftEdgeUpdateSetup.exe') {exit 1}\"");
        verify.EnvironmentVariables["DATALAB_WEBVIEW_SETUP"] = file;
        using (var signer = Process.Start(verify))
        {
            signer.WaitForExit();
            if (signer.ExitCode != 0)
                throw new InvalidDataException("WebView2 安装程序未通过微软签名和产品校验，已停止。");
        }
    }

    void InstallWebView()
    {
        // Microsoft's Evergreen bootstrapper selects the OS architecture itself.
        const string url = "https://go.microsoft.com/fwlink/p/?LinkId=2124703";
        string dir = Path.Combine(Path.GetTempPath(), "DataLab-WebView2-" + Guid.NewGuid().ToString("N"));
        string file = Path.Combine(dir, "MicrosoftEdgeWebview2Setup.exe");
        Directory.CreateDirectory(dir);
        try
        {
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            using (var client = new WebClient()) client.DownloadFile(url, file);
            // Deny writes and replacement between Authenticode verification and execution.
            using (File.Open(file, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                VerifyWebViewInstaller(file);
                Step("正在安装 Microsoft Edge WebView2…");
                var setup = Command(file, "/silent /install");
                setup.WorkingDirectory = dir;
                using (var installer = Process.Start(setup))
                {
                    if (!installer.WaitForExit(360000))
                        throw new TimeoutException("WebView2 安装超时。请确认安装程序已结束再重试。");
                    Log("WebView2 setup exit " + installer.ExitCode);
                }
            }
        }
        finally
        {
            try { File.Delete(file); Directory.Delete(dir); }
            catch (IOException) { Log("WebView2 仍在使用临时文件。"); }
        }
    }

    void OpenDesktop()
    {
        string name = @"Local\DataLab-" + Guid.NewGuid().ToString("N");
        var app = Command(Path.Combine(root, @".venv\Scripts\pythonw.exe"),
            "-I -B -X utf8 DataLab.pyw --ready " + name);
        using (var ready = new EventWaitHandle(false, EventResetMode.ManualReset, name))
        using (var child = Process.Start(app))
        {
            var elapsed = Stopwatch.StartNew();
            while (!ready.WaitOne(250))
            {
                if (child.HasExited)
                    throw new InvalidOperationException("主窗口加载前进程已退出，状态码 " +
                        child.ExitCode + "。请查看日志并检查 WebView2。");
                if (elapsed.Elapsed.TotalMinutes >= 3)
                    throw new TimeoutException("尚未收到主窗口加载信号。请检查已打开的窗口，关闭旧窗口后再重试。");
            }
            Log("WebView2 ready");
        }
    }

    internal void Run(bool check)
    {
        File.WriteAllText(log, DateTime.Now.ToString("s") + Environment.NewLine);
        string host = StartupPolicy.DetectHost();
        Step("正在检查系统和 WebView2 · " + (host == "ARM64" ? "ARM64 / x64 仿真" : "x64"));
        string runtime = StartupPolicy.InstalledWebView();
        if (runtime == null && !check)
        {
            Step("正在从微软下载 WebView2 安装程序…");
            InstallWebView();
            runtime = StartupPolicy.InstalledWebView();
        }
        if (runtime == null) throw new InvalidOperationException("未检测到 WebView2。请检查网络或设备安装策略。");
        Log("WebView2 " + runtime);
        Step("正在校验应用文件…");
        Prepare(check);
        if (check) return;
        Step("正在加载数据分析组件并打开主窗口…");
        OpenDesktop();
    }
}

sealed class WindowsLauncher : Form
{
    readonly Label status = new Label { AutoSize = false, Text = "正在启动…" };
    readonly ProgressBar progress = new ProgressBar { Style = ProgressBarStyle.Marquee };
    readonly Button retry = new Button { Text = "重试", Visible = false };
    readonly Button logs = new Button { Text = "查看日志", Visible = false };
    readonly Startup startup;

    WindowsLauncher()
    {
        Text = "DataLab";
        Font = new Font("Microsoft YaHei UI", 10);
        BackColor = Color.White;
        ForeColor = Color.FromArgb(32, 58, 83);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        ClientSize = new Size(500, 215);
        var title = new Label { Text = "DataLab", Font = new Font("Segoe UI", 19, FontStyle.Bold) };
        title.SetBounds(24, 16, 340, 40);
        status.SetBounds(26, 69, 450, 68);
        progress.SetBounds(28, 149, 444, 9);
        var hint = new Label { Text = "首次启动需要联网，下载依赖可能需要几分钟。", ForeColor = Color.DimGray };
        hint.SetBounds(25, 172, 455, 30);
        logs.SetBounds(252, 152, 106, 36);
        retry.SetBounds(368, 152, 106, 36);
        Controls.AddRange(new Control[] { title, status, progress, hint, logs, retry });
        startup = new Startup(line => {
            try { BeginInvoke((Action)(() => status.Text = line)); }
            catch (InvalidOperationException) { /* Closing while a download finishes. */ }
        });
        FormClosing += (s, e) => startup.cancelled = true;
        logs.Click += (s, e) => Process.Start(Path.Combine(Environment.SystemDirectory, "notepad.exe"),
                                              "\"" + startup.log + "\"");
        Shown += (s, e) => Run(hint);
        retry.Click += (s, e) => Run(hint);
    }

    async void Run(Label hint)
    {
        retry.Visible = logs.Visible = false;
        progress.Visible = hint.Visible = true;
        try
        {
            await Task.Run(() => startup.Run(false));
            Close();
        }
        catch (Exception ex)
        {
            startup.Log(ex.Message);
            status.Text = ex.Message;
            progress.Visible = hint.Visible = false;
            retry.Visible = logs.Visible = true;
        }
    }

    [STAThread]
    static int Main(string[] args)
    {
        bool check = args.Length == 1 && args[0] == "--check";
        try
        {
            if (check)
            {
                var startup = new Startup(line => { });
                startup.Run(true);
            }
            else
            {
                Application.EnableVisualStyles();
                Application.Run(new WindowsLauncher());
            }
            return 0;
        }
        catch (Exception ex)
        {
            if (!check) MessageBox.Show(ex.Message, "DataLab", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
