package com.bank.avpiteam.review;

import lombok.Getter;
import lombok.Setter;
import org.springframework.boot.context.properties.ConfigurationProperties;

@Getter
@Setter
@ConfigurationProperties(prefix = "export")
public class ExportProperties {

    // Больше строк не выгружаем: пользователю предлагается уточнить фильтр
    private int maxRows = 100_000;

    // Сколько строк JDBC-курсор забирает из БД за раз
    private int fetchSize = 1_000;

    // Сколько строк SXSSF держит в памяти, остальные сброшены во временный файл
    private int windowRows = 100;
}
