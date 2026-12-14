// The only things the mini page may ask of the desktop shell. Nothing else of Node/Electron is exposed to the page.
const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('miniApi', {
  ignoreMouse: (on) => ipcRenderer.send('mini:ignore', !!on),   // true = clicks pass through to the app underneath
  drag: (on) => ipcRenderer.send('mini:drag', !!on),
  activity: (on) => ipcRenderer.send('mini:active', !!on),      // the team is working / talking right now
  hide: () => ipcRenderer.send('mini:hide'),
  offline: () => ipcRenderer.send('mini:offline'),               // the lab server is gone: close
});
