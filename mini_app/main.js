// AVENGERS MINI: a small transparent window that floats above every app and shows the active hero (upper body) with live status.
// The picture itself is lab/mini.html, served by avengers_lab.py; this file only provides the window: transparent, always on top,
// never takes keyboard focus, click-through except on the hero and the card, draggable, hidden from screenshots (so the agent's
// own screen reading does not see it).  Tray icon / Ctrl+Alt+M: Auto, Outside the lab, Hidden.
const { app, BrowserWindow, Tray, Menu, ipcMain, screen, nativeImage, globalShortcut } = require('electron');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { spawn } = require('child_process');
const LOG = path.join(os.tmpdir(), 'avengers_mini.log');   // look here if the window does not appear
const log = (...a) => { try { fs.appendFileSync(LOG, new Date().toISOString().slice(11, 19) + '  ' + a.join(' ') + '\n'); } catch (e) { /* ignore */ } };
try { fs.writeFileSync(LOG, ''); } catch (e) { /* ignore */ }
process.on('uncaughtException', (e) => log('UNCAUGHT', e && e.stack || e));

const PORT = process.env.AVENGERS_LAB_PORT || '8765';
const ORIGIN = `http://127.0.0.1:${PORT}`;
const SCALE = Math.min(1.5, Math.max(0.3, parseFloat(process.env.AVENGERS_MINI_SCALE) || 0.6));   // 0.6 = 40% smaller than before (set AVENGERS_MINI_SCALE=1 for the old size)
const W = Math.round(360 * SCALE), H = Math.round(500 * SCALE), LINGER_MS = 30000;
let locked = false, win = null, tray = null, mode = 'outside', prevMode = 'outside', labFront = false, active = false, lastActive = 0, dragTimer = null, fg = null;

if (!app.requestSingleInstanceLock()) app.quit();   // a mini window is already running

const posFile = () => path.join(app.getPath('userData'), 'position.json'), modeFile = () => path.join(app.getPath('userData'), 'mode.json');
const lockFile = () => path.join(app.getPath('userData'), 'lock.json');
function loadLock() { try { locked = !!JSON.parse(fs.readFileSync(lockFile(), 'utf8')).locked; } catch (e) { /* first run */ } }
function setLocked(v) { locked = !!v; try { fs.writeFileSync(lockFile(), JSON.stringify({ locked })); } catch (e) { /* ignore */ } log('locked ->', locked); if (win && !win.isDestroyed()) win.webContents.send('mini:lock', locked); buildTray(); }
function loadMode() { try { const m = JSON.parse(fs.readFileSync(modeFile(), 'utf8')).mode; if (['auto', 'outside', 'hidden'].includes(m)) { mode = m; prevMode = m === 'hidden' ? 'outside' : m; } } catch (e) { /* first run */ } }
function startPosition() {
  const wa = screen.getPrimaryDisplay().workArea;
  let p = { x: wa.x + wa.width - W - 16, y: wa.y + wa.height - H + 8 };   // bottom-right corner
  try {
    const s = JSON.parse(fs.readFileSync(posFile(), 'utf8'));
    s.x += (s.w || 360) - W; s.y += (s.h || 500) - H;   // the window size changed: keep its bottom-right corner where it was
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
  win.webContents.on('did-fail-load', (e, code, desc) => { log('page failed to load:', code, desc); setTimeout(load, 2000); });
  win.webContents.on('did-finish-load', () => { win.webContents.setZoomFactor(SCALE); win.webContents.send('mini:lock', locked); log('page loaded', ORIGIN + '/mini.html', 'scale', SCALE); });   // zoom shrinks the hero and the card together
  win.webContents.on('console-message', (e, level, msg) => { if (level >= 2) log('page', level === 3 ? 'ERROR' : 'warn', String(msg).slice(0, 300)); });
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
  if (want && !win.isVisible()) { win.showInactive(); log('shown (front window is not the lab)'); }
  else if (!want && win.isVisible()) { win.hide(); log('hidden: mode=' + mode + ' labFront=' + labFront + ' active=' + active); }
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
    fg.stdout.on('data', (d) => { buf += d; let i; while ((i = buf.indexOf('\n')) >= 0) { const t = buf.slice(0, i).trim(), was = labFront; labFront = /AVENGERS LAB/i.test(t); if (labFront !== was) log('front window:', JSON.stringify(t), '-> lab in front =', labFront); buf = buf.slice(i + 1); } });
    fg.stderr.on('data', (d) => log('foreground watcher error:', String(d).slice(0, 200)));
    fg.on('exit', () => { fg = null; labFront = false; });
  } catch (e) { labFront = false; }
}

function setMode(m) { mode = m; if (m !== 'hidden') prevMode = m; try { fs.writeFileSync(modeFile(), JSON.stringify({ mode })); } catch (e) { /* ignore */ } log('mode ->', m); buildTray(); apply(); }
function buildTray() {
  const item = (label, m) => ({ label, type: 'radio', checked: mode === m, click: () => setMode(m) });
  if (!tray) {
    let icon = nativeImage.createFromPath(path.join(__dirname, '..', 'lab', 'logo.png'));
    icon = icon.isEmpty() ? nativeImage.createEmpty() : icon.resize({ width: 16, height: 16 });
    tray = new Tray(icon); tray.setToolTip('AVENGERS MINI (Ctrl+Alt+M shows / hides)');
    tray.on('click', () => setMode(mode === 'hidden' ? prevMode : 'hidden'));
  }
  tray.setContextMenu(Menu.buildFromTemplate([
    item('Always show when I am in another app', 'outside'), item('Only while the team works (30 s after)', 'auto'), item('Hidden', 'hidden'),
    { label: 'Fixed (lock position)', type: 'checkbox', checked: locked, click: (mi) => setLocked(mi.checked) },
    { type: 'separator' }, { label: 'Close the mini window', click: () => app.quit() },
  ]));
}

const fromOurPage = (e) => !!e.senderFrame && e.senderFrame.url.startsWith(ORIGIN + '/');
ipcMain.on('mini:ignore', (e, on) => { if (fromOurPage(e) && win && !win.isDestroyed()) win.setIgnoreMouseEvents(!!on, { forward: true }); });
ipcMain.on('mini:active', (e, on) => { if (!fromOurPage(e)) return; active = !!on; if (on) lastActive = Date.now(); });
ipcMain.on('mini:hide', (e) => { if (fromOurPage(e)) setMode('hidden'); });
ipcMain.on('mini:offline', (e) => { if (fromOurPage(e)) app.quit(); });
ipcMain.on('mini:menu', (e) => {   // right-click on the hero or the card: native menu, so it works even though this window never takes focus
  if (!fromOurPage(e) || !win || win.isDestroyed()) return;
  win.setIgnoreMouseEvents(false);
  Menu.buildFromTemplate([
    { label: 'Slide (move anywhere)', type: 'radio', checked: !locked, click: () => setLocked(false) },
    { label: 'Fixed (lock here)', type: 'radio', checked: locked, click: () => setLocked(true) },
    { type: 'separator' },
    { label: 'Close (Ctrl+Alt+M shows it again)', click: () => setMode('hidden') },
  ]).popup({ window: win });
});
ipcMain.on('mini:drag', (e, on) => {
  if (!fromOurPage(e) || !win || win.isDestroyed()) return;
  if (locked && on) return;
  clearInterval(dragTimer); dragTimer = null;
  if (!on) { const [x, y] = win.getPosition(); try { fs.writeFileSync(posFile(), JSON.stringify({ x, y, w: W, h: H })); } catch (err) { /* not important */ } return; }
  const c0 = screen.getCursorScreenPoint(), [x0, y0] = win.getPosition();
  dragTimer = setInterval(() => { const c = screen.getCursorScreenPoint(); win.setBounds({ x: x0 + c.x - c0.x, y: y0 + c.y - c0.y, width: W, height: H }); }, 16);   // setBounds, not setPosition: keeps the size fixed on scaled screens
});

app.on('second-instance', () => { if (mode === 'hidden') setMode(prevMode); });
app.whenReady().then(() => {
  loadMode(); loadLock(); log('started, mode =', mode, ' lab =', ORIGIN);
  createWindow();
  setInterval(apply, 400);   // before anything that could fail
  try { buildTray(); } catch (e) { log('tray failed:', e && e.message); }
  try { watchForeground(); } catch (e) { log('foreground watcher failed:', e && e.message); }
  try { globalShortcut.register('Control+Alt+M', () => setMode(mode === 'hidden' ? prevMode : 'hidden')); } catch (e) { log('shortcut failed:', e && e.message); }
});
app.on('window-all-closed', () => app.quit());
app.on('will-quit', () => { globalShortcut.unregisterAll(); try { if (fg) fg.kill(); } catch (e) { /* gone already */ } });
