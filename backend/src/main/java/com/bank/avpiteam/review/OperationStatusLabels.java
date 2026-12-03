package com.bank.avpiteam.review;

import com.bank.avpiteam.domain.Operation.OperationStatus;

import java.util.EnumMap;
import java.util.Map;

/** Названия статусов для пользователя (выгрузка, экраны). */
public final class OperationStatusLabels {

    private static final Map<OperationStatus, String> RU = new EnumMap<>(Map.of(
            OperationStatus.PENDING, "Новая",
            OperationStatus.WAITING_NLP, "Разбор назначения",
            OperationStatus.PARSED, "Ожидает привязки",
            OperationStatus.AUTO_MAPPED, "Привязана автоматически",
            OperationStatus.MANUAL_MAPPED, "Привязана вручную",
            OperationStatus.AMBIGUOUS, "Несколько подходящих договоров",
            OperationStatus.MANUAL_REQUIRED, "Требует ручной проверки",
            OperationStatus.NOT_FOUND, "Договор не найден"));

    private OperationStatusLabels() {
    }

    public static String ru(OperationStatus status) {
        return RU.get(status);
    }

    /** Способ привязки по operations.mapping_source. */
    public static String mappingSourceRu(String mappingSource) {
        if (mappingSource == null) {
            return "";
        }
        return switch (mappingSource) {
            case "AUTO" -> "Автоматически";
            case "MANUAL" -> "Вручную";
            default -> mappingSource;
        };
    }
}
