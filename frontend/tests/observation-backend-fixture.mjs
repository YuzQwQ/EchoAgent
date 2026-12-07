import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createServer } from "node:http";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";

const backendScript = `
import socket
import uvicorn

listener = socket.socket()
listener.bind(('127.0.0.1', 0))
listener.listen()
print('FIXTURE_PORT', listener.getsockname()[1], flush=True)
uvicorn.Server(uvicorn.Config('api_server:app', log_level='warning')).run(sockets=[listener])
`;

export async function waitForFixture(predicate, message) {
  const deadline = Date.now() + 12_000;
  do {
    if (await predicate()) return;
    await delay(100);
  } while (Date.now() < deadline);
  assert.fail(message);
}

export async function startObservationBackend(directory, developmentOrigin) {
  const frames = [];
  let hold = null;
  const provider = createServer(async (request, response) => {
    try {
      const chunks = [];
      for await (const chunk of request) chunks.push(chunk);
      const body = JSON.parse(Buffer.concat(chunks));
      const frame = body.messages?.flatMap((message) => message.content)
        .find((part) => part?.type === 'image_url')?.image_url?.url;
      assert.equal(request.url, '/v1/chat/completions');
      assert.match(frame, /^data:image\/(jpeg|png);base64,/);
      frames.push(frame);
      const held = hold;
      hold = null;
      held?.arrive();
      if (held) await held.release;
      response.writeHead(200, { 'Content-Type': 'application/json' });
      response.end(JSON.stringify({ choices: [{ message: { content: JSON.stringify({
        description: held ? 'Late fixture result' : 'Approved fixture result', category: 'NOTICE',
      }) } }] }));
    } catch {
      response.writeHead(400).end();
    }
  });
  provider.listen(0, '127.0.0.1');
  await once(provider, 'listening');
  const destination = `http://127.0.0.1:${provider.address().port}`;
  const root = path.resolve('..');
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) =>
    /^(path|systemroot|windir|temp|tmp|userprofile|localappdata|appdata)$/i.test(name)));
  const backend = spawn(path.join(root, '.venv/Scripts/python.exe'), ['-B', '-X', 'utf8', '-u', '-c', backendScript], {
    cwd: root,
    windowsHide: true,
    env: {
      ...env,
      PYTHON_DOTENV_DISABLED: '1',
      ECHO_WORKSPACE_ROOT: directory,
      ECHO_RUNTIME_CONFIG_FILE: path.join(directory, 'fixture-config.json'),
      ECHO_DEV_RENDERER_URL: developmentOrigin || '',
      PRIMARY_MODEL_API_KEY: 'fixture-chat-key',
      PRIMARY_MODEL_BASE_URL: `${destination}/v1`,
      VISION_MODEL_API_KEY: 'fixture-vision-key',
      VISION_MODEL_BASE_URL: `${destination}/v1`,
      VISION_MODEL: 'fixture-vision',
      ECHO_LEGACY_DESKTOP_READ_TOOLS_ENABLED: '0',
    },
  });
  let port = '';
  let stdout = '';
  let failed = null;
  const stopped = once(backend, 'close').catch((error) => { failed = error; });
  backend.stdout.on('data', (data) => {
    stdout = `${stdout}${data}`.slice(-4000);
    port ||= stdout.match(/FIXTURE_PORT (\d+)\s/)?.[1] || '';
  });
  backend.stderr.on('data', (data) => { stdout = `${stdout}${data}`.slice(-4000); });
  let releaseHeld;
  const close = async () => {
    releaseHeld?.();
    backend.kill();
    await stopped;
    provider.closeAllConnections();
    await new Promise((resolve) => provider.close(resolve));
  };
  try {
    await waitForFixture(async () => {
      if (failed || backend.exitCode !== null) throw new Error(`Observation fixture backend exited: ${failed || stdout}`);
      return port && await fetch(`http://127.0.0.1:${port}/health`, {
        signal: AbortSignal.timeout(500),
      }).then((result) => result.ok, () => false);
    }, 'Observation fixture backend did not start');
  } catch (error) {
    await close();
    throw error;
  }
  return {
    address: `127.0.0.1:${port}`,
    destination,
    frames,
    holdNextFrame() {
      const arrived = Promise.withResolvers();
      const release = Promise.withResolvers();
      releaseHeld = release.resolve;
      hold = { arrive: arrived.resolve, release: release.promise };
      return { arrived: arrived.promise, release: release.resolve };
    },
    close,
  };
}
