import Foundation

public enum ThinkingTier: String, Codable, Sendable {
    case low
    case high
    case custom
}

public enum FileStatus: String, Codable, Sendable {
    case uploading
    case processing
    case ready
    case failed
}

public enum ConversationStatus: String, Codable, Sendable {
    case ready
    case busy
    case stateUncertain = "state_uncertain"
}

public enum ResearchStatus: String, Codable, Sendable {
    case planning
    case starting
    case queued
    case running
    case completed
    case failed
    case stateUncertain = "state_uncertain"
}

public enum MessageRole: String, Codable, Sendable {
    case system
    case user
    case assistant
}

public enum NativeContentRole: String, Codable, Sendable {
    case user
    case model
}

public struct Health: Codable, Equatable, Sendable {
    public let status: String
    public let service: String
    public let upstream: String
    public let unofficial: Bool
    public let cookieSyncConfigured: Bool

    enum CodingKeys: String, CodingKey {
        case status, service, upstream, unofficial
        case cookieSyncConfigured = "cookie_sync_configured"
    }
}

public struct ModelCapabilities: Codable, Equatable, Sendable {
    public let streaming: Bool
    public let statefulConversation: Bool
    public let systemInstruction: Bool
    public let imageInput: Bool
    public let documentInput: Bool
    public let audioInput: Bool
    public let extendedThinking: Bool
    public let thinkingTiers: [ThinkingTier]
    public let deepResearch: Bool
    public let deepResearchAccountDependent: Bool
    public let thinkingLevels: [Int]

    enum CodingKeys: String, CodingKey {
        case streaming
        case statefulConversation = "stateful_conversation"
        case systemInstruction = "system_instruction"
        case imageInput = "image_input"
        case documentInput = "document_input"
        case audioInput = "audio_input"
        case extendedThinking = "extended_thinking"
        case thinkingTiers = "thinking_tiers"
        case deepResearch = "deep_research"
        case deepResearchAccountDependent = "deep_research_account_dependent"
        case thinkingLevels = "thinking_levels"
    }
}

public struct Model: Codable, Equatable, Sendable {
    public let id: String
    public let created: Int
    public let ownedBy: String
    public let capabilities: ModelCapabilities

    enum CodingKeys: String, CodingKey {
        case id, created, capabilities
        case ownedBy = "owned_by"
    }
}

public struct ModelList: Codable, Equatable, Sendable {
    public let data: [Model]
}

public struct GeminiModel: Codable, Equatable, Sendable {
    public let name: String
    public let displayName: String
    public let description: String
    public let supportedGenerationMethods: [String]
    public let capabilities: ModelCapabilities
}

public struct GeminiModelList: Codable, Equatable, Sendable {
    public let models: [GeminiModel]
}

public struct UploadFile: Sendable {
    public let data: Data
    public let filename: String
    public let mimeType: String
    public let reusable: Bool

    public init(data: Data, filename: String, mimeType: String, reusable: Bool = false) {
        self.data = data
        self.filename = filename
        self.mimeType = mimeType
        self.reusable = reusable
    }
}

public struct FileResource: Codable, Equatable, Sendable {
    public let id: String
    public let filename: String
    public let mimeType: String
    public let size: Int
    public let status: FileStatus
    public let createdAt: Int
    public let expiresAt: Int
    public let reusable: Bool
    public let failureReason: String?
    public let deleted: Bool

    enum CodingKeys: String, CodingKey {
        case id, filename, size, status, reusable, deleted
        case mimeType = "mime_type"
        case createdAt = "created_at"
        case expiresAt = "expires_at"
        case failureReason = "failure_reason"
    }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        id = try values.decode(String.self, forKey: .id)
        filename = try values.decode(String.self, forKey: .filename)
        mimeType = try values.decode(String.self, forKey: .mimeType)
        size = try values.decode(Int.self, forKey: .size)
        status = try values.decode(FileStatus.self, forKey: .status)
        createdAt = try values.decode(Int.self, forKey: .createdAt)
        expiresAt = try values.decode(Int.self, forKey: .expiresAt)
        reusable = try values.decode(Bool.self, forKey: .reusable)
        failureReason = try values.decodeIfPresent(String.self, forKey: .failureReason)
        deleted = try values.decodeIfPresent(Bool.self, forKey: .deleted) ?? false
    }

    public func encode(to encoder: Encoder) throws {
        var values = encoder.container(keyedBy: CodingKeys.self)
        try values.encode(id, forKey: .id)
        try values.encode(filename, forKey: .filename)
        try values.encode(mimeType, forKey: .mimeType)
        try values.encode(size, forKey: .size)
        try values.encode(status, forKey: .status)
        try values.encode(createdAt, forKey: .createdAt)
        try values.encode(expiresAt, forKey: .expiresAt)
        try values.encode(reusable, forKey: .reusable)
        try values.encodeIfPresent(failureReason, forKey: .failureReason)
        try values.encode(deleted, forKey: .deleted)
    }
}

public struct CreateConversationRequest: Sendable {
    public let model: String
    public let extendedThinking: Bool?
    public let systemInstruction: String?
    public let attachmentIds: [String]

    public init(
        model: String = "gemini-web-fast",
        extendedThinking: Bool? = nil,
        systemInstruction: String? = nil,
        attachmentIds: [String] = []
    ) {
        self.model = model
        self.extendedThinking = extendedThinking
        self.systemInstruction = systemInstruction
        self.attachmentIds = attachmentIds
    }
}

public struct Conversation: Codable, Equatable, Sendable {
    public let id: String
    public let model: String
    public let thinkingLevel: Int
    public let thinkingTier: ThinkingTier
    public let extendedThinking: Bool
    public let status: ConversationStatus
    public let createdAt: Int
    public let updatedAt: Int
    public let expiresAt: Int
    public let turnCount: Int
    public let attachmentIds: [String]
    public let systemInstructionPresent: Bool
    public let deleted: Bool

    enum CodingKeys: String, CodingKey {
        case id, model, status, deleted
        case thinkingLevel = "thinking_level"
        case thinkingTier = "thinking_tier"
        case extendedThinking = "extended_thinking"
        case createdAt = "created_at"
        case updatedAt = "updated_at"
        case expiresAt = "expires_at"
        case turnCount = "turn_count"
        case attachmentIds = "attachment_ids"
        case systemInstructionPresent = "system_instruction_present"
    }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        id = try values.decode(String.self, forKey: .id)
        model = try values.decode(String.self, forKey: .model)
        thinkingLevel = try values.decode(Int.self, forKey: .thinkingLevel)
        thinkingTier = try values.decode(ThinkingTier.self, forKey: .thinkingTier)
        extendedThinking = try values.decode(Bool.self, forKey: .extendedThinking)
        status = try values.decode(ConversationStatus.self, forKey: .status)
        createdAt = try values.decode(Int.self, forKey: .createdAt)
        updatedAt = try values.decode(Int.self, forKey: .updatedAt)
        expiresAt = try values.decode(Int.self, forKey: .expiresAt)
        turnCount = try values.decode(Int.self, forKey: .turnCount)
        attachmentIds = try values.decode([String].self, forKey: .attachmentIds)
        systemInstructionPresent = try values.decode(Bool.self, forKey: .systemInstructionPresent)
        deleted = try values.decodeIfPresent(Bool.self, forKey: .deleted) ?? false
    }

    public func encode(to encoder: Encoder) throws {
        var values = encoder.container(keyedBy: CodingKeys.self)
        try values.encode(id, forKey: .id)
        try values.encode(model, forKey: .model)
        try values.encode(thinkingLevel, forKey: .thinkingLevel)
        try values.encode(thinkingTier, forKey: .thinkingTier)
        try values.encode(extendedThinking, forKey: .extendedThinking)
        try values.encode(status, forKey: .status)
        try values.encode(createdAt, forKey: .createdAt)
        try values.encode(updatedAt, forKey: .updatedAt)
        try values.encode(expiresAt, forKey: .expiresAt)
        try values.encode(turnCount, forKey: .turnCount)
        try values.encode(attachmentIds, forKey: .attachmentIds)
        try values.encode(systemInstructionPresent, forKey: .systemInstructionPresent)
        try values.encode(deleted, forKey: .deleted)
    }
}

public enum ContentPart: Equatable, Sendable {
    case text(String)
    case image(fileId: String)
    case file(fileId: String)
}

public struct SendMessageRequest: Sendable {
    public let content: [ContentPart]
    public let attachmentIds: [String]

    public init(content: [ContentPart], attachmentIds: [String] = []) {
        self.content = content
        self.attachmentIds = attachmentIds
    }
}

public struct AssistantMessage: Codable, Equatable, Sendable {
    public let role: MessageRole
    public let content: String
}

public struct MessageChoice: Codable, Equatable, Sendable {
    public let index: Int
    public let message: AssistantMessage
    public let finishReason: String

    enum CodingKeys: String, CodingKey {
        case index, message
        case finishReason = "finish_reason"
    }
}

public struct ConversationMessage: Codable, Equatable, Sendable {
    public let id: String
    public let created: Int
    public let conversationId: String
    public let model: String
    public let choices: [MessageChoice]
    public let conversation: Conversation

    enum CodingKeys: String, CodingKey {
        case id, created, model, choices, conversation
        case conversationId = "conversation_id"
    }
}

public struct ResearchPlan: Codable, Equatable, Sendable {
    public let title: String?
    public let query: String?
    public let steps: [String]
    public let eta: String?
    public let confirmPrompt: String
    public let modifyPrompt: String?

    enum CodingKeys: String, CodingKey {
        case title, query, steps, eta
        case confirmPrompt = "confirm_prompt"
        case modifyPrompt = "modify_prompt"
    }
}

public struct CreateResearchRequest: Sendable {
    public let prompt: String
    public let model: String
    public let extendedThinking: Bool
    public let sources: [String]

    public init(
        prompt: String,
        model: String = "gemini-web-pro",
        extendedThinking: Bool = true,
        sources: [String] = ["google_search"]
    ) {
        self.prompt = prompt
        self.model = model
        self.extendedThinking = extendedThinking
        self.sources = sources
    }
}

public struct Research: Codable, Equatable, Sendable {
    public let id: String
    public let model: String
    public let thinkingLevel: Int
    public let thinkingTier: ThinkingTier
    public let extendedThinking: Bool
    public let status: ResearchStatus
    public let prompt: String
    public let sources: [String]
    public let plan: ResearchPlan?
    public let notes: [String]
    public let responseAvailable: Bool
    public let failureReason: String?
    public let createdAt: Int
    public let updatedAt: Int

    enum CodingKeys: String, CodingKey {
        case id, model, status, prompt, sources, plan, notes
        case thinkingLevel = "thinking_level"
        case thinkingTier = "thinking_tier"
        case extendedThinking = "extended_thinking"
        case responseAvailable = "response_available"
        case failureReason = "failure_reason"
        case createdAt = "created_at"
        case updatedAt = "updated_at"
    }
}

public struct ResearchResponse: Equatable, Sendable {
    public let id: String
    public let status: ResearchStatus
    public let model: String
    public let text: String
}

public struct ChatMessage: Codable, Equatable, Sendable {
    public let role: MessageRole
    public let content: String

    public init(role: MessageRole, content: String) {
        self.role = role
        self.content = content
    }
}

public struct CreateChatCompletionRequest: Sendable {
    public let messages: [ChatMessage]
    public let model: String
    public let extendedThinking: Bool?

    public init(
        messages: [ChatMessage],
        model: String = "gemini-web-fast",
        extendedThinking: Bool? = nil
    ) {
        self.messages = messages
        self.model = model
        self.extendedThinking = extendedThinking
    }
}

public struct WebMetadata: Codable, Equatable, Sendable {
    public let conversationId: String
    public let responseId: String
    public let unofficial: Bool

    enum CodingKeys: String, CodingKey {
        case unofficial
        case conversationId = "conversation_id"
        case responseId = "response_id"
    }
}

public struct ChatCompletion: Codable, Equatable, Sendable {
    public let id: String
    public let created: Int
    public let model: String
    public let choices: [MessageChoice]
    public let webMetadata: WebMetadata

    enum CodingKeys: String, CodingKey {
        case id, created, model, choices
        case webMetadata = "x_gemini_web"
    }
}

public struct TextPart: Codable, Equatable, Sendable {
    public let text: String

    public init(text: String) {
        self.text = text
    }
}

public struct NativeContent: Codable, Equatable, Sendable {
    public let role: NativeContentRole
    public let parts: [TextPart]

    public init(role: NativeContentRole, parts: [TextPart]) {
        self.role = role
        self.parts = parts
    }
}

public struct GenerateContentRequest: Sendable {
    public let contents: [NativeContent]
    public let systemInstruction: [TextPart]
    public let extendedThinking: Bool?

    public init(
        contents: [NativeContent],
        systemInstruction: [TextPart] = [],
        extendedThinking: Bool? = nil
    ) {
        self.contents = contents
        self.systemInstruction = systemInstruction
        self.extendedThinking = extendedThinking
    }
}

public struct GenerateCandidate: Codable, Equatable, Sendable {
    public let content: NativeContent
    public let index: Int
    public let finishReason: String?
}

public struct GenerateContentResponse: Codable, Equatable, Sendable {
    public let candidates: [GenerateCandidate]
    public let modelVersion: String
    public let unofficial: Bool

    enum CodingKeys: String, CodingKey {
        case candidates, modelVersion
        case unofficial = "xGeminiWebUnofficial"
    }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        candidates = try values.decode([GenerateCandidate].self, forKey: .candidates)
        modelVersion = try values.decode(String.self, forKey: .modelVersion)
        unofficial = try values.decodeIfPresent(Bool.self, forKey: .unofficial) ?? false
    }

    public func encode(to encoder: Encoder) throws {
        var values = encoder.container(keyedBy: CodingKeys.self)
        try values.encode(candidates, forKey: .candidates)
        try values.encode(modelVersion, forKey: .modelVersion)
        try values.encode(unofficial, forKey: .unofficial)
    }
}

public struct StreamEvent: Equatable, Sendable {
    public let delta: String
    public let model: String
    public let done: Bool
    public let conversationId: String?
    public let conversation: Conversation?

    public init(
        delta: String,
        model: String,
        done: Bool,
        conversationId: String? = nil,
        conversation: Conversation? = nil
    ) {
        self.delta = delta
        self.model = model
        self.done = done
        self.conversationId = conversationId
        self.conversation = conversation
    }
}
