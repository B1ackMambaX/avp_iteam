"""
Гипотеза Б: извлечение сущностей из назначения платежа
с использованием Natasha.

Обновление: логика выбора кандидата приведена в соответствие
с Java-реализацией ("ближайший к маркеру", а не "первый найденный") -
иначе сравнение гипотез было бы нечестным из-за разной логики выбора.
Также добавлен фильтр стоп-слов (аналог Java) и regex-паттерн
для маркера "третье лицо" в любой словоформе.
"""

import re

from natasha import (
    Segmenter,
    MorphVocab,
    NewsEmbedding,
    NewsMorphTagger,
    NewsNERTagger,
    PER,
    Doc,
)

_segmenter = Segmenter()
_morph_vocab = MorphVocab()
_emb = NewsEmbedding()
_morph_tagger = NewsMorphTagger(_emb)
_ner_tagger = NewsNERTagger(_emb)

MARKER_PATTERNS = [
    re.compile(r"\bвыгодоприобретател\w*\b"),
    re.compile(r"\bв\s+пользу\b"),
    re.compile(r"\bпо\s+поручени\w*\b"),
    re.compile(r"\bалимент\w*\b"),
    re.compile(r"\bисполнительн\w*\b"),
    re.compile(r"треть\S*\s+лиц\S*"),
]

NEGATION_WORDS = {"не", "нет", "отсутств", "без"}
NEGATION_WINDOW = 20

STOP_WORDS = {
    "выгодоприобретатель", "оплата", "перевод", "платеж", "платёж",
    "перечисление", "возврат", "погашение", "заработная", "алименты",
}

NEGATION_PATTERN = re.compile(r"\b(не|нет|отсутств\w*|без)\b", re.UNICODE)
NEGATION_WINDOW = 20

def is_negated(lower_text: str, marker_start: int, marker_end: int) -> bool:
    window_start = max(0, marker_start - NEGATION_WINDOW)
    window_end = min(len(lower_text), marker_end + NEGATION_WINDOW)
    window = lower_text[window_start:window_end]
    return bool(NEGATION_PATTERN.search(window))


def find_marker_position(lower_text: str) -> int:
    earliest = -1
    for pattern in MARKER_PATTERNS:
        for match in pattern.finditer(lower_text):
            idx = match.start()
            if is_negated(lower_text, idx, match.end()):
                continue
            if earliest == -1 or idx < earliest:
                earliest = idx
            break
    return earliest


def is_third_party(text: str) -> bool:
    return find_marker_position(text.lower()) >= 0


def strip_leading_stop_word(candidate: str) -> str | None:
    """Аналог Java-версии: если кандидат начинается со служебного
    слова, случайно попавшего в NER-спан, отбрасываем его."""
    words = candidate.split()
    if not words:
        return None

    first_lower = words[0].lower()
    if not any(first_lower.startswith(sw) for sw in STOP_WORDS):
        return candidate

    remaining = words[1:]
    if len(remaining) < 2:
        return None
    return " ".join(remaining)


def _is_whitespace_gap(text: str, start: int, stop: int) -> bool:
    return text[start:stop].strip() == ""


def _merge_adjacent_per_spans(per_spans, text):
    """
    Natasha иногда распознаёт одно ФИО как несколько отдельных PER-спанов
    по токену вместо одного (особенно в падежах, отличных от именительного) -
    например, "Михайлова" / "Евгения" / "Евгеньевича" как три сущности вместо
    одной. Склеиваем соседние PER-спаны, если между ними только пробел -
    это признак того, что это одно имя, а не разные упоминания.
    """
    per_spans = sorted(per_spans, key=lambda s: s.start)
    merged = []
    for span in per_spans:
        if merged and _is_whitespace_gap(text, merged[-1][1], span.start):
            merged[-1] = (merged[-1][0], span.stop)
        else:
            merged.append((span.start, span.stop))
    return merged

from app.name_normalizer import normalize_fio_nominative
from app.metrics import NAME_NORMALIZE_TOTAL

def _normalize_name_slice(text_slice: str) -> str | None:

    fixed = normalize_fio_nominative(text_slice)
    if fixed:
        NAME_NORMALIZE_TOTAL.labels(path="gender_aware").inc()
        return fixed
    NAME_NORMALIZE_TOTAL.labels(path="natasha_fallback").inc()
    return _normalize_name_slice_natasha(text_slice)

def _normalize_name_slice_natasha(text_slice: str) -> str | None:
   """Запасной путь. Прогоняет фрагмент как мини-документ через Natasha
       и берёт span.normalize(). Род не учитывает: женскую фамилию в именительном
       падеже («Волкова») может превратить в мужскую («Волков»).
       Если NER ничего не нашёл, возвращает фрагмент без изменений.
       """
   mini_doc = Doc(text_slice)
   mini_doc.segment(_segmenter)
   mini_doc.tag_morph(_morph_tagger)
   mini_doc.tag_ner(_ner_tagger)
   mini_per_spans = [s for s in mini_doc.spans if s.type == PER]
   if not mini_per_spans:
       # NER не увидела сущность даже в изолированном фрагменте -
       # не должно происходить часто, но на всякий случай fallback:
       # возвращаем исходный фрагмент как есть, без нормализации,
       # лучше отдать что-то, чем ничего.
       return text_slice.strip()
   if len(mini_per_spans) == 1:
       mini_per_spans[0].normalize(_morph_vocab)
       return mini_per_spans[0].normal
   # Редкий случай: даже на изолированном фрагменте распалось на
   # несколько спанов. Нормализуем каждый отдельно и склеиваем -
   # не идеально, но не теряем часть имени, как было в баге раньше.
   parts = []
   for span in mini_per_spans:
       span.normalize(_morph_vocab)
       parts.append(span.normal)
   return " ".join(parts)


# --- Организации и ИП (дополнение к NER, который видит только персоны) ---

# Правовые формы; длинные раньше коротких, чтобы "ПАО" не читалось как "АО"
ORG_FORMS = ("ФГУП", "ПАО", "ЗАО", "ОАО", "ООО", "НКО", "АНО", "ГУП", "МУП", "АО")
_FORM = "|".join(ORG_FORMS)
_CAP = r"[А-ЯЁ][а-яё]+(?:-[А-ЯЁ]?[а-яё]+)?"
# Название в кавычках любого вида
_ORG_QUOTED = re.compile(rf"(?<![А-ЯЁA-Z])(?P<form>{_FORM})\s*[«\"„“'](?P<name>[^»\"“”'\n]{{1,80}})[»\"“”']")
# Название без кавычек: с заглавной, до 4 слов; обрывается на пунктуации, строчном предлоге,
# реквизитах (ИНН, КПП, ОГРН) и НДС. Слово капсом ("ЗА" в "ООО Улица ЗА") частью названия считается
# и на словах назначения платежа ("ООО Ромашка оплата по счёту" -> "ООО Ромашка")
_STOP = (r"(?:по|за|от|для|согласно|в|на|через|с|и|к|ИНН|КПП|ОГРН|НДС"
         r"|(?i:сумм|оплат|возврат|счет|счёт|аренд|услуг|товар|перевод|платеж|платёж|назначени|договор)\w*)")
_ORG_PLAIN = re.compile(
    rf"(?<![А-ЯЁA-Z])(?P<form>{_FORM})\s+(?P<name>(?!{_STOP}\b)[А-ЯЁA-Z][\w-]*"
    rf"(?:\s+(?!{_STOP}\b)(?!\d)[\w-]+){{0,3}})")
# ИП: ФИО из трёх слов или фамилия с инициалами (с точками или без: "Коваль Е.Б.", "Коваль Е Б")
_IP = re.compile(
    rf"(?<![А-ЯЁA-Z])ИП\s+(?:(?P<fio>{_CAP}\s+{_CAP}\s+{_CAP})"
    rf"|(?P<surname>{_CAP})\s+(?P<i1>[А-ЯЁ])\.?\s?(?P<i2>[А-ЯЁ])\.?(?![а-яё]))")
# Маркеры третьего лица: бенефициар - ближайшая сущность после маркера
_MARKERS = re.compile(
    r"\b(?:за|в\s+пользу|по\s+поручени\w*|от\s+имени|в\s+интересах|вместо|выгодоприобретател\w*"
    r"|бенефициар\w*|треть\w*\s+лиц\w*)\b", re.IGNORECASE)


def _org_candidates(text: str) -> list[tuple[int, int, str]]:
    found = []
    for m in _ORG_QUOTED.finditer(text):
        found.append((m.start(), m.end(), f"{m.group('form')} «{' '.join(m.group('name').split())}»"))
    for m in _ORG_PLAIN.finditer(text):
        if not any(s <= m.start() < e for s, e, _ in found):
            found.append((m.start(), m.end(), f"{m.group('form')} {' '.join(m.group('name').split())}"))
    return found


def _ip_candidates(text: str) -> list[tuple[int, int, str]]:
    found = []
    for m in _IP.finditer(text):
        if m.group("fio"):
            fio = normalize_fio_nominative(m.group("fio")) or m.group("fio")
            found.append((m.start(), m.end(), "ИП " + " ".join(w.capitalize() for w in fio.split())))
        else:
            found.append((m.start(), m.end(), f"ИП {m.group('surname')} {m.group('i1')}.{m.group('i2')}."))
    return found


def _per_candidates(text: str, taken: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    doc = Doc(text)
    doc.segment(_segmenter)
    doc.tag_morph(_morph_tagger)
    doc.tag_ner(_ner_tagger)
    per_spans = [span for span in doc.spans if span.type == PER]
    found = []
    for start, stop in _merge_adjacent_per_spans(per_spans, text):
        # персона внутри названия организации или в ИП уже учтена
        if any(s <= start < e or s < stop <= e for s, e, _ in taken):
            continue
        normalized = _normalize_name_slice(text[start:stop])
        cleaned = strip_leading_stop_word(normalized) if normalized else None
        if cleaned:
            found.append((start, stop, cleaned.title()))
    return found


def _pick_after_marker(candidates: list[tuple[int, int, str]], text: str) -> str | None:
    """Ближайшая сущность после маркера третьего лица; маркера перед сущностями нет - первая в тексте."""
    if not candidates:
        return None
    marker_ends = [m.end() for m in _MARKERS.finditer(text)]
    best = None
    for start, _, value in candidates:
        gaps = [start - e for e in marker_ends if e <= start]
        if gaps and (best is None or min(gaps) < best[0]):
            best = (min(gaps), start, value)
    if best:
        return best[2]
    return min(candidates, key=lambda c: c[0])[2]


def extract_beneficiary_name(text: str, marker_position: int, organizations: bool = False) -> str | None:
    """
    organizations=False (/parse, имя идёт в маппинг по клиентам-физлицам): только персоны из NER
    (соседние спаны склеиваются, см. _merge_adjacent_per_spans), выбирается ближайшая к позиции
    маркера - та же логика, что и в Java-парсере.

    organizations=True (/extract-name): ещё ИП (форма + ФИО или фамилия с инициалами) и организации
    (правовая форма + название в кавычках или без). Персона внутри ИП или названия организации
    не дублируется. Выбор - ближайшая сущность после маркера третьего лица, без маркера - первая в тексте.
    """
    if not organizations:
        candidates = _per_candidates(text, [])
        if not candidates:
            return None
        return min(candidates, key=lambda c: (abs(c[0] - marker_position), c[0]))[2]
    taken = _ip_candidates(text)
    taken += [c for c in _org_candidates(text) if not any(s <= c[0] < e for s, e, _ in taken)]
    return _pick_after_marker(taken + _per_candidates(text, taken), text)


def parse_payment_purpose(text: str) -> dict:
    if not text or not text.strip():
        return {"third_party": False, "beneficiary_name": None, "confidence": 0.9}

    lower = text.lower()
    marker_position = find_marker_position(lower)
    third_party = marker_position >= 0

    if not third_party:
        return {"third_party": False, "beneficiary_name": None, "confidence": 0.9}

    name = extract_beneficiary_name(text, marker_position)
    confidence = 0.8 if name else 0.3

    return {"third_party": True, "beneficiary_name": name, "confidence": confidence}