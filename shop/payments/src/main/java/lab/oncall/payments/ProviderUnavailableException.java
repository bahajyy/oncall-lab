package lab.oncall.payments;

/** The provider timed out, refused the connection, or answered with a server error. */
public class ProviderUnavailableException extends RuntimeException {

    public ProviderUnavailableException(String message, Throwable cause) {
        super(message, cause);
    }
}
