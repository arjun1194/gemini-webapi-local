package io.github.googleunofficial.gemini;

import java.util.List;

import io.github.googleunofficial.gemini.CommonModels.ThinkingTier;

/** Repository-owned stateful conversation declarations. */
public final class ConversationModels {
    private ConversationModels() {}

    public enum ConversationStatus {
        READY("ready"), BUSY("busy"), STATE_UNCERTAIN("state_uncertain");

        private final String wireValue;

        ConversationStatus(String wireValue) {
            this.wireValue = wireValue;
        }

        static ConversationStatus fromWire(String value) {
            for (ConversationStatus item : values()) {
                if (item.wireValue.equals(value)) return item;
            }
            throw new GeminiDecodingException("Unsupported conversation status: " + value);
        }
    }

    public record CreateConversationRequest(
            String model,
            Boolean extendedThinking,
            String systemInstruction,
            List<String> attachmentIds) {
        public CreateConversationRequest {
            model = model == null ? "gemini-3.5-flash" : model;
            attachmentIds = attachmentIds == null ? List.of() : List.copyOf(attachmentIds);
        }
    }

    public record Conversation(
            String id,
            String model,
            int thinkingLevel,
            ThinkingTier thinkingTier,
            boolean extendedThinking,
            ConversationStatus status,
            long createdAt,
            long updatedAt,
            long expiresAt,
            int turnCount,
            List<String> attachmentIds,
            boolean systemInstructionPresent,
            boolean deleted) {
        public Conversation {
            attachmentIds = List.copyOf(attachmentIds);
        }
    }

    public sealed interface ContentPart permits InputText, InputImage, InputFile {}

    public record InputText(String text) implements ContentPart {}

    public record InputImage(String fileId) implements ContentPart {}

    public record InputFile(String fileId) implements ContentPart {}

    public record SendMessageRequest(List<ContentPart> content, List<String> attachmentIds) {
        public SendMessageRequest {
            content = List.copyOf(content);
            attachmentIds = attachmentIds == null ? List.of() : List.copyOf(attachmentIds);
        }
    }

    public record ConversationMessage(
            String id,
            long created,
            String conversationId,
            String model,
            List<GenerationModels.MessageChoice> choices,
            Conversation conversation) {
        public ConversationMessage {
            choices = List.copyOf(choices);
        }
    }
}
