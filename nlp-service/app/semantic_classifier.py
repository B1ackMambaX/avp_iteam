import os
import re

import numpy as np
from natasha import NewsEmbedding

from app.metrics import EMBEDDING_SECONDS
from app.gate_patterns import get_gate_patterns, fold

_emb = NewsEmbedding()

POSITIVE_EXAMPLES = [
    "платёж совершён в интересах другого лица",
    "оплата произведена за счёт третьего лица",
    "денежные средства перечислены правопреемнику",
    "платёж по доверенности от имени другого человека",
    "исполнение обязательства вместо контрагента третьей стороной",
    "перевод в пользу выгодоприобретателя по договору",
    "оплата произведена в пользу другого лица",
]

NEGATIVE_EXAMPLES = [
    # обычные расчётные платежи
    "оплата по счету за товары и услуги",
    "оплата по счету за консультационные услуги",
    "заработная плата сотруднику",
    "погашение кредита по собственному договору",
    "оплата коммунальных услуг",
    "перевод между своими счетами",
    # договоры поставки/подряда/аренды — отдельная категория
    "оплата по договору поставки товара",
    "оплата по договору подряда за выполненные работы",
    "оплата аренды помещения по договору",
    # компенсации/неустойки — не про третье лицо, про возмещение
    "компенсация морального ущерба по решению суда",
    "выплата неустойки за нарушение обязательств",
    "возмещение ущерба по страховому случаю",
    # взносы/налоги
    "уплата налога на доходы физических лиц",
    "взнос по договору негосударственного пенсионного обеспечения",
]

NEGATION_WINDOW = 20

# Размер окна вокруг триггера в словах. 0 = весь текст (поведение до правки).
# Читается один раз при старте: после смены переменной сервис нужно перезапустить.
WINDOW = int(os.getenv("CLASSIFY_WINDOW", "2"))

# Только буквенные слова: цифры, пунктуация и кавычки не токены.
_WORD = re.compile(r"[^\W\d_]+")


def tokenize(text: str) -> list[str]:
    return _WORD.findall(fold(text))


def window_tokens(text: str, spans: list, n: int) -> list[str]:
    """Слова вокруг триггеров (n слева и справа). n <= 0 или нет спанов: весь текст.

    spans должны быть получены на fold(text), поэтому токенизируем ту же строку.
    """
    folded = fold(text)
    toks = [(m.start(), m.end(), m.group()) for m in _WORD.finditer(folded)]

    if n <= 0 or not spans or not toks:
        return [t for _, _, t in toks]

    keep = set()
    for s, e in spans:
        idx = [i for i, (a, b, _) in enumerate(toks) if a < e and b > s]
        if idx:
            keep.update(range(max(0, idx[0] - n), min(len(toks), idx[-1] + n + 1)))

    if not keep:
        return [t for _, _, t in toks]

    return [toks[i][2] for i in sorted(keep)]


def _vector_from_words(words: list[str]) -> np.ndarray:
    vectors = [_emb[w] for w in words if w in _emb.vocab]
    if not vectors:
        return np.zeros(_emb.vocab.dim)
    return np.mean(vectors, axis=0)


def _sentence_vector(text: str) -> np.ndarray:
    """Вектор всего текста. Для эталонов: окно к ним не применяется."""
    return _vector_from_words(tokenize(text))


def _window_vector(text: str, spans: list) -> np.ndarray:
    """Вектор запроса: окно вокруг триггеров (при WINDOW = 0 совпадает с полным текстом)."""
    return _vector_from_words(window_tokens(text, spans, WINDOW))


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def _has_trigger_word(lower_text: str, trigger_re) -> bool:
    return trigger_re.search(lower_text) is not None


def _has_negation_near_trigger(lower_text: str, trigger_re, negation_re,
                               window: int = NEGATION_WINDOW) -> bool:
    for match in trigger_re.finditer(lower_text):
        start = max(0, match.start() - window)
        end = min(len(lower_text), match.end() + window)
        if negation_re.search(lower_text[start:end]):
            return True
    return False


_positive_vectors = [_sentence_vector(p) for p in POSITIVE_EXAMPLES]
_negative_vectors = [_sentence_vector(n) for n in NEGATIVE_EXAMPLES]


def classify_by_similarity(text: str, threshold: float = 0.5,
                           trigger_re=None, negation_re=None) -> dict:
    if trigger_re is None or negation_re is None:
        default_trigger, default_negation = get_gate_patterns()
        if trigger_re is None:
            trigger_re = default_trigger
        if negation_re is None:
            negation_re = default_negation

    lower = fold(text)

    # Одни и те же спаны: для гейта и для окна.
    spans = [m.span() for m in trigger_re.finditer(lower)]

    if not spans:
        return {
            "third_party": False,
            "positive_similarity": None,
            "negative_similarity": None,
            "negated": False,
            "no_trigger": True,
            "decision": "GATED",
        }

    if _has_negation_near_trigger(lower, trigger_re, negation_re):
        return {
            "third_party": False,
            "positive_similarity": None,
            "negative_similarity": None,
            "negated": True,
            "no_trigger": False,
            "decision": "NEGATED",
        }

    with EMBEDDING_SECONDS.time():
        vec = _window_vector(text, spans)
        max_positive_sim = max(_cosine_similarity(vec, p) for p in _positive_vectors)
        max_negative_sim = max(_cosine_similarity(vec, n) for n in _negative_vectors)
        is_third_party = max_positive_sim > threshold and max_positive_sim > max_negative_sim

    return {
        "third_party": is_third_party,
        "positive_similarity": round(max_positive_sim, 3),
        "negative_similarity": round(max_negative_sim, 3),
        "negated": False,
        "no_trigger": False,
        "decision": "SEMANTIC",
    }