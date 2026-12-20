package lab.oncall.payments;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import java.util.UUID;

/** Body of POST /charges, as in contracts/openapi/payments.yaml. */
public record ChargeRequest(
        @NotNull UUID orderId,
        @Min(1) int amountCents,
        @NotNull @Pattern(regexp = "EUR") String currency) {
}
