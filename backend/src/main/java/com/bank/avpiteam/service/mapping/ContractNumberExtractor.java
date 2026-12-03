package com.bank.avpiteam.service.mapping;

import java.util.LinkedHashSet;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Извлекает номера договоров из назначения платежа.
 * Номер ищется только после слов "договор" / "дог." / "соглашение" (до двух слов между ними:
 * "по договору поставки № 12-2024", "по агентскому соглашению № 987654/1"),
 * чтобы не путать с номерами счетов и накладных.
 * Номер обязан содержать цифру; допускается короткий буквенный префикс
 * через пробел или дефис: "ДГ-00000123", "ДГ 00000123", "110-кр", "13/КР-2021".
 * Не считаются номером договора: дата ("по соглашению сторон от 12.03.2024")
 * и номер дополнительного соглашения ("дополнительному соглашению № 3 к договору № 123").
 */
public final class ContractNumberExtractor {

    private static final Pattern CONTRACT_NUMBER = Pattern.compile(
            "(?:договор\\w*|дог\\.|(?<!дополнительн[а-яё]{0,4}\\s)(?<!доп\\.\\s)(?<!доп\\.)соглашени\\w*)"
                    + "(?:\\s+[а-яё]+){0,2}?\\s*(?:№|#)?\\s*"
                    + "([A-Za-zА-Яа-яЁё]{0,4}[\\s\\-]?\\d[\\dA-Za-zА-Яа-яЁё\\-/.]*)",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE | Pattern.UNICODE_CHARACTER_CLASS
    );

    // Дата после якоря - не номер договора: "от 12.03.2024", "05.03.26". Только с точками и правдоподобными
    // днём и месяцем: "65/47/52" или "123.45.67" - номера. Короткое слово ("от") попадает в префикс токена
    private static final Pattern DATE = Pattern.compile(
            "(?:[а-яё]{1,4}\\s)?(?:0?[1-9]|[12]\\d|3[01])\\.(?:0?[1-9]|1[0-2])\\.(?:\\d{2}|\\d{4})\\.?",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    private ContractNumberExtractor() {
    }

    /** Нормализованные номера договоров в порядке появления в тексте. */
    public static Set<String> extractNormalized(String paymentPurpose) {
        Set<String> result = new LinkedHashSet<>();
        if (paymentPurpose == null || paymentPurpose.isBlank()) {
            return result;
        }
        Matcher matcher = CONTRACT_NUMBER.matcher(paymentPurpose);
        while (matcher.find()) {
            if (DATE.matcher(matcher.group(1).strip()).matches()) {
                continue;
            }
            String normalized = Normalization.contractNumber(matcher.group(1));
            if (normalized != null) {
                result.add(normalized);
            }
        }
        return result;
    }
}
