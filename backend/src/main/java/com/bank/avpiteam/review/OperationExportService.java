package com.bank.avpiteam.review;

import com.bank.avpiteam.domain.Operation.OperationStatus;
import com.bank.avpiteam.stats.StatsProperties;
import com.bank.avpiteam.stats.StatsSummary;
import com.bank.avpiteam.stats.StatsSummaryService;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.CellStyle;
import org.apache.poi.ss.usermodel.Font;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.xssf.streaming.SXSSFSheet;
import org.apache.poi.xssf.streaming.SXSSFWorkbook;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import javax.sql.DataSource;
import java.io.IOException;
import java.io.OutputStream;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.Clock;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Excel-выгрузка списка операций и очереди ручного разбора (EXPORT_DATA).
 *
 * Два шага, чтобы ошибка «слишком много строк» приходила до начала файла:
 *  plan()  - права, валидация фильтра, подсчёт строк, лимит, имя файла;
 *  write() - потоковая запись: JDBC-курсор (fetchSize) + SXSSF (в памяти только окно строк).
 * Фильтры и сортировка - те же, что у OperationQueryService, поэтому строк столько же, сколько в списке.
 */
@Slf4j
@Service
@EnableConfigurationProperties(ExportProperties.class)
public class OperationExportService {

    public enum Kind { OPERATIONS, REVIEW_QUEUE }

    /** Что выгружаем: фильтр уже проверен, строк не больше лимита. */
    public record ExportPlan(Kind kind, OperationFilter filter, boolean includeSummary, long rows, String fileName) {
    }

    private static final String[] HEADERS = {
            "ID", "Референс", "Дата операции", "Отправитель", "ИНН отправителя", "Получатель", "ИНН получателя",
            "Сумма", "Валюта", "Назначение платежа", "Статус", "Номер договора", "Кем привязано",
            "Способ привязки", "Когда привязано", "Лучшая оценка"
    };
    private static final int[] WIDTHS = {10, 30, 18, 40, 16, 40, 16, 16, 8, 70, 30, 24, 16, 16, 18, 14};

    // Символы, с которых Excel начинает формулу (CSV/DDE injection): такие строки экранируются апострофом
    private static final String FORMULA_START = "=+-@\t\r";

    private final NamedParameterJdbcTemplate jdbc;
    private final NamedParameterJdbcTemplate streaming;
    private final TransactionTemplate readOnlyTx;
    private final StatsSummaryService statsSummary;
    private final StatsProperties statsProperties;
    private final ExportProperties properties;
    private final ObjectMapper objectMapper;
    private final Clock clock;

    @Autowired
    public OperationExportService(DataSource dataSource, PlatformTransactionManager transactionManager,
                                  StatsSummaryService statsSummary, StatsProperties statsProperties,
                                  ExportProperties properties, ObjectMapper objectMapper) {
        this(dataSource, transactionManager, statsSummary, statsProperties, properties, objectMapper, Clock.systemUTC());
    }

    OperationExportService(DataSource dataSource, PlatformTransactionManager transactionManager,
                           StatsSummaryService statsSummary, StatsProperties statsProperties,
                           ExportProperties properties, ObjectMapper objectMapper, Clock clock) {
        this.jdbc = new NamedParameterJdbcTemplate(dataSource);
        JdbcTemplate cursor = new JdbcTemplate(dataSource);
        cursor.setFetchSize(properties.getFetchSize());
        this.streaming = new NamedParameterJdbcTemplate(cursor);
        this.readOnlyTx = new TransactionTemplate(transactionManager);
        this.readOnlyTx.setReadOnly(true);
        this.statsSummary = statsSummary;
        this.statsProperties = statsProperties;
        this.properties = properties;
        this.objectMapper = objectMapper;
        this.clock = clock;
    }

    // ---------- шаг 1: план ----------

    /** Список операций с текущими фильтрами (страница и размер игнорируются: выгружается всё по фильтру). */
    @PreAuthorize("hasAuthority('EXPORT_DATA') and hasAuthority('VIEW_DATA')")
    public ExportPlan planOperations(OperationFilter filter, boolean includeSummary) {
        OperationFilter f = filter != null ? filter : OperationFilter.all();
        return plan(Kind.OPERATIONS, new OperationFilter(f.statuses(), f.from(), f.to(), f.q(), null, null), includeSummary);
    }

    /** Очередь ручного разбора: AMBIGUOUS и/или MANUAL_REQUIRED. */
    @PreAuthorize("hasAuthority('EXPORT_DATA') and hasAuthority('VIEW_DATA')")
    public ExportPlan planReviewQueue(Set<OperationStatus> statuses, LocalDate from, LocalDate to, String q,
                                      boolean includeSummary) {
        return plan(Kind.REVIEW_QUEUE,
                OperationQueryService.queueFilter(statuses, from, to, q, null, null), includeSummary);
    }

    private ExportPlan plan(Kind kind, OperationFilter filter, boolean includeSummary) {
        OperationQueryService.validate(filter);
        MapSqlParameterSource params = new MapSqlParameterSource();
        Long rows = jdbc.queryForObject("SELECT count(*) FROM operations o" + OperationQueryService.where(filter, params),
                params, Long.class);
        long count = rows == null ? 0 : rows;
        if (count > properties.getMaxRows()) {
            throw new ExportLimitExceededException(count, properties.getMaxRows());
        }
        return new ExportPlan(kind, filter, includeSummary, count, fileName(kind));
    }

    // Только ASCII: имя без проблем проходит в Content-Disposition и в любую файловую систему
    String fileName(Kind kind) {
        String prefix = kind == Kind.OPERATIONS ? "operations" : "review-queue";
        ZonedDateTime now = ZonedDateTime.now(clock.withZone(statsProperties.getTimeZone()));
        return prefix + "_" + now.format(DateTimeFormatter.ofPattern("yyyy-MM-dd_HHmm")) + ".xlsx";
    }

    // ---------- шаг 2: запись ----------

    /** Пишет xlsx в out (поток не закрывает) и записывает выгрузку в журнал. @return число строк данных */
    @PreAuthorize("hasAuthority('EXPORT_DATA') and hasAuthority('VIEW_DATA')")
    public int write(ExportPlan plan, OutputStream out) {
        String author = SecurityContextHolder.getContext().getAuthentication().getName();
        int written;
        try (SXSSFWorkbook workbook = new SXSSFWorkbook(properties.getWindowRows())) {
            workbook.setCompressTempFiles(true);
            Styles styles = new Styles(workbook);
            SXSSFSheet sheet = workbook.createSheet(plan.kind() == Kind.OPERATIONS ? "Операции" : "Очередь разбора");
            header(sheet, styles);
            written = rows(plan.filter(), sheet, styles);
            if (plan.includeSummary()) {
                summary(workbook.createSheet("Дашборд"), styles);
            }
            workbook.write(out);
        } catch (IOException e) {
            throw new UncheckedIOException("Не удалось записать Excel-файл", e);
        }
        journal(author, plan, written);
        log.info("Выгрузка {}: {} строк, пользователь {}", plan.kind(), written, author);
        return written;
    }

    private int rows(OperationFilter filter, SXSSFSheet sheet, Styles styles) {
        MapSqlParameterSource params = new MapSqlParameterSource();
        String sql = """
                SELECT o.id, o.reference, o.operation_date, o.sender_name, o.sender_inn,
                       o.receiver_name, o.receiver_inn, o.amount, o.currency_code, o.payment_purpose,
                       o.status, c.contract_number, o.mapped_by, o.mapping_source, o.mapped_at,
                       (SELECT max(m.score) FROM operation_mapping_candidate m WHERE m.operation_id = o.id) AS best_score
                FROM operations o
                LEFT JOIN contracts c ON c.id = o.contract_id
                """ + OperationQueryService.where(filter, params) + """
                ORDER BY o.operation_date DESC, o.id DESC
                """;
        int[] count = {0};
        // PostgreSQL отдаёт строки порциями (fetchSize) только внутри транзакции
        readOnlyTx.executeWithoutResult(status -> streaming.query(sql, params, rs -> {
            Row row = sheet.createRow(++count[0]);
            int c = 0;
            row.createCell(c++).setCellValue(rs.getLong("id"));
            text(row, c++, rs.getString("reference"));
            Timestamp date = rs.getTimestamp("operation_date");
            dateCell(row, c++, date == null ? null : date.toLocalDateTime(), styles.dateTime);
            text(row, c++, rs.getString("sender_name"));
            text(row, c++, rs.getString("sender_inn"));
            text(row, c++, rs.getString("receiver_name"));
            text(row, c++, rs.getString("receiver_inn"));
            BigDecimal amount = rs.getBigDecimal("amount");
            if (amount != null) {
                Cell cell = row.createCell(c);
                cell.setCellValue(amount.doubleValue());
                cell.setCellStyle(styles.money);
            }
            c++;
            text(row, c++, rs.getString("currency_code"));
            text(row, c++, rs.getString("payment_purpose"));
            text(row, c++, OperationStatusLabels.ru(OperationStatus.valueOf(rs.getString("status"))));
            text(row, c++, rs.getString("contract_number"));
            String source = rs.getString("mapping_source");
            text(row, c++, "AUTO".equals(source) ? "Система" : rs.getString("mapped_by"));
            text(row, c++, OperationStatusLabels.mappingSourceRu(source));
            OffsetDateTime mappedAt = rs.getObject("mapped_at", OffsetDateTime.class);
            dateCell(row, c++, mappedAt == null ? null
                    : mappedAt.atZoneSameInstant(statsProperties.getTimeZone()).toLocalDateTime(), styles.dateTime);
            BigDecimal best = rs.getBigDecimal("best_score");
            if (best != null) {
                Cell cell = row.createCell(c);
                cell.setCellValue(best.doubleValue());
                cell.setCellStyle(styles.score);
            }
        }));
        return count[0];
    }

    private void header(Sheet sheet, Styles styles) {
        Row row = sheet.createRow(0);
        for (int i = 0; i < HEADERS.length; i++) {
            String title = i == 14 ? HEADERS[i] + " (" + statsProperties.getTimeZone() + ")" : HEADERS[i];
            Cell cell = row.createCell(i);
            cell.setCellValue(title);
            cell.setCellStyle(styles.header);
            sheet.setColumnWidth(i, WIDTHS[i] * 256);
        }
        sheet.createFreezePane(0, 1);
    }

    private void summary(Sheet sheet, Styles styles) {
        StatsSummary s = statsSummary.summary(null);
        Object[][] lines = {
                {"Сводка за день загрузки " + s.date() + " (" + statsProperties.getTimeZone() + ")", null},
                {"Загружено", s.loaded()},
                {"В обработке", s.inProgress()},
                {"Привязано автоматически", s.autoMapped()},
                {"Привязано вручную", s.manuallyMapped()},
                {"Несколько подходящих договоров", s.awaitingManual().ambiguous()},
                {"Требуют ручной проверки", s.awaitingManual().manualRequired()},
                {"Договор не найден", s.notFound()},
                {"Доля автопривязки", s.autoShare()},
                {"Ожидают ручного разбора (за все дни)", s.backlogAwaitingManual()},
        };
        for (int i = 0; i < lines.length; i++) {
            Row row = sheet.createRow(i);
            Cell label = row.createCell(0);
            label.setCellValue((String) lines[i][0]);
            if (i == 0) {
                label.setCellStyle(styles.header);
            }
            if (lines[i][1] instanceof Number n) {
                row.createCell(1).setCellValue(n.doubleValue());
            }
        }
        sheet.setColumnWidth(0, 60 * 256);
        sheet.setColumnWidth(1, 16 * 256);
    }

    private void journal(String author, ExportPlan plan, int rows) {
        Map<String, Object> filters = new LinkedHashMap<>();
        filters.put("statuses", plan.filter().statuses() == null ? List.of()
                : plan.filter().statuses().stream().map(Enum::name).sorted().toList());
        filters.put("from", plan.filter().from() == null ? null : plan.filter().from().toString());
        filters.put("to", plan.filter().to() == null ? null : plan.filter().to().toString());
        filters.put("q", plan.filter().q());
        try {
            jdbc.update("""
                    INSERT INTO export_log (exported_by, kind, filters, row_count, include_summary)
                    VALUES (:author, :kind, CAST(:filters AS jsonb), :rows, :summary)
                    """, new MapSqlParameterSource()
                    .addValue("author", author)
                    .addValue("kind", plan.kind().name())
                    .addValue("filters", objectMapper.writeValueAsString(filters))
                    .addValue("rows", rows)
                    .addValue("summary", plan.includeSummary()));
        } catch (JsonProcessingException e) {
            throw new IllegalStateException(e);
        }
    }

    // ---------- ячейки ----------

    /** Текстовая ячейка; строку, с которой Excel начал бы формулу, экранирует апострофом. */
    static void text(Row row, int column, String value) {
        if (value == null) {
            return;
        }
        row.createCell(column).setCellValue(escapeFormula(value));
    }

    static String escapeFormula(String value) {
        return !value.isEmpty() && FORMULA_START.indexOf(value.charAt(0)) >= 0 ? "'" + value : value;
    }

    private static void dateCell(Row row, int column, java.time.LocalDateTime value, CellStyle style) {
        if (value == null) {
            return;
        }
        Cell cell = row.createCell(column);
        cell.setCellValue(value);
        cell.setCellStyle(style);
    }

    private static final class Styles {
        final CellStyle header;
        final CellStyle dateTime;
        final CellStyle money;
        final CellStyle score;

        Styles(SXSSFWorkbook wb) {
            Font bold = wb.createFont();
            bold.setBold(true);
            header = wb.createCellStyle();
            header.setFont(bold);
            dateTime = wb.createCellStyle();
            dateTime.setDataFormat(wb.createDataFormat().getFormat("dd.mm.yyyy hh:mm"));
            money = wb.createCellStyle();
            money.setDataFormat(wb.createDataFormat().getFormat("#,##0.00"));
            score = wb.createCellStyle();
            score.setDataFormat(wb.createDataFormat().getFormat("0.0000"));
        }
    }
}
