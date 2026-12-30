import pytest
from app.structural_rule import structural_match

NEG = ("не", "нет", "отсутств*", "без")


@pytest.mark.parametrize("text", [
    "Оплата по договору за ООО Ромашка",
    "Платеж в пользу ПАО Сбербанк",
    "оплата за Иванова Ивана Ивановича",
    "оплата за ИП Петров И.И.",
    "оплата за Петров И.И.",
    "оплата за услуги Иванов Иван",
    "ОПЛАТА ЗА ООО РОМАШКА",
    "оплата за ООО Ромашка, НДС не облагается",
])
def test_positive(text):
    assert structural_match(text, NEG) is not None


@pytest.mark.parametrize("text", [
    "оплата за январь 2024",
    "оплата за услуги связи",
    "оплата за товар по счету 5",
    "Заказ ООО Ромашка",
    "оплата по договору 5 ООО Ромашка",
    "не за ООО Ромашка",
    "оплата не в пользу ООО Ромашка",
    "",
])
def test_negative(text):
    assert structural_match(text, NEG) is None


def test_without_negation_words_negative_text_matches():
    assert structural_match("не за ООО Ромашка", ()) is not None