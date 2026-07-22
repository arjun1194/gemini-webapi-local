package io.github.googleunofficial.gemini;

/** The server response no longer matches this repository's owned contract. */
public final class GeminiDecodingException extends RuntimeException {
    public GeminiDecodingException(String message) {
        super(message);
    }

    public GeminiDecodingException(String message, Throwable cause) {
        super(message, cause);
    }
}
