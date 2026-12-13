import { applyWidgets, restoreWidgets, selectedWeatherCity } from "./widgets";
import { commandFromTranscript, microphoneErrorMessage, shouldCaptureSamples } from "./voicePolicy";

type Phase =
  | "boot"
  | "model-error"
  | "mic-error"
  | "idle"
  | "speech"
  | "recognizing"
  | "thinking"
  | "speaking";

type VoiceAction = {
  name: string;
  value?: string | number | null;
  title?: string;
  body?: string;
  widget?: string;
  data?: unknown;
};

type StatusResponse = {
  stt: string;
  brain: string;
  detail: string;
  error: string;
};

type TranscribeResponse = {
  ok: boolean;
  transcript?: string;
  silence?: boolean;
  error?: string;
  detail?: string;
};

type InterpretResponse = {
  ok: boolean;
  reply?: string;
  transcript?: string;
  heard?: string;
  actions?: VoiceAction[];
  error?: string;
  detail?: string;
};

const LABELS: Record<Phase, string> = {
  boot: "Uruchamianie...",
  "model-error": "Modele niedostępne",
  "mic-error": "Błąd mikrofonu",
  idle: "Nasłuchuję",
  speech: "Słucham wypowiedzi...",
  recognizing: "Rozpoznaję mowę...",
  thinking: "Przetwarzam polecenie...",
  speaking: "Odpowiadam...",
};

const GREETING = "Cześć! Jestem Mirror AI. Możesz już wydawać mi polecenia.";

const TARGET_RATE = 16_000;
const START_SAMPLES = 2_400;
const END_SILENCE = 15_200;
const MIN_SPEECH = 3_200;
const MAX_SPEECH = TARGET_RATE * 22;
const PRE_ROLL = 8_000;

export function startVoice(volumeInput: HTMLInputElement, volumeValue: HTMLSpanElement): void {
  const voice = requireElement<HTMLElement>("#voice");
  const stateText = requireElement<HTMLParagraphElement>("#voice-state");
  const heardText = requireElement<HTMLParagraphElement>("#voice-heard");
  const replyText = requireElement<HTMLParagraphElement>("#voice-reply");
  const micButton = requireElement<HTMLButtonElement>("#voice-mic");
  const musicState = requireElement<HTMLParagraphElement>("#music-state");
  const veil = requireElement<HTMLDivElement>("#brightness-veil");
  const controlFeedback = requireElement<HTMLDivElement>("#control-feedback");
  restoreWidgets();

  let phase: Phase = "boot";
  let brightness = readStoredLevel("mirror-brightness", 100);
  let lastAudibleVolume = readStoredLevel("mirror-volume-before-mute", 50) || 50;
  let feedbackTimer = 0;
  volumeInput.value = String(readStoredLevel("mirror-volume", 50));
  volumeValue.textContent = volumeInput.value;
  veil.style.opacity = ((100 - brightness) / 100 * 0.72).toFixed(3);
  volumeInput.addEventListener("input", () => {
    const level = clamp(Number(volumeInput.value));
    storeLevel("mirror-volume", level);
    if (level > 0) {
      lastAudibleVolume = level;
      storeLevel("mirror-volume-before-mute", level);
    }
  });
  let speakToken = 0;
  let suppressMicUntil = 0;
  let pendingGreeting = false;
  let greetingAttempted = false;
  let handling = false;
  let awaitingWeatherCity = false;
  let micStream: MediaStream | null = null;
  let audioContext: AudioContext | null = null;
  let inSpeech = false;
  let speechRun = 0;
  let silenceRun = 0;
  let speechSamples = 0;
  let noise = 0.004;
  let preRoll: Float32Array[] = [];
  let preRollSamples = 0;
  let speechChunks: Float32Array[] = [];

  function setPhase(next: Phase): void {
    phase = next;
    voice.dataset.phase = next;
    stateText.textContent = LABELS[next];
  }

  sampleSink = acceptSamples;
  replyText.textContent = GREETING;
  micButton.addEventListener("click", () => {
    void startMic();
  });
  const retryGreeting = (): void => {
    if (pendingGreeting && micStream) {
      pendingGreeting = false;
      speak(GREETING, true);
    }
  };
  window.addEventListener("pointerdown", retryGreeting);
  window.addEventListener("keydown", retryGreeting);
  watchMicrophonePermission();
  void boot();

  async function boot(): Promise<void> {
    try {
      await waitForModels();
      await startMic();
    } catch (error) {
      setPhase("model-error");
      replyText.textContent = error instanceof Error ? error.message : "Nie udało się uruchomić głosu.";
    }
  }

  async function waitForModels(): Promise<void> {
    let failures = 0;
    for (;;) {
      try {
        const response = await fetch("/api/voice/status/");
        if (!response.ok) {
          throw new Error("Serwer głosu nie odpowiada.");
        }
        failures = 0;
        const data = (await response.json()) as StatusResponse;
        if (phase === "boot") {
          stateText.textContent = data.detail || LABELS.boot;
        }
        if (data.stt === "ready") {
          return;
        }
        if (data.stt === "error") {
          throw new Error(data.error || data.detail || "Nie udało się załadować modeli.");
        }
      } catch (error) {
        failures += 1;
        if (failures > 8) {
          throw error instanceof Error ? error : new Error("Serwer głosu nie odpowiada.");
        }
        if (phase === "boot") {
          stateText.textContent = "Łączę z serwerem głosu…";
        }
      }
      await delay(1500);
    }
  }

  async function startMic(): Promise<void> {
    if (micStream) {
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      showMicProblem("Ta przeglądarka nie udostępnia mikrofonu.");
      return;
    }
    if (audioContext) {
      await audioContext.close().catch(() => undefined);
      audioContext = null;
    }
    try {
      micStream = await openMicrophone();
      audioContext = new AudioContext();
      await audioContext.resume();
      await connectCapture(audioContext, micStream);
      micButton.hidden = true;
      replyText.textContent = "";
      heardText.textContent = "";
      setPhase("idle");
      if (!greetingAttempted) {
        greetingAttempted = true;
        replyText.textContent = GREETING;
        speak(GREETING, true);
      }
      const track = micStream.getAudioTracks()[0];
      console.info("Ustawienia mikrofonu", track?.getSettings());
      track?.addEventListener("ended", () => {
        micStream = null;
        void audioContext?.close();
        audioContext = null;
        preRoll = [];
        speechChunks = [];
        inSpeech = false;
        showMicProblem("Mikrofon został rozłączony.");
      });
    } catch (error) {
      micStream?.getTracks().forEach((track) => track.stop());
      micStream = null;
      await audioContext?.close().catch(() => undefined);
      audioContext = null;
      showMicProblem(microphoneErrorMessage(error));
    }
  }

  function showMicProblem(text: string): void {
    setPhase("mic-error");
    replyText.textContent = text;
    micButton.hidden = false;
  }

  function acceptSamples(samples: Float32Array): void {
    if (!samples.length || !shouldCaptureSamples(phase, handling, suppressMicUntil, Date.now())) {
      return;
    }

    const level = rms(samples);
    const peak = samples.reduce((max, sample) => Math.max(max, Math.abs(sample)), 0);
    const impulsive = peak > 0.08 && peak > level * 11;
    const threshold = Math.max(0.005, noise * 2.3);
    const voiced = level > threshold && !impulsive;
    if (!inSpeech && !voiced && !impulsive) {
      noise = Math.min(0.06, noise * 0.98 + level * 0.02);
    }

    if (!inSpeech) {
      pushPreRoll(samples);
      if (!voiced) {
        speechRun = 0;
        return;
      }
      speechRun += samples.length;
      if (speechRun < START_SAMPLES) {
        return;
      }
      inSpeech = true;
      speechChunks = preRoll.slice();
      speechSamples = preRollSamples;
      preRoll = [];
      preRollSamples = 0;
      silenceRun = 0;
      heardText.textContent = "Słucham…";
      replyText.textContent = "";
      setPhase("speech");
      return;
    }

    speechChunks.push(samples);
    speechSamples += samples.length;
    if (voiced) {
      silenceRun = 0;
    } else {
      silenceRun += samples.length;
    }
    if (silenceRun >= END_SILENCE || speechSamples >= MAX_SPEECH) {
      finishUtterance(speechSamples >= MAX_SPEECH);
    }
  }

  function pushPreRoll(samples: Float32Array): void {
    preRoll.push(samples);
    preRollSamples += samples.length;
    while (preRollSamples > PRE_ROLL && preRoll.length > 1) {
      const removed = preRoll.shift();
      if (!removed) {
        break;
      }
      preRollSamples -= removed.length;
    }
  }

  function finishUtterance(forced: boolean): void {
    const chunks = speechChunks;
    const drop = forced ? 0 : Math.max(0, silenceRun - 4_800);
    inSpeech = false;
    speechChunks = [];
    speechSamples = 0;
    silenceRun = 0;
    speechRun = 0;
    preRoll = [];
    preRollSamples = 0;
    const audio = collect(chunks, drop);
    if (audio.length < MIN_SPEECH) {
      setPhase("idle");
      return;
    }
    void submit(audio);
  }

  async function submit(samples: Float32Array): Promise<void> {
    handling = true;
    setPhase("recognizing");
    try {
      const transcribed = await postWav("/api/voice/transcribe/", encodeWav(samples, TARGET_RATE));
      const transcript = commandFromTranscript(transcribed.transcript || "");
      if (!transcript) {
        heardText.textContent = "Nie usłyszałem wyraźnej mowy. Spróbuj ponownie.";
        setPhase("idle");
        return;
      }
      heardText.textContent = transcript;
      let command = transcript;
      if (awaitingWeatherCity) {
        awaitingWeatherCity = false;
        if (/^(?:w\s+|we\s+)?[\p{L}-]+(?:\s+[\p{L}-]+){0,2}[?.!]?$/iu.test(command)
          && !/(?:pogod|pokaż|pokaz|ukryj|kalendarz|głoś|glos|jasno)/iu.test(command)) {
          command = `Pokaż pogodę w ${command.replace(/^(?:w|we)\s+/iu, "").replace(/[?.!]$/u, "")}`;
        }
      }
      setPhase("thinking");
      const interpreted = await postJson("/api/voice/interpret/", {
        text: command,
        volume: Number(volumeInput.value),
        brightness,
        weather_city: selectedWeatherCity(),
      });
      applyActions(interpreted.actions ?? []);
      const understood = (interpreted.transcript || command).trim();
      const heard = (interpreted.heard || "").trim();
      heardText.textContent =
        heard && heard.toLowerCase() !== understood.toLowerCase()
          ? `${heard} → ${understood}`
          : transcript;
      replyText.textContent = interpreted.reply || "";
      if (interpreted.reply) {
        speak(interpreted.reply);
      } else {
        setPhase("idle");
      }
    } catch (error) {
      replyText.textContent = error instanceof Error ? error.message : "Nie udało się rozpoznać mowy.";
      setPhase("idle");
    } finally {
      handling = false;
    }
  }

  function applyActions(actions: VoiceAction[]): void {
    for (const action of actions) {
      if (action.name === "request_weather_city") {
        awaitingWeatherCity = true;
      }
      if (action.name === "set_volume" && action.value != null) {
        setVolume(clamp(Number(action.value)));
      }
      if (action.name === "restore_volume") {
        setVolume(lastAudibleVolume || 50);
      }
      if (action.name === "set_brightness" && action.value != null) {
        brightness = clamp(Number(action.value));
        veil.style.opacity = ((100 - brightness) / 100 * 0.72).toFixed(3);
        storeLevel("mirror-brightness", brightness);
        showFeedback("Jasność ekranu", brightness);
      }
      if (action.name === "music") {
        const mode = String(action.value ?? "on");
        musicState.hidden = mode === "off";
        musicState.textContent =
          mode === "pause" ? "Muzyka wstrzymana" : mode === "off" ? "Muzyka wyłączona" : "Muzyka włączona";
      }
    }
    applyWidgets(actions);
  }

  function setVolume(level: number): void {
    if (level === 0 && Number(volumeInput.value) > 0) {
      lastAudibleVolume = Number(volumeInput.value);
      storeLevel("mirror-volume-before-mute", lastAudibleVolume);
    }
    if (level > 0) {
      lastAudibleVolume = level;
      storeLevel("mirror-volume-before-mute", level);
    }
    volumeInput.value = String(level);
    volumeValue.textContent = String(level);
    storeLevel("mirror-volume", level);
    showFeedback("Głośność mowy", level);
  }

  function showFeedback(label: string, level: number): void {
    controlFeedback.textContent = `${label}: ${level} procent`;
    controlFeedback.hidden = false;
    window.clearTimeout(feedbackTimer);
    feedbackTimer = window.setTimeout(() => { controlFeedback.hidden = true; }, 2500);
  }

  function speak(text: string, startup = false): void {
    if (!window.speechSynthesis || Number(volumeInput.value) === 0) {
      setPhase("idle");
      return;
    }
    speakToken += 1;
    const token = speakToken;
    window.speechSynthesis.cancel();
    resetSpeechDetection();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "pl-PL";
    utterance.rate = 1;
    utterance.volume = Math.min(1, Math.max(0, Number(volumeInput.value) / 100));
    const availableVoices = window.speechSynthesis.getVoices();
    const polish = availableVoices
      .filter((item) => item.lang.toLowerCase() === "pl-pl")
      .sort((a, b) => voiceScore(b) - voiceScore(a))[0];
    if (availableVoices.length && !polish) {
      setPhase("idle");
      return;
    }
    if (polish) {
      utterance.voice = polish;
    }
    let started = false;
    let startTimer = 0;
    let completionTimer = 0;
    utterance.onstart = () => {
      started = true;
      pendingGreeting = false;
      window.clearTimeout(startTimer);
      completionTimer = window.setTimeout(() => {
        if (token === speakToken && phase === "speaking") {
          window.speechSynthesis.cancel();
          resetSpeechDetection();
          suppressMicUntil = Date.now() + 650;
          setPhase("idle");
        }
      }, 30_000);
    };
    utterance.onend = () => {
      window.clearTimeout(startTimer);
      window.clearTimeout(completionTimer);
      if (token !== speakToken || phase !== "speaking") {
        return;
      }
      resetSpeechDetection();
      suppressMicUntil = Date.now() + 650;
      setPhase("idle");
    };
    utterance.onerror = () => {
      window.clearTimeout(startTimer);
      window.clearTimeout(completionTimer);
      if (token === speakToken && phase === "speaking") {
        if (startup && !started) pendingGreeting = true;
        resetSpeechDetection();
        suppressMicUntil = Date.now() + 650;
        setPhase("idle");
      }
    };
    setPhase("speaking");
    try {
      window.speechSynthesis.speak(utterance);
    } catch {
      if (startup) pendingGreeting = true;
      suppressMicUntil = Date.now() + 650;
      setPhase("idle");
      return;
    }
    startTimer = window.setTimeout(() => {
      if (!started && token === speakToken && phase === "speaking") {
        window.speechSynthesis.cancel();
        if (startup) pendingGreeting = true;
        resetSpeechDetection();
        suppressMicUntil = Date.now() + 650;
        setPhase("idle");
      }
    }, startup ? 2500 : 4000);
  }

  function resetSpeechDetection(): void {
    inSpeech = false;
    speechRun = 0;
    silenceRun = 0;
    speechSamples = 0;
    preRoll = [];
    preRollSamples = 0;
    speechChunks = [];
  }
}

function readStoredLevel(key: string, fallback: number): number {
  try {
    const raw = localStorage.getItem(key);
    const value = Number(raw);
    return raw === null || !Number.isFinite(value) ? fallback : clamp(value);
  } catch { return fallback; }
}

function storeLevel(key: string, value: number): void {
  try { localStorage.setItem(key, String(value)); } catch { /* Optional persistence. */ }
}

function requireElement<T extends Element>(selector: string): T {
  const element = document.querySelector<T>(selector);
  if (!element) {
    throw new Error(`Brak elementu ${selector}`);
  }
  return element;
}

function voiceScore(voice: SpeechSynthesisVoice): number {
  const name = voice.name.toLowerCase();
  return (/(female|kobieta|zofia|paulina|agnieszka|ewa|maria)/.test(name) ? 10 : 0)
    + (/(neural|natural|online)/.test(name) ? 3 : 0);
}

async function openMicrophone(): Promise<MediaStream> {
  const audio = {
    channelCount: 1,
    echoCancellation: true,
    noiseSuppression: true,
    autoGainControl: true,
  };
  try {
    return await navigator.mediaDevices.getUserMedia({ audio, video: false });
  } catch (error) {
    if (!(error instanceof DOMException) || (error.name !== "OverconstrainedError" && error.name !== "NotSupportedError")) {
      throw error;
    }
    return navigator.mediaDevices.getUserMedia({ audio: true, video: false });
  }
}

async function connectCapture(context: AudioContext, stream: MediaStream): Promise<void> {
  const source = context.createMediaStreamSource(stream);
  const highpass = context.createBiquadFilter();
  highpass.type = "highpass";
  highpass.frequency.value = 120;
  const compressor = context.createDynamicsCompressor();
  compressor.threshold.value = -24;
  compressor.knee.value = 18;
  compressor.ratio.value = 2.2;
  compressor.attack.value = 0.003;
  compressor.release.value = 0.25;
  const mute = context.createGain();
  mute.gain.value = 0;
  source.connect(highpass);
  highpass.connect(compressor);

  try {
    await context.audioWorklet.addModule("/capture-worklet.js");
    const node = new AudioWorkletNode(context, "capture-processor");
    node.port.onmessage = (event: MessageEvent<Float32Array>) => {
      publish(context.sampleRate, event.data);
    };
    compressor.connect(node);
    node.connect(mute);
  } catch {
    const processor = context.createScriptProcessor(4096, 1, 1);
    processor.onaudioprocess = (event) => {
      publish(context.sampleRate, new Float32Array(event.inputBuffer.getChannelData(0)));
    };
    compressor.connect(processor);
    processor.connect(mute);
  }
  mute.connect(context.destination);
}

let sampleSink: ((samples: Float32Array) => void) | null = null;

function publish(sampleRate: number, input: Float32Array): void {
  sampleSink?.(downsample(input, sampleRate, TARGET_RATE));
}

function watchMicrophonePermission(): void {
  const permissions = navigator.permissions;
  if (!permissions?.query) {
    return;
  }
  permissions
    .query({ name: "microphone" as PermissionName })
    .then((status) => {
      status.addEventListener("change", () => {
        if (status.state === "granted") {
          const button = document.querySelector<HTMLButtonElement>("#voice-mic");
          button?.click();
        }
      });
    })
    .catch(() => undefined);
}

function rms(samples: Float32Array): number {
  let sum = 0;
  for (const sample of samples) {
    sum += sample * sample;
  }
  return Math.sqrt(sum / samples.length);
}

function collect(chunks: Float32Array[], dropTail: number): Float32Array {
  const total = Math.max(0, chunks.reduce((sum, chunk) => sum + chunk.length, 0) - dropTail);
  const output = new Float32Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    if (offset >= total) {
      break;
    }
    const take = Math.min(chunk.length, total - offset);
    output.set(chunk.subarray(0, take), offset);
    offset += take;
  }
  return output;
}

function downsample(input: Float32Array, fromRate: number, toRate: number): Float32Array {
  if (fromRate === toRate) {
    return input;
  }
  const ratio = fromRate / toRate;
  const length = Math.max(0, Math.floor(input.length / ratio));
  const output = new Float32Array(length);
  for (let index = 0; index < length; index += 1) {
    const start = Math.floor(index * ratio);
    const end = Math.min(input.length, Math.floor((index + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let cursor = start; cursor < end; cursor += 1) {
      sum += input[cursor];
      count += 1;
    }
    output[index] = count ? sum / count : 0;
  }
  return output;
}

function encodeWav(samples: Float32Array, sampleRate: number): ArrayBuffer {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  writeString(view, 0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeString(view, 8, "WAVE");
  writeString(view, 12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeString(view, 36, "data");
  view.setUint32(40, samples.length * 2, true);
  let offset = 44;
  for (const sample of samples) {
    const clamped = Math.max(-1, Math.min(1, sample));
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
    offset += 2;
  }
  return buffer;
}

function writeString(view: DataView, offset: number, value: string): void {
  for (let index = 0; index < value.length; index += 1) {
    view.setUint8(offset + index, value.charCodeAt(index));
  }
}

async function postWav(url: string, body: ArrayBuffer): Promise<TranscribeResponse> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "audio/wav" },
    body,
    signal: AbortSignal.timeout(120_000),
  });
  return readPayload<TranscribeResponse>(response);
}

async function postJson(url: string, payload: unknown): Promise<InterpretResponse> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(120_000),
  });
  return readPayload<InterpretResponse>(response);
}

async function readPayload<T extends { ok: boolean; error?: string; detail?: string }>(
  response: Response,
): Promise<T> {
  let data: T;
  try {
    data = (await response.json()) as T;
  } catch {
    throw new Error("Usługa głosu zwróciła nieczytelną odpowiedź.");
  }
  if (!response.ok || data.ok === false) {
    throw new Error(data.error || data.detail || "Usługa głosu nie odpowiedziała.");
  }
  return data;
}

function clamp(value: number): number {
  if (!Number.isFinite(value)) {
    return 0;
  }
  return Math.max(0, Math.min(100, Math.round(value)));
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}
