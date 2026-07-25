"""In-memory file and conversation resources with explicit lifecycle rules."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from io import BytesIO
from pathlib import Path
import secrets
import threading
import time
import zipfile

from .config import Settings
from .errors import (
    ConversationBusyError,
    ConversationDeletedError,
    ConversationExpiredError,
    ConversationNotFoundError,
    ConversationStateUncertainError,
    FileExpiredError,
    FileNotFoundError,
    FileNotReadyError,
    FileTooLargeError,
    InvalidConversationStateError,
    InvalidResearchStateError,
    ResearchBusyError,
    ResearchExpiredError,
    ResearchNotFoundError,
    ResearchStateUncertainError,
    UnsupportedMediaTypeError,
)
from .models import (
    ConversationInfo,
    ConversationState,
    ConversationStatus,
    FileResource,
    FileStatus,
    ModelSpec,
    ResearchInfo,
    ResearchPlan,
    ResearchStatus,
)
from .protocol import UpstreamAttachment


_IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}
_DOCUMENT_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
    "text/markdown",
}
_AUDIO_MIME_TYPES = {
    "audio/flac",
    "audio/wav",
}
SUPPORTED_MIME_TYPES = _IMAGE_MIME_TYPES | _DOCUMENT_MIME_TYPES | _AUDIO_MIME_TYPES


@dataclass(slots=True)
class _FileRecord:
    id: str
    filename: str
    mime_type: str
    size: int
    status: FileStatus
    created_at: int
    expires_at: int
    reusable: bool
    upstream_reference: str | None = field(default=None, repr=False)
    owner_conversation_id: str | None = None
    failure_reason: str | None = None

    def public(self) -> FileResource:
        return FileResource(
            id=self.id,
            filename=self.filename,
            mime_type=self.mime_type,
            size=self.size,
            status=self.status,
            created_at=self.created_at,
            expires_at=self.expires_at,
            reusable=self.reusable,
            failure_reason=self.failure_reason,
        )


@dataclass(slots=True)
class _ConversationRecord:
    id: str
    model: ModelSpec
    thinking_level: int
    system_instruction: str | None = field(repr=False)
    status: ConversationStatus = ConversationStatus.READY
    state: ConversationState = field(default_factory=ConversationState, repr=False)
    created_at: int = 0
    updated_at: int = 0
    turn_count: int = 0
    attachment_ids: tuple[str, ...] = ()
    initial_attachment_ids: tuple[str, ...] = field(default=(), repr=False)
    turn_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def public(self, ttl_seconds: float) -> ConversationInfo:
        return ConversationInfo(
            id=self.id,
            model=self.model.id,
            thinking_level=self.thinking_level,
            status=self.status,
            created_at=self.created_at,
            updated_at=self.updated_at,
            expires_at=int(self.updated_at + ttl_seconds),
            turn_count=self.turn_count,
            attachment_ids=self.attachment_ids,
            system_instruction_present=bool(self.system_instruction),
        )


@dataclass(frozen=True, slots=True)
class ConversationTurnContext:
    conversation_id: str
    model: ModelSpec
    thinking_level: int
    system_instruction: str | None
    state: ConversationState
    first_turn: bool
    attachments: tuple[UpstreamAttachment, ...]
    file_ids: tuple[str, ...]


@dataclass(slots=True)
class _ResearchRecord:
    id: str
    model: ModelSpec
    thinking_level: int
    prompt: str = field(repr=False)
    plan: ResearchPlan | None = None
    state: ConversationState = field(default_factory=ConversationState, repr=False)
    status: ResearchStatus = ResearchStatus.AWAITING_CONFIRMATION
    created_at: int = 0
    updated_at: int = 0
    notes: tuple[str, ...] = ()
    result_text: str | None = field(default=None, repr=False)
    failure_reason: str | None = None
    idempotency_key: str | None = field(default=None, repr=False)
    operation_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def public(self) -> ResearchInfo:
        return ResearchInfo(
            id=self.id,
            model=self.model.id,
            thinking_level=self.thinking_level,
            status=self.status,
            prompt=self.prompt,
            plan=self.plan,
            state=self.state,
            created_at=self.created_at,
            updated_at=self.updated_at,
            notes=self.notes,
            result_text=self.result_text,
            failure_reason=self.failure_reason,
        )


@dataclass(frozen=True, slots=True)
class ResearchStartContext:
    id: str
    model: ModelSpec
    thinking_level: int
    plan: ResearchPlan
    state: ConversationState


class ResourceRegistry:
    """Own resource limits, attachment ownership, ordering, expiry and tombstones."""

    def __init__(
        self,
        settings: Settings,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.settings = settings
        self._clock = clock
        self._lock = threading.RLock()
        self._files: dict[str, _FileRecord] = {}
        self._conversations: dict[str, _ConversationRecord] = {}
        self._research: dict[str, _ResearchRecord] = {}
        self._file_tombstones: dict[str, tuple[str, float]] = {}
        self._conversation_tombstones: dict[str, tuple[str, float]] = {}
        self._research_tombstones: dict[str, tuple[str, float]] = {}

    def begin_file_upload(
        self,
        *,
        filename: str,
        mime_type: str,
        size: int,
        reusable: bool,
    ) -> FileResource:
        with self._lock:
            self._purge_locked()
            if size <= 0:
                raise UnsupportedMediaTypeError("Uploaded file is empty")
            if size > self.settings.max_file_bytes:
                raise FileTooLargeError("Uploaded file exceeds the per-file limit")
            if len(self._files) >= self.settings.max_files:
                raise FileTooLargeError("The local file resource limit has been reached")
            current_bytes = sum(record.size for record in self._files.values())
            if current_bytes + size > self.settings.max_total_file_bytes:
                raise FileTooLargeError("The local total upload-size limit has been reached")
            now = int(self._clock())
            file_id = f"file_{secrets.token_hex(16)}"
            record = _FileRecord(
                id=file_id,
                filename=filename,
                mime_type=mime_type,
                size=size,
                status=FileStatus.UPLOADING,
                created_at=now,
                expires_at=int(now + self.settings.file_ttl_seconds),
                reusable=reusable,
            )
            self._files[file_id] = record
            return record.public()

    def mark_file_ready(self, file_id: str, upstream_reference: str) -> FileResource:
        with self._lock:
            record = self._file_record_locked(file_id)
            record.upstream_reference = upstream_reference
            record.status = FileStatus.READY
            record.failure_reason = None
            return record.public()

    def mark_file_processing(self, file_id: str) -> FileResource:
        with self._lock:
            record = self._file_record_locked(file_id)
            if record.status is not FileStatus.UPLOADING:
                raise FileNotReadyError("File is not awaiting upload processing")
            record.status = FileStatus.PROCESSING
            return record.public()

    def mark_file_failed(self, file_id: str) -> FileResource:
        with self._lock:
            record = self._file_record_locked(file_id)
            record.status = FileStatus.FAILED
            record.upstream_reference = None
            record.failure_reason = "Gemini Web did not accept the upload"
            return record.public()

    def get_file(self, file_id: str) -> FileResource:
        with self._lock:
            self._purge_locked()
            return self._file_record_locked(file_id).public()

    def delete_file(self, file_id: str) -> FileResource:
        with self._lock:
            self._purge_locked()
            record = self._file_record_locked(file_id)
            deleted = record.public()
            del self._files[file_id]
            self._file_tombstones[file_id] = ("deleted", self._clock() + 300)
            for conversation in self._conversations.values():
                conversation.attachment_ids = tuple(
                    current for current in conversation.attachment_ids if current != file_id
                )
                conversation.initial_attachment_ids = tuple(
                    current
                    for current in conversation.initial_attachment_ids
                    if current != file_id
                )
            return deleted

    def create_conversation(
        self,
        *,
        model: ModelSpec,
        thinking_level: int,
        system_instruction: str | None,
        attachment_ids: Iterable[str],
    ) -> ConversationInfo:
        with self._lock:
            self._purge_locked()
            if len(self._conversations) >= self.settings.max_conversations:
                raise InvalidConversationStateError(
                    "The local conversation resource limit has been reached"
                )
            if system_instruction and (
                len(system_instruction) > self.settings.max_system_instruction_chars
            ):
                raise InvalidConversationStateError(
                    "System instruction exceeds the configured character limit"
                )
            if not 0 <= thinking_level <= 4:
                raise ValueError("thinking_level must be between 0 and 4")

            conversation_id = f"conv_{secrets.token_hex(16)}"
            file_ids = self._unique_file_ids(attachment_ids)
            records = self._resolve_file_records_locked(
                [(file_id, None) for file_id in file_ids],
                conversation_id=conversation_id,
            )
            now = int(self._clock())
            conversation = _ConversationRecord(
                id=conversation_id,
                model=model,
                thinking_level=thinking_level,
                system_instruction=system_instruction,
                created_at=now,
                updated_at=now,
                attachment_ids=file_ids,
                initial_attachment_ids=file_ids,
            )
            for record in records:
                if not record.reusable:
                    record.owner_conversation_id = conversation_id
            self._conversations[conversation_id] = conversation
            return conversation.public(self.settings.conversation_ttl_seconds)

    def get_conversation(self, conversation_id: str) -> ConversationInfo:
        with self._lock:
            self._purge_locked()
            record = self._conversation_record_locked(conversation_id)
            return record.public(self.settings.conversation_ttl_seconds)

    def update_conversation_model(
        self,
        conversation_id: str,
        *,
        model: ModelSpec,
        thinking_level: int,
    ) -> ConversationInfo:
        """Atomically change the model used by future turns.

        The opaque upstream conversation state is deliberately retained. A model
        update is rejected while a turn is in flight so one request cannot be
        split across two model configurations.
        """
        with self._lock:
            self._purge_locked()
            record = self._conversation_record_locked(conversation_id)
            if record.status is ConversationStatus.STATE_UNCERTAIN:
                raise ConversationStateUncertainError(
                    "Conversation state is uncertain; delete it before continuing"
                )
            if record.turn_lock.locked():
                raise ConversationBusyError("Conversation has an in-flight generation")
            if not 0 <= thinking_level <= 4:
                raise ValueError("thinking_level must be between 0 and 4")
            record.model = model
            record.thinking_level = thinking_level
            record.updated_at = int(self._clock())
            return record.public(self.settings.conversation_ttl_seconds)

    def delete_conversation(self, conversation_id: str) -> ConversationInfo:
        with self._lock:
            self._purge_locked()
            record = self._conversation_record_locked(conversation_id)
            if record.turn_lock.locked():
                raise ConversationBusyError("Conversation has an in-flight generation")
            deleted = record.public(self.settings.conversation_ttl_seconds)
            del self._conversations[conversation_id]
            self._release_conversation_files_locked(conversation_id)
            self._conversation_tombstones[conversation_id] = (
                "deleted",
                self._clock() + 300,
            )
            return deleted

    def begin_turn(
        self,
        conversation_id: str,
        requested_files: Iterable[tuple[str, str | None]],
    ) -> ConversationTurnContext:
        with self._lock:
            self._purge_locked()
            conversation = self._conversation_record_locked(conversation_id)
            if conversation.status is ConversationStatus.STATE_UNCERTAIN:
                raise ConversationStateUncertainError(
                    "Conversation state is uncertain; delete it before continuing"
                )
            if not conversation.turn_lock.acquire(blocking=False):
                raise ConversationBusyError("Conversation has an in-flight generation")
            try:
                requested = list(requested_files)
                combined: list[tuple[str, str | None]] = []
                if conversation.turn_count == 0:
                    combined.extend(
                        (file_id, None)
                        for file_id in conversation.initial_attachment_ids
                    )
                combined.extend(requested)
                combined = self._unique_file_requests(combined)
                records = self._resolve_file_records_locked(
                    combined,
                    conversation_id=conversation_id,
                )
                for record in records:
                    if not record.reusable:
                        record.owner_conversation_id = conversation_id
                conversation.status = ConversationStatus.BUSY
                conversation.updated_at = int(self._clock())
                return ConversationTurnContext(
                    conversation_id=conversation.id,
                    model=conversation.model,
                    thinking_level=conversation.thinking_level,
                    system_instruction=conversation.system_instruction,
                    state=conversation.state,
                    first_turn=conversation.turn_count == 0,
                    attachments=tuple(
                        UpstreamAttachment(
                            reference=record.upstream_reference or "",
                            filename=record.filename,
                            mime_type=record.mime_type,
                        )
                        for record in records
                    ),
                    file_ids=tuple(record.id for record in records),
                )
            except Exception:
                conversation.turn_lock.release()
                raise

    def commit_turn(
        self,
        conversation_id: str,
        *,
        state: ConversationState,
        file_ids: Iterable[str],
    ) -> ConversationInfo:
        with self._lock:
            conversation = self._conversation_record_locked(conversation_id)
            if not (
                state.conversation_id and state.response_id and state.choice_id
            ):
                conversation.status = ConversationStatus.STATE_UNCERTAIN
                conversation.updated_at = int(self._clock())
                if conversation.turn_lock.locked():
                    conversation.turn_lock.release()
                raise InvalidConversationStateError(
                    "Gemini did not return a complete conversation state"
                )
            conversation.state = state
            conversation.turn_count += 1
            conversation.initial_attachment_ids = ()
            conversation.attachment_ids = self._unique_file_ids(
                (*conversation.attachment_ids, *tuple(file_ids))
            )
            conversation.status = ConversationStatus.READY
            conversation.updated_at = int(self._clock())
            if conversation.turn_lock.locked():
                conversation.turn_lock.release()
            return conversation.public(self.settings.conversation_ttl_seconds)

    def fail_turn(self, conversation_id: str, *, uncertain: bool) -> None:
        with self._lock:
            conversation = self._conversations.get(conversation_id)
            if conversation is None:
                return
            conversation.status = (
                ConversationStatus.STATE_UNCERTAIN
                if uncertain
                else ConversationStatus.READY
            )
            conversation.updated_at = int(self._clock())
            if conversation.turn_lock.locked():
                conversation.turn_lock.release()

    def create_research(
        self,
        *,
        model: ModelSpec,
        thinking_level: int,
        prompt: str,
        idempotency_key: str | None = None,
    ) -> ResearchInfo:
        with self._lock:
            self._purge_locked()
            if len(self._research) >= self.settings.max_conversations:
                raise InvalidResearchStateError(
                    "The local research resource limit has been reached"
                )
            now = int(self._clock())
            research_id = f"research_{secrets.token_hex(16)}"
            record = _ResearchRecord(
                id=research_id,
                model=model,
                thinking_level=thinking_level,
                prompt=prompt,
                status=ResearchStatus.PLANNING,
                created_at=now,
                updated_at=now,
                idempotency_key=idempotency_key,
            )
            self._research[research_id] = record
            return record.public()

    def commit_research_plan(
        self,
        research_id: str,
        *,
        plan: ResearchPlan,
        state: ConversationState,
    ) -> ResearchInfo:
        with self._lock:
            record = self._research_record_locked(research_id)
            if record.status is not ResearchStatus.PLANNING:
                raise InvalidResearchStateError(
                    f"Research cannot accept a plan while status is {record.status.value}"
                )
            if not (state.conversation_id and state.response_id and state.choice_id):
                raise InvalidResearchStateError(
                    "Gemini did not return complete state for the research plan"
                )
            record.plan = plan
            record.state = state
            record.status = ResearchStatus.AWAITING_CONFIRMATION
            record.updated_at = int(self._clock())
            return record.public()

    def fail_research(self, research_id: str, reason: str) -> None:
        with self._lock:
            record = self._research.get(research_id)
            if record is None or record.status is ResearchStatus.STATE_UNCERTAIN:
                return
            record.status = ResearchStatus.FAILED
            record.failure_reason = reason
            record.updated_at = int(self._clock())
            if record.operation_lock.locked():
                record.operation_lock.release()

    def find_research_by_idempotency_key(
        self, idempotency_key: str
    ) -> ResearchInfo | None:
        with self._lock:
            self._purge_locked()
            return next(
                (
                    record.public()
                    for record in self._research.values()
                    if record.idempotency_key == idempotency_key
                ),
                None,
            )

    def get_research(self, research_id: str) -> ResearchInfo:
        with self._lock:
            self._purge_locked()
            return self._research_record_locked(research_id).public()

    def begin_research_start(self, research_id: str) -> ResearchStartContext:
        with self._lock:
            self._purge_locked()
            record = self._research_record_locked(research_id)
            if record.status is ResearchStatus.STATE_UNCERTAIN:
                raise ResearchStateUncertainError(
                    "Research start state is uncertain; do not retry automatically"
                )
            if record.status is not ResearchStatus.AWAITING_CONFIRMATION:
                raise InvalidResearchStateError(
                    f"Research cannot start while status is {record.status.value}"
                )
            if record.plan is None:
                raise InvalidResearchStateError("Research plan is not available")
            if not record.operation_lock.acquire(blocking=False):
                raise ResearchBusyError("Research has an in-flight operation")
            record.status = ResearchStatus.STARTING
            record.updated_at = int(self._clock())
            return ResearchStartContext(
                id=record.id,
                model=record.model,
                thinking_level=record.thinking_level,
                plan=record.plan,
                state=record.state,
            )

    def commit_research_start(
        self,
        research_id: str,
        *,
        state: ConversationState,
        upstream_research_id: str | None = None,
    ) -> ResearchInfo:
        with self._lock:
            record = self._research_record_locked(research_id)
            if not (state.conversation_id and state.response_id and state.choice_id):
                record.status = ResearchStatus.STATE_UNCERTAIN
                record.failure_reason = "Gemini returned incomplete start state"
            else:
                record.state = state
                if (
                    upstream_research_id
                    and record.plan is not None
                    and record.plan.upstream_research_id is None
                ):
                    record.plan = replace(
                        record.plan,
                        upstream_research_id=upstream_research_id,
                    )
                record.status = ResearchStatus.QUEUED
                record.failure_reason = None
            record.updated_at = int(self._clock())
            if record.operation_lock.locked():
                record.operation_lock.release()
            return record.public()

    def fail_research_start(self, research_id: str, *, uncertain: bool) -> None:
        with self._lock:
            record = self._research.get(research_id)
            if record is None:
                return
            record.status = (
                ResearchStatus.STATE_UNCERTAIN
                if uncertain
                else ResearchStatus.AWAITING_CONFIRMATION
            )
            record.failure_reason = (
                "The upstream start outcome is unknown" if uncertain else None
            )
            record.updated_at = int(self._clock())
            if record.operation_lock.locked():
                record.operation_lock.release()

    def update_research_status(
        self,
        research_id: str,
        *,
        status: ResearchStatus,
        notes: Iterable[str] = (),
        result_text: str | None = None,
    ) -> ResearchInfo:
        with self._lock:
            record = self._research_record_locked(research_id)
            record.status = status
            record.notes = tuple(dict.fromkeys(notes))
            if result_text is not None:
                record.result_text = result_text
            record.updated_at = int(self._clock())
            return record.public()

    def _resolve_file_records_locked(
        self,
        requests: Iterable[tuple[str, str | None]],
        *,
        conversation_id: str,
    ) -> list[_FileRecord]:
        requested = list(requests)
        if len(requested) > self.settings.max_attachments_per_message:
            raise InvalidConversationStateError(
                "Attachment count exceeds the configured per-message limit"
            )
        records: list[_FileRecord] = []
        for file_id, expected_kind in requested:
            record = self._file_record_locked(file_id)
            if record.status is not FileStatus.READY or not record.upstream_reference:
                raise FileNotReadyError("Attachment is not ready")
            if (
                not record.reusable
                and record.owner_conversation_id
                and record.owner_conversation_id != conversation_id
            ):
                raise InvalidConversationStateError(
                    "Non-reusable attachment belongs to another conversation"
                )
            if expected_kind == "image" and record.mime_type not in _IMAGE_MIME_TYPES:
                raise UnsupportedMediaTypeError("Referenced file is not an image")
            if expected_kind == "file" and record.mime_type not in (
                _DOCUMENT_MIME_TYPES | _AUDIO_MIME_TYPES
            ):
                raise UnsupportedMediaTypeError("Referenced file is not a supported file")
            records.append(record)
        return records

    def _file_record_locked(self, file_id: str) -> _FileRecord:
        record = self._files.get(file_id)
        if record is not None:
            return record
        tombstone = self._file_tombstones.get(file_id)
        if tombstone and tombstone[0] == "expired":
            raise FileExpiredError("File resource has expired")
        raise FileNotFoundError("File resource was not found")

    def _conversation_record_locked(self, conversation_id: str) -> _ConversationRecord:
        record = self._conversations.get(conversation_id)
        if record is not None:
            return record
        tombstone = self._conversation_tombstones.get(conversation_id)
        if tombstone:
            if tombstone[0] == "deleted":
                raise ConversationDeletedError("Conversation has been deleted")
            if tombstone[0] == "expired":
                raise ConversationExpiredError("Conversation has expired")
        raise ConversationNotFoundError("Conversation was not found")

    def _research_record_locked(self, research_id: str) -> _ResearchRecord:
        record = self._research.get(research_id)
        if record is not None:
            return record
        tombstone = self._research_tombstones.get(research_id)
        if tombstone and tombstone[0] == "expired":
            raise ResearchExpiredError("Research resource has expired")
        raise ResearchNotFoundError("Research resource was not found")

    def _purge_locked(self) -> None:
        now = self._clock()
        for file_id, record in tuple(self._files.items()):
            if record.expires_at <= now:
                del self._files[file_id]
                self._file_tombstones[file_id] = ("expired", now + 300)
        for conversation_id, record in tuple(self._conversations.items()):
            if (
                record.status is not ConversationStatus.BUSY
                and record.updated_at + self.settings.conversation_ttl_seconds <= now
            ):
                del self._conversations[conversation_id]
                self._release_conversation_files_locked(conversation_id)
                self._conversation_tombstones[conversation_id] = (
                    "expired",
                    now + 300,
                )
        for research_id, record in tuple(self._research.items()):
            active_statuses = {
                ResearchStatus.PLANNING,
                ResearchStatus.STARTING,
                ResearchStatus.QUEUED,
                ResearchStatus.RUNNING,
            }
            # Polling refreshes updated_at. Keep unattended background jobs longer
            # than ordinary chats, but retain a hard bound on local resources.
            ttl = (
                max(self.settings.conversation_ttl_seconds, 86_400)
                if record.status in active_statuses
                else self.settings.conversation_ttl_seconds
            )
            if record.updated_at + ttl <= now:
                del self._research[research_id]
                self._research_tombstones[research_id] = ("expired", now + 300)
        self._file_tombstones = {
            key: value
            for key, value in self._file_tombstones.items()
            if value[1] > now
        }
        self._conversation_tombstones = {
            key: value
            for key, value in self._conversation_tombstones.items()
            if value[1] > now
        }
        self._research_tombstones = {
            key: value
            for key, value in self._research_tombstones.items()
            if value[1] > now
        }

    def _release_conversation_files_locked(self, conversation_id: str) -> None:
        for file_id, record in tuple(self._files.items()):
            if record.owner_conversation_id == conversation_id and not record.reusable:
                del self._files[file_id]
                self._file_tombstones[file_id] = ("deleted", self._clock() + 300)

    @staticmethod
    def _unique_file_ids(file_ids: Iterable[str]) -> tuple[str, ...]:
        return tuple(dict.fromkeys(file_ids))

    @staticmethod
    def _unique_file_requests(
        requests: Iterable[tuple[str, str | None]],
    ) -> list[tuple[str, str | None]]:
        unique: dict[str, str | None] = {}
        for file_id, kind in requests:
            previous = unique.get(file_id)
            if previous and kind and previous != kind:
                raise InvalidConversationStateError(
                    "Attachment cannot be both an image and a document"
                )
            unique[file_id] = previous or kind
        return list(unique.items())


def validate_filename(filename: str) -> str:
    if not filename or len(filename) > 255:
        raise UnsupportedMediaTypeError("Filename is missing or too long")
    if any(ord(character) < 32 or ord(character) == 127 for character in filename):
        raise UnsupportedMediaTypeError("Filename contains unsupported characters")
    if '"' in filename or "/" in filename or "\\" in filename or filename in {".", ".."}:
        raise UnsupportedMediaTypeError("Filename must not contain a path")
    return filename


def detect_media_type(
    data: bytes,
    *,
    filename: str,
    claimed_mime_type: str | None = None,
) -> str:
    """Sniff supported types from bytes; filename only distinguishes UTF-8 text."""

    normalized_claim = _normalize_mime_type(claimed_mime_type)
    detected: str | None = None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        detected = "image/jpeg"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        detected = "image/webp"
    elif b"%PDF-" in data[:1024]:
        detected = "application/pdf"
    elif _is_docx(data):
        detected = (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
    elif data.startswith(b"fLaC"):
        detected = "audio/flac"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        detected = "audio/wav"
    else:
        try:
            decoded = data.decode("utf-8")
        except UnicodeDecodeError:
            decoded = ""
        if decoded and "\x00" not in decoded:
            suffix = Path(filename).suffix.lower()
            detected = "text/markdown" if suffix in {".md", ".markdown"} else "text/plain"

    if detected not in SUPPORTED_MIME_TYPES:
        raise UnsupportedMediaTypeError("Uploaded file type is not supported")
    if normalized_claim and normalized_claim != detected:
        raise UnsupportedMediaTypeError(
            "Declared media type does not match the uploaded content"
        )
    return detected


def _normalize_mime_type(value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.split(";", 1)[0].strip().lower()
    if normalized == "application/octet-stream":
        return None
    if normalized == "image/jpg":
        return "image/jpeg"
    return normalized


def _is_docx(data: bytes) -> bool:
    if not data.startswith(b"PK"):
        return False
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            names = set(archive.namelist())
    except (zipfile.BadZipFile, OSError):
        return False
    return "[Content_Types].xml" in names and "word/document.xml" in names
