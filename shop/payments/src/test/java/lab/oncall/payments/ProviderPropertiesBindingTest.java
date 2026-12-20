package lab.oncall.payments;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

/** The documented environment names must reach ProviderProperties (the bad-config release depends on it). */
@SpringBootTest(properties = {
    "PAYMENTS_PROVIDER_URL=http://elsewhere:1234",
    "PAYMENTS_PROVIDER_CONNECT_TIMEOUT_MS=7",
    "PAYMENTS_PROVIDER_READ_TIMEOUT_MS=1"
})
class ProviderPropertiesBindingTest {

    @Autowired
    private ProviderProperties props;

    @Test
    void environmentNamesBind() {
        assertThat(props.url().toString()).isEqualTo("http://elsewhere:1234");
        assertThat(props.connectTimeoutMs()).isEqualTo(7);
        assertThat(props.readTimeoutMs()).isEqualTo(1);
    }
}
