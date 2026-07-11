# Echo Renderer

The Vue renderer owns presentation and runtime UI state only. Agent behavior, tool selection and tool execution remain backend responsibilities.

## Boundaries

- `services/agentClient.ts` is the only WebSocket owner.
- `stores/session.ts` is the only user/assistant message owner.
- `stores/trace.ts` owns bounded, redacted runtime events.
- `stores/runtime.ts` owns connection and shell mode state.
- `stores/settings.ts` owns persisted user configuration.
- Electron capabilities are available only through the typed preload `echoDesktop` bridge.

## Feature parity

| Capability | New owner | Status |
| --- | --- | --- |
| Daily Live2D stage and focus | `Live2DStage.vue` | Migrated |
| Shared daily/workbench chat | `SessionStore` + `ComposerBox.vue` | Migrated |
| Streaming response and emotion tags | `AgentClient` | Migrated |
| Workbench conversation and tool activity | `components/workbench` | Migrated |
| Trace filtering, copy, clear and detach | `TraceStore` + `TracePanel.vue` | Migrated |
| TTS playback and lip sync | `AudioPlayer` + `Live2DStage.vue` | Migrated |
| Push-to-talk STT | `VoiceRecorder` | Migrated |
| Observer screen change capture | `ScreenObserver` | Migrated |
| Workspace and connection settings | `SettingsStore` | Migrated |
| Motion window | preload bridge + `motion.html` | Migrated |
| Multi-session persistence | none | Out of scope |

The legacy global Renderer modules were removed after the packaged Electron build passed functional and visual checks.
