package io.github.googleunofficial.gemini;

import java.util.List;

import io.github.googleunofficial.gemini.ConversationModels.Conversation;

/** Repository-owned one-shot generation and normalized stream declarations. */
public final class GenerationModels {
    private GenerationModels() {}

    public enum MessageRole {
        SYSTEM("system"), USER("user"), ASSISTANT("assistant");

        private final String wireValue;

        MessageRole(String wireValue) {
            this.wireValue = wireValue;
        }

        public String wireValue() {
            return wireValue;
        }

        static MessageRole fromWire(String value) {
            for (MessageRole item : values()) {
                if (item.wireValue.equals(value)) return item;
            }
            throw new GeminiDecodingException("Unsupported message role: " + value);
        }
    }

    public enum NativeContentRole {
        USER("user"), MODEL("model");

        private final String wireValue;

        NativeContentRole(String wireValue) {
            this.wireValue = wireValue;
        }

        public String wireValue() {
            return wireValue;
        }

        static NativeContentRole fromWire(String value) {
            for (NativeContentRole item : values()) {
                if (item.wireValue.equals(value)) return item;
            }
            throw new GeminiDecodingException("Unsupported native content role: " + value);
        }
    }

    public record AssistantMessage(MessageRole role, String content) {}

    public record MessageChoice(
            int index,
            AssistantMessage message,
            String finishReason) {}

    public record ChatMessage(MessageRole role, String content) {}

    public record CreateChatCompletionRequest(
            List<ChatMessage> messages,
            String model,
            Boolean extendedThinking) {
        public CreateChatCompletionRequest {
            messages = List.copyOf(messages);
            model = model == null ? "gemini-3.5-flash" : model;
        }
    }

    public record WebMetadata(
            String conversationId,
            String responseId,
            boolean unofficial) {}

    public record ChatCompletion(
            String id,
            long created,
            String model,
            List<MessageChoice> choices,
            WebMetadata webMetadata) {
        public ChatCompletion {
            choices = List.copyOf(choices);
        }
    }

    public record TextPart(String text) {}

    public record NativeContent(NativeContentRole role, List<TextPart> parts) {
        public NativeContent {
            parts = List.copyOf(parts);
        }
    }

    public record GenerateContentRequest(
            List<NativeContent> contents,
            List<TextPart> systemInstruction,
            Boolean extendedThinking) {
        public GenerateContentRequest {
            contents = List.copyOf(contents);
            systemInstruction = systemInstruction == null
                    ? List.of()
                    : List.copyOf(systemInstruction);
        }
    }

    public record GenerateCandidate(
            NativeContent content,
            int index,
            String finishReason) {}

    public record GenerateContentResponse(
            List<GenerateCandidate> candidates,
            String modelVersion,
            boolean unofficial) {
        public GenerateContentResponse {
            candidates = List.copyOf(candidates);
        }
    }

    public record StreamEvent(
            String delta,
            String model,
            boolean done,
            String conversationId,
            Conversation conversation) {}
}
