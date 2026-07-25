package io.github.googleunofficial.gemini;

import java.util.List;

import io.github.googleunofficial.gemini.CommonModels.ThinkingTier;

/** Repository-owned asynchronous Deep Research declarations. */
public final class ResearchModels {
    private ResearchModels() {}

    public enum ResearchStatus {
        PLANNING("planning"),
        STARTING("starting"),
        QUEUED("queued"),
        RUNNING("running"),
        COMPLETED("completed"),
        FAILED("failed"),
        STATE_UNCERTAIN("state_uncertain");

        private final String wireValue;

        ResearchStatus(String wireValue) {
            this.wireValue = wireValue;
        }

        static ResearchStatus fromWire(String value) {
            for (ResearchStatus item : values()) {
                if (item.wireValue.equals(value)) return item;
            }
            throw new GeminiDecodingException("Unsupported research status: " + value);
        }
    }

    public record ResearchPlan(
            String title,
            String query,
            List<String> steps,
            String eta,
            String confirmPrompt,
            String modifyPrompt) {
        public ResearchPlan {
            steps = List.copyOf(steps);
        }
    }

    public record CreateResearchRequest(
            String prompt,
            String model,
            boolean extendedThinking,
            List<String> sources) {
        public CreateResearchRequest {
            model = model == null ? "gemini-web-pro" : model;
            sources = sources == null ? List.of("google_search") : List.copyOf(sources);
        }
    }

    public record Research(
            String id,
            String model,
            int thinkingLevel,
            ThinkingTier thinkingTier,
            boolean extendedThinking,
            ResearchStatus status,
            String prompt,
            List<String> sources,
            ResearchPlan plan,
            List<String> notes,
            boolean responseAvailable,
            String failureReason,
            long createdAt,
            long updatedAt) {
        public Research {
            sources = List.copyOf(sources);
            notes = List.copyOf(notes);
        }
    }

    public record ResearchResponse(
            String id,
            ResearchStatus status,
            String model,
            String text) {}
}
