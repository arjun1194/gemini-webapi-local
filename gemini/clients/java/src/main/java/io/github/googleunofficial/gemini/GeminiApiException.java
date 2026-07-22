package io.github.googleunofficial.gemini;

/** Stable HTTP error returned by Gemini Web API Local. */
public final class GeminiApiException extends RuntimeException {
    private final int statusCode;
    private final String code;

    public GeminiApiException(int statusCode, String code, String message) {
        super(message);
        this.statusCode = statusCode;
        this.code = code;
    }

    public int statusCode() {
        return statusCode;
    }

    public String code() {
        return code;
    }
}
