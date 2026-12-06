const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('echoTrace', {
    onTraceEvents(listener) {
        const wrapped = (_event, payload) => listener(payload);
        ipcRenderer.on('trace-events', wrapped);
        return () => ipcRenderer.removeListener('trace-events', wrapped);
    },
    ready: () => ipcRenderer.send('trace-window-ready'),
    requestTraceClear: () => ipcRenderer.send('trace-window-clear-request'),
});
