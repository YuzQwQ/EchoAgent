# Echo Server and Bridge

## Current Split

- `api_server.py`
  - Runs the Python backend, WebSocket API, memory, tools, TTS orchestration, and vision pipeline.
- `frontend/main.js`
  - Starts the desktop shell in `desktop` mode.
- `frontend/main_bridge.js`
  - Starts the lightweight desktop shell in `bridge` mode.
- `frontend/admin.html`
  - Dedicated server admin page for runtime model configuration.
- `frontend/electron-shell.js`
  - Shared Electron bootstrap for both desktop and bridge modes.

## Bridge Behavior

- Bridge loads the local UI bundle instead of loading a remote HTML page.
- Bridge connects to a remote Echo server by address.
- Bridge hides runtime model configuration by default.
- Bridge does not push saved runtime model config to the server on startup.
- Bridge first exchanges the access token for a short-lived WebSocket ticket before connecting.
- Main client settings now only manage server address, observer mode, and access token.
- Runtime model configuration has moved to `/ui/admin.html`.

Use the admin page like this:

- If `ECHO_PUBLIC_UI=1`, open `https://your-server/ui/admin.html`
- If `ECHO_PUBLIC_UI=0`, open `http://127.0.0.1:18000/ui/admin.html` on the server itself

## Supported Server Address Formats

- `127.0.0.1:18000`
- `http://192.168.1.20:18000`
- `https://echo.example.com`
- `wss://echo.example.com`

If no protocol is provided:

- local/private addresses default to `http` / `ws`
- public domains default to `https` / `wss`

## Frontend Scripts

Run from `frontend/`:

```bash
npm run start:desktop
```

```bash
npm run start:bridge
```

```bash
npm run dist:desktop
```

```bash
npm run dist:bridge
```

## Bridge Startup Options

Bridge can receive the remote server address from:

- environment variable: `ECHO_BRIDGE_SERVER`
- CLI argument: `--server=https://echo.example.com`

Example:

```bash
ECHO_BRIDGE_SERVER=https://echo.example.com npm run start:bridge
```

## Next Recommended Steps

1. Add a bridge-first settings UX with explicit "Server URL" wording.
2. Add server-side auth for WebSocket and runtime config routes.
3. Split runtime config management into a server admin view instead of bridge UI.
4. Add bridge packaging assets, icon, and installer naming.
5. Add a health check / reconnect screen for remote deployments.

## Security Environment Variables

### WebSocket credential handling

When access or admin credentials are configured, the frontend sends them only in HTTP headers to `/auth/ws-ticket`, then connects with the returned short-lived ticket. Ticket failures do not fall back to long-lived URL credentials. A failed request marks the client disconnected, records a credential-free diagnostic, and retries after three seconds. Requests time out after ten seconds; disconnect or a newer connection attempt cancels the pending request.

Without configured credentials, the existing credential-free connection remains available and the backend still controls whether it is authorized. Older servers without a working ticket endpoint must be updated for authenticated connections.

Trace events are sanitized before previews and storage. Main-window rendering, clipboard export and detached-window snapshots use the sanitized events; snapshots are plain JSON data rather than Vue proxies. Redaction covers configured client credentials and recognizable credential fields/text/URL forms, with event, depth, entry and text limits. Arbitrary unknown secrets without a recognizable context are not guaranteed to be detected. Do not include credentials in diagnostic messages intentionally.

The loopback Electron regression uses synthetic credentials and a protocol fixture; run `npm run test:credentials:electron` from `frontend/` after `npm run build:renderer`.

- `ECHO_ACCESS_TOKEN`
  - Required for `ws/chat` and protected read endpoints when set.
- `ECHO_WS_TICKET_TTL_SECONDS`
  - Lifetime for temporary WebSocket tickets. Default is `60`.
- `ECHO_ADMIN_TOKEN`
  - Required for runtime config writes.
- `ECHO_CORS_ORIGINS`
  - Comma-separated trusted browser origins such as `https://echo.example.com`.
- `ECHO_PUBLIC_HEALTH=1`
  - Makes `/health` public. Default is protected.
- `ECHO_PUBLIC_UI=0`
  - Disables remote access to `/` and `/ui`. Recommended for Bridge-only deployments.

## Runtime concurrency and retention

Desktop observation now requires explicit window/display selection and has a persistent source indicator with revoke/change actions. Trace and motion windows have separate sandboxed preloads and sessions, and all business IPC validates window/frame/page identity and payload limits. See [desktop observation and window permissions](desktop-observation.md) for usage, media boundaries and controlled integration coverage.

Synchronous chat, confirmation, image and observer work runs on worker threads. Requests sharing the main Agent execute serially; other connections can still receive validation/control responses and health checks remain responsive. Each connection accepts up to 16 queued inputs (overflow closes with code 1013); the worker output queue and TTS queue each hold up to 32 entries. Trace sends use the connection's serialized writer and wait for delivery from worker threads.

Disconnect is monitored while generation is running. It cancels the connection's work cooperatively and removes its pending confirmation and tool discovery hints. Task cancellation uses the same checkpoints after provider calls, before tool dispatch and before assistant history commits. Already-running provider/tool calls cannot be forcibly interrupted; late results are discarded. A second main-chat request waits for the first, preserving the existing shared conversation model.

Pending confirmations use monotonic expiry, at most one request per owner and 128 per Agent. Tool discovery retains at most 256 owners with a 30-minute idle monotonic TTL and the existing per-owner name limit. Reads and writes prune expired state; wall-clock UTC timestamps serve UI display and do not extend authorization.

Rolling summary uses one worker per Agent. The active prefix remains available until a non-empty summary succeeds, then a validated snapshot updates summary and archive together under the memory lock. Clear/replacement invalidates stale work. Backend shutdown waits up to two seconds for summary completion, then prevents late commits and flushes completed memory.

Run `.venv/Scripts/python.exe -m unittest discover -s tests -v` from the project root. Runtime protocol tests start only loopback HTTP/WS fixtures with gated fake model and TTS responses; they do not invoke external providers or desktop input.
