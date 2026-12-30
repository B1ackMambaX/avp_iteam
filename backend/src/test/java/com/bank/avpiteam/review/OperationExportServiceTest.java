package com.bank.avpiteam.review;

import com.bank.avpiteam.domain.Operation.OperationStatus;
import com.bank.avpiteam.review.OperationExportService.ExportPlan;
import com.bank.avpiteam.security.Authorities;
import com.bank.avpiteam.security.Role;
import com.bank.avpiteam.stats.StatsProperties;
import com.bank.avpiteam.stats.StatsSummaryService;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.CellType;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.security.authentication.AuthenticationCredentialsNotFoundException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.config.annotation.method.configuration.EnableMethodSecurity;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.test.context.junit.jupiter.SpringJUnitConfig;
import org.springframework.transaction.PlatformTransactionManager;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.utility.DockerImageName;

import javax.sql.DataSource;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.OutputStream;
import java.lang.management.ManagementFactory;
import java.lang.management.MemoryMXBean;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** Excel-выгрузка на настоящем PostgreSQL со схемой из миграций. Без Docker тест пропускается. */
@Testcontainers(disabledWithoutDocker = true)
@SpringJUnitConfig(OperationExportServiceTest.Config.class)
class OperationExportServiceTest {

    @Container
    static final PostgreSQLContainer<?> PG = new PostgreSQLContainer<>(
            DockerImageName.parse(System.getenv().getOrDefault("AVP_TEST_PG_IMAGE", "postgres:16-alpine"))
                    .asCompatibleSubstituteFor("postgres"));

    private static final ZoneId MSK = ZoneId.of("Europe/Moscow");

    @Configuration
    @EnableMethodSecurity
    @Import({OperationExportService.class, OperationQueryService.class, StatsSummaryService.class})
    static class Config {

        @Bean
        DataSource dataSource() {
            DriverManagerDataSource ds = new DriverManagerDataSource(PG.getJdbcUrl(), PG.getUsername(), PG.getPassword());
            Flyway.configure().dataSource(ds).locations("classpath:db/migration").load().migrate();
            return ds;
        }

        @Bean
        NamedParameterJdbcTemplate namedParameterJdbcTemplate(DataSource ds) {
            return new NamedParameterJdbcTemplate(ds);
        }

        @Bean
        PlatformTransactionManager transactionManager(DataSource ds) {
            return new DataSourceTransactionManager(ds);
        }

        @Bean
        ObjectMapper objectMapper() {
            return new ObjectMapper().findAndRegisterModules();
        }

        @Bean
        StatsProperties statsProperties() {
            StatsProperties p = new StatsProperties();
            p.setTimeZone(MSK);
            return p;
        }
    }

    @Autowired OperationExportService export;
    @Autowired OperationQueryService operations;
    @Autowired StatsSummaryService stats;
    @Autowired StatsProperties statsProperties;
    @Autowired DataSource dataSource;
    @Autowired PlatformTransactionManager tm;
    @Autowired ObjectMapper objectMapper;

    JdbcTemplate jdbc;
    long contract;

    @BeforeEach
    void data() {
        jdbc = new JdbcTemplate(dataSource);
        jdbc.execute("TRUNCATE operations, contracts, clients, export_log CASCADE");
        contract = jdbc.queryForObject(
                "INSERT INTO contracts (contract_type, contract_number) VALUES ('STANDARD', '0012/КР') RETURNING id", Long.class);
        // формулы в имени, назначении и референсе; ИНН и номер договора с ведущими нулями
        long auto = operation("REF-1", "2026-11-09 10:00", "=HYPERLINK(\"http://x\")", "0012345678",
                "+7 999 оплата", "AUTO_MAPPED");
        jdbc.update("""
                UPDATE operations SET contract_id = ?, mapping_source = 'AUTO', mapped_by = 'AUTO',
                       mapped_at = TIMESTAMPTZ '2026-11-09 21:30:00+00' WHERE id = ?
                """, contract, auto);
        long ambiguous = operation("@SUM(1)", "2026-11-09 11:00", "ООО «Альфа»", "7700000001", "-5 руб", "AMBIGUOUS");
        jdbc.update("""
                INSERT INTO operation_mapping_candidate (operation_id, contract_id, score, matched_rules)
                VALUES (?, ?, 0.4000, '{"PARTY_SENDER": 0.4}')
                """, ambiguous, contract);
        operation("REF-3", "2026-11-08 09:00", "ИП Петров", "500000000003", "Аренда", "MANUAL_REQUIRED");
        operation("REF-4", "2026-11-07 09:00", "ООО «Бета»", "7700000002", "Возврат", "NOT_FOUND");
    }

    @AfterEach
    void logout() {
        SecurityContextHolder.clearContext();
    }

    private long operation(String reference, String date, String sender, String inn, String purpose, String status) {
        return jdbc.queryForObject("""
                INSERT INTO operations (reference, operation_date, sender_name, sender_inn, receiver_name,
                                        receiver_inn, amount, amount_rub, payment_purpose, status)
                VALUES (?, CAST(? AS timestamp), ?, ?, 'ООО «Банк»', '0099887766', 1234.50, 1234.50, ?, ?)
                RETURNING id
                """, Long.class, reference, date, sender, inn, purpose, status);
    }

    private static void loginAs(Role role) {
        SecurityContextHolder.getContext().setAuthentication(
                new UsernamePasswordAuthenticationToken(role.name().toLowerCase(), "n/a", Authorities.of(role)));
    }

    private static XSSFWorkbook read(ByteArrayOutputStream out) throws Exception {
        return new XSSFWorkbook(new ByteArrayInputStream(out.toByteArray()));
    }

    private static Map<String, Integer> columns(Sheet sheet) {
        Map<String, Integer> idx = new java.util.HashMap<>();
        for (Cell c : sheet.getRow(0)) {
            idx.put(c.getStringCellValue().replaceAll(" \\(.*\\)$", ""), c.getColumnIndex());
        }
        return idx;
    }

    private static Row rowWithReference(Sheet sheet, String reference) {
        int col = columns(sheet).get("Референс");
        for (Row r : sheet) {
            Cell c = r.getCell(col);
            if (r.getRowNum() > 0 && c != null && c.getStringCellValue().equals(reference)) {
                return r;
            }
        }
        throw new AssertionError("нет строки " + reference);
    }

    @Test
    void escapesFormulasAndKeepsIdentifiersAsText() throws Exception {
        loginAs(Role.READER);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ExportPlan plan = export.planOperations(OperationFilter.all(), false);
        export.write(plan, out);

        try (XSSFWorkbook wb = read(out)) {
            Sheet sheet = wb.getSheet("Операции");
            Map<String, Integer> col = columns(sheet);
            Row auto = rowWithReference(sheet, "REF-1");
            assertThat(auto.getCell(col.get("Отправитель")).getStringCellValue())
                    .isEqualTo("'=HYPERLINK(\"http://x\")");
            assertThat(auto.getCell(col.get("Назначение платежа")).getStringCellValue()).isEqualTo("'+7 999 оплата");
            Row ambiguous = rowWithReference(sheet, "'@SUM(1)");
            assertThat(ambiguous.getCell(col.get("Назначение платежа")).getStringCellValue()).isEqualTo("'-5 руб");

            // ИНН и номер договора - текст, ведущие нули на месте
            Cell inn = auto.getCell(col.get("ИНН отправителя"));
            assertThat(inn.getCellType()).isEqualTo(CellType.STRING);
            assertThat(inn.getStringCellValue()).isEqualTo("0012345678");
            assertThat(auto.getCell(col.get("ИНН получателя")).getStringCellValue()).isEqualTo("0099887766");
            Cell number = auto.getCell(col.get("Номер договора"));
            assertThat(number.getCellType()).isEqualTo(CellType.STRING);
            assertThat(number.getStringCellValue()).isEqualTo("0012/КР");

            // статус по-русски, кто и как привязал, лучшая оценка, сумма числом
            assertThat(auto.getCell(col.get("Статус")).getStringCellValue()).isEqualTo("Привязана автоматически");
            assertThat(auto.getCell(col.get("Кем привязано")).getStringCellValue()).isEqualTo("Система");
            assertThat(auto.getCell(col.get("Способ привязки")).getStringCellValue()).isEqualTo("Автоматически");
            assertThat(ambiguous.getCell(col.get("Лучшая оценка")).getNumericCellValue()).isEqualTo(0.4);
            assertThat(auto.getCell(col.get("Лучшая оценка"))).isNull();
            assertThat(auto.getCell(col.get("Сумма")).getNumericCellValue()).isEqualTo(1234.5);

            // время привязки - в поясе stats.time-zone: 21:30 UTC = 00:30 следующего дня по Москве
            assertThat(auto.getCell(col.get("Когда привязано")).getLocalDateTimeCellValue())
                    .isEqualTo(LocalDate.of(2026, 11, 10).atTime(0, 30));
            assertThat(sheet.getRow(0).getCell(col.get("Когда привязано")).getStringCellValue())
                    .contains("Europe/Moscow");
            // без данных NLP-задач
            assertThat(col.keySet()).noneMatch(h -> h.toLowerCase().contains("error") || h.contains("NLP"));
        }
    }

    @Test
    void rowCountMatchesListWithSameFilter() throws Exception {
        loginAs(Role.EDITOR);
        OperationFilter filter = new OperationFilter(Set.of(OperationStatus.AMBIGUOUS, OperationStatus.MANUAL_REQUIRED,
                OperationStatus.NOT_FOUND), LocalDate.of(2026, 11, 7), LocalDate.of(2026, 11, 9), null, 0, 1);

        ExportPlan plan = export.planOperations(filter, false);
        int written = export.write(plan, new ByteArrayOutputStream());

        long listed = operations.find(filter).totalElements();
        assertThat(plan.rows()).isEqualTo(listed).isEqualTo(3);
        assertThat(written).isEqualTo(listed);
    }

    @Test
    void reviewQueueAndSummarySheet() throws Exception {
        loginAs(Role.ADMIN);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ExportPlan plan = export.planReviewQueue(null, null, null, null, true);
        export.write(plan, out);

        assertThat(plan.fileName()).matches("review-queue_\\d{4}-\\d{2}-\\d{2}_\\d{4}\\.xlsx");
        try (XSSFWorkbook wb = read(out)) {
            assertThat(wb.getSheet("Очередь разбора").getLastRowNum()).isEqualTo(2);
            Sheet summary = wb.getSheet("Дашборд");
            assertThat(summary).isNotNull();
            assertThat(summary.getRow(1).getCell(0).getStringCellValue()).isEqualTo("Загружено");
        }
        assertThatThrownBy(() -> export.planReviewQueue(Set.of(OperationStatus.AUTO_MAPPED), null, null, null, false))
                .isInstanceOf(ValidationFailedException.class);
    }

    @Test
    void journalRecordsWhoFiltersAndRows() throws Exception {
        loginAs(Role.EDITOR);
        OperationFilter filter = new OperationFilter(Set.of(OperationStatus.AMBIGUOUS), null,
                LocalDate.of(2026, 11, 9), "альфа", null, null);
        export.write(export.planOperations(filter, false), new ByteArrayOutputStream());

        Map<String, Object> log = jdbc.queryForMap("SELECT * FROM export_log");
        assertThat(log).containsEntry("exported_by", "editor").containsEntry("kind", "OPERATIONS")
                .containsEntry("row_count", 1).containsEntry("include_summary", false);
        @SuppressWarnings("unchecked")
        Map<String, Object> filters = objectMapper.readValue(log.get("filters").toString(), Map.class);
        assertThat(filters).containsEntry("q", "альфа").containsEntry("to", "2026-11-09")
                .containsEntry("statuses", java.util.List.of("AMBIGUOUS"));
    }

    @Test
    void anonymousCannotExport() {
        assertThatThrownBy(() -> export.planOperations(OperationFilter.all(), false))
                .isInstanceOf(AuthenticationCredentialsNotFoundException.class);
    }

    @Test
    void limitAsksToRefineFilter() {
        ExportProperties tight = new ExportProperties();
        tight.setMaxRows(3);
        OperationExportService limited = new OperationExportService(dataSource, tm, stats, statsProperties, tight,
                objectMapper, Clock.fixed(Instant.parse("2026-12-03T12:30:00Z"), ZoneOffset.UTC));

        assertThatThrownBy(() -> limited.planOperations(OperationFilter.all(), false))
                .isInstanceOfSatisfying(ExportLimitExceededException.class, e -> {
                    assertThat(e.rows()).isEqualTo(4);
                    assertThat(e.limit()).isEqualTo(3);
                    assertThat(e.getMessage()).contains("Уточните фильтр");
                });
        assertThat(limited.planOperations(new OperationFilter(Set.of(OperationStatus.AMBIGUOUS), null, null, null,
                null, null), false).rows()).isEqualTo(1);
        // имя файла: ASCII, время в поясе stats.time-zone (12:30 UTC = 15:30 МСК)
        assertThat(limited.fileName(OperationExportService.Kind.OPERATIONS)).isEqualTo("operations_2026-12-03_1530.xlsx");
    }

    @Test
    void exports120kRowsWithoutHeapGrowth() throws Exception {
        jdbc.update("""
                INSERT INTO operations (reference, operation_date, sender_name, sender_inn, receiver_name,
                                        receiver_inn, amount, amount_rub, payment_purpose, status)
                SELECT 'BULK-' || g, TIMESTAMP '2026-11-01 00:00' + g * INTERVAL '1 second',
                       'ООО «Отправитель ' || g || '»', lpad(g::text, 10, '0'), 'ООО «Получатель»', '7700000009',
                       g, g, 'Оплата по договору № ДГ-' || lpad(g::text, 8, '0') || ' за услуги', 'AUTO_MAPPED'
                FROM generate_series(1, 120000) g
                """);
        loginAs(Role.READER);
        // лимит по умолчанию - 100 000, для проверки памяти поднят до 150 000
        ExportProperties wide = new ExportProperties();
        wide.setMaxRows(150_000);
        OperationExportService export = new OperationExportService(dataSource, tm, stats, statsProperties, wide,
                objectMapper, Clock.systemUTC());
        // операции BULK - 1-2 ноября, остальные данные теста - 7-9 ноября
        ExportPlan plan = export.planOperations(new OperationFilter(Set.of(),
                LocalDate.of(2026, 11, 1), LocalDate.of(2026, 11, 2), null, null, null), false);
        assertThat(plan.rows()).isEqualTo(120_000);

        MemoryMXBean memory = ManagementFactory.getMemoryMXBean();
        long baseline = liveHeap(memory);
        AtomicLong peak = new AtomicLong(baseline);
        AtomicBoolean running = new AtomicBoolean(true);
        Thread sampler = new Thread(() -> {
            while (running.get()) {
                peak.accumulateAndGet(liveHeap(memory), Math::max);
                try {
                    Thread.sleep(200);
                } catch (InterruptedException e) {
                    return;
                }
            }
        });
        CountingStream sink = new CountingStream();
        sampler.start();
        int written;
        try {
            written = export.write(plan, sink);
        } finally {
            running.set(false);
            sampler.join();
        }

        assertThat(written).isEqualTo(120_000);
        assertThat(sink.bytes).as("файл записан").isGreaterThan(1_000_000);
        // Потоковая запись: в памяти окно SXSSF и одна порция курсора, а не 120 000 строк.
        // Живой heap (после GC) растёт меньше чем на 64 МБ; в памяти целиком файл занял бы сотни мегабайт
        assertThat(peak.get() - baseline).as("рост живого heap, байт").isLessThan(64L * 1024 * 1024);
    }

    // Живой объём heap: после сборки мусора, иначе used прыгает от обычного мусора
    private static long liveHeap(MemoryMXBean memory) {
        System.gc();
        return memory.getHeapMemoryUsage().getUsed();
    }

    private static final class CountingStream extends OutputStream {
        long bytes;

        @Override
        public void write(int b) {
            bytes++;
        }

        @Override
        public void write(byte[] b, int off, int len) {
            bytes += len;
        }
    }
}
