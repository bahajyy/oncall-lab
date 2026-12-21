package lab.oncall.payments;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertThrows;

import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.web.client.RestClient;

/** Real JDK HTTP client against a local stub provider. */
class ProviderClientTest {

    private HttpServer server;
    private volatile String receivedBody;
    private volatile String receivedUpgrade;
    private volatile String receivedKey;

    private ProviderClient clientFor(int status, String body, long delayMs, int readTimeoutMs) throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/v1/charges", exchange -> {
            receivedBody = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
            receivedUpgrade = exchange.getRequestHeaders().getFirst("Upgrade");
            receivedKey = exchange.getRequestHeaders().getFirst("Idempotency-Key");
            try {
                Thread.sleep(delayMs);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(status, bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
        });
        server.start();
        URI url = URI.create("http://127.0.0.1:" + server.getAddress().getPort());
        return new ProviderClient(RestClient.builder(), new ProviderProperties(url, 500, readTimeoutMs));
    }

    @AfterEach
    void stop() {
        server.stop(0);
    }

    @Test
    void approvedChargeReturnsProviderId() throws IOException {
        ProviderClient client = clientFor(200, "{\"id\":\"ch_1\",\"status\":\"approved\"}", 0, 2000);
        ProviderResult result = client.charge(UUID.randomUUID(), 500);
        assertThat(result.id()).isEqualTo("ch_1");
        assertThat(result.status()).isEqualTo("approved");
    }

    @Test
    void sendsJsonBodyOverPlainHttp1() throws IOException {
        ProviderClient client = clientFor(200, "{\"id\":\"ch_1\",\"status\":\"approved\"}", 0, 2000);
        UUID orderId = UUID.randomUUID();
        client.charge(orderId, 500);
        // An HTTP/2 upgrade header makes uvicorn drop the request body.
        assertThat(receivedUpgrade).isNull();
        assertThat(receivedBody).contains("\"order_id\":\"" + orderId + "\"").contains("\"amount_cents\":500");
    }

    @Test
    void sendsTheOrderIdAsIdempotencyKey() throws IOException {
        ProviderClient client = clientFor(200, "{\"id\":\"ch_1\",\"status\":\"approved\"}", 0, 2000);
        UUID orderId = UUID.randomUUID();
        client.charge(orderId, 500);
        assertThat(receivedKey).isEqualTo(orderId.toString());
    }

    @Test
    void slowProviderThrowsWithinReadTimeout() throws IOException {
        ProviderClient client = clientFor(200, "{\"id\":\"ch_1\",\"status\":\"approved\"}", 3000, 300);
        long start = System.nanoTime();
        assertThrows(ProviderUnavailableException.class, () -> client.charge(UUID.randomUUID(), 500));
        assertThat((System.nanoTime() - start) / 1_000_000).isLessThan(1500);
    }

    @Test
    void provider500Throws() throws IOException {
        ProviderClient client = clientFor(500, "{}", 0, 2000);
        assertThrows(ProviderUnavailableException.class, () -> client.charge(UUID.randomUUID(), 500));
    }
}
