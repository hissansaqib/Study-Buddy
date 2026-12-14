import { useCallback, useEffect, useRef, useState } from "react";
import {
  buildSttWebSocketUrl,
  downsampleToPcm16,
  formatMicrophoneError,
  mergeDictatedTranscript,
  STT_TARGET_SAMPLE_RATE,
} from "./sttHelpers.ts";

export type SttHookStatus = "idle" | "loading_model" | "listening";

export interface UseSpeechToTextOptions {
  apiBase: string;
  text: string;
  onTextChange: (nextText: string) => void;
  disabled?: boolean;
  maxLength?: number;
}

export interface UseSpeechToTextResult {
  status: SttHookStatus;
  isListening: boolean;
  isLoadingModel: boolean;
  error: string | null;
  clearError: () => void;
  toggleListening: () => void;
  startListening: () => Promise<void>;
  stopListening: () => void;
  abortListening: () => void;
  syncExternalTextEdit: (nextText: string) => void;
}

const PCM_BATCH_SAMPLES = 4000; // 250ms at 16kHz mono
const STOP_FINALIZE_TIMEOUT_MS = 2500;

const AUDIO_WORKLET_SOURCE = `
class StudyBuddyPcmProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const input = inputs[0];
    if (input && input[0] && input[0].length > 0) {
      const copy = new Float32Array(input[0].length);
      copy.set(input[0]);
      this.port.postMessage(copy, [copy.buffer]);
    }
    return true;
  }
}
registerProcessor("study-buddy-pcm-processor", StudyBuddyPcmProcessor);
`;

interface ServerSttEvent {
  type?: string;
  code?: string;
  message?: string;
  text?: string;
}

export function useSpeechToText({
  apiBase,
  text,
  onTextChange,
  disabled = false,
  maxLength = 2000,
}: UseSpeechToTextOptions): UseSpeechToTextResult {
  const [status, setStatus] = useState<SttHookStatus>("idle");
  const [error, setError] = useState<string | null>(null);

  const textRef = useRef<string>(text);
  textRef.current = text;

  const onTextChangeRef = useRef(onTextChange);
  onTextChangeRef.current = onTextChange;

  const committedPrefixRef = useRef<string>("");
  const activePartialRef = useRef<string>("");
  const sessionEpochRef = useRef<number>(0);
  const stoppingRef = useRef<boolean>(false);
  const stopTimerRef = useRef<number | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const sourceNodeRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const workletNodeRef = useRef<AudioWorkletNode | null>(null);
  const scriptNodeRef = useRef<ScriptProcessorNode | null>(null);
  const muteGainRef = useRef<GainNode | null>(null);
  const pendingPcmChunksRef = useRef<Int16Array[]>([]);
  const pendingPcmSampleCountRef = useRef<number>(0);
  const audioPipelineStartedRef = useRef<boolean>(false);

  const applyMaxLength = useCallback(
    (value: string) => (maxLength > 0 && value.length > maxLength ? value.slice(0, maxLength) : value),
    [maxLength],
  );

  const emitMergedText = useCallback(
    (prefix: string, partial: string) => {
      const merged = applyMaxLength(mergeDictatedTranscript(prefix, partial));
      onTextChangeRef.current(merged);
    },
    [applyMaxLength],
  );

  const flushPcmBuffer = useCallback((ws: WebSocket | null, forcePartial: boolean) => {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      return;
    }
    const total = pendingPcmSampleCountRef.current;
    if (total === 0) return;
    if (!forcePartial && total < PCM_BATCH_SAMPLES) return;

    const merged = new Int16Array(total);
    let offset = 0;
    for (const chunk of pendingPcmChunksRef.current) {
      merged.set(chunk, offset);
      offset += chunk.length;
    }
    pendingPcmChunksRef.current = [];
    pendingPcmSampleCountRef.current = 0;

    try {
      ws.send(merged.buffer);
    } catch {
      // Ignore send errors on closing socket
    }
  }, []);

  const teardownAudioOnly = useCallback(() => {
    audioPipelineStartedRef.current = false;
    pendingPcmChunksRef.current = [];
    pendingPcmSampleCountRef.current = 0;

    if (workletNodeRef.current) {
      try {
        workletNodeRef.current.port.onmessage = null;
        workletNodeRef.current.disconnect();
      } catch {
        // Ignore cleanup errors
      }
      workletNodeRef.current = null;
    }

    if (scriptNodeRef.current) {
      try {
        scriptNodeRef.current.onaudioprocess = null;
        scriptNodeRef.current.disconnect();
      } catch {
        // Ignore cleanup errors
      }
      scriptNodeRef.current = null;
    }

    if (sourceNodeRef.current) {
      try {
        sourceNodeRef.current.disconnect();
      } catch {
        // Ignore cleanup errors
      }
      sourceNodeRef.current = null;
    }

    if (muteGainRef.current) {
      try {
        muteGainRef.current.disconnect();
      } catch {
        // Ignore cleanup errors
      }
      muteGainRef.current = null;
    }

    if (audioCtxRef.current) {
      const ctx = audioCtxRef.current;
      audioCtxRef.current = null;
      if (ctx.state !== "closed") {
        void ctx.close().catch(() => undefined);
      }
    }

    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        try {
          track.stop();
        } catch {
          // Ignore track stop errors
        }
      }
      streamRef.current = null;
    }
  }, []);

  const clearStopTimer = useCallback(() => {
    if (stopTimerRef.current !== null) {
      window.clearTimeout(stopTimerRef.current);
      stopTimerRef.current = null;
    }
  }, []);

  const teardownAll = useCallback(
    (commitRemainingPartial: boolean) => {
      sessionEpochRef.current += 1;
      stoppingRef.current = false;
      clearStopTimer();
      teardownAudioOnly();

      if (wsRef.current) {
        const ws = wsRef.current;
        wsRef.current = null;
        ws.onopen = null;
        ws.onmessage = null;
        ws.onerror = null;
        ws.onclose = null;
        if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
          try {
            ws.close(1000);
          } catch {
            // Ignore close errors
          }
        }
      }

      if (commitRemainingPartial && activePartialRef.current.trim()) {
        const committed = applyMaxLength(
          mergeDictatedTranscript(committedPrefixRef.current, activePartialRef.current),
        );
        committedPrefixRef.current = committed;
        activePartialRef.current = "";
        onTextChangeRef.current(committed);
      } else {
        activePartialRef.current = "";
      }

      setStatus("idle");
    },
    [applyMaxLength, clearStopTimer, teardownAudioOnly],
  );

  const abortListening = useCallback(() => {
    teardownAll(false);
  }, [teardownAll]);

  const stopListening = useCallback(() => {
    if (status === "idle") {
      return;
    }
    const ws = wsRef.current;
    // Flush any tail PCM before stopping audio capture
    flushPcmBuffer(ws, true);
    teardownAudioOnly();

    if (!ws || ws.readyState !== WebSocket.OPEN) {
      teardownAll(true);
      return;
    }

    stoppingRef.current = true;
    setStatus("idle");
    try {
      ws.send(JSON.stringify({ type: "stop" }));
    } catch {
      teardownAll(true);
      return;
    }

    clearStopTimer();
    const stopEpoch = sessionEpochRef.current;
    stopTimerRef.current = window.setTimeout(() => {
      if (sessionEpochRef.current === stopEpoch) {
        teardownAll(true);
      }
    }, STOP_FINALIZE_TIMEOUT_MS);
  }, [clearStopTimer, flushPcmBuffer, status, teardownAll, teardownAudioOnly]);

  const startAudioPipeline = useCallback(
    async (epoch: number, stream: MediaStream, ws: WebSocket) => {
      if (audioPipelineStartedRef.current || sessionEpochRef.current !== epoch) {
        return;
      }
      audioPipelineStartedRef.current = true;

      const AudioCtxCtor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtxCtor) {
        throw new Error("Web Audio API is not available in this browser.");
      }

      const audioCtx = new AudioCtxCtor();
      audioCtxRef.current = audioCtx;
      if (audioCtx.state === "suspended") {
        await audioCtx.resume();
      }
      if (sessionEpochRef.current !== epoch) {
        return;
      }

      const source = audioCtx.createMediaStreamSource(stream);
      sourceNodeRef.current = source;

      const muteGain = audioCtx.createGain();
      muteGain.gain.value = 0;
      muteGainRef.current = muteGain;

      const handleFloatSamples = (samples: Float32Array) => {
        if (sessionEpochRef.current !== epoch || stoppingRef.current) {
          return;
        }
        const pcm16 = downsampleToPcm16(samples, audioCtx.sampleRate, STT_TARGET_SAMPLE_RATE);
        if (pcm16.length === 0) return;
        pendingPcmChunksRef.current.push(pcm16);
        pendingPcmSampleCountRef.current += pcm16.length;
        if (pendingPcmSampleCountRef.current >= PCM_BATCH_SAMPLES) {
          flushPcmBuffer(ws, false);
        }
      };

      if (typeof AudioWorkletNode !== "undefined" && audioCtx.audioWorklet?.addModule) {
        const blob = new Blob([AUDIO_WORKLET_SOURCE], { type: "application/javascript" });
        const workletUrl = URL.createObjectURL(blob);
        try {
          await audioCtx.audioWorklet.addModule(workletUrl);
        } finally {
          URL.revokeObjectURL(workletUrl);
        }
        if (sessionEpochRef.current !== epoch) {
          return;
        }
        const workletNode = new AudioWorkletNode(audioCtx, "study-buddy-pcm-processor", {
          numberOfInputs: 1,
          numberOfOutputs: 1,
          channelCount: 1,
        });
        workletNode.port.onmessage = (event: MessageEvent<Float32Array>) => {
          if (event.data instanceof Float32Array) {
            handleFloatSamples(event.data);
          }
        };
        workletNodeRef.current = workletNode;
        source.connect(workletNode);
        workletNode.connect(muteGain);
        muteGain.connect(audioCtx.destination);
      } else {
        // Fallback only when AudioWorklet is unavailable
        const scriptNode = audioCtx.createScriptProcessor(4096, 1, 1);
        scriptNode.onaudioprocess = (ev: AudioProcessingEvent) => {
          const channel = ev.inputBuffer.getChannelData(0);
          handleFloatSamples(new Float32Array(channel));
        };
        scriptNodeRef.current = scriptNode;
        source.connect(scriptNode);
        scriptNode.connect(muteGain);
        muteGain.connect(audioCtx.destination);
      }
    },
    [flushPcmBuffer],
  );

  const startListening = useCallback(async () => {
    if (disabled || status !== "idle") {
      return;
    }

    setError(null);

    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      setError("Microphone capture is not supported in this browser.");
      return;
    }
    if (typeof WebSocket === "undefined") {
      setError("WebSocket is not supported in this browser.");
      return;
    }

    const epoch = sessionEpochRef.current + 1;
    sessionEpochRef.current = epoch;
    stoppingRef.current = false;
    committedPrefixRef.current = textRef.current;
    activePartialRef.current = "";
    setStatus("loading_model");

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
        },
      });
    } catch (err) {
      if (sessionEpochRef.current === epoch) {
        setStatus("idle");
        setError(formatMicrophoneError(err));
      }
      return;
    }

    if (sessionEpochRef.current !== epoch) {
      for (const track of stream.getTracks()) {
        track.stop();
      }
      return;
    }
    streamRef.current = stream;

    const wsUrl = buildSttWebSocketUrl(apiBase);
    let ws: WebSocket;
    try {
      ws = new WebSocket(wsUrl);
      ws.binaryType = "arraybuffer";
    } catch {
      teardownAll(false);
      setError("Could not connect to local speech-to-text service.");
      return;
    }
    wsRef.current = ws;

    ws.onmessage = (event: MessageEvent) => {
      if (sessionEpochRef.current !== epoch) return;
      if (typeof event.data !== "string") return;

      let msg: ServerSttEvent;
      try {
        msg = JSON.parse(event.data) as ServerSttEvent;
      } catch {
        return;
      }

      if (msg.type === "loading") {
        if (!stoppingRef.current) {
          setStatus("loading_model");
        }
        return;
      }

      if (msg.type === "ready") {
        if (stoppingRef.current) return;
        setStatus("listening");
        void startAudioPipeline(epoch, stream, ws).catch((err) => {
          if (sessionEpochRef.current === epoch) {
            setError(formatMicrophoneError(err));
            teardownAll(true);
          }
        });
        return;
      }

      if (msg.type === "partial" && typeof msg.text === "string") {
        if (stoppingRef.current) return;
        activePartialRef.current = msg.text;
        emitMergedText(committedPrefixRef.current, msg.text);
        return;
      }

      if (msg.type === "final" && typeof msg.text === "string") {
        const committed = applyMaxLength(
          mergeDictatedTranscript(committedPrefixRef.current, msg.text),
        );
        committedPrefixRef.current = committed;
        activePartialRef.current = "";
        onTextChangeRef.current(committed);
        if (stoppingRef.current) {
          teardownAll(false);
        }
        return;
      }

      if (msg.type === "error") {
        setError(msg.message?.trim() || "Local speech-to-text encountered an error.");
        teardownAll(true);
      }
    };

    ws.onerror = () => {
      if (sessionEpochRef.current !== epoch) return;
      setError("Local speech-to-text WebSocket connection failed.");
      teardownAll(true);
    };

    ws.onclose = (ev: CloseEvent) => {
      if (sessionEpochRef.current !== epoch) return;
      if (!stoppingRef.current && ev.code !== 1000 && ev.code !== 1005) {
        setError("Voice input connection closed unexpectedly.");
      }
      teardownAll(true);
    };
  }, [
    apiBase,
    applyMaxLength,
    disabled,
    emitMergedText,
    startAudioPipeline,
    status,
    teardownAll,
  ]);

  const toggleListening = useCallback(() => {
    if (status === "idle") {
      void startListening();
    } else {
      stopListening();
    }
  }, [startListening, status, stopListening]);

  const syncExternalTextEdit = useCallback(
    (nextText: string) => {
      if (status !== "idle") {
        committedPrefixRef.current = nextText;
        activePartialRef.current = "";
      }
    },
    [status],
  );

  const clearError = useCallback(() => {
    setError(null);
  }, []);

  useEffect(() => {
    return () => {
      teardownAll(false);
    };
  }, [teardownAll]);

  return {
    status,
    isListening: status === "listening",
    isLoadingModel: status === "loading_model",
    error,
    clearError,
    toggleListening,
    startListening,
    stopListening,
    abortListening,
    syncExternalTextEdit,
  };
}
