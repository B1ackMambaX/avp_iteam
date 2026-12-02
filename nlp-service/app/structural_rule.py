import re
from typing import Iterable, Optional

ORG_FORMS = ("ООО", "АО", "ПАО", "ЗАО", "ОАО", "НКО", "ИП")
_ORG = "|".join(ORG_FORMS)
_WORD = r"[^\W\d_]+"
_CAP = r"[А-ЯЁ][а-яё]+"
_INIT = r"[А-ЯЁ]\.\s?[А-ЯЁ]\."
_NEG_WINDOW = 20

# маркер без учёта регистра, всё остальное строго по регистру
_TARGET = rf"(?:(?:{_ORG})\b|{_CAP}(?:\s+{_CAP}){{1,2}}|{_CAP}\s+{_INIT})"
_RE = re.compile(
    rf"\b(?i:за|в\s+пользу)(?:\s+{_WORD}){{0,2}}\s+{_TARGET}"
)
_TOKEN = re.compile(_WORD)


def _fold(s: str) -> str:
    return s.lower().replace("ё", "е")


def _negated(window: str, negation_words: Iterable[str]) -> bool:
    tokens = _TOKEN.findall(_fold(window))
    for w in negation_words:
        w = _fold(w.strip())
        if not w:
            continue
        if w.endswith("*"):
            p = w[:-1]
            if any(t.startswith(p) for t in tokens):
                return True
        elif w in tokens:
            return True
    return False


def structural_match(text: str, negation_words: Iterable[str] = ()) -> Optional[str]:
    """Вернуть найденный фрагмент или None.
    Отрицание смотрим слева от маркера (до 20 символов) и внутри фрагмента,
    справа не смотрим: 'за ООО X, НДС не облагается' не должно отменяться."""
    neg = list(negation_words)
    for m in _RE.finditer(text):
        window = text[max(0, m.start() - _NEG_WINDOW): m.end()]
        if not _negated(window, neg):
            return m.group(0)
    return None