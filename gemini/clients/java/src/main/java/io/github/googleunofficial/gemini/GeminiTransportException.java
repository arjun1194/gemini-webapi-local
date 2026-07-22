package io.github.googleunofficial.gemini;

import java.io.IOException;

/** The local API could not be reached through the configured transport. */
public final class GeminiTransportException extends IOException {
    public GeminiTransportException(String message, Throwable cause) {
        super(message, cause);
    }
}
