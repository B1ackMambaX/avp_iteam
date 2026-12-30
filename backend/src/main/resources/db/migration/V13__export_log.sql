-- =========================================================
-- V13: журнал Excel-выгрузок - кто выгрузил, что (фильтры) и сколько строк
-- =========================================================
CREATE TABLE export_log (
    id               BIGSERIAL    PRIMARY KEY,
    exported_by      VARCHAR(100) NOT NULL,
    kind             VARCHAR(20)  NOT NULL CHECK (kind IN ('OPERATIONS', 'REVIEW_QUEUE')),
    filters          JSONB        NOT NULL,
    row_count        INTEGER      NOT NULL,
    include_summary  BOOLEAN      NOT NULL,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX idx_export_log_created_at ON export_log (created_at);
