package com.bank.avpiteam.client;

import com.fasterxml.jackson.annotation.JsonProperty;

import java.util.List;

public interface NlpServiceClient {
    ClassificationResponse classify(String paymentPurpose, double threshold,
                                    List<String> triggerWords, List<String> negationWords);
    ExtractionResponse extractName(String paymentPurpose);

    public record ClassificationResponse(
            @JsonProperty("isThirdParty") boolean thirdParty,
            @JsonProperty("score") double score,
            @JsonProperty("negativeSimilarity") Double negativeSimilarity,
            @JsonProperty("decision") String decision // <-- Добавлено, если его нет
    ) {}
    record ExtractionResponse(String fullName) {}
}