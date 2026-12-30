package com.bank.avpiteam.web;

import com.bank.avpiteam.domain.Operation.OperationStatus;
import com.bank.avpiteam.review.OperationExportService;
import com.bank.avpiteam.review.OperationExportService.ExportPlan;
import com.bank.avpiteam.review.OperationFilter;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpHeaders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.io.IOException;
import java.time.LocalDate;
import java.util.EnumSet;
import java.util.List;
import java.util.Set;

/**
 * Excel-выгрузка (EXPORT_DATA). Сначала план (права, фильтр, лимит) - ошибка приходит обычным JSON,
 * и только потом заголовки и поток файла.
 */
@RestController
@RequestMapping("/api/export")
@RequiredArgsConstructor
public class ExportController {

    static final String XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

    private final OperationExportService export;

    /** Список операций с теми же фильтрами, что GET /api/operations; summary=true - лист «Дашборд». */
    @GetMapping("/operations")
    public void operations(@RequestParam(required = false) List<OperationStatus> status,
                           @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
                           @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate to,
                           @RequestParam(required = false) String q,
                           @RequestParam(defaultValue = "false") boolean summary,
                           HttpServletResponse response) throws IOException {
        ExportPlan plan = export.planOperations(new OperationFilter(toSet(status), from, to, q, null, null), summary);
        send(plan, response);
    }

    /** Очередь ручного разбора (AMBIGUOUS, MANUAL_REQUIRED). */
    @GetMapping("/review-queue")
    public void reviewQueue(@RequestParam(required = false) List<OperationStatus> status,
                            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
                            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate to,
                            @RequestParam(required = false) String q,
                            @RequestParam(defaultValue = "false") boolean summary,
                            HttpServletResponse response) throws IOException {
        ExportPlan plan = export.planReviewQueue(toSet(status), from, to, q, summary);
        send(plan, response);
    }

    private void send(ExportPlan plan, HttpServletResponse response) throws IOException {
        response.setContentType(XLSX);
        response.setHeader(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"" + plan.fileName() + "\"");
        export.write(plan, response.getOutputStream());
        response.flushBuffer();
    }

    private static Set<OperationStatus> toSet(List<OperationStatus> statuses) {
        return statuses == null || statuses.isEmpty() ? Set.of() : EnumSet.copyOf(statuses);
    }
}
