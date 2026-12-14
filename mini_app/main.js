// AVENGERS MINI: a small transparent window that floats above every app and shows the active hero (upper body) with live status.
// The picture itself is lab/mini.html, served by avengers_lab.py; this file only provides the window: transparent, always on top,
// never takes keyboard focus, click-through except on the hero and the card, draggable, hidden from screenshots (so the agent's
// own screen reading does not see it).  Tray icon / Ctrl+Alt+M: Auto, Outside the lab, Hidden.
const { app, BrowserWindow, Tray, Menu, ipcMain, screen, nativeImage, globalShortcut } = require('electron');
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');

const PORT = process.env.AVENGERS_LAB_PORT || '8765';
const ORIGIN = `http://127.0.0.1:${PORT}`;
const W = 360, H = 500, LINGER_MS = 30000;
let win = null, tray = null, mode = 'auto', prevMode = 'auto', labFront = false, active = false, lastActive = 0, dragTimer = null, fg = null;

if (!app.requestSingleInstanceLock()) app.quit();   // a mini window is already running

const posFile = () => path.join(app.getPath('userData'), 'position.json');
function startPosition() {
  const wa = screen.getPrimaryDisplay().workArea;
  let p = { x: wa.x + wa.width - W - 16, y: wa.y + wa.height - H + 8 };   // bottom-right corner
  try {
    const s = JSON.parse(fs.readFileSync(posFile(), 'utf8'));
    if (screen.getAllDisplays().some((d) => s.x + 60 > d.bounds.x && s.x < d.bounds.x + d.bounds.width - 60 && s.y + 60 > d.bounds.y && s.y < d.bounds.y + d.bounds.height - 60)) p = s;
  } catch (e) { /* first run */ }
  return p;
}

function createWindow() {
  const p = startPosition();
  win = new BrowserWindow({
    width: W, height: H, x: p.x, y: p.y, show: false, frame: false, transparent: true, backgroundColor: '#00000000', hasShadow: false,
    resizable: false, maximizable: false, minimizable: false, fullscreenable: false, skipTaskbar: true, alwaysOnTop: true,
    focusable: false,   // clicking it never steals the keyboard from the app you are working in
    title: 'AVENGERS MINI',   // must not contain "AVENGERS LAB": the lab uses that title to know its own window is open
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true, backgroundThrottling: false, spellcheck: false },
  });
  win.setMenuBarVisibility(false);
  win.setAlwaysOnTop(true, 'screen-saver');
  win.setVisibleOnAllWorkspaces(true);
  if (process.env.AVENGERS_MINI_CAPTURE !== '1') win.setContentProtection(true);   // keep it out of screenshots / screen recording (AVENGERS_MINI_CAPTURE=1 to allow)
  win.setIgnoreMouseEvents(true, { forward: true });
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e, url) => { if (!url.startsWith(ORIGIN + '/')) e.preventDefault(); });
  const load = () => { if (win && !win.isDestroyed()) win.loadURL(`${ORIGIN}/mini.html`).catch(() => setTimeout(load, 2000)); };
  win.webContents.on('did-fail-load', () => setTimeout(load, 2000));
  load();
}

function wanted() {
  if (mode === 'hidden') return false;
  if (labFront) return false;                                  // you are looking at the AVENGERS window itself
  if (mode === 'outside') return true;
  return active || Date.now() - lastActive < LINGER_MS;        // auto: while the team works or talks, and a little after
}
function apply() {
  if (!win || win.isDestroyed()) return;
  const want = wanted();
  if (want && !win.isVisible()) win.showInactive();
  else if (!want && win.isVisible()) win.hide();
}

// Which window is in front? A tiny PowerShell loop prints its title; "AVENGERS LAB" in front = hide the mini.
function watchForeground() {
  const script = `
Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices;
public class FG { [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n); }
"@
while ($true) { $sb = New-Object System.Text.StringBuilder 256; [void][FG]::GetWindowText([FG]::GetForegroundWindow(), $sb, 256); [Console]::Out.WriteLine($sb.ToString()); [Console]::Out.Flush(); Start-Sleep -Milliseconds 500 }`;
  try {
    fg = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-EncodedCommand', Buffer.from(script, 'utf16le').toString('base64')], { windowsHide: true });
    let buf = '';
    fg.stdout.on('data', (d) => { buf += d; let i; while ((i = buf.indexOf('\n')) >= 0) { labFront = /AVENGERS LAB/i.test(buf.slice(0, i)); buf = buf.slice(i + 1); } });
    fg.on('exit', () => { fg = null; labFront = false; });
  } catch (e) { labFront = false; }
}

function setMode(m) { mode = m; if (m !== 'hidden') prevMode = m; buildTray(); apply(); }
function buildTray() {
  const item = (label, m) => ({ label, type: 'radio', checked: mode === m, click: () => setMode(m) });
  if (!tray) {
    let icon = nativeImage.createFromPath(path.join(__dirname, '..', 'lab', 'logo.png'));
    icon = icon.isEmpty() ? nativeImage.createEmpty() : icon.resize({ width: 16, height: 16 });
    tray = new Tray(icon); tray.setToolTip('AVENGERS MINI (Ctrl+Alt+M shows / hides)');
    tray.on('click', () => setMode(mode === 'hidden' ? prevMode : 'hidden'));
  }
  tray.setContextMenu(Menu.buildFromTemplate([
    item('Auto: show while the team works (outside the lab)', 'auto'), item('Always show outside the lab', 'outside'), item('Hidden', 'hidden'),
    { type: 'separator' }, { label: 'Close the mini window', click: () => app.quit() },
  ]));
}

const fromOurPage = (e) => !!e.senderFrame && e.senderFrame.url.startsWith(ORIGIN + '/');
ipcMain.on('mini:ignore', (e, on) => { if (fromOurPage(e) && win && !win.isDestroyed()) win.setIgnoreMouseEvents(!!on, { forward: true }); });
ipcMain.on('mini:active', (e, on) => { if (!fromOurPage(e)) return; active = !!on; if (on) lastActive = Date.now(); });
ipcMain.on('mini:hide', (e) => { if (fromOurPage(e)) setMode('hidden'); });
ipcMain.on('mini:offline', (e) => { if (fromOurPage(e)) app.quit(); });
ipcMain.on('mini:drag', (e, on) => {
  if (!fromOurPage(e) || !win || win.isDestroyed()) return;
  clearInterval(dragTimer); dragTimer = null;
  if (!on) { const [x, y] = win.getPosition(); try { fs.writeFileSync(posFile(), JSON.stringify({ x, y })); } catch (err) { /* not important */ } return; }
  const c0 = screen.getCursorScreenPoint(), [x0, y0] = win.getPosition();
  dragTimer = setInterval(() => { const c = screen.getCursorScreenPoint(); win.setBounds({ x: x0 + c.x - c0.x, y: y0 + c.y - c0.y, width: W, height: H }); }, 16);   // setBounds, not setPosition: keeps the size fixed on scaled screens
});

app.on('second-instance', () => { if (mode === 'hidden') setMode(prevMode); });
app.whenReady().then(() => {
  createWindow(); buildTray(); watchForeground();
  setInterval(apply, 400);
  globalShortcut.register('Control+Alt+M', () => setMode(mode === 'hidden' ? prevMode : 'hidden'));
});
app.on('window-all-closed', () => app.quit());
app.on('will-quit', () => { globalShortcut.unregisterAll(); try { if (fg) fg.kill(); } catch (e) { /* gone already */ } });
