const { bootEchoShell } = require('./electron-shell');
if (process.env.ECHO_DESKTOP_USER_DATA) {
  require('electron').app.setPath('userData', process.env.ECHO_DESKTOP_USER_DATA);
}

bootEchoShell({
  mode: 'desktop',
  defaultServerAddress: process.env.ECHO_SERVER_ADDRESS || '',
  showDevTools: process.env.ECHO_OPEN_DEVTOOLS === '1'
});
