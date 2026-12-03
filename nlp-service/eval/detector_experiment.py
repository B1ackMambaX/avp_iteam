"""Эксперимент: детектор третьего лица (ветка experiment/*, в основную не вливается).

Детектор повторяет обработчик POST /classify: сначала структурное правило (паттерн не меняем),
затем семантический классификатор с триггерами v10, порогом 0,5 и окном 2.
Варианты меняют что-то одно поверх базы. Всё в процессе, без HTTP и БД.

Наборы:
  customer_24  - 24 примера заказчика (13 положительных);
  v3/be2       - independent_v3.tsv, строки be2 (18 положительных, 37 отрицательных);
  v3/agent     - строки agent: метки противоречат заказчику по №20, в итог не входят.

Запуск (из nlp-service):  python eval/detector_experiment.py [--errors ВАРИАНТ]
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from app import semantic_classifier as sc  # noqa: E402
from app.gate_patterns import get_gate_patterns  # noqa: E402
from app.structural_rule import ORG_FORMS, structural_match  # noqa: E402

TRIGGERS_V10 = ["треть*", "лиц*", "интерес*", "правопреемник*", "довереннос*", "цессионар*",
                "контрагент*", "польз*", "выгодоприобретател*", "бенефициар*", "поручени*",
                "имени", "вместо", "за"]
NEG = ["не", "нет", "отсутств*", "без"]


def rows(path):
    """Тот же разбор, что в structural_eval.py."""
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split("\t", 2)
            if len(parts) == 2:
                label, rest = parts
                if rest.startswith("agent") and rest[5:6].isspace():
                    src, text = "agent", rest[5:].strip()
                else:
                    src, text = "be2", rest
            else:
                label, src, text = parts
            yield n, label.strip() == "1", src.strip(), text


def sets():
    out = {"customer_24": [], "v3/be2": [], "v3/agent": []}
    for n, label, _, text in rows(os.path.join(HERE, "data", "customer_24.tsv")):
        out["customer_24"].append((n, label, text))
    for n, label, src, text in rows(os.path.join(HERE, "data", "independent_v3.tsv")):
        out["v3/" + src].append((n, label, text))
    return out


# ---------- детекторы ----------

def semantic(text, threshold=0.5, triggers=TRIGGERS_V10, window=2):
    trig, neg = get_gate_patterns(triggers, NEG)
    old = sc.WINDOW
    sc.WINDOW = window
    try:
        return sc.classify_by_similarity(text, threshold=threshold, trigger_re=trig, negation_re=neg)["third_party"]
    finally:
        sc.WINDOW = old


def base(text, **kw):
    return structural_match(text, NEG) is not None or semantic(text, **kw)


# E3. Ещё маркеры перед именем/организацией - отдельным правилом, паттерн структурного не трогаем
_CAP = r"[А-ЯЁ][а-яё]+"
_TARGET = rf"(?:(?:{'|'.join(ORG_FORMS)})\b|{_CAP}(?:\s+{_CAP}){{1,2}}|{_CAP}\s+[А-ЯЁ]\.\s?[А-ЯЁ]\.)"
_EXTRA = re.compile(rf"\b(?i:по\s+поручению|от\s+имени|в\s+интересах)(?:\s+[^\W\d_]+){{0,2}}\s+{_TARGET}")


def extra_markers(text):
    m = _EXTRA.search(text)
    if m and not re.search(r"\b(?:не|нет|без)\b", text[max(0, m.start() - 20):m.end()], re.I):
        return True
    return base(text)


# E4. ФИО капсом: перед структурным правилом "ИВАНОВА И.И." -> "Иванова И.И."
# (только слова капсом от 3 букв, не правовые формы; текст целиком капсом не трогаем)
_CAPS_WORD = re.compile(r"\b[А-ЯЁ]{3,}\b")


def uncaps(text):
    letters = [c for c in text if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6:
        return text
    return _CAPS_WORD.sub(lambda m: m.group() if m.group() in ORG_FORMS else m.group().capitalize(), text)


def caps_fio(text):
    return structural_match(uncaps(text), NEG) is not None or semantic(text)


# E5. Структурное правило без "за + товар/услуги/работы/период": пост-фильтр на найденный фрагмент
_NOT_PARTY = re.compile(r"^(?i:за)\s+(?i:товар|услуг|работ|поставк|аренд|период|месяц|январ|феврал|март|апрел|"
                        r"ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр|квартал|год)", re.I)


def rule_postfilter(text):
    hit = structural_match(text, NEG)
    if hit is not None and not _NOT_PARTY.match(hit):
        return True
    return semantic(text)


VARIANTS = {
    "base (правило + v10, порог 0,5, окно 2)": base,
    "E1 порог 0,40": lambda t: base(t, threshold=0.40),
    "E1 порог 0,45": lambda t: base(t, threshold=0.45),
    "E1 порог 0,55": lambda t: base(t, threshold=0.55),
    "E1 порог 0,60": lambda t: base(t, threshold=0.60),
    "E2 окно 0 (весь текст)": lambda t: base(t, window=0),
    "E2 окно 1": lambda t: base(t, window=1),
    "E2 окно 3": lambda t: base(t, window=3),
    "E3 + маркеры 'по поручению/от имени/в интересах' + имя": extra_markers,
    "E4 ФИО капсом перед правилом": caps_fio,
    "E5 пост-фильтр 'за товар/услуги/период'": rule_postfilter,
    "E3+E4": lambda t: (_EXTRA.search(t) is not None) or caps_fio(t),
    "E6 триггеры v10 без 'за' (его покрывает правило)": lambda t: base(t, triggers=[w for w in TRIGGERS_V10 if w != "за"]),
    "E6 + окно 1": lambda t: base(t, triggers=[w for w in TRIGGERS_V10 if w != "за"], window=1),
    "E4+E6": lambda t: structural_match(uncaps(t), NEG) is not None
                       or semantic(t, triggers=[w for w in TRIGGERS_V10 if w != "за"]),
    "только правило (без семантики)": lambda t: structural_match(t, NEG) is not None,
}


def score(fn, data):
    tp = fp = fn_ = tn = 0
    errs = []
    for n, label, text in data:
        pred = fn(text)
        if label and pred:
            tp += 1
        elif label:
            fn_ += 1
            errs.append(("FN", n, text))
        elif pred:
            fp += 1
            errs.append(("FP", n, text))
        else:
            tn += 1
    return tp, fp, fn_, tn, errs


# Синтетические отрицательные примеры, написанные под риски вариантов E4 (капс) и E6 - не из наборов
PROBE_NEGATIVE = [
    "Оплата за НДС Сумма 1200",
    "ОПЛАТА ЗА ТОВАР ПО СЧЕТУ 15",
    "Оплата за ЖКУ Лицевой Счет 1234",
    "Возврат за ТМЦ Согласно Акту 5",
    "Перевод за аренду ООО «Ромашка» по договору 12",
    "Оплата за услуги связи",
    "Оплата за обучение сотрудников",
    "Возврат займа за 2024 год",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--errors", help="печатать ошибки варианта (префикс названия)")
    args = ap.parse_args()
    data = sets()
    print(f"{'вариант':58s} {'customer_24':>16s} {'v3/be2':>16s} {'v3/agent':>10s}   синтетика")
    for name, fn in VARIANTS.items():
        cells = []
        for key in ("customer_24", "v3/be2", "v3/agent"):
            tp, fp, fn_, tn, errs = score(fn, data[key])
            cells.append(f"{tp}/{tp + fn_} FP {fp}/{fp + tn}" if key != "v3/agent" else f"{tp}/{tp + fn_}")
            if args.errors and name.startswith(args.errors):
                for e in errs:
                    print(f"    {key} {e[0]} #{e[1]}: {e[2]}")
        probe = sum(1 for t in PROBE_NEGATIVE if fn(t))
        print(f"{name:58s} {cells[0]:>16s} {cells[1]:>16s} {cells[2]:>10s}   probe FP {probe}/{len(PROBE_NEGATIVE)}")


if __name__ == "__main__":
    main()
