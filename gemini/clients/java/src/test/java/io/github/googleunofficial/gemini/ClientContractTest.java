package io.github.googleunofficial.gemini;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;

import io.github.googleunofficial.gemini.GenerationModels.ChatMessage;
import io.github.googleunofficial.gemini.GenerationModels.CreateChatCompletionRequest;
import io.github.googleunofficial.gemini.GenerationModels.MessageRole;
import io.github.googleunofficial.gemini.GenerationModels.StreamEvent;

public final class ClientContractTest {
    private static final String CAPABILITIES = """
            {"streaming":true,"stateful_conversation":true,"system_instruction":true,
            "image_input":true,"document_input":true,"audio_input":true,"extended_thinking":true,
            "thinking_tiers":["low","high"],"deep_research":false,
            "deep_research_account_dependent":true,"thinking_levels":[0,1,2,3,4]}
            """.replace("\n", "");

    public static void main(String[] args) throws Exception {
        modelDiscoveryUsesOwnedTypes();
        streamingProjectsOwnedEvents();
        errorsAreTyped();
    }

    private static void modelDiscoveryUsesOwnedTypes() throws Exception {
        FakeTransport transport = new FakeTransport();
        transport.response = response(200, """
                {"object":"list","data":[{"id":"gemini-3.5-flash","object":"model",
                "created":0,"owned_by":"gemini-web-unofficial","capabilities":%s}]}
                """.formatted(CAPABILITIES));
        GeminiApiClient client = new GeminiApiClient("http://127.0.0.1:8787", "secret", transport);

        CommonModels.ModelList models = client.listModels();

        assert models.data().get(0).id().equals("gemini-3.5-flash");
        assert models.data().get(0).capabilities().audioInput();
        assert models.data().get(0).capabilities().thinkingLevels().equals(List.of(0, 1, 2, 3, 4));
        assert transport.requests.get(0).headers().get("Authorization").equals("Bearer secret");
    }

    private static void streamingProjectsOwnedEvents() throws Exception {
        FakeTransport transport = new FakeTransport();
        transport.events = List.of(
                """
                {"id":"chatcmpl-1","object":"chat.completion.chunk","created":1,
                "model":"gemini-3.5-flash","choices":[{"index":0,
                "delta":{"content":"Hi"},"finish_reason":null}]}
                """.replace("\n", ""),
                """
                {"id":"chatcmpl-1","object":"chat.completion.chunk","created":1,
                "model":"gemini-3.5-flash","choices":[{"index":0,
                "delta":{},"finish_reason":"stop"}]}
                """.replace("\n", ""),
                "[DONE]");
        GeminiApiClient client = new GeminiApiClient("http://127.0.0.1:8787", null, transport);
        List<StreamEvent> received = new ArrayList<>();

        client.streamChatCompletion(
                new CreateChatCompletionRequest(
                        List.of(new ChatMessage(MessageRole.USER, "Hello")),
                        null,
                        null),
                received::add);

        assert received.get(0).delta().equals("Hi");
        assert received.get(1).done();
    }

    private static void errorsAreTyped() throws Exception {
        FakeTransport transport = new FakeTransport();
        transport.response = response(404, """
                {"error":{"message":"Unknown conversation","type":"conversation_not_found",
                "code":"conversation_not_found"}}
                """.replace("\n", ""));
        GeminiApiClient client = new GeminiApiClient("http://127.0.0.1:8787", null, transport);
        try {
            client.getConversation("missing");
            throw new AssertionError("Expected GeminiApiException");
        } catch (GeminiApiException error) {
            assert error.statusCode() == 404;
            assert error.code().equals("conversation_not_found");
        }
    }

    private static GeminiHttpTransport.Response response(int status, String body) {
        return new GeminiHttpTransport.Response(status, body.getBytes(StandardCharsets.UTF_8));
    }

    private static final class FakeTransport implements GeminiHttpTransport {
        private Response response = response(200, "{}");
        private StreamResponse streamResponse = new StreamResponse(200, new byte[0]);
        private List<String> events = List.of();
        private final List<Request> requests = new ArrayList<>();

        @Override
        public Response send(Request request) {
            requests.add(request);
            return response;
        }

        @Override
        public StreamResponse stream(Request request, Consumer<String> onEvent) {
            requests.add(request);
            events.forEach(onEvent);
            return streamResponse;
        }
    }
}
