package com.bank.avpiteam.web;

import com.bank.avpiteam.review.ExportLimitExceededException;
import com.bank.avpiteam.review.OperationExportService;
import com.bank.avpiteam.review.OperationExportService.ExportPlan;
import com.bank.avpiteam.review.OperationFilter;
import com.bank.avpiteam.security.Authorities;
import com.bank.avpiteam.security.Role;
import com.bank.avpiteam.security.SecurityConfig;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.ComponentScan;
import org.springframework.context.annotation.FilterType;
import org.springframework.context.annotation.Import;
import org.springframework.test.web.servlet.MockMvc;

import java.io.OutputStream;
import java.util.Set;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = ExportController.class)
@Import({SecurityConfig.class, ExportControllerTest.SecurityHandlers.class, ReviewExceptionHandler.class})
class ExportControllerTest {

    // Настоящая цепочка безопасности с обработчиками 401/403 (ProblemJsonHandlers package-private)
    @TestConfiguration
    @ComponentScan(basePackageClasses = SecurityConfig.class, useDefaultFilters = false,
            includeFilters = @ComponentScan.Filter(type = FilterType.REGEX, pattern = ".*\\.ProblemJsonHandlers"))
    static class SecurityHandlers {
    }

    private static final ExportPlan PLAN = new ExportPlan(OperationExportService.Kind.OPERATIONS,
            new OperationFilter(Set.of(), null, null, null, null, null), false, 3, "operations_2026-12-03_1530.xlsx");

    @Autowired
    MockMvc mvc;

    @MockBean
    OperationExportService export;

    @ParameterizedTest
    @EnumSource(Role.class)
    void everyRoleCanExport(Role role) throws Exception {
        when(export.planOperations(any(), anyBoolean())).thenReturn(PLAN);
        doAnswer(inv -> {
            inv.<OutputStream>getArgument(1).write(new byte[]{'P', 'K'});
            return 3;
        }).when(export).write(eq(PLAN), any());

        mvc.perform(get("/api/export/operations").param("status", "AMBIGUOUS").param("q", "ООО")
                        .with(user("u").authorities(Authorities.of(role))))
                .andExpect(status().isOk())
                .andExpect(content().contentType(ExportController.XLSX))
                .andExpect(header().string("Content-Disposition",
                        "attachment; filename=\"operations_2026-12-03_1530.xlsx\""))
                .andExpect(content().bytes(new byte[]{'P', 'K'}));
    }

    @Test
    void anonymousGets401() throws Exception {
        mvc.perform(get("/api/export/operations")).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/export/review-queue")).andExpect(status().isUnauthorized());
    }

    @Test
    void tooManyRowsAsksToRefineFilter() throws Exception {
        when(export.planReviewQueue(any(), any(), any(), any(), anyBoolean()))
                .thenThrow(new ExportLimitExceededException(120_000, 100_000));

        mvc.perform(get("/api/export/review-queue").with(user("u").authorities(Authorities.of(Role.READER))))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("EXPORT_LIMIT"))
                .andExpect(jsonPath("$.rows").value(120_000))
                .andExpect(jsonPath("$.limit").value(100_000));
        verify(export, never()).write(any(), any());
    }
}
