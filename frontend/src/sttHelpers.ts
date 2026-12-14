export const STT_TARGET_SAMPLE_RATE = 16000;

export function buildSttWebSocketUrl(apiBase: string): string {
  const trimmed = apiBase.trim().replace(/\/+$/, "");
  if (!trimmed) {
    if (typeof window !== "undefined" && window.location) {
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      return `${proto}//${window.location.host}/api/stt/stream`;
    }
    return "ws://127.0.0.1:8000/api/stt/stream";
  }
  if (trimmed.startsWith("https://")) {
    return `wss://${trimmed.slice("https://".length)}/api/stt/stream`;
  }
  if (trimmed.startsWith("http://")) {
    return `ws://${trimmed.slice("http://".length)}/api/stt/stream`;
  }
  if (trimmed.startsWith("wss://") || trimmed.startsWith("ws://")) {
    return `${trimmed}/api/stt/stream`;
  }
  return `ws://${trimmed}/api/stt/stream`;
}

export function mergeDictatedTranscript(
  committedPrefix: string,
  activePartial: string,
): string {
  const partial = activePartial.trim();
  if (!partial) {
    return committedPrefix;
  }
  if (!committedPrefix) {
    return partial;
  }
  if (/\s$/.test(committedPrefix)) {
    return `${committedPrefix}${partial}`;
  }
  return `${committedPrefix} ${partial}`;
}

function clampFloatToInt16(sample: number): number {
  const clamped = Math.max(-1, Math.min(1, sample));
  return clamped < 0 ? Math.round(clamped * 32768) : Math.round(clamped * 32767);
}

export function downsampleToPcm16(
  float32Input: Float32Array,
  inputSampleRate: number,
  targetSampleRate: number = STT_TARGET_SAMPLE_RATE,
): Int16Array {
  if (inputSampleRate <= 0 || !Number.isFinite(inputSampleRate)) {
    throw new RangeError("inputSampleRate must be a positive finite number.");
  }
  if (targetSampleRate <= 0 || !Number.isFinite(targetSampleRate)) {
    throw new RangeError("targetSampleRate must be a positive finite number.");
  }
  if (float32Input.length === 0) {
    return new Int16Array(0);
  }

  if (inputSampleRate === targetSampleRate) {
    const out = new Int16Array(float32Input.length);
    for (let i = 0; i < float32Input.length; i++) {
      out[i] = clampFloatToInt16(float32Input[i]);
    }
    return out;
  }

  if (inputSampleRate > targetSampleRate) {
    const ratio = inputSampleRate / targetSampleRate;
    const outputLength = Math.max(1, Math.floor(float32Input.length / ratio));
    const result = new Int16Array(outputLength);
    let offsetBuffer = 0;

    for (let i = 0; i < outputLength; i++) {
      const nextOffsetBuffer = Math.min(
        float32Input.length,
        Math.round((i + 1) * ratio),
      );
      let sum = 0;
      let count = 0;
      for (let j = offsetBuffer; j < nextOffsetBuffer; j++) {
        sum += float32Input[j];
        count++;
      }
      const fallbackIdx = Math.min(offsetBuffer, float32Input.length - 1);
      const averaged = count > 0 ? sum / count : float32Input[fallbackIdx];
      result[i] = clampFloatToInt16(averaged);
      offsetBuffer = nextOffsetBuffer;
    }
    return result;
  }

  // Upsample via linear interpolation when input rate is below target rate
  const ratio = (float32Input.length - 1) / Math.max(1, Math.round(float32Input.length * (targetSampleRate / inputSampleRate)) - 1);
  const outputLength = Math.max(
    1,
    Math.round(float32Input.length * (targetSampleRate / inputSampleRate)),
  );
  const result = new Int16Array(outputLength);
  for (let i = 0; i < outputLength; i++) {
    const pos = i * ratio;
    const idx = Math.floor(pos);
    const frac = pos - idx;
    const s0 = float32Input[Math.min(idx, float32Input.length - 1)];
    const s1 = float32Input[Math.min(idx + 1, float32Input.length - 1)];
    result[i] = clampFloatToInt16(s0 + (s1 - s0) * frac);
  }
  return result;
}

export function formatMicrophoneError(err: unknown): string {
  const name = (err as { name?: string })?.name ?? "";
  const message = (err as { message?: string })?.message ?? "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return "Microphone permission denied. Allow microphone access in your browser settings to dictate.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "No microphone was found on this device.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "Microphone is currently in use by another application.";
  }
  if (message.trim()) {
    return message.trim();
  }
  return "Could not access microphone for voice dictation.";
}
