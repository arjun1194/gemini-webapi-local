package io.github.googleunofficial.gemini;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import io.github.googleunofficial.gemini.CommonModels.GeminiModel;
import io.github.googleunofficial.gemini.CommonModels.GeminiModelList;
import io.github.googleunofficial.gemini.CommonModels.Health;
import io.github.googleunofficial.gemini.CommonModels.Model;
import io.github.googleunofficial.gemini.CommonModels.ModelCapabilities;
import io.github.googleunofficial.gemini.CommonModels.ModelList;
import io.github.googleunofficial.gemini.CommonModels.ThinkingTier;
import io.github.googleunofficial.gemini.ConversationModels.Conversation;
import io.github.googleunofficial.gemini.ConversationModels.ConversationMessage;
import io.github.googleunofficial.gemini.ConversationModels.ConversationStatus;
import io.github.googleunofficial.gemini.FileModels.FileResource;
import io.github.googleunofficial.gemini.FileModels.FileStatus;
import io.github.googleunofficial.gemini.GenerationModels.AssistantMessage;
import io.github.googleunofficial.gemini.GenerationModels.ChatCompletion;
import io.github.googleunofficial.gemini.GenerationModels.GenerateCandidate;
import io.github.googleunofficial.gemini.GenerationModels.GenerateContentResponse;
import io.github.googleunofficial.gemini.GenerationModels.MessageChoice;
import io.github.googleunofficial.gemini.GenerationModels.MessageRole;
import io.github.googleunofficial.gemini.GenerationModels.NativeContent;
import io.github.googleunofficial.gemini.GenerationModels.NativeContentRole;
import io.github.googleunofficial.gemini.GenerationModels.StreamEvent;
import io.github.googleunofficial.gemini.GenerationModels.TextPart;
import io.github.googleunofficial.gemini.GenerationModels.WebMetadata;
import io.github.googleunofficial.gemini.ResearchModels.Research;
import io.github.googleunofficial.gemini.ResearchModels.ResearchPlan;
import io.github.googleunofficial.gemini.ResearchModels.ResearchResponse;
import io.github.googleunofficial.gemini.ResearchModels.ResearchStatus;

/** Strict private mapping between wire JSON and repository-owned Java types. */
final class Wire {
    private Wire() {}

    static Map<String, Object> root(byte[] data) {
        return object(Json.parse(new String(data, StandardCharsets.UTF_8)), "response");
    }

    static GeminiApiException apiException(int statusCode, byte[] data) {
        try {
            Map<String, Object> error = object(root(data).get("error"), "error");
            return new GeminiApiException(
                    statusCode,
                    string(error, "code"),
                    string(error, "message"));
        } catch (GeminiDecodingException ignored) {
            return new GeminiApiException(
                    statusCode,
                    "http_error",
                    "Local Gemini API returned HTTP " + statusCode);
        }
    }

    static Health health(Map<String, Object> root) {
        return new Health(
                string(root, "status"),
                string(root, "service"),
                string(root, "upstream"),
                bool(root, "unofficial"),
                bool(root, "cookie_sync_configured"));
    }

    static ModelCapabilities capabilities(Object value) {
        Map<String, Object> root = object(value, "capabilities");
        return new ModelCapabilities(
                bool(root, "streaming"),
                bool(root, "stateful_conversation"),
                bool(root, "system_instruction"),
                bool(root, "image_input"),
                bool(root, "document_input"),
                bool(root, "audio_input"),
                bool(root, "extended_thinking"),
                list(root, "thinking_tiers").stream()
                        .map(item -> ThinkingTier.fromWire(string(item, "thinking_tiers[]")))
                        .toList(),
                bool(root, "deep_research"),
                bool(root, "deep_research_account_dependent"),
                list(root, "thinking_levels").stream()
                        .map(item -> integer(item, "thinking_levels[]"))
                        .toList());
    }

    static ModelList models(Map<String, Object> root) {
        List<Model> models = new ArrayList<>();
        for (Map<String, Object> item : objectList(root, "data")) {
            models.add(new Model(
                    string(item, "id"),
                    longInteger(item, "created"),
                    string(item, "owned_by"),
                    capabilities(item.get("capabilities"))));
        }
        return new ModelList(models);
    }

    static GeminiModelList geminiModels(Map<String, Object> root) {
        List<GeminiModel> models = new ArrayList<>();
        for (Map<String, Object> item : objectList(root, "models")) {
            models.add(new GeminiModel(
                    string(item, "name"),
                    string(item, "displayName"),
                    string(item, "description"),
                    list(item, "supportedGenerationMethods").stream()
                            .map(value -> string(value, "supportedGenerationMethods[]"))
                            .toList(),
                    capabilities(item.get("capabilities"))));
        }
        return new GeminiModelList(models);
    }

    static FileResource file(Map<String, Object> root) {
        return new FileResource(
                string(root, "id"),
                string(root, "filename"),
                string(root, "mime_type"),
                longInteger(root, "size"),
                FileStatus.fromWire(string(root, "status")),
                longInteger(root, "created_at"),
                longInteger(root, "expires_at"),
                bool(root, "reusable"),
                nullableString(root, "failure_reason"),
                optionalBool(root, "deleted", false));
    }

    static Conversation conversation(Map<String, Object> root) {
        return new Conversation(
                string(root, "id"),
                string(root, "model"),
                integer(root, "thinking_level"),
                ThinkingTier.fromWire(string(root, "thinking_tier")),
                bool(root, "extended_thinking"),
                ConversationStatus.fromWire(string(root, "status")),
                longInteger(root, "created_at"),
                longInteger(root, "updated_at"),
                longInteger(root, "expires_at"),
                integer(root, "turn_count"),
                list(root, "attachment_ids").stream()
                        .map(item -> string(item, "attachment_ids[]"))
                        .toList(),
                bool(root, "system_instruction_present"),
                optionalBool(root, "deleted", false));
    }

    static MessageChoice choice(Map<String, Object> root) {
        Map<String, Object> message = object(root.get("message"), "message");
        return new MessageChoice(
                integer(root, "index"),
                new AssistantMessage(
                        MessageRole.fromWire(string(message, "role")),
                        string(message, "content")),
                string(root, "finish_reason"));
    }

    static ConversationMessage conversationMessage(Map<String, Object> root) {
        return new ConversationMessage(
                string(root, "id"),
                longInteger(root, "created"),
                string(root, "conversation_id"),
                string(root, "model"),
                objectList(root, "choices").stream().map(Wire::choice).toList(),
                conversation(object(root.get("conversation"), "conversation")));
    }

    static Research research(Map<String, Object> root) {
        ResearchPlan plan = null;
        if (root.get("plan") != null) {
            Map<String, Object> value = object(root.get("plan"), "plan");
            plan = new ResearchPlan(
                    nullableString(value, "title"),
                    nullableString(value, "query"),
                    list(value, "steps").stream()
                            .map(item -> string(item, "steps[]"))
                            .toList(),
                    nullableString(value, "eta"),
                    string(value, "confirm_prompt"),
                    nullableString(value, "modify_prompt"));
        }
        return new Research(
                string(root, "id"),
                string(root, "model"),
                integer(root, "thinking_level"),
                ThinkingTier.fromWire(string(root, "thinking_tier")),
                bool(root, "extended_thinking"),
                ResearchStatus.fromWire(string(root, "status")),
                string(root, "prompt"),
                list(root, "sources").stream()
                        .map(item -> string(item, "sources[]"))
                        .toList(),
                plan,
                list(root, "notes").stream()
                        .map(item -> string(item, "notes[]"))
                        .toList(),
                bool(root, "response_available"),
                nullableString(root, "failure_reason"),
                longInteger(root, "created_at"),
                longInteger(root, "updated_at"));
    }

    static ResearchResponse researchResponse(Map<String, Object> root) {
        Map<String, Object> response = object(root.get("response"), "response");
        return new ResearchResponse(
                string(root, "id"),
                ResearchStatus.fromWire(string(root, "status")),
                string(root, "model"),
                string(response, "text"));
    }

    static ChatCompletion chatCompletion(Map<String, Object> root) {
        Map<String, Object> metadata = object(root.get("x_gemini_web"), "x_gemini_web");
        return new ChatCompletion(
                string(root, "id"),
                longInteger(root, "created"),
                string(root, "model"),
                objectList(root, "choices").stream().map(Wire::choice).toList(),
                new WebMetadata(
                        string(metadata, "conversation_id"),
                        string(metadata, "response_id"),
                        bool(metadata, "unofficial")));
    }

    static NativeContent nativeContent(Object value) {
        Map<String, Object> root = object(value, "content");
        return new NativeContent(
                NativeContentRole.fromWire(string(root, "role")),
                objectList(root, "parts").stream()
                        .map(part -> new TextPart(string(part, "text")))
                        .toList());
    }

    static GenerateContentResponse generateContent(Map<String, Object> root) {
        List<GenerateCandidate> candidates = new ArrayList<>();
        for (Map<String, Object> item : objectList(root, "candidates")) {
            candidates.add(new GenerateCandidate(
                    nativeContent(item.get("content")),
                    integer(item, "index"),
                    item.containsKey("finishReason")
                            ? nullableString(item, "finishReason")
                            : null));
        }
        return new GenerateContentResponse(
                candidates,
                string(root, "modelVersion"),
                optionalBool(root, "xGeminiWebUnofficial", false));
    }

    static StreamEvent openAiStreamEvent(Map<String, Object> root) {
        List<Map<String, Object>> choices = objectList(root, "choices");
        if (choices.size() != 1) {
            throw new GeminiDecodingException("stream choices must contain one item");
        }
        Map<String, Object> choice = choices.get(0);
        Map<String, Object> delta = object(choice.get("delta"), "delta");
        Object finishValue = choice.get("finish_reason");
        if (finishValue != null && !(finishValue instanceof String)) {
            throw new GeminiDecodingException("finish_reason must be a string or null");
        }
        Conversation conversation = root.get("conversation") == null
                ? null
                : conversation(object(root.get("conversation"), "conversation"));
        return new StreamEvent(
                delta.get("content") == null ? "" : string(delta, "content"),
                string(root, "model"),
                "stop".equals(finishValue),
                root.get("conversation_id") == null ? null : string(root, "conversation_id"),
                conversation);
    }

    @SuppressWarnings("unchecked")
    static Map<String, Object> object(Object value, String name) {
        if (!(value instanceof Map<?, ?> map)
                || map.keySet().stream().anyMatch(key -> !(key instanceof String))) {
            throw new GeminiDecodingException(name + " must be an object");
        }
        return (Map<String, Object>) map;
    }

    static List<Object> list(Map<String, Object> root, String key) {
        Object value = root.get(key);
        if (!(value instanceof List<?> values)) {
            throw new GeminiDecodingException(key + " must be an array");
        }
        return new ArrayList<>(values);
    }

    static List<Map<String, Object>> objectList(Map<String, Object> root, String key) {
        return list(root, key).stream().map(item -> object(item, key + "[]")).toList();
    }

    static String string(Map<String, Object> root, String key) {
        return string(root.get(key), key);
    }

    static String string(Object value, String name) {
        if (!(value instanceof String text)) {
            throw new GeminiDecodingException(name + " must be a string");
        }
        return text;
    }

    static String nullableString(Map<String, Object> root, String key) {
        return root.get(key) == null ? null : string(root, key);
    }

    static int integer(Map<String, Object> root, String key) {
        return integer(root.get(key), key);
    }

    static int integer(Object value, String name) {
        long number = integral(value, name);
        if (number < Integer.MIN_VALUE || number > Integer.MAX_VALUE) {
            throw new GeminiDecodingException(name + " is outside the integer range");
        }
        return (int) number;
    }

    static long longInteger(Map<String, Object> root, String key) {
        return integral(root.get(key), key);
    }

    private static long integral(Object value, String name) {
        if (!(value instanceof Long number)) {
            throw new GeminiDecodingException(name + " must be an integer");
        }
        return number;
    }

    static boolean bool(Map<String, Object> root, String key) {
        Object value = root.get(key);
        if (!(value instanceof Boolean bool)) {
            throw new GeminiDecodingException(key + " must be a boolean");
        }
        return bool;
    }

    static boolean optionalBool(Map<String, Object> root, String key, boolean fallback) {
        return root.containsKey(key) ? bool(root, key) : fallback;
    }
}
