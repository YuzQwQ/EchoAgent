const { execFile } = require('node:child_process');
const path = require('node:path');
const { promisify } = require('node:util');

const execute = promisify(execFile);
const NATIVE_STATUSES = new Set(['foreground', 'background', 'minimized']);

// Windows PowerShell is available without a Node native addon. Keep the script in
// this module so Electron can use it from an asar without unpacking a helper file.
const command = Buffer.from(`
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;

public static class EchoWindowInventory {
    private delegate bool EnumWindowsCallback(IntPtr hwnd, IntPtr parameter);
    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool EnumWindows(EnumWindowsCallback callback, IntPtr parameter);
    [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern IntPtr GetShellWindow();
    [DllImport("user32.dll")] private static extern IntPtr GetWindow(IntPtr hwnd, uint command);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowLong(IntPtr hwnd, int index);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr hwnd, StringBuilder text, int limit);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetClassName(IntPtr hwnd, StringBuilder text, int limit);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int processId);
    [DllImport("dwmapi.dll")]
    private static extern int DwmGetWindowAttribute(IntPtr hwnd, int attribute, out int value, int size);

    public class WindowEntry {
        public string handle { get; set; }
        public string status { get; set; }
        public string title { get; set; }
        public string appName { get; set; }
        public int processId { get; set; }
        public uint threadId { get; set; }
        public string processStart { get; set; }
    }

    private class ProcessEntry {
        public string AppName;
        public string Start;
    }

    public static WindowEntry[] Read(int echoProcessId) {
        const int ExtendedStyle = -20;
        const int ToolWindow = 0x80;
        const int AppWindow = 0x40000;
        const int NoActivate = 0x8000000;
        const int GetOwner = 4;
        const int Cloaked = 14;
        var result = new List<WindowEntry>();
        var processes = new Dictionary<int, ProcessEntry>();
        IntPtr foreground = GetForegroundWindow();
        IntPtr shell = GetShellWindow();
        bool success = EnumWindows(delegate(IntPtr hwnd, IntPtr unused) {
            if (!IsWindowVisible(hwnd) || hwnd == shell) return true;
            int cloaked;
            if (DwmGetWindowAttribute(hwnd, Cloaked, out cloaked, sizeof(int)) == 0 && cloaked != 0) return true;
            int processId;
            uint threadId = GetWindowThreadProcessId(hwnd, out processId);
            if (threadId == 0) return true;
            ProcessEntry process;
            if (!processes.TryGetValue(processId, out process)) {
                process = ReadProcess(processId);
                processes.Add(processId, process);
            }
            string title = null;
            int style = GetWindowLong(hwnd, ExtendedStyle);
            if (processId != echoProcessId && (style & (ToolWindow | NoActivate)) == 0 &&
                ((style & AppWindow) != 0 || GetWindow(hwnd, GetOwner) == IntPtr.Zero)) {
                var className = new StringBuilder(64);
                GetClassName(hwnd, className, className.Capacity);
                string windowClass = className.ToString();
                if (windowClass != "Progman" && windowClass != "WorkerW" &&
                    windowClass != "Shell_TrayWnd" && windowClass != "Shell_SecondaryTrayWnd") {
                    var text = new StringBuilder(161);
                    if (GetWindowText(hwnd, text, text.Capacity) > 0) title = text.ToString();
                }
            }
            result.Add(new WindowEntry {
                handle = hwnd.ToInt64().ToString(CultureInfo.InvariantCulture),
                status = IsIconic(hwnd) ? "minimized" : hwnd == foreground ? "foreground" : "background",
                title = title,
                appName = process.AppName,
                processId = processId,
                threadId = threadId,
                processStart = process.Start
            });
            return true;
        }, IntPtr.Zero);
        if (!success) throw new Win32Exception(Marshal.GetLastWin32Error());
        return result.ToArray();
    }

    private static ProcessEntry ReadProcess(int processId) {
        var entry = new ProcessEntry();
        try {
            using (Process process = Process.GetProcessById(processId)) {
                entry.AppName = process.ProcessName;
                entry.Start = process.StartTime.ToUniversalTime().Ticks.ToString(CultureInfo.InvariantCulture);
            }
        } catch (ArgumentException) {
        } catch (InvalidOperationException) {
        } catch (Win32Exception) {
        }
        return entry;
    }
}
'@
ConvertTo-Json -InputObject ([EchoWindowInventory]::Read([int]$env:ECHO_WINDOW_INVENTORY_PARENT_PID)) -Compress
`, 'utf16le').toString('base64');

async function readNativeInventory() {
    if (process.platform !== 'win32') return null;
    const executable = path.win32.join(
        process.env.SystemRoot || 'C:\\Windows', 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe',
    );
    const { stdout } = await execute(executable, ['-NoLogo', '-NoProfile', '-NonInteractive', '-EncodedCommand', command], {
        env: { ...process.env, ECHO_WINDOW_INVENTORY_PARENT_PID: String(process.pid) },
        windowsHide: true,
        timeout: 2500,
        maxBuffer: 256 * 1024,
    });
    return stdout;
}

function boundedText(value, length) {
    return typeof value === 'string' ? value.replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, length) : '';
}

function parseInventory(output) {
    const rows = JSON.parse(output);
    if (!Array.isArray(rows)) return null;
    const windows = new Map();
    for (const row of rows) {
        if (typeof row?.handle !== 'string' || !/^-?[1-9]\d{0,19}$/.test(row.handle) || !NATIVE_STATUSES.has(row.status)) continue;
        const title = boundedText(row.title, 160);
        const appName = boundedText(row.appName, 80);
        const hasIdentity = Number.isInteger(row.processId) && row.processId > 0 && row.processId <= 0x7fffffff
            && Number.isInteger(row.threadId) && row.threadId > 0 && row.threadId <= 0xffffffff
            && typeof row.processStart === 'string' && /^[1-9]\d{0,18}$/.test(row.processStart);
        const identity = hasIdentity ? `${row.processId}:${row.threadId}:${row.processStart}` : '';
        windows.set(row.handle, { status: row.status, title, appName, identity });
    }
    return windows;
}

function createWindowInventoryReader(read = readNativeInventory) {
    let pending = null;
    let queued = null;
    function start() {
        pending = Promise.resolve().then(read).then(parseInventory)
            .catch(() => null).finally(() => { pending = null; });
        return pending;
    }
    return ({ fresh = false } = {}) => {
        if (!pending) return start();
        if (!fresh) return pending;
        // Identity checks after a user action must not reuse a read that started
        // before it. Coalesce all such waiters into one follow-up native read.
        if (!queued) {
            queued = pending.then(() => {
                queued = null;
                return pending || start();
            });
        }
        return queued;
    };
}

module.exports = { createWindowInventoryReader, readWindowInventory: createWindowInventoryReader() };
