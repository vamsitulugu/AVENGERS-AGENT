// The only things the mini page may ask of the desktop shell. Nothing else of Node/Electron is exposed to the page.
const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('miniApi', {
  ignoreMouse: (on) => ipcRenderer.send('mini:ignore', !!on),   // true = clicks pass through to the app underneath
  drag: (on) => ipcRenderer.send('mini:drag', !!on),
  dragBeat: () => ipcRenderer.send('mini:dragbeat'),             // while dragging: "still holding"
  onCursor: (cb) => ipcRenderer.on('mini:cursor', (e, p) => cb(p)),   // the shell reads the cursor and tells the page where it is
  onShown: (cb) => ipcRenderer.on('mini:shown', () => cb()),     // the window was just shown again: repaint
  activity: (on) => ipcRenderer.send('mini:active', !!on),      // the team is working / talking right now
  close: () => ipcRenderer.send('mini:close'),                   // the X on the card: close the mini window
  menu: () => ipcRenderer.send('mini:menu'),                      // right-click: the shell shows the native menu (Slide / Fixed / Close)
  onLock: (cb) => ipcRenderer.on('mini:lock', (e, v) => cb(!!v)),   // the shell tells the page whether the window is locked
  offline: () => ipcRenderer.send('mini:offline'),               // the lab server is gone: close
});
