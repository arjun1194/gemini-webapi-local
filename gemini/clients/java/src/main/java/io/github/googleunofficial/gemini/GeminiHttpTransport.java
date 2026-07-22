package io.github.googleunofficial.gemini;

import java.net.URI;
import java.util.Arrays;
import java.util.Map;
import java.util.function.Consumer;

/** Injectable network boundary used by the repository-owned API client. */
public interface GeminiHttpTransport {
    record Request(String method, URI uri, Map<String, String> headers, byte[] body) {
        public Request {
            headers = Map.copyOf(headers);
            body = body == null ? null : Arrays.copyOf(body, body.length);
        }

        @Override
        public byte[] body() {
            return body == null ? null : Arrays.copyOf(body, body.length);
        }
    }

    record Response(int statusCode, byte[] body) {
        public Response {
            body = Arrays.copyOf(body, body.length);
        }

        @Override
        public byte[] body() {
            return Arrays.copyOf(body, body.length);
        }
    }

    record StreamResponse(int statusCode, byte[] errorBody) {
        public StreamResponse {
            errorBody = Arrays.copyOf(errorBody, errorBody.length);
        }

        @Override
        public byte[] errorBody() {
            return Arrays.copyOf(errorBody, errorBody.length);
        }
    }

    Response send(Request request) throws GeminiTransportException, InterruptedException;

    StreamResponse stream(Request request, Consumer<String> onEvent)
            throws GeminiTransportException, InterruptedException;
}
