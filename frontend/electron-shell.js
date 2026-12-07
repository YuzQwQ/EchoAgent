const { app, BrowserWindow, screen, ipcMain, desktopCapturer, dialog, powerMonitor } = require('electron');
const path = require('path');
const { pathToFileURL } = require('node:url');
const policy = require('./ipc-policy.cjs');
const { CaptureController } = require('./capture-controller.cjs');
const { readWindowInventory } = require('./windows-window-inventory.cjs');
const { developmentOrigin } = require('./dev-renderer');

function loadRenderer(window, file, query = {}) {
    const origin = developmentOrigin();
    if (origin) {
        const url = new URL(file, `${origin}/`);
        Object.entries(query).forEach(([key, value]) => url.searchParams.set(key, value));
        window._echoPage = url.toString();
        return window.loadURL(url.toString());
    }
    window._echoPage = pathToFileURL(path.join(__dirname, 'renderer', file)).href;
    return window.loadFile(path.join(__dirname, 'renderer', file), { query });
}

let mainWindow = null;
let motionWindow = null;
let traceWindow = null;
let dailyBoundsBeforeWorkbench = null;
let mousePollInterval = null;
let ipcHandlersInstalled = false;
let visualExecutionHandoff = null;
let motionList = null;
const captureController = new CaptureController(
    (options) => desktopCapturer.getSources(options),
    () => {
        if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send('capture-revoked');
    },
    readWindowInventory,
);

function roleWindow(channel) {
    if (['trace-window-ready', 'trace-window-clear-request'].includes(channel)) return traceWindow;
    if (channel === 'trigger-motion') return motionWindow;
    return mainWindow;
}

function handleFor(channel, handler) {
    ipcMain.handle(channel, (event, ...args) => {
        const window = roleWindow(channel);
        if (!policy.trustedSender(event, window, window?._echoPage)) throw new Error('Unauthorized IPC sender');
        return handler(event, ...args);
    });
}

function onFor(channel, handler) {
    ipcMain.on(channel, (event, ...args) => {
        const window = roleWindow(channel);
        if (policy.trustedSender(event, window, window?._echoPage)) handler(event, ...args);
    });
}

function secureWindow(window, role) {
    const contents = window.webContents;
    const trustedFrame = (frame) => !!frame && policy.trustedSender({ sender: contents, senderFrame: frame }, window, window._echoPage);
    contents.setWindowOpenHandler(() => ({ action: 'deny' }));
    contents.on('will-navigate', (event, url) => {
        if (!policy.samePage(url, window._echoPage)) event.preventDefault();
    });
    if (role === 'main') {
        contents.on('did-start-navigation', (_event, _url, inPlace, mainFrame) => {
            if (mainFrame && !inPlace) captureController.revoke();
        });
        contents.on('render-process-gone', () => captureController.revoke());
    }
    const allowed = (webContents, permission, details = {}) => {
        if (webContents !== contents || !trustedFrame(contents.mainFrame) || details.isMainFrame === false) return false;
        if (details.requestingUrl && !policy.samePage(details.requestingUrl, window._echoPage)) return false;
        if (permission === 'clipboard-sanitized-write') return role === 'main' || role === 'trace';
        if (role !== 'main') return false;
        if (permission === 'display-capture') return !!captureController.selected;
        if (permission === 'media') {
            const types = details.mediaTypes || [details.mediaType];
            // Electron 39 also checks 'media/video' for desktop streams.
            // The display-media handler below binds its grant to the selected source.
            return (types.length > 0 && types.every((type) => type === 'audio')) || !!captureController.selected;
        }
        return false;
    };
    contents.session.setPermissionCheckHandler((wc, permission, _origin, details) => allowed(wc, permission, details));
    contents.session.setPermissionRequestHandler((wc, permission, callback, details) => callback(allowed(wc, permission, details)));
    contents.session.setDisplayMediaRequestHandler(async (request, callback) => {
        try {
            if (role !== 'main' || !trustedFrame(request.frame) || !request.videoRequested
                || request.audioRequested || !request.userGesture) return callback({});
            const generation = captureController.generation;
            const source = await captureController.take();
            if (!source || generation !== captureController.generation || !trustedFrame(request.frame)) return callback({});
            callback({ video: source });
        } catch { callback({}); }
    });
}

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

    handleFor('list-capture-sources', async () => captureController.list());
    handleFor('select-capture-source', (_event, id, instanceId) => captureController.select(id, instanceId));
    handleFor('set-capture-source-blocked', (_event, id, instanceId, blocked) => captureController.setBlocked(id, instanceId, blocked));
    handleFor('revoke-capture-source', () => captureController.revoke(false));

    onFor('close-app', () => {
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.close();
        }
    });

    handleFor('select-workspace-directory', async () => {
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

    handleFor('prepare-visual-execution', prepareVisualExecutionHandoff);
    handleFor('restore-visual-execution', async () => {
        restoreVisualExecutionHandoff();
        return true;
    });

    handleFor('set-shell-mode', async (event, mode) => {
        if (!['daily', 'workbench'].includes(mode)) return false;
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

    handleFor('open-trace-window', async () => {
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
                preload: path.join(__dirname, 'preload-trace.js'),
                partition: 'echo-trace',
                nodeIntegration: false,
                contextIsolation: true,
                sandbox: true,
            },
        });

        secureWindow(traceWindow, 'trace');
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

    onFor('trace-window-update', (event, payload) => {
        payload = policy.tracePayload(payload);
        if (!payload) return;
        if (traceWindow && !traceWindow.isDestroyed()) {
            traceWindow.webContents.send('trace-events', payload || {});
        }
    });

    onFor('trace-window-ready', () => {
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('trace-window-ready');
        }
    });

    onFor('trace-window-clear-request', () => {
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('trace-window-clear-request');
        }
    });

    onFor('open-motion-window', (event, motions) => {
        motions = policy.motionDefinitions(motions);
        if (!motions) return;
        motionList = motions;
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
                preload: path.join(__dirname, 'preload-motion.js'),
                partition: 'echo-motion',
                nodeIntegration: false,
                contextIsolation: true,
                sandbox: true,
            },
        });

        secureWindow(motionWindow, 'motion');
        motionWindow._echoPage = pathToFileURL(path.join(__dirname, 'motion.html')).href;
        motionWindow.loadFile(path.join(__dirname, 'motion.html'));
        motionWindow.webContents.on('did-finish-load', () => {
            motionWindow.webContents.send('init-motions', motions);
        });
        motionWindow.on('closed', () => {
            motionWindow = null;
        });
    });

    onFor('trigger-motion', (event, data) => {
        data = policy.motionSelection(data, motionList);
        if (!data) return;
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
            sandbox: true,
            backgroundThrottling: false,
        },
    });

    secureWindow(mainWindow, 'main');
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
        captureController.revoke();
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
        powerMonitor.on('lock-screen', () => captureController.setInhibited('locked', true));
        powerMonitor.on('unlock-screen', () => captureController.setInhibited('locked', false));
        powerMonitor.on('suspend', () => captureController.setInhibited('suspended', true));
        powerMonitor.on('resume', () => captureController.setInhibited('suspended', false));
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
