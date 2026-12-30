"""Организации и ИП в /extract-name (extract_beneficiary_name(text, 0, organizations=True)).

Формулировки общие, не копии примеров заказчика: те проверяются замером
eval/extract_name_eval.py.
"""
import pytest

from app.parser import extract_beneficiary_name


@pytest.mark.parametrize("text, expected", [
    # организация: форма + название в кавычках любого вида
    ("Перевод ПАО «Сбербанк» по договору 1", "ПАО «Сбербанк»"),
    ('Оплата за ООО "Бета" по счёту 7', "ООО «Бета»"),
    ("Оплата за АО „Север“", "АО «Север»"),
    # без кавычек: до 4 слов, обрыв на предлоге, реквизитах, словах назначения, числах
    ("Оплата по договору 12 за ЗАО Север Плюс ИНН 7701000000", "ЗАО Север Плюс"),
    ("ООО Ромашка оплата по счету 5", "ООО Ромашка"),
    ("Оплата ООО Ромашка 2024 за услуги", "ООО Ромашка"),
    ("Возврат ООО Альфа Групп Сумма 100", "ООО Альфа Групп"),
    # ИП: ФИО из трёх слов приводится к именительному, инициалы - к виду "А.Б."
    ("Оплата за ИП Иванова Ивана Ивановича", "ИП Иванов Иван Иванович"),
    ("за ИП Петров П П", "ИП Петров П.П."),
    ("Аренда за ИП Сомова Т.К. по договору 3", "ИП Сомова Т.К."),
])
def test_org_and_ip(text, expected):
    assert extract_beneficiary_name(text, 0, organizations=True) == expected


@pytest.mark.parametrize("text, expected", [
    # несколько сущностей: ближайшая после маркера третьего лица
    ('Оплата АО "Тест" за ООО «Бета» по договору 5', "ООО «Бета»"),
    ("Оплата Иванову И.И. за ООО «Бета»", "ООО «Бета»"),
    ("Оплата за Сидорова А.В., сотрудника ООО «Альфа»", "Сидоров А.В."),
    # маркера нет: первая по тексту
    ("ООО «Альфа» для АО «Бета»", "ООО «Альфа»"),
])
def test_choice_by_marker(text, expected):
    assert extract_beneficiary_name(text, 0, organizations=True) == expected


@pytest.mark.parametrize("text", [
    "ООО",
    "Оплата по договору 15 за услуги связи",
    "Оплата ООО за услуги",          # форма без названия
    "ПАОЛО оплата",                  # форма внутри слова
])
def test_nothing_extracted(text):
    assert extract_beneficiary_name(text, 0, organizations=True) is None


def test_person_inside_org_not_duplicated():
    # NER может принять часть названия за персону - побеждает организация
    assert extract_beneficiary_name("Оплата за ООО «Иванов и партнёры»", 0, organizations=True) == "ООО «Иванов и партнёры»"


def test_parse_mode_unchanged():
    # /parse (organizations=False): только персоны, ближайшая к позиции маркера - как раньше
    text = "Оплата за ООО «Бета», представитель Петров П.П."
    assert extract_beneficiary_name(text, text.index("за")) == "Петров П.П."
    assert extract_beneficiary_name("Оплата за ООО «Бета»", 7) is None
