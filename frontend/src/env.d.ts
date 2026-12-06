/// <reference types="vite/client" />

import type { EchoDesktopApi, EchoTraceApi } from "./services/electronBridge";
import type { AgentClient } from "./services/agentClient";
import type { AudioPlayer } from "./services/audioPlayer";
import type { ScreenObserver } from "./services/screenObserver";
import type { VoiceRecorder } from "./services/voiceRecorder";

declare global {
  interface Window {
    echoDesktop: EchoDesktopApi;
    echoTrace: EchoTraceApi;
    PIXI: any;
    Live2D: any;
    WavRecorder: any;
    echoRuntime: {
      client: AgentClient;
      voiceRecorder: VoiceRecorder;
      observer: ScreenObserver;
      audioPlayer: AudioPlayer;
    };
  }
}

export {};
