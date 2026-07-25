package io.github.googleunofficial.gemini.kotlin

import java.nio.charset.StandardCharsets

internal object Wire {
    fun root(data: ByteArray): Map<String, Any?> =
        obj(Json.parse(data.toString(StandardCharsets.UTF_8)), "response")

    fun apiException(statusCode: Int, data: ByteArray): GeminiApiException = try {
        val error = obj(root(data)["error"], "error")
        GeminiApiException(statusCode, string(error, "code"), string(error, "message"))
    } catch (_: GeminiDecodingException) {
        GeminiApiException(
            statusCode,
            "http_error",
            "Local Gemini API returned HTTP $statusCode",
        )
    }

    fun health(root: Map<String, Any?>): Health = Health(
        status = string(root, "status"),
        service = string(root, "service"),
        upstream = string(root, "upstream"),
        unofficial = bool(root, "unofficial"),
        cookieSyncConfigured = bool(root, "cookie_sync_configured"),
    )

    fun capabilities(value: Any?): ModelCapabilities {
        val root = obj(value, "capabilities")
        return ModelCapabilities(
            streaming = bool(root, "streaming"),
            statefulConversation = bool(root, "stateful_conversation"),
            systemInstruction = bool(root, "system_instruction"),
            imageInput = bool(root, "image_input"),
            documentInput = bool(root, "document_input"),
            audioInput = bool(root, "audio_input"),
            extendedThinking = bool(root, "extended_thinking"),
            thinkingTiers = list(root, "thinking_tiers").map {
                enumValue<ThinkingTier>(text(it, "thinking_tiers[]"), "thinking_tier") {
                    tier -> tier.wireValue
                }
            },
            deepResearch = bool(root, "deep_research"),
            deepResearchAccountDependent = bool(root, "deep_research_account_dependent"),
            thinkingLevels = list(root, "thinking_levels").map {
                integer(it, "thinking_levels[]")
            },
        )
    }

    fun models(root: Map<String, Any?>): ModelList = ModelList(
        objectList(root, "data").map { item ->
            Model(
                id = string(item, "id"),
                created = long(item, "created"),
                ownedBy = string(item, "owned_by"),
                capabilities = capabilities(item["capabilities"]),
            )
        },
    )

    fun geminiModels(root: Map<String, Any?>): GeminiModelList = GeminiModelList(
        objectList(root, "models").map { item ->
            GeminiModel(
                name = string(item, "name"),
                displayName = string(item, "displayName"),
                description = string(item, "description"),
                supportedGenerationMethods = list(item, "supportedGenerationMethods").map {
                    text(it, "supportedGenerationMethods[]")
                },
                capabilities = capabilities(item["capabilities"]),
            )
        },
    )

    fun file(root: Map<String, Any?>): FileResource = FileResource(
        id = string(root, "id"),
        filename = string(root, "filename"),
        mimeType = string(root, "mime_type"),
        size = long(root, "size"),
        status = enumValue<FileStatus>(string(root, "status"), "status") { it.wireValue },
        createdAt = long(root, "created_at"),
        expiresAt = long(root, "expires_at"),
        reusable = bool(root, "reusable"),
        failureReason = nullableString(root, "failure_reason"),
        deleted = optionalBool(root, "deleted", false),
    )

    fun conversation(root: Map<String, Any?>): Conversation = Conversation(
        id = string(root, "id"),
        model = string(root, "model"),
        thinkingLevel = int(root, "thinking_level"),
        thinkingTier = enumValue<ThinkingTier>(
            string(root, "thinking_tier"),
            "thinking_tier",
        ) { it.wireValue },
        extendedThinking = bool(root, "extended_thinking"),
        status = enumValue<ConversationStatus>(string(root, "status"), "status") {
            it.wireValue
        },
        createdAt = long(root, "created_at"),
        updatedAt = long(root, "updated_at"),
        expiresAt = long(root, "expires_at"),
        turnCount = int(root, "turn_count"),
        attachmentIds = list(root, "attachment_ids").map {
            text(it, "attachment_ids[]")
        },
        systemInstructionPresent = bool(root, "system_instruction_present"),
        deleted = optionalBool(root, "deleted", false),
    )

    fun choice(root: Map<String, Any?>): MessageChoice {
        val message = obj(root["message"], "message")
        return MessageChoice(
            index = int(root, "index"),
            message = AssistantMessage(
                role = enumValue<MessageRole>(string(message, "role"), "role") {
                    it.wireValue
                },
                content = string(message, "content"),
            ),
            finishReason = string(root, "finish_reason"),
        )
    }

    fun conversationMessage(root: Map<String, Any?>): ConversationMessage = ConversationMessage(
        id = string(root, "id"),
        created = long(root, "created"),
        conversationId = string(root, "conversation_id"),
        model = string(root, "model"),
        choices = objectList(root, "choices").map(::choice),
        conversation = conversation(obj(root["conversation"], "conversation")),
    )

    fun research(root: Map<String, Any?>): Research {
        val plan = root["plan"]?.let { raw ->
            val item = obj(raw, "plan")
            ResearchPlan(
                title = nullableString(item, "title"),
                query = nullableString(item, "query"),
                steps = list(item, "steps").map { text(it, "steps[]") },
                eta = nullableString(item, "eta"),
                confirmPrompt = string(item, "confirm_prompt"),
                modifyPrompt = nullableString(item, "modify_prompt"),
            )
        }
        return Research(
            id = string(root, "id"),
            model = string(root, "model"),
            thinkingLevel = int(root, "thinking_level"),
            thinkingTier = enumValue<ThinkingTier>(
                string(root, "thinking_tier"),
                "thinking_tier",
            ) { it.wireValue },
            extendedThinking = bool(root, "extended_thinking"),
            status = enumValue<ResearchStatus>(string(root, "status"), "status") {
                it.wireValue
            },
            prompt = string(root, "prompt"),
            sources = list(root, "sources").map { text(it, "sources[]") },
            plan = plan,
            notes = list(root, "notes").map { text(it, "notes[]") },
            responseAvailable = bool(root, "response_available"),
            failureReason = nullableString(root, "failure_reason"),
            createdAt = long(root, "created_at"),
            updatedAt = long(root, "updated_at"),
        )
    }

    fun researchResponse(root: Map<String, Any?>): ResearchResponse {
        val response = obj(root["response"], "response")
        return ResearchResponse(
            id = string(root, "id"),
            status = enumValue<ResearchStatus>(string(root, "status"), "status") {
                it.wireValue
            },
            model = string(root, "model"),
            text = string(response, "text"),
        )
    }

    fun chatCompletion(root: Map<String, Any?>): ChatCompletion {
        val metadata = obj(root["x_gemini_web"], "x_gemini_web")
        return ChatCompletion(
            id = string(root, "id"),
            created = long(root, "created"),
            model = string(root, "model"),
            choices = objectList(root, "choices").map(::choice),
            webMetadata = WebMetadata(
                conversationId = string(metadata, "conversation_id"),
                responseId = string(metadata, "response_id"),
                unofficial = bool(metadata, "unofficial"),
            ),
        )
    }

    fun nativeContent(value: Any?): NativeContent {
        val root = obj(value, "content")
        return NativeContent(
            role = enumValue<NativeContentRole>(string(root, "role"), "role") {
                it.wireValue
            },
            parts = objectList(root, "parts").map { TextPart(string(it, "text")) },
        )
    }

    fun generateContent(root: Map<String, Any?>): GenerateContentResponse =
        GenerateContentResponse(
            candidates = objectList(root, "candidates").map { item ->
                GenerateCandidate(
                    content = nativeContent(item["content"]),
                    index = int(item, "index"),
                    finishReason = if ("finishReason" in item) {
                        nullableString(item, "finishReason")
                    } else {
                        null
                    },
                )
            },
            modelVersion = string(root, "modelVersion"),
            unofficial = optionalBool(root, "xGeminiWebUnofficial", false),
        )

    fun openAiStreamEvent(root: Map<String, Any?>): StreamEvent {
        val choices = objectList(root, "choices")
        if (choices.size != 1) {
            throw GeminiDecodingException("stream choices must contain one item")
        }
        val choice = choices.single()
        val delta = obj(choice["delta"], "delta")
        val finish = choice["finish_reason"]
        if (finish != null && finish !is String) {
            throw GeminiDecodingException("finish_reason must be a string or null")
        }
        return StreamEvent(
            delta = delta["content"]?.let { text(it, "content") } ?: "",
            model = string(root, "model"),
            done = finish == "stop",
            conversationId = root["conversation_id"]?.let { text(it, "conversation_id") },
            conversation = root["conversation"]?.let {
                conversation(obj(it, "conversation"))
            },
        )
    }

    @Suppress("UNCHECKED_CAST")
    fun obj(value: Any?, name: String): Map<String, Any?> {
        if (value !is Map<*, *> || value.keys.any { it !is String }) {
            throw GeminiDecodingException("$name must be an object")
        }
        return value as Map<String, Any?>
    }

    private fun list(root: Map<String, Any?>, key: String): List<Any?> =
        root[key] as? List<*> ?: throw GeminiDecodingException("$key must be an array")

    private fun objectList(root: Map<String, Any?>, key: String): List<Map<String, Any?>> =
        list(root, key).map { obj(it, "$key[]") }

    private fun string(root: Map<String, Any?>, key: String): String = text(root[key], key)

    private fun text(value: Any?, name: String): String =
        value as? String ?: throw GeminiDecodingException("$name must be a string")

    private fun nullableString(root: Map<String, Any?>, key: String): String? =
        root[key]?.let { text(it, key) }

    private fun int(root: Map<String, Any?>, key: String): Int = integer(root[key], key)

    private fun integer(value: Any?, name: String): Int {
        val number = value as? Long
            ?: throw GeminiDecodingException("$name must be an integer")
        if (number !in Int.MIN_VALUE..Int.MAX_VALUE) {
            throw GeminiDecodingException("$name is outside the integer range")
        }
        return number.toInt()
    }

    private fun long(root: Map<String, Any?>, key: String): Long =
        root[key] as? Long ?: throw GeminiDecodingException("$key must be an integer")

    private fun bool(root: Map<String, Any?>, key: String): Boolean =
        root[key] as? Boolean ?: throw GeminiDecodingException("$key must be a boolean")

    private fun optionalBool(root: Map<String, Any?>, key: String, fallback: Boolean): Boolean =
        if (key in root) bool(root, key) else fallback

    private inline fun <reified T : Enum<T>> enumValue(
        wireValue: String,
        name: String,
        value: (T) -> String,
    ): T = enumValues<T>().firstOrNull { value(it) == wireValue }
        ?: throw GeminiDecodingException("Unsupported $name: $wireValue")
}
