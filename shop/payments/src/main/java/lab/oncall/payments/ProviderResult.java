package lab.oncall.payments;

/** The provider's answer to a charge. */
public record ProviderResult(String id, String status) {
}
