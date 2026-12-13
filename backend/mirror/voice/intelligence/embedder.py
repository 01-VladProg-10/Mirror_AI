"""Lokalne embeddingi bez dodatkowego modelu.

Wektory powstają z hashy słów i trójznakowych fragmentów (crc32). Są stabilne
między uruchomieniami i liczone na CPU biblioteką NumPy, która już jest w
projekcie. Moduł można podmienić na embeddingi z ONNX, gdy pojawi się model.
"""

import zlib

import numpy as np

from mirror.voice.intelligence.textutil import fold, tokens

DIM = 384
_STOP = {
    "a",
    "i",
    "o",
    "w",
    "z",
    "na",
    "do",
    "to",
    "sie",
    "jak",
    "co",
    "czy",
    "jest",
    "sa",
    "nie",
    "ten",
    "ta",
    "te",
    "dla",
    "od",
    "po",
    "ze",
    "za",
    "jej",
    "jego",
    "oraz",
    "albo",
    "czyli",
}


def embed(text: str) -> np.ndarray:
    vector = np.zeros(DIM, dtype=np.float32)
    folded = fold(text)
    for size in (3, 4):
        for index in range(0, max(0, len(folded) - size + 1)):
            gram = folded[index : index + size]
            if gram.strip() == "":
                continue
            vector[_bucket(gram)] += 1.0
    for word in tokens(text):
        if word in _STOP or len(word) < 2:
            continue
        vector[_bucket("w:" + word)] += 2.5
    norm = float(np.linalg.norm(vector))
    if norm:
        vector /= norm
    return vector


def rank_score(query: str, passage: str, query_vector: np.ndarray, passage_vector: np.ndarray) -> float:
    cosine = float(np.dot(query_vector, passage_vector))
    query_words = _words(query)
    passage_words = _words(passage)
    if not query_words:
        return 0.0
    overlap = len(query_words & passage_words) / len(query_words)
    if overlap == 0 and cosine < 0.55:
        return 0.0
    return 0.45 * cosine + 0.55 * overlap


def _words(text: str) -> set[str]:
    return {word for word in tokens(text) if word not in _STOP and len(word) > 2}


def _bucket(token: str) -> int:
    return zlib.crc32(token.encode("utf-8")) % DIM
