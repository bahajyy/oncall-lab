package lab.oncall.payments;

import java.net.URI;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/**
 * Where the payment provider is and how long to wait for it. Set from the environment:
 * PAYMENTS_PROVIDER_URL, PAYMENTS_PROVIDER_CONNECT_TIMEOUT_MS, PAYMENTS_PROVIDER_READ_TIMEOUT_MS.
 */
@ConfigurationProperties("payments.provider")
public record ProviderProperties(
        @DefaultValue("http://toxiproxy:8666") URI url,
        @DefaultValue("500") int connectTimeoutMs,
        @DefaultValue("2000") int readTimeoutMs) {
}
