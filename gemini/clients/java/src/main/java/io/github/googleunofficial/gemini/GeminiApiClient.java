package io.github.googleunofficial.gemini;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;
import java.util.function.Consumer;

import io.github.googleunofficial.gemini.CommonModels.GeminiModelList;
import io.github.googleunofficial.gemini.CommonModels.Health;
import io.github.googleunofficial.gemini.CommonModels.ModelList;
import io.github.googleunofficial.gemini.ConversationModels.ContentPart;
import io.github.googleunofficial.gemini.ConversationModels.Conversation;
import io.github.googleunofficial.gemini.ConversationModels.ConversationMessage;
import io.github.googleunofficial.gemini.ConversationModels.CreateConversationRequest;
import io.github.googleunofficial.gemini.ConversationModels.InputFile;
import io.github.googleunofficial.gemini.ConversationModels.InputImage;
import io.github.googleunofficial.gemini.ConversationModels.InputText;
import io.github.googleunofficial.gemini.ConversationModels.SendMessageRequest;
import io.github.googleunofficial.gemini.FileModels.FileResource;
import io.github.googleunofficial.gemini.FileModels.UploadFile;
import io.github.googleunofficial.gemini.GenerationModels.ChatCompletion;
import io.github.googleunofficial.gemini.GenerationModels.CreateChatCompletionRequest;
import io.github.googleunofficial.gemini.GenerationModels.GenerateContentRequest;
import io.github.googleunofficial.gemini.GenerationModels.GenerateContentResponse;
import io.github.googleunofficial.gemini.GenerationModels.NativeContent;
import io.github.googleunofficial.gemini.GenerationModels.StreamEvent;
import io.github.googleunofficial.gemini.ResearchModels.CreateResearchRequest;
import io.github.googleunofficial.gemini.ResearchModels.Research;
import io.github.googleunofficial.gemini.ResearchModels.ResearchResponse;

/** Complete blocking Java client over the stable localhost HTTP boundary. */
public final class GeminiApiClient {
    private final URI baseUri;
    private final String apiKey;
    private final GeminiHttpTransport transport;

    public GeminiApiClient() {
        this("http://127.0.0.1:8787", null, new JdkGeminiHttpTransport());
    }

    public GeminiApiClient(String baseUrl, String apiKey) {
        this(baseUrl, apiKey, new JdkGeminiHttpTransport());
    }

    public GeminiApiClient(String baseUrl, String apiKey, GeminiHttpTransport transport) {
        String normalized = Objects.requireNonNull(baseUrl).replaceAll("/+$", "");
        if (normalized.isEmpty()) throw new IllegalArgumentException("baseUrl must not be empty");
        this.baseUri = URI.create(normalized);
        this.apiKey = apiKey;
        this.transport = Objects.requireNonNull(transport);
    }

    public Health health() throws IOException, InterruptedException {
        return Wire.health(getJson("/health"));
    }

    public ModelList listModels() throws IOException, InterruptedException {
        return Wire.models(getJson("/v1/models"));
    }

    public GeminiModelList listGeminiModels() throws IOException, InterruptedException {
        return Wire.geminiModels(getJson("/v1beta/models"));
    }

    public FileResource uploadFile(UploadFile upload) throws IOException, InterruptedException {
        if (upload.filename().isEmpty() || upload.mimeType().isEmpty()) {
            throw new IllegalArgumentException("filename and mimeType must not be empty");
        }
        String boundary = "gemini-local-" + UUID.randomUUID();
        byte[] body = multipart(upload, boundary);
        return Wire.file(requestJson(
                "POST",
                "/v1/files",
                body,
                Map.of("Content-Type", "multipart/form-data; boundary=" + boundary)));
    }

    public FileResource getFile(String fileId) throws IOException, InterruptedException {
        return Wire.file(getJson("/v1/files/" + id(fileId)));
    }

    public FileResource deleteFile(String fileId) throws IOException, InterruptedException {
        return Wire.file(requestJson("DELETE", "/v1/files/" + id(fileId), null, Map.of()));
    }

    public Conversation createConversation(CreateConversationRequest request)
            throws IOException, InterruptedException {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("model", request.model());
        body.put("attachment_ids", request.attachmentIds());
        put(body, "extended_thinking", request.extendedThinking());
        put(body, "system_instruction", request.systemInstruction());
        return Wire.conversation(postJson("/v1/conversations", body, Map.of()));
    }

    public Conversation getConversation(String conversationId)
            throws IOException, InterruptedException {
        return Wire.conversation(getJson("/v1/conversations/" + id(conversationId)));
    }

    public Conversation deleteConversation(String conversationId)
            throws IOException, InterruptedException {
        return Wire.conversation(requestJson(
                "DELETE",
                "/v1/conversations/" + id(conversationId),
                null,
                Map.of()));
    }

    public ConversationMessage sendMessage(String conversationId, SendMessageRequest request)
            throws IOException, InterruptedException {
        return Wire.conversationMessage(postJson(
                "/v1/conversations/" + id(conversationId) + "/messages",
                messageBody(request, false),
                Map.of()));
    }

    public void streamMessage(
            String conversationId,
            SendMessageRequest request,
            Consumer<StreamEvent> onEvent)
            throws IOException, InterruptedException {
        openAiStream(
                "/v1/conversations/" + id(conversationId) + "/messages",
                messageBody(request, true),
                onEvent);
    }

    public Research createResearch(CreateResearchRequest request, String idempotencyKey)
            throws IOException, InterruptedException {
        if (idempotencyKey == null || idempotencyKey.isEmpty()) {
            throw new IllegalArgumentException("idempotencyKey must not be empty");
        }
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("prompt", request.prompt());
        body.put("model", request.model());
        body.put("extended_thinking", request.extendedThinking());
        body.put("sources", request.sources());
        return Wire.research(postJson(
                "/v1/research",
                body,
                Map.of("Idempotency-Key", idempotencyKey)));
    }

    public Research getResearch(String researchId) throws IOException, InterruptedException {
        return Wire.research(getJson("/v1/research/" + id(researchId)));
    }

    public ResearchResponse getResearchResponse(String researchId)
            throws IOException, InterruptedException {
        return Wire.researchResponse(getJson("/v1/research/" + id(researchId) + "/response"));
    }

    public ChatCompletion createChatCompletion(CreateChatCompletionRequest request)
            throws IOException, InterruptedException {
        return Wire.chatCompletion(postJson(
                "/v1/chat/completions",
                chatBody(request, false),
                Map.of()));
    }

    public void streamChatCompletion(
            CreateChatCompletionRequest request,
            Consumer<StreamEvent> onEvent)
            throws IOException, InterruptedException {
        openAiStream("/v1/chat/completions", chatBody(request, true), onEvent);
    }

    public GenerateContentResponse generateContent(String model, GenerateContentRequest request)
            throws IOException, InterruptedException {
        return Wire.generateContent(postJson(
                "/v1beta/models/" + id(model) + ":generateContent",
                generateBody(request),
                Map.of()));
    }

    public void streamGenerateContent(
            String model,
            GenerateContentRequest request,
            Consumer<StreamEvent> onEvent)
            throws IOException, InterruptedException {
        GeminiHttpTransport.StreamResponse response = transport.stream(
                httpRequest(
                        "POST",
                        "/v1beta/models/" + id(model) + ":streamGenerateContent",
                        jsonBytes(generateBody(request)),
                        Map.of("Content-Type", "application/json")),
                data -> {
                    GenerateContentResponse decoded = Wire.generateContent(
                            Wire.object(Json.parse(data), "stream event"));
                    String delta = decoded.candidates().stream()
                            .flatMap(candidate -> candidate.content().parts().stream())
                            .map(GenerationModels.TextPart::text)
                            .reduce("", String::concat);
                    onEvent.accept(new StreamEvent(
                            delta, decoded.modelVersion(), false, null, null));
                });
        requireSuccess(response.statusCode(), response.errorBody());
    }

    private void openAiStream(
            String path,
            Map<String, Object> body,
            Consumer<StreamEvent> onEvent)
            throws IOException, InterruptedException {
        GeminiHttpTransport.StreamResponse response = transport.stream(
                httpRequest(
                        "POST",
                        path,
                        jsonBytes(body),
                        Map.of("Content-Type", "application/json")),
                data -> {
                    if ("[DONE]".equals(data)) return;
                    Map<String, Object> root = Wire.object(Json.parse(data), "stream event");
                    if (root.containsKey("error")) {
                        throw Wire.apiException(200, data.getBytes(StandardCharsets.UTF_8));
                    }
                    onEvent.accept(Wire.openAiStreamEvent(root));
                });
        requireSuccess(response.statusCode(), response.errorBody());
    }

    private Map<String, Object> getJson(String path) throws IOException, InterruptedException {
        return requestJson("GET", path, null, Map.of());
    }

    private Map<String, Object> postJson(
            String path,
            Map<String, Object> body,
            Map<String, String> extraHeaders)
            throws IOException, InterruptedException {
        Map<String, String> headers = new LinkedHashMap<>(extraHeaders);
        headers.put("Content-Type", "application/json");
        return requestJson("POST", path, jsonBytes(body), headers);
    }

    private Map<String, Object> requestJson(
            String method,
            String path,
            byte[] body,
            Map<String, String> extraHeaders)
            throws IOException, InterruptedException {
        GeminiHttpTransport.Response response = transport.send(
                httpRequest(method, path, body, extraHeaders));
        requireSuccess(response.statusCode(), response.body());
        return Wire.root(response.body());
    }

    private GeminiHttpTransport.Request httpRequest(
            String method,
            String path,
            byte[] body,
            Map<String, String> extraHeaders) {
        Map<String, String> headers = new LinkedHashMap<>();
        headers.put("Accept", "application/json, text/event-stream");
        if (apiKey != null) headers.put("Authorization", "Bearer " + apiKey);
        headers.putAll(extraHeaders);
        return new GeminiHttpTransport.Request(
                method,
                baseUri.resolve(path),
                headers,
                body);
    }

    private void requireSuccess(int statusCode, byte[] body) {
        if (statusCode < 200 || statusCode >= 300) {
            throw Wire.apiException(statusCode, body);
        }
    }

    private byte[] jsonBytes(Map<String, Object> body) {
        return Json.stringify(body).getBytes(StandardCharsets.UTF_8);
    }

    private String id(String value) {
        if (value == null || value.isEmpty()) {
            throw new IllegalArgumentException("resource identifier must not be empty");
        }
        return URLEncoder.encode(value, StandardCharsets.UTF_8).replace("+", "%20");
    }

    private void put(Map<String, Object> body, String key, Object value) {
        if (value != null) body.put(key, value);
    }

    private Map<String, Object> messageBody(SendMessageRequest request, boolean stream) {
        List<Map<String, Object>> content = new ArrayList<>();
        for (ContentPart part : request.content()) {
            Map<String, Object> item = new LinkedHashMap<>();
            if (part instanceof InputText text) {
                item.put("type", "input_text");
                item.put("text", text.text());
            } else if (part instanceof InputImage image) {
                item.put("type", "input_image");
                item.put("file_id", image.fileId());
            } else if (part instanceof InputFile file) {
                item.put("type", "input_file");
                item.put("file_id", file.fileId());
            }
            content.add(item);
        }
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("content", content);
        body.put("attachment_ids", request.attachmentIds());
        body.put("stream", stream);
        return body;
    }

    private Map<String, Object> chatBody(
            CreateChatCompletionRequest request,
            boolean stream) {
        List<Map<String, Object>> messages = request.messages().stream()
                .map(message -> Map.<String, Object>of(
                        "role", message.role().wireValue(),
                        "content", message.content()))
                .toList();
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("model", request.model());
        body.put("messages", messages);
        body.put("stream", stream);
        put(body, "extended_thinking", request.extendedThinking());
        return body;
    }

    private Map<String, Object> generateBody(GenerateContentRequest request) {
        List<Map<String, Object>> contents = request.contents().stream()
                .map(this::nativeContent)
                .toList();
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("contents", contents);
        if (!request.systemInstruction().isEmpty()) {
            body.put("systemInstruction", Map.of(
                    "parts",
                    request.systemInstruction().stream()
                            .map(part -> Map.<String, Object>of("text", part.text()))
                            .toList()));
        }
        if (request.extendedThinking() != null) {
            body.put("generationConfig", Map.of(
                    "extendedThinking", request.extendedThinking()));
        }
        return body;
    }

    private Map<String, Object> nativeContent(NativeContent content) {
        return Map.of(
                "role", content.role().wireValue(),
                "parts", content.parts().stream()
                        .map(part -> Map.<String, Object>of("text", part.text()))
                        .toList());
    }

    private byte[] multipart(UploadFile upload, String boundary) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        write(output, "--" + boundary + "\r\n");
        write(output, "Content-Disposition: form-data; name=\"reusable\"\r\n\r\n");
        write(output, upload.reusable() ? "true\r\n" : "false\r\n");
        write(output, "--" + boundary + "\r\n");
        String filename = upload.filename().replace("\"", "");
        write(output, "Content-Disposition: form-data; name=\"file\"; filename=\""
                + filename + "\"\r\n");
        write(output, "Content-Type: " + upload.mimeType() + "\r\n\r\n");
        output.write(upload.data());
        write(output, "\r\n--" + boundary + "--\r\n");
        return output.toByteArray();
    }

    private void write(ByteArrayOutputStream output, String value) throws IOException {
        output.write(value.getBytes(StandardCharsets.UTF_8));
    }
}
