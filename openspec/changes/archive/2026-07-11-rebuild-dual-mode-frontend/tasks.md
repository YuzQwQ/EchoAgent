## 1. Foundation and migration harness

- [x] 1.1 Add Vue 3, TypeScript, Vite, Pinia and Lucide dependencies plus development/build/type-check scripts
- [x] 1.2 Create the new Renderer entry, application shell, shared type declarations and development switch without removing the legacy entry
- [x] 1.3 Define design tokens, typography, semantic colors, spacing, elevation and reduced-motion behavior
- [x] 1.4 Document a feature-parity matrix for daily mode, workbench, settings, audio, Observer, Live2D and auxiliary windows

## 2. Typed services and state

- [x] 2.1 Implement typed Agent protocol models and a single AgentClient with connection, reconnect, send and event parsing
- [x] 2.2 Implement SessionStore with stable message ids, streaming assembly, send state, local user insertion and duplicate prevention
- [x] 2.3 Implement TraceStore, RuntimeStore and SettingsStore with explicit ownership and bounded/redacted diagnostics
- [x] 2.4 Add Vitest coverage for protocol parsing, malformed events, streaming across mode changes, duplicate prevention and disconnected sends

## 3. Workbench migration

- [x] 3.1 Build the workbench shell, header/navigation and complete conversation view using Vue components
- [x] 3.2 Build the one-to-eight-line Composer with Enter/Shift+Enter semantics, paste support and clear connection/generation states
- [x] 3.3 Build compact tool activity cards from provable trace fields and a full Trace view with filtering, clear and copy operations
- [x] 3.4 Migrate Trace resize/detach synchronization without creating a second AgentClient
- [x] 3.5 Verify long messages, paths, scrolling, selection and minimum workbench bounds without overlap

## 4. Daily mode migration

- [x] 4.1 Migrate the Live2D stage into an isolated component/composable with stable per-mode sizing and DPI-aware resize behavior
- [x] 4.2 Build subtitle, quick Composer and a compact high-frequency toolbar backed by the same SessionStore actions as workbench
- [x] 4.3 Group history, settings and other low-frequency actions without crowding or obscuring the Live2D stage
- [x] 4.4 Migrate TTS/STT, motion and Observer adapters while preserving their current backend behavior

## 5. Settings and Electron boundary

- [x] 5.1 Migrate runtime settings and workspace directory selection into typed SettingsStore and Vue UI
- [x] 5.2 Define the typed preload `echoDesktop` API for shell mode, directory selection, close, motion and Trace windows
- [x] 5.3 Migrate all Renderer IPC calls to the bridge with unsubscribe support and remove direct `require('electron')`
- [x] 5.4 Enable context isolation, disable Node integration, remove unnecessary `webSecurity=false`, and regression-test desktop capabilities
- [x] 5.5 Preserve actual daily bounds, always-on-top behavior and stable Live2D scale through repeated mode switches

## 6. Cutover, verification and packaging

- [x] 6.1 Add ESLint, Prettier, vue-tsc and automated checks for the new frontend
- [x] 6.2 Add Playwright/Electron flows for shared session, streaming mode switch, Composer keys, Trace detach and window bounds restoration
- [x] 6.3 Run visual screenshot checks at daily/workbench bounds and common desktop scaling, including long Chinese content and reduced motion
- [x] 6.4 Remove Bootstrap, legacy global scripts, dead CSS and the migration switch after feature parity is accepted
- [x] 6.5 Update Electron Builder inputs, rebuild the launcher and verify chat, text tools, Vault tools, Observer, audio, settings and auxiliary windows
- [x] 6.6 Run strict OpenSpec validation and the existing backend test suite; do not commit or tag until explicitly requested
