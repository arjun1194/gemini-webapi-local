import Foundation

struct ConversationWireRequest: Encodable {
    let model: String
    let extendedThinking: Bool?
    let systemInstruction: String?
    let attachmentIds: [String]

    enum CodingKeys: String, CodingKey {
        case model
        case extendedThinking = "extended_thinking"
        case systemInstruction = "system_instruction"
        case attachmentIds = "attachment_ids"
    }
}

struct ContentPartWireRequest: Encodable {
    let type: String
    let text: String?
    let fileId: String?

    enum CodingKeys: String, CodingKey {
        case type, text
        case fileId = "file_id"
    }
}

struct MessageWireRequest: Encodable {
    let content: [ContentPartWireRequest]
    let attachmentIds: [String]
    let stream: Bool

    enum CodingKeys: String, CodingKey {
        case content, stream
        case attachmentIds = "attachment_ids"
    }
}

struct ResearchWireRequest: Encodable {
    let prompt: String
    let model: String
    let extendedThinking: Bool
    let sources: [String]

    enum CodingKeys: String, CodingKey {
        case prompt, model, sources
        case extendedThinking = "extended_thinking"
    }
}

struct ChatWireRequest: Encodable {
    let model: String
    let messages: [ChatMessage]
    let extendedThinking: Bool?
    let stream: Bool

    enum CodingKeys: String, CodingKey {
        case model, messages, stream
        case extendedThinking = "extended_thinking"
    }
}

struct GenerateWireRequest: Encodable {
    struct SystemInstruction: Encodable {
        let parts: [TextPart]
    }

    struct GenerationConfig: Encodable {
        let extendedThinking: Bool
    }

    let contents: [NativeContent]
    let systemInstruction: SystemInstruction?
    let generationConfig: GenerationConfig?
}

struct ResearchResponseWire: Decodable {
    struct Body: Decodable {
        let text: String
    }

    let id: String
    let status: ResearchStatus
    let model: String
    let response: Body
}

struct StreamChunkWire: Decodable {
    struct Choice: Decodable {
        struct Delta: Decodable {
            let content: String?
        }

        let delta: Delta
        let finishReason: String?

        enum CodingKeys: String, CodingKey {
            case delta
            case finishReason = "finish_reason"
        }
    }

    let model: String
    let choices: [Choice]
    let conversationId: String?
    let conversation: Conversation?

    enum CodingKeys: String, CodingKey {
        case model, choices, conversation
        case conversationId = "conversation_id"
    }
}
