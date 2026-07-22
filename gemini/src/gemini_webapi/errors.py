"""Public exception hierarchy."""


class GeminiWebError(Exception):
    """Base error for the adapter."""


class ConfigurationError(GeminiWebError):
    """Configuration is missing or unsafe."""


class AuthenticationError(GeminiWebError):
    """Gemini rejected or could not bootstrap the browser session."""


class UpstreamError(GeminiWebError):
    """Gemini Web returned an HTTP or transport error."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class ProtocolError(GeminiWebError):
    """Gemini's private positional protocol no longer matched our codec."""


class ModelNotFoundError(GeminiWebError):
    """The requested local model alias is unknown."""


class PublicAPIError(GeminiWebError):
    """A safe, stable error that can cross the localhost HTTP boundary."""

    code = "invalid_request_error"
    status = 400


class UnsupportedMediaTypeError(PublicAPIError):
    code = "unsupported_media_type"
    status = 415


class FileTooLargeError(PublicAPIError):
    code = "file_too_large"
    status = 413


class FileNotFoundError(PublicAPIError):
    code = "file_not_found"
    status = 404


class FileExpiredError(PublicAPIError):
    code = "file_expired"
    status = 410


class FileNotReadyError(PublicAPIError):
    code = "file_not_ready"
    status = 409


class FileUploadFailedError(PublicAPIError):
    code = "file_upload_failed"
    status = 502


class FileUploadAuthenticationError(PublicAPIError):
    code = "session_expired"
    status = 401


class ConversationNotFoundError(PublicAPIError):
    code = "conversation_not_found"
    status = 404


class ConversationDeletedError(PublicAPIError):
    code = "conversation_deleted"
    status = 410


class ConversationExpiredError(PublicAPIError):
    code = "conversation_expired"
    status = 410


class ConversationBusyError(PublicAPIError):
    code = "conversation_busy"
    status = 409


class ConversationStateUncertainError(PublicAPIError):
    code = "conversation_state_uncertain"
    status = 409


class InvalidConversationStateError(PublicAPIError):
    code = "invalid_conversation_state"
    status = 409


class MultimodalNotSupportedError(PublicAPIError):
    code = "multimodal_not_supported"
    status = 400


class ResearchNotFoundError(PublicAPIError):
    code = "research_not_found"
    status = 404


class ResearchExpiredError(PublicAPIError):
    code = "research_expired"
    status = 410


class ResearchBusyError(PublicAPIError):
    code = "research_busy"
    status = 409


class InvalidResearchStateError(PublicAPIError):
    code = "invalid_research_state"
    status = 409


class ResearchStateUncertainError(PublicAPIError):
    code = "research_state_uncertain"
    status = 409


class ResearchNotReadyError(PublicAPIError):
    code = "research_not_ready"
    status = 409
