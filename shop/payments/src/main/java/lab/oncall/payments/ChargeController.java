package lab.oncall.payments;

import jakarta.validation.Valid;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class ChargeController {

    private static final Logger log = LoggerFactory.getLogger(ChargeController.class);

    private final ProviderClient provider;

    public ChargeController(ProviderClient provider) {
        this.provider = provider;
    }

    @PostMapping("/charges")
    public ChargeResponse charge(@Valid @RequestBody ChargeRequest req) {
        ProviderResult result = provider.charge(req.orderId(), req.amountCents());
        return new ChargeResponse(result.status(), result.id());
    }

    @ExceptionHandler(ProviderUnavailableException.class)
    public ResponseEntity<Map<String, String>> providerUnavailable(ProviderUnavailableException e) {
        log.warn("charge failed: {}", e.getMessage());
        return ResponseEntity.status(HttpStatus.BAD_GATEWAY).body(Map.of("error", "provider_unavailable"));
    }
}
