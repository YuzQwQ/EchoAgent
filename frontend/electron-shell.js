const { app, BrowserWindow, screen, ipcMain, desktopCapturer, dialog } = require('electron');
const path = require('path');
const { developmentOrigin } = require('./dev-renderer');

function loadRenderer(window, file, query = {}) {
    const origin = developmentOrigin();
    if (origin) {
        const url = new URL(file, `${origin}/`);
        Object.entries(query).forEach(([key, value]) => url.searchParams.set(key, value));
        return window.loadURL(url.toString());
    }
    return window.loadFile(path.join(__dirname, 'renderer', file), { query });
}

let mainWindow = null;
let motionWindow = null;
let traceWindow = null;
let dailyBoundsBeforeWorkbench = null;
let mousePollInterval = null;
let ipcHandlersInstalled = false;
let visualExecutionHandoff = null;

const SHELL_SIZES = {
    daily: { width: 380, height: 570 },
    workbench: { width: 960, height: 720 },
};

async function restoreExactBounds(window, target) {
    let requested = { ...target };
    for (let attempt = 0; attempt < 3; attempt += 1) {
        window.setBounds(requested, false);
        await new Promise((resolve) => setTimeout(resolve, 40));
        const actual = window.getBounds();
        if (actual.x === target.x && actual.y === target.y && actual.width === target.width && actual.height === target.height) {
            return;
        }
        requested = {
            x: requested.x + target.x - actual.x,
            y: requested.y + target.y - actual.y,
            width: requested.width + target.width - actual.width,
            height: requested.height + target.height - actual.height,
        };
    }
}

function restoreVisualExecutionHandoff() {
    const handoff = visualExecutionHandoff;
    visualExecutionHandoff = null;
    if (!handoff) {
        return false;
    }
    clearTimeout(handoff.timeout);
    if (!mainWindow || mainWindow.isDestroyed()) {
        return false;
    }
    mainWindow.showInactive();
    if (handoff.alwaysOnTop) {
        mainWindow.setAlwaysOnTop(true, 'screen-saver');
    }
    return true;
}

async function prepareVisualExecutionHandoff() {
    if (!mainWindow || mainWindow.isDestroyed()) {
        return false;
    }
    if (visualExecutionHandoff) {
        return true;
    }
    const handoff = {
        alwaysOnTop: mainWindow.isAlwaysOnTop(),
        timeout: null,
    };
    visualExecutionHandoff = handoff;
    try {
        mainWindow.setAlwaysOnTop(false);
        mainWindow.hide();
        await new Promise((resolve) => setTimeout(resolve, 100));
        handoff.timeout = setTimeout(restoreVisualExecutionHandoff, 15000);
        return true;
    } catch (error) {
        console.error('Failed to yield Echo focus for visual execution:', error);
        restoreVisualExecutionHandoff();
        return false;
    }
}

function startGlobalMousePolling() {
    if (mousePollInterval) {
        clearInterval(mousePollInterval);
    }

    mousePollInterval = setInterval(() => {
        if (!mainWindow || mainWindow.isDestroyed()) {
            return;
        }

        try {
            const point = screen.getCursorScreenPoint();
            const bounds = mainWindow.getBounds();
            mainWindow.webContents.send('global-mouse-move', {
                x: point.x - bounds.x,
                y: point.y - bounds.y,
                globalX: point.x,
                globalY: point.y,
            });
        } catch (e) {
            // Ignore transient window state errors.
        }
    }, 30);
}

function stopGlobalMousePolling() {
    if (mousePollInterval) {
        clearInterval(mousePollInterval);
        mousePollInterval = null;
    }
}

function installIpcHandlers() {
    if (ipcHandlersInstalled) {
        return;
    }
    ipcHandlersInstalled = true;

    ipcMain.handle('get-screen-source-id', async () => {
        try {
            const sources = await desktopCapturer.getSources({ types: ['screen'] });
            const source = sources[0];
            return source ? source.id : null;
        } catch (error) {
            console.error('Failed to get screen sources:', error);
            return null;
        }
    });

    ipcMain.on('close-app', () => {
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.close();
        }
    });

    ipcMain.handle('select-workspace-directory', async () => {
        try {
            const result = await dialog.showOpenDialog(mainWindow || undefined, {
                title: '选择工作目录',
                properties: ['openDirectory', 'createDirectory'],
            });
            if (result.canceled) {
                return null;
            }
            return result.filePaths?.[0] || null;
        } catch (error) {
            console.error('Failed to select workspace directory:', error);
            return null;
        }
    });

    ipcMain.handle('prepare-visual-execution', prepareVisualExecutionHandoff);
    ipcMain.handle('restore-visual-execution', async () => {
        restoreVisualExecutionHandoff();
        return true;
    });

    ipcMain.handle('set-shell-mode', async (event, mode) => {
        if (!mainWindow || mainWindow.isDestroyed()) {
            return false;
        }
        const size = SHELL_SIZES[mode] || SHELL_SIZES.daily;
        if (mode === 'workbench') {
            if (!dailyBoundsBeforeWorkbench) {
                dailyBoundsBeforeWorkbench = mainWindow.getBounds();
            }
            mainWindow.setAlwaysOnTop(false);
            mainWindow.setSkipTaskbar(false);
            mainWindow.setSize(size.width, size.height, true);
            mainWindow.show();
            mainWindow.focus();
            return true;
        }
        if (mode === 'daily') {
            if (dailyBoundsBeforeWorkbench) {
                await restoreExactBounds(mainWindow, dailyBoundsBeforeWorkbench);
                dailyBoundsBeforeWorkbench = null;
            } else {
                mainWindow.setSize(SHELL_SIZES.daily.width, SHELL_SIZES.daily.height, true);
            }
            mainWindow.setAlwaysOnTop(true, 'screen-saver');
            return true;
        }
        mainWindow.setSize(size.width, size.height, true);
        return true;
    });

    ipcMain.handle('open-trace-window', async () => {
        if (traceWindow && !traceWindow.isDestroyed()) {
            traceWindow.focus();
            if (mainWindow && !mainWindow.isDestroyed()) {
                mainWindow.webContents.send('trace-window-ready');
            }
            return true;
        }

        traceWindow = new BrowserWindow({
            width: 760,
            height: 520,
            minWidth: 520,
            minHeight: 320,
            title: 'Echo Trace Log',
            autoHideMenuBar: true,
            resizable: true,
            webPreferences: {
                preload: path.join(__dirname, 'preload.js'),
                nodeIntegration: false,
                contextIsolation: true,
            },
        });

        loadRenderer(traceWindow, 'trace-window.html');
        traceWindow.webContents.on('did-finish-load', () => {
            if (mainWindow && !mainWindow.isDestroyed()) {
                mainWindow.webContents.send('trace-window-ready');
            }
        });
        traceWindow.on('closed', () => {
            traceWindow = null;
            if (mainWindow && !mainWindow.isDestroyed()) {
                mainWindow.webContents.send('trace-window-closed');
            }
        });
        return true;
    });

    ipcMain.on('trace-window-update', (event, payload) => {
        if (traceWindow && !traceWindow.isDestroyed()) {
            traceWindow.webContents.send('trace-events', payload || {});
        }
    });

    ipcMain.on('trace-window-ready', () => {
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('trace-window-ready');
        }
    });

    ipcMain.on('trace-window-clear-request', () => {
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('trace-window-clear-request');
        }
    });

    ipcMain.on('open-motion-window', (event, motions) => {
        if (motionWindow && !motionWindow.isDestroyed()) {
            motionWindow.focus();
            motionWindow.webContents.send('init-motions', motions);
            return;
        }

        motionWindow = new BrowserWindow({
            width: 400,
            height: 600,
            title: 'Echo Motion',
            autoHideMenuBar: true,
            webPreferences: {
                preload: path.join(__dirname, 'preload.js'),
                nodeIntegration: false,
                contextIsolation: true,
            },
        });

        motionWindow.loadFile('motion.html');
        motionWindow.webContents.on('did-finish-load', () => {
            motionWindow.webContents.send('init-motions', motions);
        });
        motionWindow.on('closed', () => {
            motionWindow = null;
        });
    });

    ipcMain.on('trigger-motion', (event, data) => {
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('play-motion', data);
        }
    });
}

function createWindow({ mode = 'desktop', defaultServerAddress = '', showDevTools = false } = {}) {
    mainWindow = new BrowserWindow({
        width: SHELL_SIZES.daily.width,
        height: SHELL_SIZES.daily.height,
        frame: false,
        transparent: true,
        alwaysOnTop: true,
        hasShadow: false,
        resizable: true,
        skipTaskbar: false,
        fullscreenable: false,
        maximizable: false,
        webPreferences: {
            preload: path.join(__dirname, 'preload.js'),
            nodeIntegration: false,
            contextIsolation: true,
            backgroundThrottling: false,
        },
    });

    mainWindow.setAlwaysOnTop(true, 'screen-saver');
    mainWindow.setMenu(null);
    mainWindow.webContents.on('did-finish-load', () => {
        if (process.send) process.send({ type: 'echo-renderer-ready' });
    });
    mainWindow.webContents.on('did-fail-load', (_event, code, description) => {
        if (process.send) process.send({ type: 'echo-renderer-error', error: `加载失败 ${code}: ${description}` });
    });
    loadRenderer(mainWindow, 'index.html', {
        mode,
        server: defaultServerAddress || '',
        forceServer: process.env.ECHO_FORCE_SERVER === '1' ? '1' : '',
    });

    if (showDevTools) {
        mainWindow.webContents.openDevTools({ mode: 'detach' });
    }

    startGlobalMousePolling();

    mainWindow.on('closed', () => {
        if (visualExecutionHandoff) {
            clearTimeout(visualExecutionHandoff.timeout);
            visualExecutionHandoff = null;
        }
        mainWindow = null;
        stopGlobalMousePolling();
        if (motionWindow && !motionWindow.isDestroyed()) {
            motionWindow.close();
        }
        if (traceWindow && !traceWindow.isDestroyed()) {
            traceWindow.close();
        }
    });

}

function bootEchoShell({ mode = 'desktop', defaultServerAddress = '', showDevTools = false } = {}) {
    process.env.ELECTRON_DISABLE_SECURITY_WARNINGS = 'true';
    installIpcHandlers();
    if (process.send) {
        process.on('message', (message) => {
            if (message?.type === 'echo-open-devtools' && mainWindow && !mainWindow.isDestroyed()) {
                mainWindow.webContents.openDevTools({ mode: 'detach' });
            }
        });
    }

    app.whenReady().then(() => {
        createWindow({ mode, defaultServerAddress, showDevTools });

        app.on('activate', () => {
            if (mainWindow === null) {
                createWindow({ mode, defaultServerAddress, showDevTools });
            }
        });
    });

    app.on('window-all-closed', () => {
        if (process.platform !== 'darwin') {
            app.quit();
        }
    });
}

module.exports = {
    bootEchoShell,
};
