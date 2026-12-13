"""Pamięć rozmowy, preferencje, zadania i notatki. Sekrety nie są zapisywane."""

import re
from datetime import datetime, timedelta

from mirror.voice.intelligence.store import Store
from mirror.voice.intelligence.textutil import clip, fold, looks_secret, tokens
from mirror.voice.intelligence.tools import ToolResult

_STALE_DAYS = 180


class Memory:
    def __init__(self, store: Store) -> None:
        self.store = store

    def remember_utterance(self, text: str) -> ToolResult:
        if looks_secret(text):
            return ToolResult(
                "Nie zapisuję haseł, tokenów ani danych wrażliwych.",
                uncertain=True,
                ok=False,
            )
        name = _capture(text, r"nazywam si[eę]\s+(.+)")
        if name:
            self.remember("preference", name, key="name")
            return ToolResult(f"Zapamiętam, że masz na imię {name}.")
        task = _capture(text, r"przypomnij mi(?:\s*,)?(?:\s+że|\s+ze)?\s*(.+)")
        if task:
            self.remember("task", task, key=f"task:{fold(task)}")
            return ToolResult(f"Zapamiętane zadanie: {task}.")
        liked = _capture(text, r"lubi[eę]\s+(.+)")
        if liked:
            self.remember("preference", liked, key=f"like:{fold(liked)}")
            return ToolResult(f"Zapamiętam, że lubisz {liked}.")
        fact = _capture(text, r"zapami[eę]taj(?:\s*,)?(?:\s+że|\s+ze)?\s*(.+)")
        if fact:
            self.remember("long", fact, key=f"fact:{fold(fact)}")
            return ToolResult(f"Zapamiętam: {fact}.")
        return ToolResult("Co mam zapamiętać?", uncertain=True, ok=False)

    def recall(self, text: str) -> ToolResult:
        folded = fold(text)
        if any(word in folded for word in ("mowilem", "rozmawialismy", "przed chwila", "wczesniej")):
            recent = self.recent()
            if not recent:
                return ToolResult("Nie mam jeszcze wcześniejszej rozmowy.", uncertain=True)
            return ToolResult("Ostatnio: " + clip(recent, 300))
        if "imie" in folded or "nazywam" in folded:
            rows = self._rows("memory_key = ?", ("name",))
            if not rows:
                return ToolResult("Nie znam Twojego imienia.", uncertain=True)
            return ToolResult(self._with_age(f"Masz na imię {rows[0]['content']}.", rows[0]))
        if "lubie" in folded:
            rows = self._rows("kind = ? AND memory_key LIKE ?", ("preference", "like:%"))
            if not rows:
                return ToolResult("Nie mam zapisanych upodobań.", uncertain=True)
            likes = ", ".join(row["content"] for row in rows)
            return ToolResult(self._with_age(f"Lubisz {likes}.", rows[0]))
        if "zadani" in folded:
            rows = self._rows("kind = ?", ("task",))
            if not rows:
                return ToolResult("Nie mam zapamiętanych zadań.", uncertain=True)
            tasks = "; ".join(row["content"] for row in rows)
            return ToolResult(f"Zapamiętane zadania: {tasks}.")
        row = self._best(text)
        if row is None:
            return ToolResult("Nie mam tego w pamięci.", uncertain=True)
        return ToolResult(self._with_age(row["content"], row))

    def forget(self, text: str) -> ToolResult:
        folded = fold(text)
        if "wszystko" in folded:
            self.store.execute("DELETE FROM memories")
            return ToolResult("Usunąłem zapamiętaną pamięć.")
        if "imie" in folded:
            self.store.execute("DELETE FROM memories WHERE memory_key = ?", ("name",))
            return ToolResult("Usunąłem zapamiętane imię.")
        row = self._best(text)
        if row is None:
            return ToolResult("Nie znalazłem takiej pamięci.", uncertain=True, ok=False)
        self.store.execute("DELETE FROM memories WHERE id = ?", (row["id"],))
        return ToolResult("Usunąłem tę pamięć.")

    def remember(self, kind: str, content: str, key: str = "", source: str = "rozmowa") -> bool:
        clean = " ".join(content.split())[:300]
        if not clean or looks_secret(clean):
            return False
        now = _now()
        if key:
            rows = self.store.query(
                "SELECT id FROM memories WHERE kind = ? AND memory_key = ?",
                (kind, key),
            )
            if rows:
                self.store.execute(
                    """
                    UPDATE memories
                    SET content = ?, source = ?, updated_at = ?, stale = 0
                    WHERE id = ?
                    """,
                    (clean, source[:200], now, rows[0]["id"]),
                )
                return True
        self.store.execute(
            """
            INSERT INTO memories
                (kind, memory_key, content, source, created_at, updated_at, stale)
            VALUES (?, ?, ?, ?, ?, ?, 0)
            """,
            (kind, key[:160], clean, source[:200], now, now),
        )
        return True

    def note_document(self, title: str, source: str) -> None:
        self.remember("knowledge", f"Dokument w bazie: {title}.", key=f"doc:{source}", source=source or title)

    def forget_source(self, source: str) -> None:
        self.store.execute("DELETE FROM memories WHERE memory_key = ?", (f"doc:{source}",))

    def add_turn(self, user: str, reply: str) -> None:
        if looks_secret(user) or looks_secret(reply):
            return
        content = clip(f"Użytkownik: {user} Asystent: {reply}", 400)
        if not content:
            return
        self.remember("short", content, source="rozmowa")
        rows = self.store.query("SELECT id FROM memories WHERE kind = 'short' ORDER BY id DESC")
        for row in rows[12:]:
            self.store.execute("DELETE FROM memories WHERE id = ?", (row["id"],))

    def recent(self, limit: int = 4) -> str:
        rows = self.store.query(
            "SELECT content FROM memories WHERE kind = 'short' ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return "\n".join(row["content"] for row in reversed(rows))

    def list_memories(self) -> list[dict]:
        rows = self.store.query(
            """
            SELECT id, kind, memory_key, content, source, updated_at, stale
            FROM memories ORDER BY id DESC
            """
        )
        return [dict(row) for row in rows]

    def delete(self, memory_id: int) -> bool:
        rows = self.store.query("SELECT id FROM memories WHERE id = ?", (memory_id,))
        if not rows:
            return False
        self.store.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        return True

    def _rows(self, clause: str, params: tuple) -> list:
        return self.store.query(
            f"SELECT id, kind, content, updated_at, stale FROM memories WHERE {clause} ORDER BY id",
            params,
        )

    def _best(self, question: str):
        rows = self.store.query(
            """
            SELECT id, kind, content, updated_at, stale
            FROM memories WHERE kind != 'short'
            """
        )
        asked = _words(question)
        best = None
        best_score = 0.0
        for row in rows:
            have = _words(row["content"])
            if not asked or not have:
                continue
            score = len(asked & have) / len(asked)
            if score > best_score:
                best = row
                best_score = score
        if best is None or best_score < 0.34:
            return None
        return best

    def _with_age(self, speech: str, row) -> str:
        try:
            updated = datetime.fromisoformat(row["updated_at"])
        except (TypeError, ValueError):
            return speech
        if datetime.now().astimezone() - updated > timedelta(days=_STALE_DAYS):
            self.store.execute("UPDATE memories SET stale = 1 WHERE id = ?", (row["id"],))
            return speech + " To może być nieaktualne."
        return speech


def _capture(text: str, pattern: str) -> str:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if not match:
        return ""
    value = match.group(1).strip(" .,!?:;")
    if looks_secret(value):
        return ""
    return value[:180]


def _words(text: str) -> set[str]:
    skip = {"jak", "co", "czy", "mam", "masz", "jest", "sie", "to", "nie", "moje", "moj"}
    return {word for word in tokens(text) if word not in skip and len(word) > 2}


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
