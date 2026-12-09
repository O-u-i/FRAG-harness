// The WebView has no URL-based management endpoint, host objects, or file access.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.8")]

internal sealed class ReviewWindow : Form
{
    private const string Origin = "https://frag-review.invalid";
    private const string Entry = Origin + "/index.html";
    private const int InputLimit = 64 * 1024;
    private readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = InputLimit, RecursionLimit = 32 };
    private readonly WebView2 view = new WebView2 { Dock = DockStyle.Fill, AllowExternalDrop = false };
    private readonly string[] args;
    private readonly string install;
    private readonly string instanceKey;
    private readonly int activationMessage;
    private readonly Label cover = new Label { Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleCenter, Text = "Starting FRAG Review…" };
    private Process host;
    private bool stopping;
    private bool enteredView;
    private bool fileDialogOpen;
    private static readonly HashSet<string> Actions = new HashSet<string>(StringComparer.Ordinal) {
        "overview", "run-get", "plan-confirm", "source-save", "source-build", "source-status",
        "fc-connection-open", "fc-connection-check", "locations-info",
        "memory-candidate", "memory-conflict", "memory-resolve", "memory-recommend",
        "memory-versions", "memory-revise", "memory-promote", "memory-retire",
        "ui-preferences-read", "ui-preferences-save", "review-queue", "review-preview", "review-decision"
    };

    private delegate bool WindowVisitor(IntPtr window, IntPtr data);
    [DllImport("user32.dll")]
    private static extern bool EnumWindows(WindowVisitor visitor, IntPtr data);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern uint RegisterWindowMessage(string name);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool SetProp(IntPtr window, string name, IntPtr data);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr GetProp(IntPtr window, string name);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr RemoveProp(IntPtr window, string name);
    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
    [DllImport("user32.dll")]
    private static extern bool AllowSetForegroundWindow(uint processId);
    [DllImport("user32.dll", EntryPoint = "PostMessageW")]
    private static extern bool PostMessage(IntPtr window, int message, IntPtr wParam, IntPtr lParam);

    [STAThread]
    private static void Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        if (args.Length < 3 || args.Length > 4 || (args.Length == 4 && args[3] != "--enable-fc")) {
            MessageBox.Show("Start FRAG Review with the project launcher.", "FRAG Review");
            return;
        }
        try {
            string key = InstanceKey(args[0], args[1]);
            int message = (int)RegisterWindowMessage(key);
            if (message == 0) throw new Win32Exception(Marshal.GetLastWin32Error());
            using (var instance = new Mutex(false, "Local\\" + key)) {
                bool owned;
                try { owned = instance.WaitOne(0); }
                catch (AbandonedMutexException) { owned = true; }
                if (!owned) {
                    if (!ActivateExisting(key, message))
                        MessageBox.Show("FRAG Review is starting or not responding. Try opening it again in a moment.", "FRAG Review");
                    return;
                }
                try {
                    using (var icon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath))
                    using (var window = new ReviewWindow(args, key, message) { Icon = icon })
                        Application.Run(window);
                } finally { instance.ReleaseMutex(); }
            }
        } catch (Exception) {
            MessageBox.Show("FRAG Review could not start. Check the matching Host and project launcher.", "FRAG Review");
        }
    }

    private static string InstanceKey(string project, string privateRoot)
    {
        // Match the Host's state identity, not the executable or an install version.
        string state = Path.GetFullPath(project).TrimEnd('\\', '/').ToUpperInvariant() + "\0"
            + Path.GetFullPath(privateRoot).TrimEnd('\\', '/').ToUpperInvariant();
        using (var sha = SHA256.Create())
            return "FRAG.Review." + BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(state))).Replace("-", "");
    }

    private static bool ActivateExisting(string key, int message)
    {
        // A fast second launch can arrive before the first form has an HWND.
        for (int attempt = 0; attempt < 40; attempt++) {
            IntPtr target = IntPtr.Zero;
            EnumWindows((window, data) => {
                if (GetProp(window, key) == IntPtr.Zero) return true;
                target = window;
                return false;
            }, IntPtr.Zero);
            uint pid;
            if (target != IntPtr.Zero && GetWindowThreadProcessId(target, out pid) != 0) {
                AllowSetForegroundWindow(pid);
                if (PostMessage(target, message, IntPtr.Zero, IntPtr.Zero)) return true;
            }
            Thread.Sleep(50);
        }
        return false;
    }

    private ReviewWindow(string[] args, string key, int message)
    {
        this.args = args;
        instanceKey = key;
        activationMessage = message;
        install = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", ".."));
        Text = "FRAG Review";
        Size = new Size(980, 850);
        MinimumSize = new Size(425, 380);
        AutoScaleMode = AutoScaleMode.Dpi;
        Controls.Add(view);
        Controls.Add(cover);
        cover.BringToFront();
        Shown += async (sender, e) => await Start();
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        if (!SetProp(Handle, instanceKey, new IntPtr(1)))
            throw new Win32Exception(Marshal.GetLastWin32Error());
    }

    protected override void WndProc(ref Message message)
    {
        if (message.Msg == activationMessage && activationMessage != 0) {
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
            Activate();
            return;
        }
        if (message.Msg == 0x0082 && instanceKey != null) // WM_NCDESTROY
            RemoveProp(message.HWnd, instanceKey);
        base.WndProc(ref message);
    }

    private async Task Start()
    {
        try {
            var python = Path.Combine(install, "backend", ".venv", "Scripts", "python.exe");
            var arguments = "-I -B -X utf8 -m frag_api.codex_host --workspace " + Quote(args[0])
                + " --private-root " + Quote(args[1]) + " --installation " + Quote(install)
                + (args.Length == 4 ? " --enable-fc" : "");
            var start = new ProcessStartInfo(python, arguments) {
                WorkingDirectory = install, UseShellExecute = false, RedirectStandardInput = true,
                RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true,
                StandardOutputEncoding = new UTF8Encoding(false, true)
            };
            // Codex/model credentials, Python overrides, and browser-debug flags are not inherited.
            start.EnvironmentVariables.Clear();
            foreach (string name in new[] {"PATH","SystemRoot","WINDIR","TEMP","TMP","USERPROFILE","LOCALAPPDATA","APPDATA","COMSPEC"}) {
                string value = Environment.GetEnvironmentVariable(name);
                if (value != null) start.EnvironmentVariables[name] = value;
            }
            start.EnvironmentVariables["PYTHON_DOTENV_DISABLED"] = "1";
            host = Process.Start(start);
            host.BeginErrorReadLine();
            var task = ReadReplies();
            // Create a dedicated profile outside the project and away from normal browser sessions.
            foreach (string name in new[] {"WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS","WEBVIEW2_BROWSER_EXECUTABLE_FOLDER",
                     "WEBVIEW2_USER_DATA_FOLDER","WEBVIEW2_PIPE_FOR_SCRIPT_DEBUGGER","WEBVIEW2_RELEASE_CHANNEL_PREFERENCE"})
                Environment.SetEnvironmentVariable(name, null);
            var options = new CoreWebView2EnvironmentOptions("--disable-features=msEdgeSidebarV2,msPasswordManager");
            var environment = await CoreWebView2Environment.CreateAsync(null, args[2], options);
            await view.EnsureCoreWebView2Async(environment);
            if (host.HasExited || stopping) throw new InvalidOperationException();
            Configure(view.CoreWebView2, environment);
            view.CoreWebView2.Navigate(Entry);
            cover.Visible = false;
            await task;
        } catch (Exception) {
            if (!stopping) Fail();
        }
    }

    private void Configure(CoreWebView2 core, CoreWebView2Environment environment)
    {
        core.Settings.AreDevToolsEnabled = false;
        core.Settings.AreDefaultContextMenusEnabled = false;
        core.Settings.AreBrowserAcceleratorKeysEnabled = false;
        core.Settings.IsStatusBarEnabled = false;
        core.Settings.IsPasswordAutosaveEnabled = false;
        core.Settings.IsGeneralAutofillEnabled = false;
        core.Settings.AreHostObjectsAllowed = false;
        core.Settings.IsSwipeNavigationEnabled = false;
        core.Settings.IsBuiltInErrorPageEnabled = false;
        core.NavigationStarting += (s, e) => { e.Cancel = e.Uri != Entry || enteredView; if (!e.Cancel) enteredView = true; };
        core.FrameNavigationStarting += (s, e) => e.Cancel = true;
        core.NewWindowRequested += (s, e) => e.Handled = true;
        core.DownloadStarting += (s, e) => { e.Cancel = true; e.Handled = true; };
        core.PermissionRequested += (s, e) => e.State = CoreWebView2PermissionState.Deny;
        core.ProcessFailed += (s, e) => BeginInvoke((Action)(() => Fail()));
        var html = File.ReadAllText(Path.Combine(install, "resources", "dist", "index.html"), Encoding.UTF8);
        var assets = new Dictionary<string, Tuple<byte[], string>>(StringComparer.Ordinal) {
            { Entry, Tuple.Create(Encoding.UTF8.GetBytes(html), "text/html; charset=utf-8") }
        };
        foreach (System.Text.RegularExpressions.Match match in System.Text.RegularExpressions.Regex.Matches(
                html, "(?:src|href)=\"\\./assets/([a-zA-Z0-9_.-]+\\.(?:js|css))\"")) {
            string file = match.Groups[1].Value;
            if (file.Contains("..")) throw new InvalidOperationException();
            assets.Add(Origin + "/assets/" + file, Tuple.Create(
                File.ReadAllBytes(Path.Combine(install, "resources", "dist", "assets", file)),
                file.EndsWith(".js", StringComparison.Ordinal) ? "text/javascript; charset=utf-8" : "text/css; charset=utf-8"));
        }
        if (assets.Count != 3) throw new InvalidOperationException();
        core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All, CoreWebView2WebResourceRequestSourceKinds.All);
        core.WebResourceRequested += (s, e) => {
            Tuple<byte[], string> data;
            if (e.Request.Method == "GET" && assets.TryGetValue(e.Request.Uri, out data)) {
                e.Response = environment.CreateWebResourceResponse(new MemoryStream(data.Item1, false), 200, "OK",
                    "Content-Type: " + data.Item2 + "\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
                    + "Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'\r\n");
            } else e.Response = environment.CreateWebResourceResponse(null, 403, "Blocked", "Cache-Control: no-store\r\n");
        };
        core.WebMessageReceived += FromView;
    }

    private void FromView(object sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        if (e.Source != Entry || view.CoreWebView2.Source != Entry || stopping || host == null || host.HasExited)
            return;
        int id = 0;
        try {
            string message = e.WebMessageAsJson;
            if (Encoding.UTF8.GetByteCount(message) >= InputLimit) return;
            var request = json.Deserialize<Dictionary<string, object>>(message);
            if (request.Count != 3 || !(request["body"] is Dictionary<string, object>)) return;
            id = (int)request["id"];
            var action = (string)request["action"];
            if (!Actions.Contains(action)) throw new InvalidOperationException();
            if (action == "fc-connection-open") {
                if (args.Length != 4 || fileDialogOpen || ((Dictionary<string, object>)request["body"]).Count != 0)
                    throw new InvalidOperationException();
                using (var file = new OpenFileDialog { Title = "Choose existing private FC configuration",
                        Filter = "FC configuration (*.env;*.txt)|*.env;*.txt|All files (*.*)|*.*",
                        CheckFileExists = true, Multiselect = false, RestoreDirectory = true }) {
                    fileDialogOpen = true;
                    DialogResult choice;
                    try { choice = file.ShowDialog(this); } finally { fileDialogOpen = false; }
                    if (choice != DialogResult.OK) {
                        Post("{\"id\":" + id + ",\"value\":{\"cancelled\":true}}");
                        return;
                    }
                    request["action"] = "fc-import-file";
                    request["body"] = new Dictionary<string, string> { { "path", file.FileName } };
                    message = json.Serialize(request);
                }
            }
            // Write the original UTF-8 transport, without a code-page or BOM conversion.
            byte[] data = new UTF8Encoding(false, true).GetBytes(message + "\n");
            if (data.Length > InputLimit) throw new InvalidOperationException();
            host.StandardInput.BaseStream.Write(data, 0, data.Length);
            host.StandardInput.BaseStream.Flush();
        } catch (Exception) {
            if (!stopping) Post("{\"id\":" + id + ",\"error\":\"LOCAL_OPERATION_FAILED\"}");
        }
    }

    private async Task ReadReplies()
    {
        string line;
        while ((line = await host.StandardOutput.ReadLineAsync()) != null && !stopping)
            Post(line);
        if (!stopping) Fail();
    }

    private void Post(string jsonMessage)
    {
        if (!stopping && view.CoreWebView2 != null && view.CoreWebView2.Source == Entry)
            view.CoreWebView2.PostWebMessageAsJson(jsonMessage);
    }

    private void Fail()
    {
        cover.Text = "FRAG Review is unavailable.\nCheck the matching Host, WebView2 Runtime and single project instance.";
        cover.Visible = true;
        cover.BringToFront();
        StopHost();
    }

    private void StopHost()
    {
        if (stopping) return;
        stopping = true;
        view.Dispose();
        if (host != null) {
            try {
                host.StandardInput.Close();
                if (!host.WaitForExit(2000)) host.Kill();
            } catch (InvalidOperationException) {}
            host.Dispose();
        }
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        StopHost();
        base.OnFormClosed(e);
    }

    private static string Quote(string path)
    {
        if (path.IndexOf('"') >= 0) throw new ArgumentException();
        return "\"" + path.TrimEnd('\\', '/') + "\"";
    }
}
