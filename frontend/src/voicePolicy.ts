export function commandFromTranscript(value: string): string {
  return value.trim();
}

export function shouldCaptureSamples(phase: string, handling: boolean, suppressUntil: number, now: number): boolean {
  return !handling && now >= suppressUntil && (phase === "idle" || phase === "speech");
}

export function microphoneErrorMessage(error: unknown): string {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return "Zezwól na mikrofon, a potem kliknij Włącz mikrofon.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "Mikrofon jest zajęty przez inny program. Zamknij go i kliknij Włącz mikrofon.";
  }
  if (name === "NotFoundError") return "Nie znaleziono mikrofonu.";
  return "Nie udało się włączyć mikrofonu. Kliknij Włącz mikrofon.";
}
