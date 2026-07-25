package io.github.googleunofficial.gemini;

import java.util.List;

/** Repository-owned health and model-discovery declarations. */
public final class CommonModels {
    private CommonModels() {}

    public enum ThinkingTier {
        LOW("low"), HIGH("high"), CUSTOM("custom");

        private final String wireValue;

        ThinkingTier(String wireValue) {
            this.wireValue = wireValue;
        }

        public String wireValue() {
            return wireValue;
        }

        static ThinkingTier fromWire(String value) {
            for (ThinkingTier item : values()) {
                if (item.wireValue.equals(value)) return item;
            }
            throw new GeminiDecodingException("Unsupported thinking tier: " + value);
        }
    }

    public record Health(
            String status,
            String service,
            String upstream,
            boolean unofficial,
            boolean cookieSyncConfigured) {}

    public record ModelCapabilities(
            boolean streaming,
            boolean statefulConversation,
            boolean systemInstruction,
            boolean imageInput,
            boolean documentInput,
            boolean audioInput,
            boolean extendedThinking,
            List<ThinkingTier> thinkingTiers,
            boolean deepResearch,
            boolean deepResearchAccountDependent,
            List<Integer> thinkingLevels) {
        public ModelCapabilities {
            thinkingTiers = List.copyOf(thinkingTiers);
            thinkingLevels = List.copyOf(thinkingLevels);
        }
    }

    public record Model(
            String id,
            long created,
            String ownedBy,
            ModelCapabilities capabilities) {}

    public record ModelList(List<Model> data) {
        public ModelList {
            data = List.copyOf(data);
        }
    }

    public record GeminiModel(
            String name,
            String displayName,
            String description,
            List<String> supportedGenerationMethods,
            ModelCapabilities capabilities) {
        public GeminiModel {
            supportedGenerationMethods = List.copyOf(supportedGenerationMethods);
        }
    }

    public record GeminiModelList(List<GeminiModel> models) {
        public GeminiModelList {
            models = List.copyOf(models);
        }
    }
}
