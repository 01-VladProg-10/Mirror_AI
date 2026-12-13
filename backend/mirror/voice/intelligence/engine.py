"""Rdzeń asystenta: plan, narzędzia, baza wiedzy, pamięć i kontrola odpowiedzi.

Bielik zostaje modelem językowym. Fakty z pogody, zegara, kalkulatora, wyszukiwarki
i bazy wiedzy są wstawiane z narzędzi, bo model 1.5B nie utrzyma ich sam.
"""

import logging
from pathlib import Path

from django.conf import settings

from mirror.voice.errors import VoiceError
from mirror.voice.intelligence.knowledge import Knowledge
from mirror.voice.intelligence.memory import Memory
from mirror.voice.intelligence.planner import plan
from mirror.voice.intelligence.store import Store
from mirror.voice.intelligence.textutil import clip, fold, sanitize
from mirror.voice.intelligence.tools import ToolResult
from mirror.voice.intelligence.tools import calculator, clock, search, weather, widgets
from mirror.voice.intelligence.validator import guard

logger = logging.getLogger("mirror.voice")

_LIVE = ("dzisiaj", "dzis", "teraz", "aktualnie", "wczoraj", "cena", "kurs")


class Assistant:
    def __init__(self, db_path: Path | None = None) -> None:
        path = Path(db_path) if db_path else Path(settings.ASSISTANT_DB)
        self.store = Store(path)
        self.knowledge = Knowledge(self.store)
        self.memory = Memory(self.store)
        self.knowledge.on_document = self.memory.note_document
        self.knowledge.on_delete = self.memory.forget_source

    def answer(self, text: str, volume: int = 50, brightness: int = 100, last_weather_city: str = "") -> dict:
        heard = clip(text, 400)
        if not heard:
            raise VoiceError("Brak tekstu do interpretacji.")
        try:
            self.knowledge.sync_directory(Path(settings.KNOWLEDGE_DIR))
        except OSError:
            logger.exception("Nie udało się odświeżyć bazy wiedzy.")
        chosen = plan(heard)
        logger.info("Asystent: %s", ", ".join(chosen.tools))
        if chosen.clarify:
            return self._finish(heard, chosen, chosen.clarify, [], True, [])

        speeches: list[str] = []
        sources: list[dict] = []
        actions: list[dict] = []
        uncertain = False
        for name in chosen.tools:
            if name == "device":
                from mirror.voice.actions import device_command

                decision = device_command(heard, volume, brightness)
                if decision:
                    speeches.append(decision["reply"])
                    actions.extend(decision["actions"])
                continue
            if name == "mirror":
                speech, mirror_actions = self._mirror(heard, volume, brightness)
                speeches.append(speech)
                actions.extend(mirror_actions)
                continue
            result = self._run(name, heard, last_weather_city)
            if result.speech:
                speeches.append(result.speech)
            sources.extend(result.sources)
            actions.extend(result.actions)
            uncertain = uncertain or result.uncertain
        reply = " ".join(speeches).strip()
        reply, uncertain = guard(reply, uncertain)
        return self._finish(heard, chosen, reply, sources, uncertain, actions)

    def _run(self, name: str, text: str, last_weather_city: str = "") -> ToolResult:
        if name == "weather":
            return weather.answer(text)
        if name == "clock":
            return clock.answer(text)
        if name == "calculator":
            return calculator.answer(text)
        if name == "search":
            return search.answer(text)
        if name == "memory_write":
            return self.memory.remember_utterance(text)
        if name == "memory_read":
            return self.memory.recall(text)
        if name == "memory_forget":
            return self.memory.forget(text)
        if name == "knowledge":
            return self._knowledge(text)
        if name == "widget":
            return widgets.answer(text, last_weather_city)
        return ToolResult("Nie mam narzędzia do tego pytania.", uncertain=True, ok=False)

    def _knowledge(self, text: str) -> ToolResult:
        found = self.knowledge.reply_for(text)
        if found["hit"]:
            return ToolResult(found["speech"], sources=found["sources"], uncertain=found["uncertain"])
        folded = fold(text)
        if "w bazie" in folded or "z bazy" in folded or not _brain_ready():
            return ToolResult("Nie mam tego w bazie wiedzy.", uncertain=True)
        if any(word in folded for word in _LIVE):
            return ToolResult(
                "Nie mam aktualnych danych. Powiedz „wyszukaj”, jeśli mam sprawdzić to w internecie.",
                uncertain=True,
            )
        phrased = self._phrase(text, "Brak pasujących fragmentów w bazie wiedzy.")
        return ToolResult(phrased["reply"], uncertain=phrased["uncertain"])

    def _phrase(self, question: str, data: str) -> dict:
        from mirror.voice.brain import bielik
        from mirror.voice.intelligence.context import untrusted
        from mirror.voice.runtime import infer_lock

        packed = untrusted("dane", sanitize(data))
        conversation = untrusted("rozmowa", self.memory.recent() or "brak")
        try:
            with infer_lock:
                return bielik.reply_grounded(question, packed, conversation)
        except (OSError, RuntimeError, TimeoutError):
            logger.exception("Bielik nie ułożył odpowiedzi.")
            return {"reply": "Nie mam wystarczających danych, żeby odpowiedzieć.", "uncertain": True}

    def _mirror(self, text: str, volume: int, brightness: int) -> tuple[str, list[dict]]:
        from mirror.voice.actions import execute
        from mirror.voice.brain import bielik
        from mirror.voice.runtime import infer_lock

        with infer_lock:
            decision = bielik.interpret(text, volume, brightness)
        result = execute(decision, text, volume, brightness)
        return result["reply"], result["actions"]

    def _finish(self, heard, chosen, reply, sources, uncertain, actions) -> dict:
        self.memory.add_turn(heard, reply)
        return {
            "reply": reply,
            "actions": actions,
            "plan": chosen.as_dict(),
            "sources": sources,
            "uncertain": uncertain,
        }


_assistant: Assistant | None = None


def get_assistant() -> Assistant:
    global _assistant
    if _assistant is None:
        _assistant = Assistant()
    return _assistant


def _brain_ready() -> bool:
    from mirror.voice.runtime import status

    return status().get("brain") == "ready"
