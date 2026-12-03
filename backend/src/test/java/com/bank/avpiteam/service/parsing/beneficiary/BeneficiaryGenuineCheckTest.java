package com.bank.avpiteam.service.parsing.beneficiary;

import static com.bank.avpiteam.service.parsing.beneficiary.BeneficiaryDetectionServiceImpl.isNotOperationParty;
import static org.junit.jupiter.api.Assertions.*;
import org.junit.jupiter.api.Test;

class BeneficiaryGenuineCheckTest {

    @Test
    void sameNameWithYoIsNotThirdParty() {
        assertFalse(isNotOperationParty("Семёнов Игорь Васильевич",
                "Семенов Игорь Васильевич", "ООО «Внешний партнер»"));
    }

    @Test
    void receiverMatchAlsoCounts() {
        assertFalse(isNotOperationParty("Королёва Надежда", "ООО «Х»", "королева  надежда"));
    }

    @Test
    void caseAndSpacesAreIgnored() {
        assertFalse(isNotOperationParty("  КОВАЛЁВ   Александр ", "Ковалев Александр", null));
    }

    @Test
    void differentPersonIsThirdParty() {
        assertTrue(isNotOperationParty("Семенов Игнат", "Семенов Игорь", "ООО «Х»"));
    }

    @Test
    void missingPartyNamesDoNotMatch() {
        assertTrue(isNotOperationParty("Иванов Иван", null, null));
    }

    @Test
    void organizationQuotesAreIgnored() {
        // /extract-name отдаёт организацию с ёлочками или без - получатель тот же
        assertFalse(isNotOperationParty("ООО «Ромашка»", "Иванов Иван", "ООО Ромашка"));
        assertFalse(isNotOperationParty("ООО Ромашка", "ООО \"Ромашка\"", null));
    }

    @Test
    void otherOrganizationIsThirdParty() {
        assertTrue(isNotOperationParty("ООО «Бета»", "ООО «Альфа»", "Иванов Иван"));
    }

    @Test
    void initialsSpacingIsIgnored() {
        assertFalse(isNotOperationParty("Иванов И.И.", "Иванов И. И.", null));
    }
}
