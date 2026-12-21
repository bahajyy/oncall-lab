package lab.oncall.payments;

import java.net.http.HttpClient;
import java.time.Duration;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.MediaType;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.HttpServerErrorException;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

/** Calls the external payment provider with explicit connect and read timeouts. */
@Component
public class ProviderClient {

    private final RestClient http;

    public ProviderClient(RestClient.Builder builder, ProviderProperties props) {
        // HTTP/1.1: the default HTTP/2 upgrade (h2c) on plain HTTP makes uvicorn drop the request body.
        HttpClient jdk = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofMillis(props.connectTimeoutMs()))
                .build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(jdk);
        factory.setReadTimeout(Duration.ofMillis(props.readTimeoutMs()));
        this.http = builder.baseUrl(props.url().toString()).requestFactory(factory).build();
    }

    /** Safe to repeat: the order id is the idempotency key, so the provider charges an order once. */
    public ProviderResult charge(UUID orderId, int amountCents) {
        Map<String, Object> body = Map.of("order_id", orderId.toString(), "amount_cents", amountCents, "currency", "EUR");
        try {
            return http.post()
                    .uri("/v1/charges")
                    .header("Idempotency-Key", orderId.toString())
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(body)
                    .retrieve()
                    .body(ProviderResult.class);
        } catch (ResourceAccessException | HttpServerErrorException e) {
            throw new ProviderUnavailableException("provider call failed: " + e.getMessage(), e);
        }
    }
}
