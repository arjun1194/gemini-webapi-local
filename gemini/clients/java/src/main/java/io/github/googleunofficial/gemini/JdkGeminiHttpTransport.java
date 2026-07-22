package io.github.googleunofficial.gemini;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;

/** Java 17 HTTP adapter with deliberate no-retry behavior. */
public final class JdkGeminiHttpTransport implements GeminiHttpTransport {
    private final HttpClient client;
    private final Duration timeout;

    public JdkGeminiHttpTransport() {
        this(Duration.ofSeconds(200));
    }

    public JdkGeminiHttpTransport(Duration timeout) {
        if (timeout.isZero() || timeout.isNegative()) {
            throw new IllegalArgumentException("timeout must be positive");
        }
        this.timeout = timeout;
        this.client = HttpClient.newBuilder().connectTimeout(timeout).build();
    }

    @Override
    public Response send(Request request) throws GeminiTransportException, InterruptedException {
        try {
            HttpResponse<byte[]> response = client.send(
                    httpRequest(request),
                    HttpResponse.BodyHandlers.ofByteArray());
            return new Response(response.statusCode(), response.body());
        } catch (IOException error) {
            throw new GeminiTransportException("Local Gemini API request failed", error);
        }
    }

    @Override
    public StreamResponse stream(Request request, Consumer<String> onEvent)
            throws GeminiTransportException, InterruptedException {
        try {
            HttpResponse<InputStream> response = client.send(
                    httpRequest(request),
                    HttpResponse.BodyHandlers.ofInputStream());
            try (InputStream body = response.body()) {
                if (response.statusCode() < 200 || response.statusCode() >= 300) {
                    return new StreamResponse(response.statusCode(), body.readAllBytes());
                }
                parseEvents(body, onEvent);
                return new StreamResponse(response.statusCode(), new byte[0]);
            }
        } catch (IOException error) {
            throw new GeminiTransportException("Local Gemini API stream failed", error);
        }
    }

    private HttpRequest httpRequest(Request request) {
        HttpRequest.Builder builder = HttpRequest.newBuilder(request.uri()).timeout(timeout);
        request.headers().forEach(builder::header);
        byte[] body = request.body();
        if (body == null) {
            builder.method(request.method(), HttpRequest.BodyPublishers.noBody());
        } else {
            builder.method(request.method(), HttpRequest.BodyPublishers.ofByteArray(body));
        }
        return builder.build();
    }

    private void parseEvents(InputStream stream, Consumer<String> onEvent) throws IOException {
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(stream, StandardCharsets.UTF_8))) {
            List<String> dataLines = new ArrayList<>();
            String line;
            while ((line = reader.readLine()) != null) {
                if (line.isEmpty()) {
                    emit(dataLines, onEvent);
                } else if (line.startsWith("data:")) {
                    dataLines.add(line.substring(5).stripLeading());
                }
            }
            emit(dataLines, onEvent);
        }
    }

    private void emit(List<String> dataLines, Consumer<String> onEvent) {
        if (!dataLines.isEmpty()) {
            onEvent.accept(String.join("\n", dataLines));
            dataLines.clear();
        }
    }
}
