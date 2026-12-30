package com.bank.avpiteam.service.mapping;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.MethodSource;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Objects;
import java.util.stream.Stream;

import static org.assertj.core.api.Assertions.assertThat;

class ContractNumberExtractorTest {

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {
            "Оплата по договору № ДГ-00000124 за услуги         | ДГ00000124",
            "Оплата по договору дг-00000124 согласно счету № 55 | ДГ00000124",
            "Перечисление аванса по дог. ДГ 00000124            | ДГ00000124",
            "Оплата по договору поставки №123/КР-2023, НДС 20%  | 123КР2023",
            "Оплата за третье лицо по договору №110-кр          | 110КР",
            "Платеж по договору № 123/кр-2023                   | 123КР2023",
            "Депозит по агентскому соглашению № 987654/1 от 11.05.2013 | 9876541",
            "Оплата по соглашению № ДС-15/2024                  | ДС152024",
            "Оплата по дополнительному соглашению № 3 к договору № 123 | 123",
            "Оплата по доп. соглашению № 7 к договору № 456     | 456",
    })
    void extractsNormalizedNumber(String purpose, String expected) {
        assertThat(ContractNumberExtractor.extractNormalized(purpose)).containsExactly(expected);
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {
            "Оплата за услуги по счету № 4521 от 2026-10-01",
            "Оплата по счету-фактуре № 812",
            "Платеж по поручению Сидорова Алексея Алексеевича, основание - договор подряда",
            "Предоплата за поставку продукции",
            "Соглашение о неустойке без номера",
            "Возврат по соглашению сторон",
            "Возврат по соглашению сторон от 12.03.2024",
            "Оплата по договору от 05.03.2026 за услуги",
    })
    void ignoresNumbersNotAfterContractWordAndDates(String purpose) {
        assertThat(ContractNumberExtractor.extractNormalized(purpose)).isEmpty();
    }

    @Test
    void extractsSeveralNumbers() {
        assertThat(ContractNumberExtractor.extractNormalized("Оплата по договору № 12-А и договору № 13-Б"))
                .containsExactly("12А", "13Б");
    }

    @Test
    void normalizationMatchesSqlGeneratedColumn() {
        // те же примеры, что проверялись на contracts.contract_number_norm в V2
        assertThat(Normalization.contractNumber("№ 110-кр")).isEqualTo("110КР");
        assertThat(Normalization.contractNumber("DOG-00000001")).isEqualTo("DOG00000001");
        assertThat(Normalization.fullName("  ЁЛКИН   Пётр ")).isEqualTo("елкин петр");
    }

    /**
     * Регрессия на 24 примерах заказчика (nlp-service/eval/data/customer_24.tsv):
     * ожидаемые номера из ТЗ, пусто - номера в тексте нет. До якоря «соглашение» - 23 из 24.
     */
    @ParameterizedTest(name = "пример {0}")
    @MethodSource("customerExamples")
    void customerExamples(int id, String[] expected, String purpose) {
        String[] normalized = Arrays.stream(expected).map(Normalization::contractNumber).toArray(String[]::new);
        assertThat(ContractNumberExtractor.extractNormalized(purpose)).containsExactly(normalized);
    }

    static Stream<Arguments> customerExamples() throws Exception {
        try (var reader = new BufferedReader(new InputStreamReader(Objects.requireNonNull(
                ContractNumberExtractorTest.class.getResourceAsStream("/customer_24_contract_numbers.tsv")),
                StandardCharsets.UTF_8))) {
            return reader.lines()
                    .filter(line -> !line.isBlank() && !line.startsWith("#"))
                    .map(line -> line.split("\t", 3))
                    .map(p -> Arguments.of(Integer.parseInt(p[0]),
                            p[1].isEmpty() ? new String[0] : p[1].split(";"), p[2]))
                    .toList()
                    .stream();
        }
    }
}
