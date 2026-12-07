const { contextBridge, ipcRenderer } = require('electron');

function on(channel, listener) {
    const wrapped = (_event, payload) => listener(payload);
    ipcRenderer.on(channel, wrapped);
    return () => ipcRenderer.removeListener(channel, wrapped);
}

contextBridge.exposeInMainWorld('echoDesktop', {
    isElectron: true,
    setShellMode: (mode) => ipcRenderer.invoke('set-shell-mode', mode),
    selectWorkspaceDirectory: () => ipcRenderer.invoke('select-workspace-directory'),
    prepareVisualExecution: () => ipcRenderer.invoke('prepare-visual-execution'),
    restoreVisualExecution: () => ipcRenderer.invoke('restore-visual-execution'),
    openTraceWindow: () => ipcRenderer.invoke('open-trace-window'),
    updateTraceWindow: (payload) => ipcRenderer.send('trace-window-update', payload),
    closeApp: () => ipcRenderer.send('close-app'),
    listCaptureSources: () => ipcRenderer.invoke('list-capture-sources'),
    selectCaptureSource: (id, instanceId) => ipcRenderer.invoke('select-capture-source', id, instanceId),
    setCaptureSourceBlocked: (id, instanceId, blocked) => ipcRenderer.invoke('set-capture-source-blocked', id, instanceId, blocked),
    revokeCaptureSource: () => ipcRenderer.invoke('revoke-capture-source'),
    onCaptureRevoked: (listener) => on('capture-revoked', listener),
    openMotionWindow: (motions) => ipcRenderer.send('open-motion-window', motions),
    onGlobalMouseMove: (listener) => on('global-mouse-move', listener),
    onTraceWindowReady: (listener) => on('trace-window-ready', listener),
    onTraceWindowClosed: (listener) => on('trace-window-closed', listener),
    onTraceWindowClearRequest: (listener) => on('trace-window-clear-request', listener),
    onPlayMotion: (listener) => on('play-motion', listener),
});
