import assert from "node:assert/strict";
import test from "node:test";

const { commandFromTranscript, shouldCaptureSamples, microphoneErrorMessage } = await import("../src/voicePolicy.ts");

test("polecenia są przyjmowane bez słowa wybudzającego", () => {
  assert.equal(commandFromTranscript("  Ustaw głośność na pięćdziesiąt procent.  "),
    "Ustaw głośność na pięćdziesiąt procent.");
  assert.equal(commandFromTranscript("Ukryj kalendarz"), "Ukryj kalendarz");
  assert.equal(commandFromTranscript("  "), "");
});

test("nasłuch wraca po kolejnych wypowiedziach i po odpowiedzi", () => {
  assert.equal(shouldCaptureSamples("idle", false, 0, 1000), true);
  assert.equal(shouldCaptureSamples("speech", false, 0, 1000), true);
  assert.equal(shouldCaptureSamples("recognizing", false, 0, 1000), false);
  assert.equal(shouldCaptureSamples("idle", true, 0, 1000), false);
  assert.equal(shouldCaptureSamples("speaking", false, 0, 1000), false);
  assert.equal(shouldCaptureSamples("idle", false, 1600, 1200), false);
  assert.equal(shouldCaptureSamples("idle", false, 1600, 1600), true);
});

test("odmowa dostępu do mikrofonu daje polską wskazówkę", () => {
  assert.match(microphoneErrorMessage(new DOMException("", "NotAllowedError")), /Zezwól na mikrofon/);
  assert.match(microphoneErrorMessage(new DOMException("", "NotReadableError")), /zajęty/);
});
