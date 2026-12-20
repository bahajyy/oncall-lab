package lab.oncall.payments;

/** Answer of POST /charges, as in contracts/openapi/payments.yaml. */
public record ChargeResponse(String status, String providerRef) {
}
