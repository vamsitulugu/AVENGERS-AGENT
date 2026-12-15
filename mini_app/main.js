// AVENGERS MINI: a small transparent window that floats above every app and shows the active hero (upper body) with live status.
// The picture itself is lab/mini.html, served by avengers_lab.py; this file only provides the window: transparent, always on top,
// never takes keyboard focus, click-through except on the hero and the card, draggable, hidden from screenshots (so the agent's
// own screen reading does not see it).  Tray icon: Always show / Only while the team works.  The X on the card (or right-click > Close) closes it.
const { app, BrowserWindow, Tray, Menu, ipcMain, screen, nativeImage } = require('electron');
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
const HEAD = Math.min(1.6, Math.max(1, parseFloat(process.env.AVENGERS_MINI_HEADROOM) || 1.2));   // 1.2 = 20% taller: room above the head so breathing never clips it (the hero itself keeps the same size)
const W = Math.round(360 * SCALE), H = Math.round(500 * HEAD * SCALE), LINGER_MS = 30000;
let ignoring = true, dragBeat = 0, cursorTimer = null, locked = false, win = null, tray = null, mode = 'outside', prevMode = 'outside', labFront = false, active = false, lastActive = 0, dragTimer = null, fg = null;

if (!app.requestSingleInstanceLock()) app.quit();   // a mini window is already running

const posFile = () => path.join(app.getPath('userData'), 'position.json'), modeFile = () => path.join(app.getPath('userData'), 'mode.json');
const lockFile = () => path.join(app.getPath('userData'), 'lock.json');
function loadLock() { try { locked = !!JSON.parse(fs.readFileSync(lockFile(), 'utf8')).locked; } catch (e) { /* first run */ } }
function setLocked(v) { locked = !!v; try { fs.writeFileSync(lockFile(), JSON.stringify({ locked })); } catch (e) { /* ignore */ } log('locked ->', locked); if (win && !win.isDestroyed()) win.webContents.send('mini:lock', locked); buildTray(); }
function loadMode() { try { const m = JSON.parse(fs.readFileSync(modeFile(), 'utf8')).mode; if (['auto', 'outside'].includes(m)) { mode = m; prevMode = m; } } catch (e) { /* first run */ } }   // a saved 'hidden' from older versions is ignored: it always starts visible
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

function setIgnore(on) { if (!win || win.isDestroyed() || ignoring === !!on) return; ignoring = !!on; win.setIgnoreMouseEvents(ignoring, { forward: true }); }
function win0Cache() { require('electron').session.defaultSession.clearCache().catch(() => {}); }   // never show an old copy of the mini page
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
  win.setIgnoreMouseEvents(true, { forward: true }); ignoring = true;
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e, url) => { if (!url.startsWith(ORIGIN + '/')) e.preventDefault(); });
  const load = () => { if (win && !win.isDestroyed()) win.loadURL(`${ORIGIN}/mini.html?t=${Date.now()}`).catch(() => setTimeout(load, 2000)); };
  win.webContents.on('did-fail-load', (e, code, desc) => { log('page failed to load:', code, desc); setTimeout(load, 2000); });
  win.webContents.on('did-finish-load', () => { win.webContents.setZoomFactor(SCALE); win.webContents.send('mini:lock', locked); log('page loaded', ORIGIN + '/mini.html', 'scale', SCALE); });   // zoom shrinks the hero and the card together
  // Electron 35+ passes one event object (event.level is a word, event.message the text); older versions pass (event, level, message).
  // A listener written with (...args) works on both and does not trigger the "arguments are deprecated" warning in the terminal.
  win.webContents.on('console-message', (...a) => {
    const ev = a[0] || {}, modern = typeof ev.message === 'string', msg = String(modern ? ev.message : a[2]), lv = modern ? ev.level : a[1];
    const n = typeof lv === 'number' ? lv : ({ debug: 0, info: 1, warning: 2, error: 3 }[lv] ?? 1);
    if (n >= 2) log('page', n === 3 ? 'ERROR' : 'warn', msg.slice(0, 300));
    else if (msg.startsWith('[mini]')) log('page', msg.slice(0, 300));   // progress lines from the page, so the log shows what it is waiting for
  });
  win.webContents.on('render-process-gone', (e, d) => { log('page process gone:', d && d.reason); setTimeout(load, 1000); });
  win.webContents.on('unresponsive', () => { log('page unresponsive: reloading'); load(); });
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
  if (want && !win.isVisible()) { win.showInactive(); try { win.webContents.invalidate(); win.webContents.send('mini:shown'); } catch (e) { /* ignore */ } log('shown (front window is not the lab)'); }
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
    tray = new Tray(icon); tray.setToolTip('AVENGERS MINI');
    tray.on('click', () => tray.popUpContextMenu());
  }
  tray.setContextMenu(Menu.buildFromTemplate([
    item('Always show when I am in another app', 'outside'), item('Only while the team works (30 s after)', 'auto'),
    { label: 'Fixed (lock position)', type: 'checkbox', checked: locked, click: (mi) => setLocked(mi.checked) },
    { type: 'separator' }, { label: 'Close the mini window', click: () => app.quit() },
  ]));
}

const fromOurPage = (e) => !!e.senderFrame && e.senderFrame.url.startsWith(ORIGIN + '/');
ipcMain.on('mini:ignore', (e, on) => { if (fromOurPage(e) && !dragTimer) setIgnore(on); });
ipcMain.on('mini:active', (e, on) => { if (!fromOurPage(e)) return; active = !!on; if (on) lastActive = Date.now(); });
ipcMain.on('mini:close', (e) => { log('close clicked, from our page =', fromOurPage(e)); if (fromOurPage(e)) { log('closed from the X button'); app.quit(); } });
ipcMain.on('mini:offline', (e) => { if (fromOurPage(e)) app.quit(); });
ipcMain.on('mini:menu', (e) => {   // right-click on the hero or the card: native menu, so it works even though this window never takes focus
  if (!fromOurPage(e) || !win || win.isDestroyed()) return;
  setIgnore(false);
  Menu.buildFromTemplate([
    { label: 'Slide (move anywhere)', type: 'radio', checked: !locked, click: () => setLocked(false) },
    { label: 'Fixed (lock here)', type: 'radio', checked: locked, click: () => setLocked(true) },
    { type: 'separator' },
    { label: 'Close the mini window', click: () => { log('closed from the menu'); app.quit(); } },
  ]).popup({ window: win, callback: () => { ignoring = false; } });   // after the menu closes the page decides again within 40 ms
});
function endDrag() {
  if (!dragTimer) return;
  clearInterval(dragTimer); dragTimer = null;
  if (win && !win.isDestroyed()) { const [x, y] = win.getPosition(); try { fs.writeFileSync(posFile(), JSON.stringify({ x, y, w: W, h: H })); } catch (err) { /* not important */ } }
  log('drag end');
}
ipcMain.on('mini:dragbeat', (e) => { if (fromOurPage(e)) dragBeat = Date.now(); });   // the page says "still dragging" every 200 ms; no beat for 1.5 s = the mouse-up was lost, so stop
ipcMain.on('mini:drag', (e, on) => {
  if (!fromOurPage(e) || !win || win.isDestroyed()) return;
  if (!on) { endDrag(); return; }
  if (locked) { log('drag ignored: locked'); return; }
  endDrag(); setIgnore(false); dragBeat = Date.now();
  const c0 = screen.getCursorScreenPoint(), [x0, y0] = win.getPosition(); log('drag start');
  dragTimer = setInterval(() => {
    if (!win || win.isDestroyed() || Date.now() - dragBeat > 1500) { endDrag(); return; }
    const c = screen.getCursorScreenPoint(); win.setBounds({ x: x0 + c.x - c0.x, y: y0 + c.y - c0.y, width: W, height: H });   // setBounds, not setPosition: keeps the size fixed on scaled screens
  }, 16);
});

// Hover detection does not depend on Windows forwarding mouse-moves to a click-through window (that is what made dragging fail now and then):
// every 40 ms the shell reads the cursor itself and tells the page where it is inside the window; the page answers whether it is over the hero or the card.
function watchCursor() {
  let wasIn = false;
  cursorTimer = setInterval(() => {
    if (!win || win.isDestroyed() || !win.isVisible() || dragTimer) return;
    const c = screen.getCursorScreenPoint(), b = win.getBounds(), inside = c.x >= b.x && c.x < b.x + b.width && c.y >= b.y && c.y < b.y + b.height;
    if (inside) win.webContents.send('mini:cursor', { x: (c.x - b.x) / SCALE, y: (c.y - b.y) / SCALE });   // page pixels = window pixels / zoom
    else if (wasIn) setIgnore(true);
    wasIn = inside;
  }, 40);
}

app.whenReady().then(() => {
  loadMode(); locked = false; log('started, mode =', mode, 'locked =', locked, ' lab =', ORIGIN);   // always starts in Slide mode: a saved "Fixed" made dragging look broken
  try { win0Cache(); } catch (e) { /* ignore */ }
  createWindow();
  setInterval(apply, 400);   // before anything that could fail
  watchCursor();
  try { buildTray(); } catch (e) { log('tray failed:', e && e.message); }
  try { watchForeground(); } catch (e) { log('foreground watcher failed:', e && e.message); }
});
app.on('window-all-closed', () => app.quit());
app.on('will-quit', () => { try { clearInterval(cursorTimer); clearInterval(dragTimer); } catch (e) { /* ignore */ } try { if (fg) fg.kill(); } catch (e) { /* gone already */ } });
