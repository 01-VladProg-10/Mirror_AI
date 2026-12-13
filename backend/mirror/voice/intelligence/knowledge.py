"""Baza wiedzy: dokumenty, fragmenty, embeddingi i sprzeczne twierdzenia."""

import logging
import re
from datetime import datetime
from pathlib import Path

import numpy as np

from mirror.voice.intelligence.embedder import DIM, embed, rank_score
from mirror.voice.intelligence.store import Store
from mirror.voice.intelligence.textutil import fold, sanitize, tokens

logger = logging.getLogger("mirror.voice")

_FORMATS = {".txt", ".md", ".json", ".pdf"}
_CLAIM = re.compile(
    r"^(?P<subj>.{3,80}?) (?P<verb>to|nazywa się|nazywa sie|wynosi) (?P<obj>.+)$",
    re.IGNORECASE,
)
_STOP = {"jak", "jaki", "jaka", "jakie", "co", "czy", "sie", "jest", "sa", "to", "nazywa"}


class Knowledge:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.on_document = None
        self.on_delete = None

    def sync_directory(self, folder: Path) -> None:
        if not folder.is_dir():
            return
        for path in sorted(folder.iterdir()):
            if not path.is_file() or path.suffix.lower() not in _FORMATS:
                continue
            if path.stat().st_size > 2_000_000:
                logger.warning("Pomijam zbyt duży plik %s.", path.name)
                continue
            stamp = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
            rows = self.store.query(
                "SELECT id, updated_at FROM documents WHERE source = ?",
                (str(path),),
            )
            if rows and rows[0]["updated_at"] == stamp:
                continue
            try:
                text = read_document(path)
            except (OSError, ValueError) as exc:
                logger.warning("Pomijam dokument %s: %s", path.name, exc)
                continue
            if rows:
                self.update(int(rows[0]["id"]), text, updated_at=stamp)
            else:
                self.add_text(
                    path.stem,
                    text,
                    source=str(path),
                    fmt=path.suffix.lower().lstrip("."),
                    updated_at=stamp,
                )

    def add_text(
        self,
        title: str,
        text: str,
        source: str = "",
        fmt: str = "txt",
        updated_at: str | None = None,
    ) -> int:
        clean = _prepare(text)
        stamp = updated_at or _now()
        document_id = self.store.execute(
            """
            INSERT INTO documents (title, source, format, updated_at, text)
            VALUES (?, ?, ?, ?, ?)
            """,
            (title.strip()[:200] or "Dokument", source[:500], fmt[:12], stamp, clean),
        )
        self._index(document_id, clean)
        if self.on_document:
            self.on_document(title.strip() or "Dokument", source)
        return document_id

    def update(self, document_id: int, text: str, title: str | None = None, updated_at: str | None = None) -> None:
        clean = _prepare(text)
        rows = self.store.query("SELECT id, title, source FROM documents WHERE id = ?", (document_id,))
        if not rows:
            raise ValueError("Nie ma takiego dokumentu.")
        stamp = updated_at or _now()
        new_title = title.strip()[:200] if title else rows[0]["title"]
        self.store.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
        self.store.execute(
            "UPDATE documents SET text = ?, title = ?, updated_at = ? WHERE id = ?",
            (clean, new_title, stamp, document_id),
        )
        self._index(document_id, clean)
        if self.on_document:
            self.on_document(new_title, rows[0]["source"])

    def delete(self, document_id: int) -> bool:
        rows = self.store.query("SELECT source FROM documents WHERE id = ?", (document_id,))
        if not rows:
            return False
        source = rows[0]["source"]
        self.store.execute("DELETE FROM documents WHERE id = ?", (document_id,))
        if self.on_delete:
            self.on_delete(source)
        return True

    def list_documents(self) -> list[dict]:
        rows = self.store.query(
            "SELECT id, title, source, format, updated_at FROM documents ORDER BY id"
        )
        return [dict(row) for row in rows]

    def get_document(self, document_id: int) -> dict | None:
        rows = self.store.query("SELECT * FROM documents WHERE id = ?", (document_id,))
        return dict(rows[0]) if rows else None

    def search(self, query: str, limit: int = 4) -> list[dict]:
        rows = self.store.query(
            """
            SELECT chunks.text AS text, chunks.embedding AS embedding,
                   documents.id AS document_id, documents.title AS title,
                   documents.source AS source, documents.updated_at AS updated_at
            FROM chunks JOIN documents ON documents.id = chunks.document_id
            """
        )
        if not rows:
            return []
        query_vector = embed(query)
        scored = []
        for row in rows:
            vector = np.frombuffer(bytes(row["embedding"]), dtype=np.float32)
            if vector.shape != (DIM,):
                continue
            score = rank_score(query, row["text"], query_vector, vector)
            scored.append((score, row))
        scored.sort(key=lambda item: item[0], reverse=True)
        hits = []
        for score, row in scored[:limit]:
            if score < 0.22:
                continue
            hits.append(
                {
                    "text": row["text"],
                    "title": row["title"],
                    "source": row["source"],
                    "updated_at": row["updated_at"],
                    "document_id": row["document_id"],
                    "score": round(float(score), 3),
                }
            )
        return hits

    def reply_for(self, question: str) -> dict:
        matched = self._matching_claims(question)
        conflict = self._expand_conflict(matched)
        if conflict:
            return {
                "hit": True,
                "uncertain": True,
                "speech": _conflict_speech(conflict),
                "sources": _sources(conflict),
            }
        if matched:
            best = matched[0]
            return {
                "hit": True,
                "uncertain": False,
                "speech": (
                    f"{best['subject']} {best['verb']} {best['object']}. "
                    f"Źródło: {best['title']}, aktualizacja {best['updated_at'][:10]}."
                ),
                "sources": _sources([best]),
            }
        hits = self.search(question)
        if hits:
            top = hits[0]
            snippet = " ".join(top["text"].split())[:280]
            return {
                "hit": True,
                "uncertain": False,
                "speech": f"Z bazy wiedzy, {top['title']}: {snippet}",
                "sources": [
                    {
                        "title": top["title"],
                        "source": top["source"],
                        "updated_at": top["updated_at"],
                    }
                ],
            }
        return {"hit": False, "uncertain": True, "speech": "", "sources": []}

    def _matching_claims(self, question: str) -> list[dict]:
        asked = _content_words(question)
        matched = []
        for claim in self._all_claims():
            subject_words = _content_words(claim["subject"])
            if not subject_words:
                continue
            overlap = len(asked & subject_words) / len(subject_words)
            if overlap >= 0.5:
                matched.append(claim)
        return matched

    def _expand_conflict(self, matched: list[dict]) -> list[dict]:
        if not matched:
            return []
        related = []
        for claim in self._all_claims():
            if any(_same_subject(claim["subject"], item["subject"]) for item in matched):
                related.append(claim)
        objects = {fold(item["object"]) for item in related}
        if len(objects) < 2:
            return []
        return related

    def _all_claims(self) -> list[dict]:
        rows = self.store.query(
            """
            SELECT chunks.text AS text, documents.title AS title,
                   documents.source AS source, documents.updated_at AS updated_at
            FROM chunks JOIN documents ON documents.id = chunks.document_id
            """
        )
        claims = []
        for row in rows:
            for subject, verb, obj in extract_claims(row["text"]):
                claims.append(
                    {
                        "subject": subject,
                        "verb": verb,
                        "object": obj,
                        "title": row["title"],
                        "source": row["source"],
                        "updated_at": row["updated_at"],
                    }
                )
        return claims

    def _index(self, document_id: int, text: str) -> None:
        for position, piece in enumerate(split_chunks(text)):
            self.store.execute(
                """
                INSERT INTO chunks (document_id, position, text, embedding)
                VALUES (?, ?, ?, ?)
                """,
                (document_id, position, piece, embed(piece).tobytes()),
            )


def read_document(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError("Do odczytu PDF brakuje pakietu pypdf.") from exc
        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    return path.read_text(encoding="utf-8")


def extract_claims(text: str) -> list[tuple[str, str, str]]:
    found = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        cleaned = sentence.strip().rstrip(".!?").strip()
        match = _CLAIM.match(cleaned)
        if not match:
            continue
        subject = " ".join(match.group("subj").split())
        verb = "nazywa się" if match.group("verb").lower().startswith("nazywa") else match.group("verb").lower()
        obj = " ".join(match.group("obj").split())
        if len(subject) >= 3 and obj:
            found.append((subject, verb, obj))
    return found


def split_chunks(text: str, size: int = 480, overlap: int = 60) -> list[str]:
    clean = " ".join(text.split())
    if not clean:
        return []
    if len(clean) <= size:
        return [clean]
    pieces = []
    start = 0
    while start < len(clean):
        pieces.append(clean[start : start + size])
        start += size - overlap
    return pieces


def _prepare(text: str) -> str:
    clean = sanitize(text)
    if not clean:
        raise ValueError("Dokument nie zawiera treści do zapisania.")
    if len(clean) > 200_000:
        raise ValueError("Dokument jest za długi.")
    return clean


def _content_words(text: str) -> set[str]:
    return {word for word in tokens(text) if word not in _STOP and len(word) > 2}


def _same_subject(left: str, right: str) -> bool:
    a = _content_words(left)
    b = _content_words(right)
    return bool(a) and a == b


def _conflict_speech(claims: list[dict]) -> str:
    parts = []
    for claim in claims[:3]:
        parts.append(
            f"Według {claim['title']} ({claim['updated_at'][:10]}): "
            f"{claim['subject']} {claim['verb']} {claim['object']}."
        )
    return "Źródła się różnią. " + " ".join(parts)


def _sources(claims: list[dict]) -> list[dict]:
    seen = []
    for claim in claims:
        item = {
            "title": claim["title"],
            "source": claim["source"],
            "updated_at": claim["updated_at"],
        }
        if item not in seen:
            seen.append(item)
    return seen


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
