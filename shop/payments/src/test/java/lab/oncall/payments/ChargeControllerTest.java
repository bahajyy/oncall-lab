package lab.oncall.payments;

import static com.atlassian.oai.validator.mockmvc.OpenApiValidationMatchers.openApi;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(ChargeController.class)
class ChargeControllerTest {

    private static final String CONTRACT = "payments.yaml";

    @Autowired
    private MockMvc mvc;

    @MockitoBean
    private ProviderClient provider;

    private static String body(int amountCents) {
        return "{\"order_id\":\"" + UUID.randomUUID() + "\",\"amount_cents\":" + amountCents + ",\"currency\":\"EUR\"}";
    }

    @Test
    void approvedChargeMatchesContract() throws Exception {
        when(provider.charge(any(), anyInt())).thenReturn(new ProviderResult("ch_1", "approved"));
        mvc.perform(post("/charges").contentType(MediaType.APPLICATION_JSON).content(body(500)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("approved"))
                .andExpect(jsonPath("$.provider_ref").value("ch_1"))
                .andExpect(openApi().isValid(CONTRACT));
    }

    @Test
    void zeroAmountIs400() throws Exception {
        mvc.perform(post("/charges").contentType(MediaType.APPLICATION_JSON).content(body(0)))
                .andExpect(status().isBadRequest());
    }

    @Test
    void providerDownIs502() throws Exception {
        when(provider.charge(any(), anyInt())).thenThrow(new ProviderUnavailableException("down", null));
        mvc.perform(post("/charges").contentType(MediaType.APPLICATION_JSON).content(body(500)))
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.error").value("provider_unavailable"))
                .andExpect(openApi().isValid(CONTRACT));
    }
}
