// Built as AnyCPU. Only uv, CPython and its extensions run as x64 on both hosts.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;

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

// Resolve files relative to the executable. Neither cmd's current code page nor
// PowerShell's wildcard interpretation of the working directory is involved.
[DataContract]
sealed class Bundle
{
    [DataMember(Name = "version", IsRequired = true)]
    public string Version { get; set; }
    [DataMember(Name = "files", IsRequired = true)]
    public Dictionary<string, string> Files { get; set; }

    void CheckFolder(string root, string relative)
    {
        var folder = new DirectoryInfo(Path.Combine(root, relative));
        if (!folder.Exists) throw new DirectoryNotFoundException("缺少应用目录 " + relative);
        if ((folder.Attributes & FileAttributes.ReparsePoint) != 0)
            throw new InvalidDataException("应用目录不能使用链接 " + relative);
        foreach (var entry in folder.EnumerateFileSystemInfos())
        {
            string key = relative + "/" + entry.Name;
            if ((entry.Attributes & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException("应用文件不能使用链接 " + key);
            if (entry is DirectoryInfo) CheckFolder(root, key);
            else if (!Files.ContainsKey(key)) throw new InvalidDataException("发现多余文件 " + key);
        }
    }

    internal static string Verify(string root)
    {
        var reader = new DataContractJsonSerializer(typeof(Bundle),
            new DataContractJsonSerializerSettings { UseSimpleDictionaryFormat = true });
        Bundle m;
        string manifest = Path.Combine(root, "manifest.json");
        if (!File.Exists(manifest))
            throw new FileNotFoundException("找不到 manifest.json。请将启动器放在完整的 DataLab 安装目录中。");
        try
        {
            using (var stream = File.OpenRead(manifest)) m = (Bundle)reader.ReadObject(stream);
        }
        catch (SerializationException ex)
        {
            throw new InvalidDataException("无法读取 manifest.json，请核对安装包。", ex);
        }
        if (m == null || m.Files == null || String.IsNullOrEmpty(m.Version))
            throw new InvalidDataException("manifest.json 格式错误。");
        foreach (string key in new[] { "DataLab.exe", "DataLab.pyw", "tools/uv.exe", "pyproject.toml", "uv.lock" })
            if (!m.Files.ContainsKey(key)) throw new InvalidDataException("校验清单缺少 " + key);
        foreach (string dir in new[] { "examples", "lab", "runtime", "ui", "tools" })
            m.CheckFolder(root, dir);
        using (var sha = SHA256.Create())
        {
            foreach (var pair in m.Files)
            {
                string key = pair.Key;
                if (Path.IsPathRooted(key) || key.Contains(":") || key.Contains("\\") ||
                    Array.Exists(key.Split('/'), part => part == "." || part == ".." || part.Length == 0))
                    throw new InvalidDataException("manifest.json 含无效路径。");
                string path = Path.Combine(root, key);
                if (!File.Exists(path)) throw new FileNotFoundException("缺少应用文件 " + key);
                string digest;
                using (var file = File.OpenRead(path))
                    digest = BitConverter.ToString(sha.ComputeHash(file)).Replace("-", "");
                if (!String.Equals(digest, pair.Value, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("文件校验失败 " + key);
            }
        }
        return "DataLab " + m.Version + " 预览版";
    }
}

// Overall progress follows completed milestones. uv only emits per-package
// download notifications for large archives, not a stream of byte offsets.
sealed class StartupProgress
{
    internal static readonly string[] Labels = { "检查系统", "校验文件", "准备 Python", "安装依赖", "打开工作台" };
    static readonly int[] Milestones = { 0, 5, 10, 22, 90 };
    static readonly Regex Download = new Regex(@"^Downloading ([\w.-]+) \(([\d.]+)\s*MiB\)$");
    readonly Dictionary<string, double> pending = new Dictionary<string, double>();
    readonly HashSet<string> done = new HashSet<string>();
    readonly bool cold;
    readonly double budget;
    double first = -1, completed, last, stepStart, sourceStartMiB;
    internal int Step { get; private set; }
    internal int Percent { get; private set; }
    internal string Detail { get; private set; }
    internal string Source { get; private set; }
    internal readonly Stopwatch Clock = Stopwatch.StartNew();

    internal static double DownloadMiB()
    {
        var assembly = typeof(StartupProgress).Assembly;
        using (var stream = assembly.GetManifestResourceStream("download-bytes"))
        {
            if (stream == null) return 0;
            using (var reader = new StreamReader(stream))
                return Int64.Parse(reader.ReadToEnd(), CultureInfo.InvariantCulture) / 1048576.0;
        }
    }

    internal StartupProgress(bool cold, double budget)
    {
        this.cold = cold;
        this.budget = budget;
        Move(1, "正在检查 Windows 和 WebView2…");
    }

    internal void Move(int step, string detail)
    {
        if (step < Step) return;
        if (step != Step) stepStart = Clock.Elapsed.TotalSeconds;
        Step = step;
        Percent = Math.Max(Percent, Milestones[step - 1]);
        Detail = detail;
    }

    internal void SyncSource(string label)
    {
        Source = label;
        pending.Clear();
        first = -1;
        sourceStartMiB = completed;
        Detail = label == "官方源" ? "国内镜像暂不可用，正在切换到官方源…" : "正在连接国内镜像…";
    }

    internal void Observe(string line, double now)
    {
        if (line == null || Step > 4) return;
        line = line.Trim();
        if (line.StartsWith("Downloading cpython-"))
        {
            Move(3, "正在下载 Python 3.12（x64）…");
            Percent = Math.Max(Percent, 14);
        }
        else if (line.StartsWith("Creating virtual environment") || line.StartsWith("Using CPython"))
        {
            Move(3, "正在配置 Python 3.12（x64）…");
            Percent = Math.Max(Percent, 18);
        }
        else if (line.StartsWith("Resolved "))
            Move(4, "正在检查需要安装的依赖…");
        else if (line.StartsWith("Prepared "))
        {
            Move(4, "下载完成，正在安装依赖…");
            Percent = Math.Max(Percent, 80);
        }
        else if (line.StartsWith("Installed ") || line.StartsWith("Checked "))
        {
            Move(4, "正在检查安装结果…");
            Percent = Math.Max(Percent, 87);
        }
        else if (line.StartsWith("Building "))
            Move(4, "正在构建 " + line.Substring(9));
        else if (Percent < 80)
        {
            var match = Download.Match(line);
            double size;
            if (match.Success && Double.TryParse(match.Groups[2].Value, NumberStyles.AllowDecimalPoint,
                CultureInfo.InvariantCulture, out size))
            {
                string name = match.Groups[1].Value;
                if (first < 0) first = now;
                pending[name] = size;
                Move(4, "正在下载 " + name + "  ·  " + match.Groups[2].Value + " MiB");
            }
            else if (line.StartsWith("Downloaded "))
            {
                string name = line.Substring(11);
                if (!pending.TryGetValue(name, out size)) return;
                pending.Remove(name);
                if (done.Add(name)) completed += size;
                last = now;
                if (budget > 0)
                    Percent = Math.Max(Percent, 22 + (int)(56 * Math.Min(1, completed / budget)));
                string info = "已完成 " + done.Count + " 项下载";
                foreach (string next in pending.Keys) { info += "，正在下载 " + next; break; }
                Move(4, info);
            }
        }
    }

    internal void Ready() { Percent = 100; Detail = "工作台已就绪"; }

    internal string Estimate(double now)
    {
        if (Percent == 100) return "启动完成";
        double left;
        // Initial ranges and the local setup allowance reflect cold-start measurements.
        // Drop a stale estimate when the network stalls or a phase overruns.
        if (Step == 5) left = (cold ? 30 : 15) - (now - stepStart);
        else if (Percent >= 80) return cold ? "预计还需 30–60 秒" : "预计还需 10–30 秒";
        else if (first >= 0 && now - Math.Max(first, last) > 45) return "正在重新估算…";
        else if (first >= 0 && done.Count >= 2 && last - first >= 3 && completed > sourceStartMiB && budget > 0)
            left = Math.Max(0, budget - completed) * (last - first) / (completed - sourceStartMiB) + 40 - (now - last);
        else if (now > 60) return "正在估算剩余时间…";
        else return cold ? "首次启动预计 1–3 分钟" : "正在估算剩余时间…";
        if (left <= 0) return Step == 5 ? "正在等待工作台就绪…" : "正在重新估算…";
        int seconds = (int)Math.Ceiling(left / 5) * 5;
        if (seconds % 60 == 0) return "预计还需 " + seconds / 60 + " 分钟";
        return "预计还需 " + (seconds >= 60 ? seconds / 60 + " 分 " : "") +
            seconds % 60 + " 秒";
    }
}

// Only a newly created desktop environment belongs to this installation.
// The receipt contains fingerprints, never paths to execute or delete.
static class DesktopEnvironment
{
    const string Receipt = ".datalab-files-v1";
    const uint OpenReparsePoint = 0x00200000, BackupSemantics = 0x02000000;

    [StructLayout(LayoutKind.Sequential)]
    struct FileInfoByHandle
    {
        public FileAttributes Attributes;
        public uint CreatedLow, CreatedHigh, AccessLow, AccessHigh, WriteLow, WriteHigh;
        public uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CreateDirectory(string path, IntPtr security);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern SafeFileHandle CreateFile(string path, uint access, FileShare share,
        IntPtr security, FileMode mode, uint flags, IntPtr template);

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool GetFileInformationByHandle(SafeFileHandle handle, out FileInfoByHandle info);

    // Keep the directory open without delete sharing during traversal. Never
    // descend through a junction, symlink or other reparse point.
    static SafeFileHandle Pin(string path, out string id)
    {
        id = null;
        var h = CreateFile(path, 0, FileShare.ReadWrite, IntPtr.Zero, FileMode.Open,
                           OpenReparsePoint | BackupSemantics, IntPtr.Zero);
        FileInfoByHandle info;
        if (h.IsInvalid || !GetFileInformationByHandle(h, out info) ||
            (info.Attributes & (FileAttributes.ReparsePoint | FileAttributes.Directory)) != FileAttributes.Directory)
        {
            h.Dispose();
            return null;
        }
        id = String.Format(CultureInfo.InvariantCulture, "{0:X8}{1:X8}{2:X8}{3:X8}{4:X8}",
            info.Volume, info.IndexHigh, info.IndexLow, info.CreatedHigh, info.CreatedLow);
        return h;
    }

    internal static string Begin(string root)
    {
        if (!File.Exists(Path.Combine(root, "Uninstall.exe"))) return null;
        var dir = new DirectoryInfo(Path.Combine(root, ".venv"));
        bool fresh = CreateDirectory(dir.FullName, IntPtr.Zero);
        string id;
        using (var handle = Pin(dir.FullName, out id))
        {
            if (handle == null || fresh) return id;
            // Resume a failed download only if the original partial tree is intact.
            // A normal second launch must never adopt user-added files.
            using (var hash = SHA256.Create())
            {
                var prior = ReadReceipt(dir, id, hash, true);
                if (prior == null) return null;
                var current = new HashSet<string>();
                Visit(dir, "", hash, current, false);
                if (!prior.SetEquals(current)) return null;
                File.Delete(Path.Combine(dir.FullName, Receipt));
                return id;
            }
        }
    }

    static string Digest(SHA256 hash, string value)
    {
        return Convert.ToBase64String(hash.ComputeHash(Encoding.UTF8.GetBytes(value)));
    }

    // Enumerate the actual tree one level at a time. Modified or new files
    // and unrecognised directories survive, even inside the environment.
    static void Visit(DirectoryInfo dir, string prefix, SHA256 hash, HashSet<string> files, bool remove)
    {
        foreach (var item in dir.GetFileSystemInfos())
        {
            if ((item.Attributes & FileAttributes.ReparsePoint) != 0 ||
                (prefix == "" && item.Name == Receipt)) continue;
            string name = prefix + item.Name;
            var child = item as DirectoryInfo;
            // Reject unlisted names before opening their contents.
            string key = Digest(hash, (child == null ? "F:" : "D:") + name);
            if (remove && !files.Contains(key)) continue;
            if (!remove) files.Add(key);
            if (child == null)
            {
                string content;
                using (var file = File.OpenRead(item.FullName))
                    content = key + Convert.ToBase64String(hash.ComputeHash(file));
                if (!remove) files.Add(content);
                else if (files.Contains(content)) item.Delete();
                continue;
            }
            string id;
            using (var handle = Pin(child.FullName, out id))
            {
                if (handle == null) continue;
                Visit(child, name + "/", hash, files, remove);
            }
            if (remove && child.GetFileSystemInfos().Length == 0) child.Delete();
        }
    }

    static string Owner(DirectoryInfo dir, string id)
    {
        var uninstall = new FileInfo(Path.Combine(dir.Parent.FullName, "Uninstall.exe"));
        return dir.FullName.ToUpperInvariant() + "|" + id + "|" +
            uninstall.CreationTimeUtc.Ticks.ToString(CultureInfo.InvariantCulture);
    }

    static HashSet<string> ReadReceipt(DirectoryInfo dir, string id, SHA256 hash, bool retry)
    {
        var file = new FileInfo(Path.Combine(dir.FullName, Receipt));
        if (!file.Exists || (file.Attributes & FileAttributes.ReparsePoint) != 0 ||
            file.Length > 16 * 1024 * 1024) return null;
        using (var reader = file.OpenText())
        {
            string state = reader.ReadLine();
            if (state != "partial" && (retry || state != "complete")) return null;
            string digest = reader.ReadLine();
            string body = reader.ReadToEnd();
            if (digest != Digest(hash, Owner(dir, id) + "\n" + state + "\n" + body)) return null;
            return new HashSet<string>(body.Split(new[] { '\n' }, StringSplitOptions.RemoveEmptyEntries));
        }
    }

    internal static void Record(string root, string owner, bool complete = true)
    {
        if (owner == null) return;
        var dir = new DirectoryInfo(Path.Combine(root, ".venv"));
        string id;
        using (var handle = Pin(dir.FullName, out id))
        using (var hash = SHA256.Create())
        {
            if (handle == null || id != owner) return;
            var files = new HashSet<string>();
            Visit(dir, "", hash, files, false);
            string body = String.Join("\n", files);
            string state = complete ? "complete" : "partial";
            string digest = Digest(hash, Owner(dir, id) + "\n" + state + "\n" + body);
            using (var stream = new FileStream(Path.Combine(dir.FullName, Receipt), FileMode.CreateNew))
            using (var writer = new StreamWriter(stream))
                writer.Write(state + "\n" + digest + "\n" + body);
        }
    }

    internal static void Remove(string root)
    {
        var dir = new DirectoryInfo(Path.Combine(root, ".venv"));
        for (var parent = dir.Parent; parent != null; parent = parent.Parent)
            if ((parent.Attributes & FileAttributes.ReparsePoint) != 0) return;
        if (!File.Exists(Path.Combine(root, "Uninstall.exe"))) return;
        string id;
        using (var handle = Pin(dir.FullName, out id))
        using (var hash = SHA256.Create())
        {
            if (handle == null) return;
            var files = ReadReceipt(dir, id, hash, false);
            if (files == null) return;
            Visit(dir, "", hash, files, true);
            File.Delete(Path.Combine(dir.FullName, Receipt));
        }
        if (dir.GetFileSystemInfos().Length == 0) dir.Delete();
    }
}

sealed class Startup
{
    readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    readonly string system = Environment.SystemDirectory;
    readonly StartupProgress progress;
    readonly TextWriter output;
    readonly object sync = new object();
    internal readonly string log;
    internal volatile bool cancelled;

    internal Startup(StartupProgress progress, TextWriter output = null)
    {
        this.progress = progress;
        this.output = output;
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
            if (output != null) output.WriteLine(text);
            // Never let an asynchronous pipe callback crash the launcher if
            // another instance has opened the log or the disk becomes full.
            try { File.AppendAllText(log, DateTime.Now.ToString("HH:mm:ss  ") + text + Environment.NewLine); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }

    void Step(int number, string text)
    {
        if (cancelled) throw new OperationCanceledException();
        Log(text);
        if (progress != null) lock (progress) progress.Move(number, text);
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
        // Isolate launcher settings from any active development environment.
        foreach (string key in new System.Collections.ArrayList(env.Keys))
            if (key.StartsWith("UV_", StringComparison.OrdinalIgnoreCase) ||
                key.StartsWith("PYTHON", StringComparison.OrdinalIgnoreCase) ||
                key.Equals("VIRTUAL_ENV", StringComparison.OrdinalIgnoreCase))
                env.Remove(key);
        env["PYTHONUTF8"] = "1";
        return info;
    }

    int Execute(ProcessStartInfo info, string task, bool syncPackages = false)
    {
        if (cancelled) throw new OperationCanceledException();
        info.RedirectStandardOutput = info.RedirectStandardError = true;
        info.StandardOutputEncoding = info.StandardErrorEncoding = Encoding.UTF8;
        using (var proc = new Process { StartInfo = info })
        {
            proc.OutputDataReceived += (sender, line) => Log(line.Data);
            proc.ErrorDataReceived += (sender, line) => {
                Log(line.Data);
                if (syncPackages && progress != null)
                    lock (progress) progress.Observe(line.Data, progress.Clock.Elapsed.TotalSeconds);
            };
            try { proc.Start(); }
            catch (Win32Exception ex)
            {
                throw new InvalidOperationException(task + "失败，无法运行 " + info.FileName +
                    "（Windows " + ex.NativeErrorCode + "）" + ex.Message, ex);
            }
            proc.BeginOutputReadLine();
            proc.BeginErrorReadLine();
            proc.WaitForExit();
            Log(task + "，退出码 " + proc.ExitCode);
            return proc.ExitCode;
        }
    }

    const string PackageMirror = "https://mirrors.tuna.tsinghua.edu.cn/pypi/web";
    const string PythonMirror = "https://registry.npmmirror.com/-/binary/python-build-standalone";

    internal static string MirrorLock(string original)
    {
        // Locked wheels have absolute URLs. Keep every version, digest and registry
        // identity intact, including for reuse of cached packages on fallback.
        return original.Replace("https://files.pythonhosted.org/packages/", PackageMirror + "/packages/");
    }

    bool TryMirror(ProcessStartInfo setup)
    {
        string dir = Path.Combine(Path.GetTempPath(), "DataLab-sync-" + Guid.NewGuid().ToString("N"));
        var env = setup.EnvironmentVariables;
        try
        {
            Directory.CreateDirectory(dir);
            File.Copy(Path.Combine(root, "pyproject.toml"), Path.Combine(dir, "pyproject.toml"));
            File.WriteAllText(Path.Combine(dir, "uv.lock"), MirrorLock(File.ReadAllText(Path.Combine(root, "uv.lock"))));
            setup.WorkingDirectory = dir;
            env["UV_INDEX"] = PackageMirror + "/simple";
            env["UV_PYTHON_INSTALL_MIRROR"] = PythonMirror;
            env["UV_HTTP_RETRIES"] = "0";
            env["UV_HTTP_CONNECT_TIMEOUT"] = "8";
            env["UV_HTTP_TIMEOUT"] = "25";
            Log("下载源：清华 PyPI 镜像 / npmmirror Python");
            if (progress != null) lock (progress) progress.SyncSource("国内镜像");
            return Execute(setup, "镜像同步 Python 和依赖", true) == 0;
        }
        catch (IOException ex) { Log(ex.Message); return false; }
        catch (UnauthorizedAccessException ex) { Log(ex.Message); return false; }
        finally
        {
            setup.WorkingDirectory = root;
            foreach (string key in new[] { "UV_INDEX", "UV_PYTHON_INSTALL_MIRROR", "UV_HTTP_RETRIES",
                                           "UV_HTTP_CONNECT_TIMEOUT", "UV_HTTP_TIMEOUT" })
                env.Remove(key);
            try
            {
                File.Delete(Path.Combine(dir, "uv.lock"));
                File.Delete(Path.Combine(dir, "pyproject.toml"));
                Directory.Delete(dir);
            }
            catch (IOException) { Log("未能清理镜像临时目录。"); }
            catch (UnauthorizedAccessException) { Log("无权清理镜像临时目录。"); }
        }
    }

    bool SyncPackages(ProcessStartInfo setup, bool offline)
    {
        // Ordinary starts reuse the verified local environment without contacting
        // any mirror. Explicit offline checks must never fall through to network.
        if (offline || File.Exists(Path.Combine(root, @".venv\Scripts\python.exe")))
        {
            setup.EnvironmentVariables["UV_OFFLINE"] = "1";
            bool ok = Execute(setup, "离线检查 Python 和依赖", true) == 0;
            if (ok || offline) return ok;
            setup.EnvironmentVariables.Remove("UV_OFFLINE");
        }
        if (TryMirror(setup)) return true;
        Log("国内镜像同步失败，正在使用官方源重试。");
        if (progress != null) lock (progress) progress.SyncSource("官方源");
        return Execute(setup, "官方源同步 Python 和依赖", true) == 0;
    }

    void Prepare(string mode)
    {
        Log(Bundle.Verify(root));
        if (File.Exists(Path.Combine(root, ".env")) || Directory.Exists(Path.Combine(root, ".env")))
            throw new InvalidDataException("请勿在应用目录中放置 .env。请移走后重试。");

        // Keep x64 CPython and wheels even when launched on Windows 11 ARM64.
        const string python = "cpython-3.12-windows-x86_64-none";
        string uv = Path.Combine(root, @"tools\uv.exe");
        string local = Environment.GetEnvironmentVariable("LOCALAPPDATA");
        bool managed = mode == "--check-managed" || mode == "--check-managed-offline";
        bool offline = mode == "--check-offline" || mode == "--check-managed-offline";
        Step(3, "正在检查本机的 Python 3.12 和应用依赖…");
        if (!managed)
            managed = Execute(Command(uv, "python find " + python +
                " --system --offline --no-config --no-python-downloads"), "查找本机 Python") != 0;

        var setup = Command(uv, "sync --locked --no-dev --no-config --system-certs --link-mode copy --python " +
            python + (managed ? " --managed-python" : " --no-python-downloads"));
        var env = setup.EnvironmentVariables;
        env["UV_PROJECT_ENVIRONMENT"] = Path.Combine(root, ".venv");
        env["UV_PYTHON_INSTALL_BIN"] = env["UV_PYTHON_INSTALL_REGISTRY"] = "0";
        env["UV_CONCURRENT_DOWNLOADS"] = "3";
        env["UV_CONCURRENT_BUILDS"] = "1";
        env["UV_CONCURRENT_INSTALLS"] = "2";
        if (mode == "--check-managed" || mode == "--check-managed-offline")
            env["UV_CACHE_DIR"] = Path.Combine(local, @"uv\cache");
        if (managed)
        {
            env["UV_PYTHON_INSTALL_DIR"] = Path.Combine(local, @"DataLab\python");
            Step(3, "正在准备 DataLab 专用的 Python 3.12…");
        }
        string owner = null;
        try { owner = DesktopEnvironment.Begin(root); }
        catch (IOException ex) { Log("无法核对桌面环境清单。" + ex.Message); }
        catch (UnauthorizedAccessException ex) { Log("无权核对桌面环境清单。" + ex.Message); }
        bool synced = false;
        try
        {
            synced = SyncPackages(setup, offline);
            if (!synced)
                throw new InvalidOperationException("应用环境准备失败。请查看日志并检查网络和目录写入权限后重试。");
        }
        finally
        {
            // A failed download can also leave a partially populated environment.
            // A receipt failure must not block launching a working installation.
            try { DesktopEnvironment.Record(root, owner, synced); }
            catch (IOException ex) { Log("无法记录桌面环境清单，卸载时将保留环境。" + ex.Message); }
            catch (UnauthorizedAccessException ex) { Log("无权记录桌面环境清单，卸载时将保留环境。" + ex.Message); }
        }
        Step(4, "正在验证 Python 和应用依赖…");
        string exe = Path.Combine(root, @".venv\Scripts\python.exe");
        if (!File.Exists(Path.Combine(root, @".venv\Scripts\pythonw.exe")))
            throw new FileNotFoundException("应用环境中缺少 .venv\\Scripts\\pythonw.exe。");
        const string args = "-I -B -X utf8 DataLab.pyw ";
        if (Execute(Command(exe, args + "--check-python"), "检查 Python 架构") != 0)
            throw new InvalidOperationException("Python 3.12 x64 自检失败。请查看日志。");
        if (mode != null && mode != "--prepare" &&
            Execute(Command(exe, args + "--check"), "检查示例") != 0)
            throw new InvalidOperationException("示例自检失败。请查看日志。");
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
                Step(1, "正在安装 Microsoft Edge WebView2…");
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

    internal void Run(string mode)
    {
        File.WriteAllText(log, DateTime.Now.ToString("s") + Environment.NewLine);
        Log("应用目录 " + root);
        string host = StartupPolicy.DetectHost();
        Step(1, "正在检查系统和 WebView2 · " + (host == "ARM64" ? "ARM64 / x64 仿真" : "x64"));
        string runtime = StartupPolicy.InstalledWebView();
        if (runtime == null && mode == null)
        {
            Step(1, "正在从微软下载 WebView2 安装程序…");
            InstallWebView();
            runtime = StartupPolicy.InstalledWebView();
        }
        if (runtime == null) throw new InvalidOperationException("未检测到 WebView2。请检查网络或设备安装策略。");
        Log("WebView2 " + runtime);
        Step(2, "正在校验应用文件…");
        Prepare(mode);
        if (mode != null) return;
        Step(5, "正在加载数据分析组件并打开主窗口…");
        OpenDesktop();
        if (progress != null) lock (progress) progress.Ready();
    }
}

sealed class WindowsLauncher : Form
{
    static readonly Color Brand = Color.FromArgb(57, 95, 136);
    static readonly Color Muted = Color.FromArgb(85, 101, 119);
    static readonly Color Track = Color.FromArgb(226, 233, 241);
    static readonly Color Error = Color.FromArgb(167, 58, 47);
    readonly Label count = new Label(), status = new Label(), detail = new Label();
    readonly Label percent = new Label(), eta = new Label(), elapsed = new Label(), source = new Label();
    readonly Button retry = new Button { Text = "重试", Visible = false };
    readonly Button logs = new Button { Text = "查看日志", Visible = false };
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer { Interval = 250 };
    Startup startup;
    StartupProgress progress;
    int step, value;
    bool failed;

    void Place(Label label, int x, int y, int width, int height, Color color, bool right = false)
    {
        label.SetBounds(x, y, width, height);
        label.ForeColor = color;
        label.TextAlign = right ? ContentAlignment.MiddleRight : ContentAlignment.MiddleLeft;
        label.UseMnemonic = false;
        label.AutoEllipsis = true;
        Controls.Add(label);
    }

    internal WindowsLauncher()
    {
        Text = "DataLab";
        AutoScaleMode = AutoScaleMode.None;
        Font = new Font("Microsoft YaHei UI", 14, FontStyle.Regular, GraphicsUnit.Pixel);
        BackColor = Color.White;
        ForeColor = Color.FromArgb(25, 36, 49);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        DoubleBuffered = true;
        ClientSize = new Size(564, 322);
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        var title = new Label { Text = "DataLab", Font = new Font("Segoe UI", 24, FontStyle.Bold, GraphicsUnit.Pixel) };
        Place(title, 67, 19, 200, 38, ForeColor);
        Place(count, 314, 22, 222, 32, Brand, true);
        status.Font = new Font(Font.FontFamily, 20, FontStyle.Bold, GraphicsUnit.Pixel);
        percent.Font = new Font("Segoe UI", 24, FontStyle.Bold, GraphicsUnit.Pixel);
        Place(status, 26, 151, 405, 36, ForeColor);
        Place(percent, 432, 151, 106, 36, Brand, true);
        Place(detail, 27, 191, 510, 26, Muted);
        Place(eta, 27, 249, 295, 26, Brand);
        Place(elapsed, 332, 249, 205, 26, Muted, true);
        source.Font = new Font(Font.FontFamily, 13, FontStyle.Regular, GraphicsUnit.Pixel);
        Place(source, 27, 279, 510, 22, Muted);
        logs.SetBounds(315, 262, 111, 36);
        retry.SetBounds(436, 262, 98, 36);
        retry.BackColor = Brand;
        retry.ForeColor = Color.White;
        retry.FlatStyle = FlatStyle.Flat;
        Controls.AddRange(new Control[] { logs, retry });
        timer.Tick += (s, e) => UpdateDisplay();
        FormClosing += (s, e) => { timer.Stop(); if (startup != null) startup.cancelled = true; };
        FormClosed += (s, e) => timer.Dispose();
        logs.Click += (s, e) => Process.Start(Path.Combine(Environment.SystemDirectory, "notepad.exe"),
                                              "\"" + startup.log + "\"");
        Shown += (s, e) => Run();
        retry.Click += (s, e) => Run();
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        if (Icon != null) g.DrawIcon(Icon, new Rectangle(30, 22, 32, 32));
        using (var rail = new Pen(Track, 2))
        using (var finishedDot = new SolidBrush(Brand))
        using (var complete = new Pen(Brand, 2))
        using (var check = new Pen(Color.White, 2))
        using (var active = new SolidBrush(failed ? Error : Brand))
        using (var track = new SolidBrush(Track))
        {
            for (int i = 1; i <= StartupProgress.Labels.Length; i++)
            {
                int x = 70 + (i - 1) * 106;
                bool finished = i < step || value == 100;
                if (i > 1) g.DrawLine(i <= step ? complete : rail, x - 90, 89, x - 16, 89);
                g.FillEllipse(finished ? finishedDot : i == step ? active : track, x - 12, 77, 24, 24);
                if (finished)
                    g.DrawLines(check, new[] { new Point(x - 5, 89), new Point(x - 1, 93), new Point(x + 6, 85) });
                else
                    TextRenderer.DrawText(g, i.ToString(), Font, new Rectangle(x - 12, 77, 24, 24),
                        i == step ? Color.White : Muted, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
                TextRenderer.DrawText(g, StartupProgress.Labels[i - 1], Font, new Rectangle(x - 53, 105, 106, 26),
                    i == step ? active.Color : Muted, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
            }
            if (!failed)
            {
                rail.Width = complete.Width = 9;
                rail.StartCap = rail.EndCap = complete.StartCap = complete.EndCap = LineCap.Round;
                g.DrawLine(rail, 35, 232, 529, 232);
                if (value > 0) g.DrawLine(complete, 35, 232, 35 + 494 * value / 100, 232);
            }
        }
    }

    void UpdateDisplay()
    {
        lock (progress)
        {
            step = progress.Step;
            value = progress.Percent;
            TimeSpan time = progress.Clock.Elapsed;
            count.Text = "第 " + step + " 步 / 共 " + StartupProgress.Labels.Length + " 步";
            status.Text = value == 100 ? "启动完成" : "正在" + StartupProgress.Labels[step - 1];
            detail.Text = progress.Detail;
            percent.Text = value + "%";
            eta.Text = progress.Estimate(time.TotalSeconds);
            elapsed.Text = "已用时 " + (time.TotalMinutes >= 1 ? (int)time.TotalMinutes + " 分 " : "") + time.Seconds + " 秒";
            source.Text = step == 5 ? "工作台就绪后，此窗口将自动关闭。" :
                progress.Source == "国内镜像" ? "下载源 · 国内镜像（清华 PyPI / npmmirror）" :
                progress.Source == "官方源" ? "下载源 · 官方源（已自动切换）" :
                "首次启动需要联网，准备好后可离线打开。";
        }
        Invalidate();
    }

    async void Run()
    {
        failed = retry.Visible = logs.Visible = false;
        percent.Visible = eta.Visible = elapsed.Visible = source.Visible = true;
        status.ForeColor = ForeColor;
        detail.Height = 26;
        try
        {
            bool cold = !File.Exists(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, @".venv\Scripts\python.exe"));
            progress = new StartupProgress(cold, StartupProgress.DownloadMiB());
            startup = new Startup(progress);
            UpdateDisplay();
            timer.Start();
            await Task.Run(() => startup.Run(null));
            if (IsDisposed) return;
            timer.Stop();
            UpdateDisplay();
            await Task.Delay(250);
            if (!IsDisposed) Close();
        }
        catch (Exception ex)
        {
            if (IsDisposed) return;
            timer.Stop();
            if (startup != null) startup.Log(ex.Message);
            if (progress != null) UpdateDisplay();
            failed = true;
            status.ForeColor = Error;
            status.Text = (step > 0 ? StartupProgress.Labels[step - 1] : "启动") + "失败";
            detail.Height = 62;
            detail.Text = ex.Message;
            percent.Visible = eta.Visible = elapsed.Visible = source.Visible = false;
            retry.Visible = true;
            logs.Visible = startup != null;
            Invalidate();
        }
    }

    [STAThread]
    static int Main(string[] args)
    {
        bool check = args.Length != 0;
        Startup startup = null;
        TextWriter output = null;
        try
        {
            // A stale inherited SystemRoot also breaks loading .NET's JSON reader.
            // Use the OS-reported directory in this process and its children only.
            Environment.SetEnvironmentVariable("SystemRoot", Path.GetDirectoryName(Environment.SystemDirectory));
            if (args.Length == 2 && args[0] == "--remove-managed-venv")
            {
                DesktopEnvironment.Remove(args[1]);
                return 0;
            }
            if (check)
            {
                output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true };
                if (args.Length != 1) return 2;
                switch (args[0])
                {
                    case "--verify":
                        output.WriteLine(Bundle.Verify(AppDomain.CurrentDomain.BaseDirectory));
                        return 0;
                    case "--prepare":
                    case "--check":
                    case "--check-offline":
                    case "--check-managed":
                    case "--check-managed-offline":
                        startup = new Startup(null, output);
                        startup.Run(args[0]);
                        break;
                    default: return 2;
                }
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
            else if (startup != null) startup.Log(ex.Message);
            else if (output != null) output.WriteLine(ex.Message);
            return 1;
        }
    }
}
