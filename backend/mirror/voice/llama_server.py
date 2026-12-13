import json
import logging
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from django.conf import settings

LLAMA_ZIP = (
    "https://github.com/ggml-org/llama.cpp/releases/download/"
    "b12359/llama-b12359-bin-win-cpu-x64.zip"
)

logger = logging.getLogger("mirror.voice")
_lock = threading.Lock()
_started = False
_llm_calls = 0


def llm_call_count() -> int:
    return _llm_calls


def ensure_started() -> None:
    global _started
    with _lock:
        if _started and health_ok():
            return
        model = download_model()
        exe = ensure_binary()
        if health_ok():
            _started = True
            return
        free_port()
        process = spawn(exe, model)
        wait_until_ready(process)
        _started = True


def complete(system: str, user: str) -> str:
    payload = {
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.1,
        "max_tokens": 180,
        "cache_prompt": True,
        "response_format": {"type": "json_object"},
    }
    try:
        return post_chat(payload)
    except urllib.error.HTTPError as exc:
        if exc.code not in (400, 422):
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Bielik odrzucił zapytanie: {detail[:300]}") from exc
        payload.pop("response_format", None)
        return post_chat(payload)


def download_model() -> Path:
    folder = settings.MIRROR_MODELS_DIR / "bielik"
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / settings.BIELIK_FILE
    ready = wait_for_partial_model(final)
    if ready is not None:
        return ready
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    from huggingface_hub import hf_hub_download

    path = hf_hub_download(
        repo_id=settings.BIELIK_REPO,
        filename=settings.BIELIK_FILE,
        local_dir=folder,
    )
    return Path(path)


def wait_for_partial_model(path: Path) -> Path | None:
    if not path.exists() or path.stat().st_size <= 0:
        return None
    from mirror.voice.runtime import _set

    last_size = -1
    stalls = 0
    target = 1_699_568_288
    while path.stat().st_size < target:
        size = path.stat().st_size
        percent = min(99, round(size * 100 / target))
        _set(detail=f"Pobieram Bielika: {percent}%.")
        if size == last_size:
            stalls += 1
            if stalls >= 30:
                return None
        else:
            stalls = 0
            last_size = size
        time.sleep(2)
    return path


def ensure_binary() -> Path:
    folder = settings.MIRROR_MODELS_DIR / "llama-cpp"
    existing = find_server(folder)
    if existing is not None:
        return existing
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / "llama-win-cpu-x64.zip"
    download_file(LLAMA_ZIP, archive)
    with zipfile.ZipFile(archive) as packed:
        packed.extractall(folder)
    existing = find_server(folder)
    if existing is None:
        raise RuntimeError("W paczce llama.cpp nie znalazłem llama-server.")
    return existing


def find_server(folder: Path) -> Path | None:
    if not folder.exists():
        return None
    matches = sorted(folder.rglob("llama-server.exe"))
    return matches[0] if matches else None


def download_file(url: str, target: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "mirror-local"})
    with urllib.request.urlopen(request, timeout=120) as response, target.open("wb") as handle:
        while True:
            chunk = response.read(1024 * 256)
            if not chunk:
                break
            handle.write(chunk)


def spawn(exe: Path, model: Path) -> subprocess.Popen:
    help_text = server_help(exe)
    threads = max(2, (os.cpu_count() or 4) - 1)
    command = [
        str(exe),
        "-m",
        str(model),
        "--host",
        "127.0.0.1",
        "--port",
        str(settings.LLAMA_PORT),
        "-c",
        "2048",
        "-t",
        str(threads),
    ]
    if "-ngl" in help_text or "--gpu-layers" in help_text or "--n-gpu-layers" in help_text:
        command.extend(["-ngl", "0"])
    if "--jinja" in help_text:
        command.append("--jinja")
    if "--no-webui" in help_text:
        command.append("--no-webui")
    log_path = settings.MIRROR_MODELS_DIR / "llama-server.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_handle = log_path.open("ab", buffering=0)
    return subprocess.Popen(
        command,
        cwd=exe.parent,
        stdin=subprocess.DEVNULL,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def server_help(exe: Path) -> str:
    try:
        completed = subprocess.run(
            [str(exe), "--help"],
            cwd=exe.parent,
            check=False,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return f"{completed.stdout}\n{completed.stderr}"


def wait_until_ready(process: subprocess.Popen) -> None:
    log_path = settings.MIRROR_MODELS_DIR / "llama-server.log"
    deadline = time.time() + 180
    while time.time() < deadline:
        if process.poll() is not None:
            tail = ""
            if log_path.exists():
                tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
            raise RuntimeError(f"Proces Bielika zakończył się przed startem. {tail}")
        if health_ok():
            return
        time.sleep(1)
    raise RuntimeError("Bielik nie zdążył się załadować na CPU.")


def health_ok() -> bool:
    try:
        with urllib.request.urlopen(endpoint("/health"), timeout=1) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        return False


def post_chat(payload: dict) -> str:
    global _llm_calls
    _llm_calls += 1
    logger.info("Bielik: wywołanie %s.", _llm_calls)
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        endpoint("/v1/chat/completions"),
        data=body,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        data = json.loads(response.read().decode("utf-8"))
    message = data["choices"][0]["message"]
    content = message.get("content") or ""
    if not str(content).strip():
        raise RuntimeError("Bielik zwrócił pustą odpowiedź.")
    return str(content)


def endpoint(path: str) -> str:
    return f"http://127.0.0.1:{settings.LLAMA_PORT}{path}"


def free_port() -> None:
    pids = listening_pids(settings.LLAMA_PORT)
    if not pids:
        return
    for pid in pids:
        name = process_name(pid).lower()
        if "llama-server" not in name:
            raise RuntimeError(
                f"Port {settings.LLAMA_PORT} jest zajęty przez inny program ({name or pid})."
            )
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/F"],
            check=False,
            capture_output=True,
        )
    time.sleep(0.6)


def listening_pids(port: int) -> list[int]:
    try:
        output = subprocess.check_output(
            ["netstat", "-ano", "-p", "tcp"],
            text=True,
            errors="replace",
        )
    except (OSError, subprocess.CalledProcessError):
        return []
    token = f":{port}"
    pids = []
    for line in output.splitlines():
        if "LISTENING" not in line or token not in line:
            continue
        parts = line.split()
        if parts and parts[-1].isdigit():
            pids.append(int(parts[-1]))
    return pids


def process_name(pid: int) -> str:
    try:
        output = subprocess.check_output(
            ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
            text=True,
            errors="replace",
        )
    except (OSError, subprocess.CalledProcessError):
        return ""
    if output.startswith('"'):
        return output.split('"', 2)[1]
    return ""
