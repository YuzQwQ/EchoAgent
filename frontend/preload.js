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
    getScreenSourceId: () => ipcRenderer.invoke('get-screen-source-id'),
    openMotionWindow: (motions) => ipcRenderer.send('open-motion-window', motions),
    onGlobalMouseMove: (listener) => on('global-mouse-move', listener),
    onTraceWindowReady: (listener) => on('trace-window-ready', listener),
    onTraceWindowClosed: (listener) => on('trace-window-closed', listener),
    onTraceWindowClearRequest: (listener) => on('trace-window-clear-request', listener),
    onTraceEvents: (listener) => on('trace-events', listener),
    traceWindowReady: () => ipcRenderer.send('trace-window-ready'),
    requestTraceClear: () => ipcRenderer.send('trace-window-clear-request'),
    onInitMotions: (listener) => on('init-motions', listener),
    onPlayMotion: (listener) => on('play-motion', listener),
    triggerMotion: (motion) => ipcRenderer.send('trigger-motion', motion),
});
