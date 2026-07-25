export const OPERATION_GROUPS = [
  {
    id: "server",
    label: "Server & discovery",
    description: "Safe read-only checks for reachability, authentication, and models.",
  },
  {
    id: "files",
    label: "File lifecycle",
    description: "Uploads one tiny text file, reads it, and deletes it.",
  },
  {
    id: "conversations",
    label: "Stateful conversation",
    description: "Creates one conversation, exercises both response modes, and deletes it.",
  },
  {
    id: "generation",
    label: "Compatibility APIs",
    description: "Checks OpenAI- and Gemini-shaped generation and streaming.",
  },
  {
    id: "research",
    label: "Deep Research",
    description: "Optional because it can use account quota and take several minutes.",
  },
];

export const OPERATIONS = [
  { id: "health", group: "server", method: "GET", path: "/health", label: "Health" },
  { id: "listModels", group: "server", method: "GET", path: "/v1/models", label: "OpenAI models" },
  { id: "listGeminiModels", group: "server", method: "GET", path: "/v1beta/models", label: "Gemini models" },
  { id: "uploadFile", group: "files", method: "POST", path: "/v1/files", label: "Upload file" },
  { id: "getFile", group: "files", method: "GET", path: "/v1/files/{file_id}", label: "Get file" },
  { id: "deleteFile", group: "files", method: "DELETE", path: "/v1/files/{file_id}", label: "Delete file" },
  { id: "createConversation", group: "conversations", method: "POST", path: "/v1/conversations", label: "Create conversation" },
  { id: "getConversation", group: "conversations", method: "GET", path: "/v1/conversations/{conversation_id}", label: "Get conversation" },
  { id: "updateConversation", group: "conversations", method: "PATCH", path: "/v1/conversations/{conversation_id}", label: "Update conversation" },
  { id: "sendMessage", group: "conversations", method: "POST", path: "/v1/conversations/{conversation_id}/messages", label: "Send message" },
  { id: "streamMessage", group: "conversations", method: "POST", path: "/v1/conversations/{conversation_id}/messages", label: "Stream message" },
  { id: "deleteConversation", group: "conversations", method: "DELETE", path: "/v1/conversations/{conversation_id}", label: "Delete conversation" },
  { id: "createChatCompletion", group: "generation", method: "POST", path: "/v1/chat/completions", label: "Chat completion" },
  { id: "streamChatCompletion", group: "generation", method: "POST", path: "/v1/chat/completions", label: "Stream chat completion" },
  { id: "generateContent", group: "generation", method: "POST", path: "/v1beta/models/{model}:generateContent", label: "Generate content" },
  { id: "streamGenerateContent", group: "generation", method: "POST", path: "/v1beta/models/{model}:streamGenerateContent", label: "Stream generated content" },
  { id: "createResearch", group: "research", method: "POST", path: "/v1/research", label: "Create research" },
  { id: "getResearch", group: "research", method: "GET", path: "/v1/research/{research_id}", label: "Poll research" },
  { id: "getResearchResponse", group: "research", method: "GET", path: "/v1/research/{research_id}/response", label: "Get research response" },
];

export const DIAGNOSTIC_PROMPT =
  "Local API diagnostic. Reply with a short confirmation that this request succeeded.";

export const RESEARCH_PROMPT =
  "Briefly research what the Gemini web application is and cite primary sources.";
