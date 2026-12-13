import re

_FOLD = str.maketrans("ąćęłńóśźż", "acelnoszz")

# Słowa poleceń. Krótkie wyrazy dopasowujemy tylko po zbieżnym zapisie, bez zgadywania.
_FUZZY = (
    "hejka",
    "kolego",
    "która",
    "godzina",
    "dzisiaj",
    "będzie",
    "pogoda",
    "zwiększ",
    "zmniejsz",
    "jasność",
    "ekranu",
    "głośność",
    "głośniej",
    "ciszej",
    "włącz",
    "wyłącz",
    "muzykę",
    "muzyka",
    "kalendarz",
    "otwórz",
    "zrobienia",
    "zadania",
    "zadanie",
    "pokaż",
    "usuń",
    "schowaj",
    "ukryj",
    "wyświetl",
    "dodaj",
    "przyciemnij",
    "rozjaśnij",
)
_EXACT = ("cześć", "jest", "jaka", "jaki", "ekran", "co", "mam", "do", "na", "mi")
_PHRASES = (
    "hejka kolego",
    "która jest godzina",
    "jaka będzie dzisiaj pogoda",
    "jaka jest dzisiaj pogoda",
    "zwiększ jasność",
    "zwiększ jasność ekranu",
    "zmniejsz jasność",
    "zwiększ głośność",
    "zmniejsz głośność",
    "włącz muzykę",
    "wyłącz muzykę",
    "otwórz kalendarz",
    "pokaż pogodę",
    "pokaż kalendarz",
    "pokaż zadania",
    "usuń kalendarz",
    "usuń pogodę",
    "schowaj kalendarz",
    "co mam dzisiaj do zrobienia",
)


def correct_utterance(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip(" .,!?:;")
    if not cleaned:
        return ""
    tokens = [_correct_token(token) for token in cleaned.split(" ")]
    corrected = " ".join(token for token in tokens if token)
    snapped = _snap_phrase(corrected)
    if snapped:
        return _capitalize(snapped)
    return _capitalize(corrected)


def fold(text: str) -> str:
    return text.lower().translate(_FOLD)


def _correct_token(token: str) -> str:
    match = re.match(r"^(\W*)(.*?)(\W*)$", token, flags=re.UNICODE)
    if not match:
        return token
    prefix, word, suffix = match.groups()
    if not word:
        return token
    folded = fold(word)
    for known in (*_FUZZY, *_EXACT):
        if fold(known) == folded:
            return f"{prefix}{known}{suffix}"
    if len(folded) < 5:
        return token
    best = ""
    best_distance = 2
    ambiguous = False
    for known in _FUZZY:
        distance = _distance(folded, fold(known))
        if distance < best_distance:
            best = known
            best_distance = distance
            ambiguous = False
        elif distance == best_distance:
            ambiguous = True
    if best and best_distance <= 1 and not ambiguous:
        return f"{prefix}{best}{suffix}"
    return token


def _snap_phrase(text: str) -> str:
    folded = fold(text)
    best = ""
    best_distance = 3
    for phrase in _PHRASES:
        target = fold(phrase)
        if abs(len(folded) - len(target)) > 2:
            continue
        distance = _distance(folded, target)
        if distance < best_distance:
            best = phrase
            best_distance = distance
    if best and best_distance <= 2:
        return best
    return ""


def _capitalize(text: str) -> str:
    if not text:
        return ""
    return text[0].upper() + text[1:]


def _distance(left: str, right: str) -> int:
    if abs(len(left) - len(right)) > 2:
        return 3
    rows = len(left) + 1
    cols = len(right) + 1
    grid = [[0] * cols for _ in range(rows)]
    for i in range(rows):
        grid[i][0] = i
    for j in range(cols):
        grid[0][j] = j
    for i in range(1, rows):
        for j in range(1, cols):
            cost = 0 if left[i - 1] == right[j - 1] else 1
            grid[i][j] = min(
                grid[i - 1][j] + 1,
                grid[i][j - 1] + 1,
                grid[i - 1][j - 1] + cost,
            )
            if (
                i > 1
                and j > 1
                and left[i - 1] == right[j - 2]
                and left[i - 2] == right[j - 1]
            ):
                grid[i][j] = min(grid[i][j], grid[i - 2][j - 2] + 1)
    return grid[-1][-1]
