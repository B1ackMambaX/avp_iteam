package com.bank.avpiteam.review;

/** Под фильтр попадает больше строк, чем разрешено выгружать: нужно уточнить фильтр. */
public class ExportLimitExceededException extends RuntimeException {

    private final long rows;
    private final int limit;

    public ExportLimitExceededException(long rows, int limit) {
        super("Под фильтр попадает " + rows + " строк, выгрузить можно не больше " + limit + ". Уточните фильтр");
        this.rows = rows;
        this.limit = limit;
    }

    public long rows() {
        return rows;
    }

    public int limit() {
        return limit;
    }
}
