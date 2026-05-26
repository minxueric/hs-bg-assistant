// Electron main process: opens a transparent, click-through, always-on-top
// window that hosts the React overlay. The overlay connects to the Python
// backend over WebSocket on 127.0.0.1:8765 (default).

const { app, BrowserWindow, ipcMain, globalShortcut, screen } = require('electron');
const path = require('path');

let win = null;
let clickThrough = true;

function createWindow() {
  const { workArea } = screen.getPrimaryDisplay();
  win = new BrowserWindow({
    x: workArea.x + workArea.width - 360,
    y: workArea.y + 40,
    width: 340,
    height: 540,
    frame: false,
    transparent: true,
    resizable: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    hasShadow: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  win.setIgnoreMouseEvents(true, { forward: true });
  win.setAlwaysOnTop(true, 'screen-saver');

  // Load the bundled UI; fall back to the Vite dev server if HSBG_DEV is set.
  if (process.env.HSBG_DEV === '1') {
    win.loadURL('http://localhost:5173');
  } else {
    win.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  }

  win.webContents.on('did-finish-load', () => {
    win.webContents.send('overlay:ready', { clickThrough });
  });
}

app.whenReady().then(() => {
  createWindow();

  // Ctrl+Alt+H toggles click-through so the user can interact with the
  // overlay (e.g. press the "sync now" button) without minimising the game.
  globalShortcut.register('Control+Alt+H', () => {
    clickThrough = !clickThrough;
    if (win) {
      win.setIgnoreMouseEvents(clickThrough, { forward: true });
      win.webContents.send('overlay:click-through', { clickThrough });
    }
  });
});

ipcMain.on('overlay:set-click-through', (_event, value) => {
  clickThrough = Boolean(value);
  if (win) win.setIgnoreMouseEvents(clickThrough, { forward: true });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

app.on('will-quit', () => {
  globalShortcut.unregisterAll();
});
