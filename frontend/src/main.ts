import "./style.css";
import { startVoice } from "./voice";

function requireElement<T extends Element>(selector: string): T {
  const element = document.querySelector<T>(selector);
  if (!element) {
    throw new Error(`Brak elementu ${selector}`);
  }
  return element;
}

const video = requireElement<HTMLVideoElement>("#camera");
const message = requireElement<HTMLDivElement>("#camera-message");
const messageText = requireElement<HTMLParagraphElement>("#camera-text");
const startButton = requireElement<HTMLButtonElement>("#camera-start");
const timeElement = requireElement<HTMLParagraphElement>("#time");
const dayElement = requireElement<HTMLParagraphElement>("#day");
const volumeInput = requireElement<HTMLInputElement>("#volume");
const volumeValue = requireElement<HTMLSpanElement>("#volume-value");

let startingCamera = false;

function showCameraMessage(text: string): void {
  messageText.textContent = text;
  message.hidden = false;
}

function hideCameraMessage(): void {
  message.hidden = true;
}

function cameraErrorText(error: unknown): string {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return "Zezwól na kamerę w podglądzie, a potem kliknij Włącz kamerę.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "Kamera jest zajęta przez inny program. Zamknij go i kliknij Włącz kamerę.";
  }
  if (name === "NotFoundError") {
    return "Nie znaleziono kamery.";
  }
  return "Nie udało się włączyć kamery. Kliknij Włącz kamerę.";
}

async function startCamera(): Promise<void> {
  if (startingCamera || video.srcObject) {
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    showCameraMessage("Ta przeglądarka nie udostępnia kamery.");
    return;
  }

  startingCamera = true;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: true,
    });
    video.srcObject = stream;
    video.muted = true;
    await video.play();
    hideCameraMessage();
  } catch (error) {
    if (video.srcObject instanceof MediaStream) {
      for (const track of video.srcObject.getTracks()) {
        track.stop();
      }
    }
    video.srcObject = null;
    showCameraMessage(cameraErrorText(error));
  } finally {
    startingCamera = false;
  }
}

startButton.addEventListener("click", () => {
  void startCamera();
});

function retryWhenCameraIsAllowed(): void {
  const permissions = navigator.permissions;
  if (!permissions?.query) {
    return;
  }

  permissions
    .query({ name: "camera" as PermissionName })
    .then((status) => {
      const retryIfGranted = (): void => {
        if (status.state === "granted") {
          void startCamera();
        }
      };
      status.addEventListener("change", retryIfGranted);
      retryIfGranted();
    })
    .catch(() => {
      // Wbudowany podgląd Cursora nie zawsze obsługuje to zapytanie.
    });
}

retryWhenCameraIsAllowed();

async function refreshClock(): Promise<void> {
  const response = await fetch("/api/now/");
  if (!response.ok) {
    return;
  }

  const data = (await response.json()) as { time: string; day: string };
  timeElement.textContent = data.time;
  dayElement.textContent = data.day;
}

volumeInput.addEventListener("input", () => {
  volumeValue.textContent = volumeInput.value;
});

startVoice(volumeInput, volumeValue);
void startCamera();
void refreshClock();
window.setInterval(() => {
  void refreshClock();
}, 1000);
