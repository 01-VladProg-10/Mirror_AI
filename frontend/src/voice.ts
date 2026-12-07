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
  boot: "Ładowanie modeli…",
  "model-error": "Modele niedostępne",
  "mic-error": "Błąd mikrofonu",
  idle: "Czuwanie",
  speech: "Nasłuchiwanie",
  recognizing: "Rozpoznawanie mowy",
  thinking: "Przetwarzanie polecenia",
  speaking: "Odpowiadam",
};

const TARGET_RATE = 16_000;
const START_SAMPLES = 1_600;
const END_SILENCE = 11_200;
const MIN_SPEECH = 3_200;
const MAX_SPEECH = TARGET_RATE * 12;
const PRE_ROLL = 4_800;
const AWAKE_MS = 18_000;

export function startVoice(volumeInput: HTMLInputElement, volumeValue: HTMLSpanElement): void {
  const voice = requireElement<HTMLElement>("#voice");
  const stateText = requireElement<HTMLParagraphElement>("#voice-state");
  const heardText = requireElement<HTMLParagraphElement>("#voice-heard");
  const replyText = requireElement<HTMLParagraphElement>("#voice-reply");
  const micButton = requireElement<HTMLButtonElement>("#voice-mic");
  const panel = requireElement<HTMLElement>("#mirror-panel");
  const panelTitle = requireElement<HTMLHeadingElement>("#mirror-panel-title");
  const panelBody = requireElement<HTMLParagraphElement>("#mirror-panel-body");
  const musicState = requireElement<HTMLParagraphElement>("#music-state");
  const veil = requireElement<HTMLDivElement>("#brightness-veil");

  let phase: Phase = "boot";
  let brightness = 100;
  let awakeUntil = 0;
  let speakToken = 0;
  let bargeInAllowedAt = 0;
  let handling = false;
  let micStream: MediaStream | null = null;
  let audioContext: AudioContext | null = null;
  let inSpeech = false;
  let speechRun = 0;
  let silenceRun = 0;
  let speechSamples = 0;
  let noise = 0.008;
  let preRoll: Float32Array[] = [];
  let preRollSamples = 0;
  let speechChunks: Float32Array[] = [];

  function setPhase(next: Phase): void {
    phase = next;
    voice.dataset.phase = next;
    stateText.textContent = LABELS[next];
    if (next === "idle" && !heardText.textContent) {
      heardText.textContent = isAwake() ? "Słucham polecenia." : "Powiedz: hejka kolego";
    }
  }

  function isAwake(): boolean {
    return Date.now() < awakeUntil;
  }

  function arm(): void {
    awakeUntil = Date.now() + AWAKE_MS;
  }

  sampleSink = acceptSamples;
  micButton.addEventListener("click", () => {
    void startMic();
  });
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
        if (data.stt === "ready" && data.brain === "ready") {
          return;
        }
        if (data.stt === "error" || data.brain === "error") {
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
      const track = micStream.getAudioTracks()[0];
      track?.addEventListener("ended", () => {
        micStream = null;
        showMicProblem("Mikrofon został rozłączony.");
      });
    } catch (error) {
      micStream = null;
      showMicProblem(micErrorText(error));
    }
  }

  function showMicProblem(text: string): void {
    setPhase("mic-error");
    replyText.textContent = text;
    micButton.hidden = false;
  }

  function acceptSamples(samples: Float32Array): void {
    if (!samples.length || handling) {
      return;
    }
    if (phase !== "idle" && phase !== "speech" && phase !== "speaking") {
      return;
    }
    if (phase === "speaking" && Date.now() < bargeInAllowedAt) {
      return;
    }

    const level = rms(samples);
    const interrupting = phase === "speaking";
    const threshold = Math.max(interrupting ? 0.035 : 0.012, noise * (interrupting ? 5 : 3));
    const voiced = level > threshold;
    if (!voiced && !inSpeech && !interrupting) {
      noise = noise * 0.9 + level * 0.1;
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
      if (interrupting) {
        stopSpeaking();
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
    const drop = forced ? 0 : Math.max(0, silenceRun - 1_920);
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
      const transcript = (transcribed.transcript || "").trim();
      if (!transcript) {
        heardText.textContent = "Cisza, pomijam.";
        setPhase("idle");
        return;
      }
      heardText.textContent = transcript;
      const command = prepareCommand(transcript);
      if (!command) {
        replyText.textContent = "Powiedz: hejka kolego";
        setPhase("idle");
        return;
      }
      setPhase("thinking");
      const interpreted = await postJson("/api/voice/interpret/", {
        text: command,
        volume: Number(volumeInput.value),
        brightness,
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

  function prepareCommand(transcript: string): string | null {
    const awake = isAwake();
    const woke = hasWake(transcript);
    if (!awake && !woke) {
      return null;
    }
    arm();
    if (!awake || woke) {
      return stripWake(transcript) || "Hejka kolego";
    }
    return transcript;
  }

  function applyActions(actions: VoiceAction[]): void {
    let showedPanel = false;
    for (const action of actions) {
      if (action.name === "set_volume" && action.value != null) {
        const level = String(clamp(Number(action.value)));
        volumeInput.value = level;
        volumeValue.textContent = level;
      }
      if (action.name === "set_brightness" && action.value != null) {
        brightness = clamp(Number(action.value));
        veil.style.opacity = ((100 - brightness) / 100 * 0.72).toFixed(3);
      }
      if (action.name === "music") {
        const mode = String(action.value ?? "on");
        musicState.hidden = mode === "off";
        musicState.textContent =
          mode === "pause" ? "Muzyka wstrzymana" : mode === "off" ? "Muzyka wyłączona" : "Muzyka włączona";
      }
      if (action.name === "show_calendar" || action.name === "show_tasks") {
        panel.hidden = false;
        panelTitle.textContent = action.title || "";
        panelBody.textContent = action.body || "";
        showedPanel = true;
      }
    }
    if (!showedPanel) {
      panel.hidden = true;
    }
  }

  function speak(text: string): void {
    if (!window.speechSynthesis) {
      setPhase("idle");
      return;
    }
    speakToken += 1;
    const token = speakToken;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "pl-PL";
    utterance.rate = 1;
    utterance.volume = Math.min(1, Math.max(0, Number(volumeInput.value) / 100));
    const polish = window.speechSynthesis
      .getVoices()
      .find((item) => item.lang.toLowerCase().startsWith("pl"));
    if (polish) {
      utterance.voice = polish;
    }
    utterance.onend = () => {
      if (token !== speakToken || phase !== "speaking") {
        return;
      }
      setPhase("idle");
    };
    utterance.onerror = () => {
      if (token === speakToken && phase === "speaking") {
        setPhase("idle");
      }
    };
    bargeInAllowedAt = Date.now() + 450;
    setPhase("speaking");
    window.speechSynthesis.speak(utterance);
  }

  function stopSpeaking(): void {
    speakToken += 1;
    window.speechSynthesis?.cancel();
  }
}

function requireElement<T extends Element>(selector: string): T {
  const element = document.querySelector<T>(selector);
  if (!element) {
    throw new Error(`Brak elementu ${selector}`);
  }
  return element;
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
  } catch {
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

function micErrorText(error: unknown): string {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return "Zezwól na mikrofon, a potem kliknij Włącz mikrofon.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "Mikrofon jest zajęty przez inny program. Zamknij go i kliknij Włącz mikrofon.";
  }
  if (name === "NotFoundError") {
    return "Nie znaleziono mikrofonu.";
  }
  return "Nie udało się włączyć mikrofonu. Kliknij Włącz mikrofon.";
}

function hasWake(text: string): boolean {
  const words = text.split(/\s+/);
  return words.some((word) => closeTo(word, "hejka")) && words.some((word) => closeTo(word, "kolego"));
}

function closeTo(word: string, target: string): boolean {
  const token = foldLetters(word);
  return token.length >= 4 && editDistance(token, target) <= 1;
}

function foldLetters(word: string): string {
  return word
    .toLowerCase()
    .replace(/[^\p{L}]/gu, "")
    .replace(/[ąà]/g, "a")
    .replace(/ć/g, "c")
    .replace(/ę/g, "e")
    .replace(/ł/g, "l")
    .replace(/ń/g, "n")
    .replace(/ó/g, "o")
    .replace(/ś/g, "s")
    .replace(/[źż]/g, "z");
}

function editDistance(left: string, right: string): number {
  const rows = left.length + 1;
  const cols = right.length + 1;
  const grid = Array.from({ length: rows }, () => new Array<number>(cols).fill(0));
  for (let i = 0; i < rows; i += 1) {
    grid[i][0] = i;
  }
  for (let j = 0; j < cols; j += 1) {
    grid[0][j] = j;
  }
  for (let i = 1; i < rows; i += 1) {
    for (let j = 1; j < cols; j += 1) {
      const cost = left[i - 1] === right[j - 1] ? 0 : 1;
      grid[i][j] = Math.min(grid[i - 1][j] + 1, grid[i][j - 1] + 1, grid[i - 1][j - 1] + cost);
    }
  }
  return grid[left.length][right.length];
}

function stripWake(text: string): string {
  const withoutGreeting = text.replace(
    /^(?:cześć|czesć|czesc|hej|witaj|halo|dzień dobry|dzien dobry)(?![\p{L}])[,!\s]*/iu,
    "",
  );
  return withoutGreeting
    .split(/\s+/)
    .filter((word) => word && !closeTo(word, "hejka") && !closeTo(word, "kolego"))
    .join(" ")
    .replace(/^[\s,!.?-]+|[\s,!.?-]+$/g, "")
    .replace(/\s+/g, " ")
    .trim();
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
