package io.github.googleunofficial.gemini.kotlin

public enum class ThinkingTier(public val wireValue: String) {
    LOW("low"),
    HIGH("high"),
    CUSTOM("custom"),
}

public enum class FileStatus(public val wireValue: String) {
    UPLOADING("uploading"),
    PROCESSING("processing"),
    READY("ready"),
    FAILED("failed"),
}

public enum class ConversationStatus(public val wireValue: String) {
    READY("ready"),
    BUSY("busy"),
    STATE_UNCERTAIN("state_uncertain"),
}

public enum class ResearchStatus(public val wireValue: String) {
    PLANNING("planning"),
    STARTING("starting"),
    QUEUED("queued"),
    RUNNING("running"),
    COMPLETED("completed"),
    FAILED("failed"),
    STATE_UNCERTAIN("state_uncertain"),
}

public enum class MessageRole(public val wireValue: String) {
    SYSTEM("system"),
    USER("user"),
    ASSISTANT("assistant"),
}

public enum class NativeContentRole(public val wireValue: String) {
    USER("user"),
    MODEL("model"),
}

public data class Health(
    public val status: String,
    public val service: String,
    public val upstream: String,
    public val unofficial: Boolean,
    public val cookieSyncConfigured: Boolean,
)

public data class ModelCapabilities(
    public val streaming: Boolean,
    public val statefulConversation: Boolean,
    public val systemInstruction: Boolean,
    public val imageInput: Boolean,
    public val documentInput: Boolean,
    public val audioInput: Boolean,
    public val extendedThinking: Boolean,
    public val thinkingTiers: List<ThinkingTier>,
    public val deepResearch: Boolean,
    public val deepResearchAccountDependent: Boolean,
    public val thinkingLevels: List<Int>,
)

public data class Model(
    public val id: String,
    public val created: Long,
    public val ownedBy: String,
    public val capabilities: ModelCapabilities,
)

public data class ModelList(public val data: List<Model>)

public data class GeminiModel(
    public val name: String,
    public val displayName: String,
    public val description: String,
    public val supportedGenerationMethods: List<String>,
    public val capabilities: ModelCapabilities,
)

public data class GeminiModelList(public val models: List<GeminiModel>)

public class UploadFile(
    data: ByteArray,
    public val filename: String,
    public val mimeType: String,
    public val reusable: Boolean = false,
) {
    private val ownedData: ByteArray = data.copyOf()

    public fun data(): ByteArray = ownedData.copyOf()
}

public data class FileResource(
    public val id: String,
    public val filename: String,
    public val mimeType: String,
    public val size: Long,
    public val status: FileStatus,
    public val createdAt: Long,
    public val expiresAt: Long,
    public val reusable: Boolean,
    public val failureReason: String?,
    public val deleted: Boolean,
)

public data class CreateConversationRequest(
    public val model: String = "gemini-web-fast",
    public val extendedThinking: Boolean? = null,
    public val systemInstruction: String? = null,
    public val attachmentIds: List<String> = emptyList(),
)

public data class Conversation(
    public val id: String,
    public val model: String,
    public val thinkingLevel: Int,
    public val thinkingTier: ThinkingTier,
    public val extendedThinking: Boolean,
    public val status: ConversationStatus,
    public val createdAt: Long,
    public val updatedAt: Long,
    public val expiresAt: Long,
    public val turnCount: Int,
    public val attachmentIds: List<String>,
    public val systemInstructionPresent: Boolean,
    public val deleted: Boolean,
)

public sealed interface ContentPart {
    public data class Text(public val text: String) : ContentPart
    public data class Image(public val fileId: String) : ContentPart
    public data class File(public val fileId: String) : ContentPart
}

public data class SendMessageRequest(
    public val content: List<ContentPart>,
    public val attachmentIds: List<String> = emptyList(),
)

public data class AssistantMessage(
    public val role: MessageRole,
    public val content: String,
)

public data class MessageChoice(
    public val index: Int,
    public val message: AssistantMessage,
    public val finishReason: String,
)

public data class ConversationMessage(
    public val id: String,
    public val created: Long,
    public val conversationId: String,
    public val model: String,
    public val choices: List<MessageChoice>,
    public val conversation: Conversation,
)

public data class ResearchPlan(
    public val title: String?,
    public val query: String?,
    public val steps: List<String>,
    public val eta: String?,
    public val confirmPrompt: String,
    public val modifyPrompt: String?,
)

public data class CreateResearchRequest(
    public val prompt: String,
    public val model: String = "gemini-web-pro",
    public val extendedThinking: Boolean = true,
    public val sources: List<String> = listOf("google_search"),
)

public data class Research(
    public val id: String,
    public val model: String,
    public val thinkingLevel: Int,
    public val thinkingTier: ThinkingTier,
    public val extendedThinking: Boolean,
    public val status: ResearchStatus,
    public val prompt: String,
    public val sources: List<String>,
    public val plan: ResearchPlan?,
    public val notes: List<String>,
    public val responseAvailable: Boolean,
    public val failureReason: String?,
    public val createdAt: Long,
    public val updatedAt: Long,
)

public data class ResearchResponse(
    public val id: String,
    public val status: ResearchStatus,
    public val model: String,
    public val text: String,
)

public data class ChatMessage(
    public val role: MessageRole,
    public val content: String,
)

public data class CreateChatCompletionRequest(
    public val messages: List<ChatMessage>,
    public val model: String = "gemini-web-fast",
    public val extendedThinking: Boolean? = null,
)

public data class WebMetadata(
    public val conversationId: String,
    public val responseId: String,
    public val unofficial: Boolean,
)

public data class ChatCompletion(
    public val id: String,
    public val created: Long,
    public val model: String,
    public val choices: List<MessageChoice>,
    public val webMetadata: WebMetadata,
)

public data class TextPart(public val text: String)

public data class NativeContent(
    public val role: NativeContentRole,
    public val parts: List<TextPart>,
)

public data class GenerateContentRequest(
    public val contents: List<NativeContent>,
    public val systemInstruction: List<TextPart> = emptyList(),
    public val extendedThinking: Boolean? = null,
)

public data class GenerateCandidate(
    public val content: NativeContent,
    public val index: Int,
    public val finishReason: String?,
)

public data class GenerateContentResponse(
    public val candidates: List<GenerateCandidate>,
    public val modelVersion: String,
    public val unofficial: Boolean,
)

public data class StreamEvent(
    public val delta: String,
    public val model: String,
    public val done: Boolean,
    public val conversationId: String? = null,
    public val conversation: Conversation? = null,
)
