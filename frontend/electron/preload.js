// Preload bridge — exposes a tiny, safe API surface to the renderer.
// We intentionally keep this minimal: the renderer should only be able to
// nudge mouse-passthrough and listen for status events.

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('hsbg', {
  setClickThrough(value) {
    ipcRenderer.send('overlay:set-click-through', value);
  },
  onReady(cb) {
    ipcRenderer.on('overlay:ready', (_e, payload) => cb(payload));
  },
  onClickThroughChange(cb) {
    ipcRenderer.on('overlay:click-through', (_e, payload) => cb(payload));
  },
});
