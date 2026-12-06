const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('echoMotion', {
    onInitMotions(listener) {
        const wrapped = (_event, payload) => listener(payload);
        ipcRenderer.on('init-motions', wrapped);
        return () => ipcRenderer.removeListener('init-motions', wrapped);
    },
    triggerMotion: (motion) => ipcRenderer.send('trigger-motion', motion),
});
