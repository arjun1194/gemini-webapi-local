"""Typed SDK and stateful use cases over the private Gemini Web transport."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
import json
from pathlib import Path
import threading

from .config import Settings
from .errors import (
    AuthenticationError,
    FileUploadAuthenticationError,
    FileUploadFailedError,
    FileTooLargeError,
    ProtocolError,
    ResearchNotReadyError,
    UpstreamError,
)
from .models import (
    ContentPart,
    ConversationInfo,
    ConversationState,
    FileResource,
    GeminiResponse,
    InputFile,
    InputImage,
    InputText,
    DiscoveredModel,
    ModelCatalog,
    ModelSpec,
    ParsedSnapshot,
    ResearchInfo,
    ResearchStatus,
    StreamEvent,
    DEFAULT_MODEL,
    DEFAULT_RESEARCH_MODEL,
    resolve_model,
    resolve_research_model,
    resolve_thinking_level,
)
from .protocol import (
    BatchRPC,
    IncrementalTextProjector,
    UpstreamAttachment,
    iter_rpc_payloads,
    iter_snapshots,
)
from .research import (
    BARD_ACTIVITY_RPC,
    DEEP_RESEARCH_BOOTSTRAP_RPC,
    DEEP_RESEARCH_STATUS_RPC,
    READ_CHAT_RPC,
    extract_latest_chat_text,
    extract_research_status,
)
from .resources import (
    ConversationTurnContext,
    ResourceRegistry,
    detect_media_type,
    validate_filename,
)
from .transport import GeminiWebTransport


class GeminiClient:
    """Thread-safe public client with conservative upstream concurrency."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: GeminiWebTransport | None = None,
        resources: ResourceRegistry | None = None,
        model_catalog: ModelCatalog | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.transport = transport or GeminiWebTransport(self.settings)
        self.resources = resources or ResourceRegistry(self.settings)
        self.model_catalog = model_catalog or ModelCatalog()
        self._capacity = threading.BoundedSemaphore(self.settings.max_concurrency)
        self._research_registration_lock = threading.Lock()

    def generate(
        self,
        prompt: str,
        *,
        model: str = DEFAULT_MODEL,
        state: ConversationState | None = None,
        extended_thinking: bool | None = None,
        thinking_level: int | None = None,
    ) -> GeminiResponse:
        spec, model_level = resolve_model(model, self.model_catalog)
        resolved_level = resolve_thinking_level(
            model_level,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
        )
        return self._generate_turn(
            prompt,
            spec=spec,
            thinking_level=resolved_level,
            state=state,
            attachments=(),
        )

    def stream(
        self,
        prompt: str,
        *,
        model: str = DEFAULT_MODEL,
        state: ConversationState | None = None,
        holdback: int = 32,
        extended_thinking: bool | None = None,
        thinking_level: int | None = None,
    ) -> Iterator[StreamEvent]:
        spec, model_level = resolve_model(model, self.model_catalog)
        resolved_level = resolve_thinking_level(
            model_level,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
        )
        return self._stream_turn(
            prompt,
            spec=spec,
            thinking_level=resolved_level,
            state=state,
            attachments=(),
            holdback=holdback,
        )

    def upload_file(
        self,
        source: str | Path | bytes,
        *,
        filename: str | None = None,
        mime_type: str | None = None,
        reusable: bool = False,
    ) -> FileResource:
        data, resolved_filename = _read_upload_source(
            source,
            filename=filename,
            max_bytes=self.settings.max_file_bytes,
        )
        resolved_filename = validate_filename(resolved_filename)
        detected_mime_type = detect_media_type(
            data,
            filename=resolved_filename,
            claimed_mime_type=mime_type,
        )
        pending = self.resources.begin_file_upload(
            filename=resolved_filename,
            mime_type=detected_mime_type,
            size=len(data),
            reusable=reusable,
        )
        try:
            self.resources.mark_file_processing(pending.id)
            with self._capacity:
                reference = self.transport.upload_file(
                    data,
                    filename=resolved_filename,
                    mime_type=detected_mime_type,
                )
        except AuthenticationError as exc:
            self.resources.mark_file_failed(pending.id)
            raise FileUploadAuthenticationError(
                "The Gemini session expired. Open or refresh Gemini in Chrome, then try the upload again."
            ) from exc
        except Exception as exc:
            self.resources.mark_file_failed(pending.id)
            raise FileUploadFailedError(
                "Gemini Web did not accept the file upload"
            ) from exc
        return self.resources.mark_file_ready(pending.id, reference)

    def get_file(self, file_id: str) -> FileResource:
        return self.resources.get_file(file_id)

    def delete_file(self, file_id: str) -> FileResource:
        return self.resources.delete_file(file_id)

    def conversation(
        self,
        *,
        model: str = DEFAULT_MODEL,
        extended_thinking: bool | None = None,
        thinking_level: int | None = None,
        system_instruction: str | None = None,
        attachment_ids: Iterable[str] = (),
    ) -> "GeminiConversation":
        return self.create_conversation(
            model=model,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
            system_instruction=system_instruction,
            attachment_ids=attachment_ids,
        )

    def create_conversation(
        self,
        *,
        model: str = DEFAULT_MODEL,
        extended_thinking: bool | None = None,
        thinking_level: int | None = None,
        system_instruction: str | None = None,
        attachment_ids: Iterable[str] = (),
    ) -> "GeminiConversation":
        spec, model_thinking_level = resolve_model(model, self.model_catalog)
        resolved_thinking_level = resolve_thinking_level(
            model_thinking_level,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
        )
        instruction = system_instruction.strip() if system_instruction else None
        info = self.resources.create_conversation(
            model=spec,
            thinking_level=resolved_thinking_level,
            system_instruction=instruction,
            attachment_ids=attachment_ids,
        )
        return GeminiConversation(self, info.id)

    def get_conversation(self, conversation_id: str) -> ConversationInfo:
        return self.resources.get_conversation(conversation_id)

    def update_conversation_model(
        self,
        conversation_id: str,
        *,
        model: str,
        extended_thinking: bool | None = None,
        thinking_level: int | None = None,
    ) -> ConversationInfo:
        spec, model_thinking_level = resolve_model(model, self.model_catalog)
        resolved_thinking_level = resolve_thinking_level(
            model_thinking_level,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
        )
        return self.resources.update_conversation_model(
            conversation_id,
            model=spec,
            thinking_level=resolved_thinking_level,
        )

    def delete_conversation(self, conversation_id: str) -> ConversationInfo:
        return self.resources.delete_conversation(conversation_id)

    def _request_research_plan(
        self,
        prompt: str,
        *,
        model: str = DEFAULT_RESEARCH_MODEL,
        extended_thinking: bool | None = None,
        thinking_level: int | None = None,
    ) -> ParsedSnapshot:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")
        spec, resolved_level = resolve_research_model(
            model,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
            catalog=self.model_catalog,
        )
        # Mirrors the web client's best-effort activity/preflight calls. The
        # generation request remains the authoritative entitlement check.
        try:
            self._batch_payloads(
                BatchRPC(BARD_ACTIVITY_RPC, '[[["bard_activity_enabled"]]]')
            )
        except UpstreamError:
            pass
        # Mirrors the web client's feature bootstrap. The generation request
        # remains the authoritative entitlement check for the signed-in account.
        self._batch_payloads(
            BatchRPC(
                DEEP_RESEARCH_BOOTSTRAP_RPC,
                json.dumps(
                    [
                        self.settings.language,
                        None,
                        None,
                        None,
                        4,
                        None,
                        None,
                        [2, 4, 7, 15],
                        None,
                        [[5]],
                    ],
                    separators=(",", ":"),
                ),
            )
        )
        snapshot = self._generate_snapshot(
            prompt,
            spec=spec,
            thinking_level=resolved_level,
            state=None,
            attachments=(),
            deep_research=True,
        )
        if snapshot.research_plan is None:
            raise ProtocolError(
                "Gemini returned no Deep Research plan; the private schema may have changed"
            )
        return snapshot

    def _start_research_once(
        self, research_id: str, *, confirm_prompt: str | None = None
    ) -> ResearchInfo:
        context = self.resources.begin_research_start(research_id)
        prompt = confirm_prompt or context.plan.confirm_prompt or "Start research"
        if not isinstance(prompt, str) or not prompt.strip():
            self.resources.fail_research_start(research_id, uncertain=False)
            raise ValueError("confirm_prompt must be a non-empty string")
        try:
            snapshot = self._generate_snapshot(
                prompt,
                spec=context.model,
                thinking_level=context.thinking_level,
                state=context.state,
                attachments=(),
                deep_research=True,
            )
        except AuthenticationError:
            self.resources.fail_research_start(research_id, uncertain=False)
            raise
        except Exception:
            # Starting is non-idempotent: a dropped response may still have
            # launched the upstream job, so automatic retry is unsafe.
            self.resources.fail_research_start(research_id, uncertain=True)
            raise
        return self.resources.commit_research_start(
            research_id,
            state=snapshot.state,
            upstream_research_id=snapshot.upstream_research_id,
        )

    def register_research(
        self,
        prompt: str,
        *,
        model: str = DEFAULT_RESEARCH_MODEL,
        extended_thinking: bool | None = None,
        thinking_level: int | None = None,
        idempotency_key: str,
    ) -> ResearchInfo:
        """Create the plan and start it once under a caller-owned retry key."""

        if not isinstance(idempotency_key, str) or not idempotency_key:
            raise ValueError("idempotency_key must be a non-empty string")
        spec, resolved_level = resolve_research_model(
            model,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
            catalog=self.model_catalog,
        )
        # One lock covers lookup through commit so concurrent requests using the
        # same key cannot both cross the non-idempotent upstream boundary.
        with self._research_registration_lock:
            existing = self.resources.find_research_by_idempotency_key(
                idempotency_key
            )
            if existing is not None:
                if (
                    existing.prompt != prompt
                    or existing.model != spec.id
                    or existing.thinking_level != resolved_level
                ):
                    raise ValueError(
                        "idempotency_key is already associated with different research inputs"
                    )
                return existing
            created = self.resources.create_research(
                model=spec,
                thinking_level=resolved_level,
                prompt=prompt,
                idempotency_key=idempotency_key,
            )
            worker = threading.Thread(
                target=self._complete_research_registration,
                kwargs={
                    "research_id": created.id,
                    "prompt": prompt,
                    "model": model,
                    "extended_thinking": extended_thinking,
                    "thinking_level": thinking_level,
                },
                name=f"gemini-research-{created.id[-8:]}",
                daemon=True,
            )
            worker.start()
            return created

    def _complete_research_registration(
        self,
        *,
        research_id: str,
        prompt: str,
        model: str,
        extended_thinking: bool | None,
        thinking_level: int | None,
    ) -> None:
        try:
            snapshot = self._request_research_plan(
                prompt,
                model=model,
                extended_thinking=extended_thinking,
                thinking_level=thinking_level,
            )
            assert snapshot.research_plan is not None
            self.resources.commit_research_plan(
                research_id,
                plan=snapshot.research_plan,
                state=snapshot.state,
            )
        except Exception:
            self.resources.fail_research(
                research_id, "Gemini did not return a usable Deep Research plan"
            )
            return

        try:
            self._start_research_once(research_id)
        except AuthenticationError:
            self.resources.fail_research(
                research_id, "Gemini authentication failed before research started"
            )
        except Exception:
            # _start_research_once has already marked ambiguous outcomes uncertain.
            if (
                self.resources.get_research(research_id).status
                is not ResearchStatus.STATE_UNCERTAIN
            ):
                self.resources.fail_research(
                    research_id, "Gemini could not start Deep Research"
                )

    def get_research(
        self,
        research_id: str,
        *,
        refresh: bool = True,
        include_response: bool = False,
    ) -> ResearchInfo:
        info = self.resources.get_research(research_id)
        if not refresh or info.status in {
            ResearchStatus.PLANNING,
            ResearchStatus.AWAITING_CONFIRMATION,
            ResearchStatus.STARTING,
            ResearchStatus.FAILED,
            ResearchStatus.STATE_UNCERTAIN,
        }:
            return info

        if info.status is ResearchStatus.COMPLETED and (
            info.result_text or not include_response
        ):
            return info
        if info.plan is None:
            raise ProtocolError(
                "Research entered a pollable state without an upstream plan"
            )

        if not info.plan.upstream_research_id:
            raise ProtocolError(
                "Gemini started Deep Research without returning a pollable identifier"
            )

        status_payloads = self._batch_payloads(
            BatchRPC(
                DEEP_RESEARCH_STATUS_RPC,
                json.dumps(
                    [info.plan.upstream_research_id], separators=(",", ":")
                ),
            )
        )
        snapshot = next(
            (
                parsed
                for payload in status_payloads
                if (parsed := extract_research_status(payload)) is not None
            ),
            None,
        )
        if snapshot is None:
            raise ProtocolError(
                "Gemini returned no Deep Research status; the private schema may have changed"
            )

        result_text = info.result_text
        status = ResearchStatus.COMPLETED if snapshot.done else ResearchStatus.RUNNING
        if snapshot.done and include_response and not result_text:
            read_payloads = self._batch_payloads(
                BatchRPC(
                    READ_CHAT_RPC,
                    json.dumps(
                        [info.state.conversation_id, 5, None, 1, [1], [4], None, 1],
                        separators=(",", ":"),
                    ),
                )
            )
            result_text = next(
                (
                    text
                    for payload in read_payloads
                    if (text := extract_latest_chat_text(payload)) is not None
                ),
                None,
            )
        return self.resources.update_research_status(
            research_id,
            status=status,
            notes=snapshot.notes,
            result_text=result_text,
        )

    def get_research_response(self, research_id: str) -> ResearchInfo:
        info = self.get_research(
            research_id, refresh=True, include_response=True
        )
        if info.status is not ResearchStatus.COMPLETED or info.result_text is None:
            raise ResearchNotReadyError(
                "Deep Research response is not ready; continue polling the status endpoint"
            )
        return info

    def send_conversation(
        self,
        conversation_id: str,
        content: str | Iterable[ContentPart],
        *,
        attachment_ids: Iterable[str] = (),
    ) -> GeminiResponse:
        prompt, requested_files = _normalize_content(content, attachment_ids)
        context = self.resources.begin_turn(conversation_id, requested_files)
        upstream_prompt = _conversation_prompt(context, prompt)
        try:
            response = self._generate_turn(
                upstream_prompt,
                spec=context.model,
                thinking_level=context.thinking_level,
                state=context.state,
                attachments=context.attachments,
            )
        except AuthenticationError:
            self.resources.fail_turn(conversation_id, uncertain=False)
            raise
        except Exception:
            self.resources.fail_turn(conversation_id, uncertain=True)
            raise
        self.resources.commit_turn(
            conversation_id,
            state=response.state,
            file_ids=context.file_ids,
        )
        return response

    def stream_conversation(
        self,
        conversation_id: str,
        content: str | Iterable[ContentPart],
        *,
        attachment_ids: Iterable[str] = (),
        holdback: int = 32,
    ) -> Iterator[StreamEvent]:
        prompt, requested_files = _normalize_content(content, attachment_ids)

        def events() -> Iterator[StreamEvent]:
            completed = False
            safe_failure = False
            context = self.resources.begin_turn(conversation_id, requested_files)
            upstream_prompt = _conversation_prompt(context, prompt)
            try:
                upstream_events = self._stream_turn(
                    upstream_prompt,
                    spec=context.model,
                    thinking_level=context.thinking_level,
                    state=context.state,
                    attachments=context.attachments,
                    holdback=holdback,
                )
                try:
                    for event in upstream_events:
                        if event.done:
                            self.resources.commit_turn(
                                conversation_id,
                                state=event.state,
                                file_ids=context.file_ids,
                            )
                            completed = True
                        yield event
                finally:
                    close = getattr(upstream_events, "close", None)
                    if close:
                        close()
            except AuthenticationError:
                safe_failure = True
                self.resources.fail_turn(conversation_id, uncertain=False)
                raise
            except BaseException:
                self.resources.fail_turn(conversation_id, uncertain=True)
                raise
            finally:
                if not completed and not safe_failure:
                    self.resources.fail_turn(conversation_id, uncertain=True)

        return events()

    def list_model_specs(self) -> tuple[ModelSpec, ...]:
        """Return the current website-backed catalog without probing generation."""

        return self.model_catalog.models()

    def update_model_catalog(
        self,
        models: tuple[DiscoveredModel, ...],
        *,
        complete: bool,
    ) -> tuple[ModelSpec, ...]:
        """Merge or replace selector models captured by the Chrome companion."""

        return self.model_catalog.update(models, complete=complete)

    def replace_cookies(self, cookie_header: str) -> int:
        """Replace cookies only while no generation is using the upstream session."""

        with self._capacity:
            return self.transport.replace_cookies(cookie_header)

    def _generate_turn(
        self,
        prompt: str,
        *,
        spec: ModelSpec,
        thinking_level: int,
        state: ConversationState | None,
        attachments: tuple[UpstreamAttachment, ...],
    ) -> GeminiResponse:
        last = self._generate_snapshot(
            prompt,
            spec=spec,
            thinking_level=thinking_level,
            state=state,
            attachments=attachments,
        )
        if not last.candidates:
            raise ProtocolError(
                "Gemini returned no response text; its private schema may have changed"
            )
        return GeminiResponse(
            text=last.text,
            candidates=tuple(last.candidates),
            state=last.state,
            model=spec.id,
        )

    def _generate_snapshot(
        self,
        prompt: str,
        *,
        spec: ModelSpec,
        thinking_level: int,
        state: ConversationState | None,
        attachments: tuple[UpstreamAttachment, ...],
        deep_research: bool = False,
    ) -> ParsedSnapshot:
        with self._capacity:
            kwargs: dict[str, object] = {
                "mode": spec.mode,
                "thinking_level": thinking_level,
                "state": state,
                "attachments": attachments,
                "model_id": spec.upstream_model_id,
                "model_capacity": spec.upstream_capacity,
            }
            if deep_research:
                kwargs["deep_research"] = True
            lines = self.transport.stream_generate(prompt, **kwargs)
            last: ParsedSnapshot | None = None
            research_plan = None
            try:
                for snapshot in iter_snapshots(lines):
                    last = snapshot
                    research_plan = snapshot.research_plan or research_plan
            finally:
                close = getattr(lines, "close", None)
                if close:
                    close()
        if last is None:
            raise ProtocolError(
                "Gemini returned no response; its private schema may have changed"
            )
        last.research_plan = research_plan
        return last

    def _batch_payloads(self, request: BatchRPC) -> tuple[object, ...]:
        with self._capacity:
            lines = self.transport.batch_execute((request,))
        return tuple(iter_rpc_payloads(lines, request.rpc_id))

    def _stream_turn(
        self,
        prompt: str,
        *,
        spec: ModelSpec,
        thinking_level: int,
        state: ConversationState | None,
        attachments: tuple[UpstreamAttachment, ...],
        holdback: int,
    ) -> Iterator[StreamEvent]:
        def events() -> Iterator[StreamEvent]:
            projector = IncrementalTextProjector(holdback=holdback)
            last: ParsedSnapshot | None = None
            with self._capacity:
                lines = self.transport.stream_generate(
                    prompt,
                    mode=spec.mode,
                    thinking_level=thinking_level,
                    state=state,
                    attachments=attachments,
                    model_id=spec.upstream_model_id,
                    model_capacity=spec.upstream_capacity,
                )
                snapshots = iter_snapshots(lines)
                try:
                    for snapshot in snapshots:
                        last = snapshot
                        delta = projector.update(snapshot.text)
                        if delta:
                            yield StreamEvent(
                                delta=delta,
                                text=snapshot.text,
                                state=snapshot.state,
                                model=spec.id,
                            )
                finally:
                    snapshots.close()
                    close = getattr(lines, "close", None)
                    if close:
                        close()
            if last is None:
                raise ProtocolError(
                    "Gemini returned no response text; its private schema may have changed"
                )
            tail = projector.finish()
            if tail:
                yield StreamEvent(
                    delta=tail,
                    text=last.text,
                    state=last.state,
                    model=spec.id,
                )
            yield StreamEvent(
                delta="",
                text=last.text,
                state=last.state,
                model=spec.id,
                done=True,
            )

        return events()


class GeminiConversation:
    """Stateful wrapper backed by one server-owned Gemini Web conversation."""

    def __init__(self, client: GeminiClient, conversation_id: str) -> None:
        self._client = client
        self.id = conversation_id

    @property
    def info(self) -> ConversationInfo:
        return self._client.get_conversation(self.id)

    @property
    def model(self) -> str:
        return self.info.model

    def update_model(
        self,
        model: str,
        *,
        extended_thinking: bool | None = None,
        thinking_level: int | None = None,
    ) -> ConversationInfo:
        return self._client.update_conversation_model(
            self.id,
            model=model,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
        )

    def send(
        self,
        content: str | Iterable[ContentPart],
        *,
        attachment_ids: Iterable[str] = (),
    ) -> GeminiResponse:
        return self._client.send_conversation(
            self.id,
            content,
            attachment_ids=attachment_ids,
        )

    def stream(
        self,
        content: str | Iterable[ContentPart],
        *,
        attachment_ids: Iterable[str] = (),
        holdback: int = 32,
    ) -> Iterator[StreamEvent]:
        return self._client.stream_conversation(
            self.id,
            content,
            attachment_ids=attachment_ids,
            holdback=holdback,
        )

    def delete(self) -> ConversationInfo:
        return self._client.delete_conversation(self.id)


def _read_upload_source(
    source: str | Path | bytes,
    *,
    filename: str | None,
    max_bytes: int,
) -> tuple[bytes, str]:
    if isinstance(source, bytes):
        if not filename:
            raise ValueError("filename is required when uploading bytes")
        if len(source) > max_bytes:
            raise FileTooLargeError("Uploaded file exceeds the per-file limit")
        return source, filename
    path = Path(source).expanduser()
    if not path.is_file():
        raise ValueError("upload source must be an existing file")
    if path.stat().st_size > max_bytes:
        raise FileTooLargeError("Uploaded file exceeds the per-file limit")
    return path.read_bytes(), filename or path.name


def _normalize_content(
    content: str | Iterable[ContentPart],
    attachment_ids: Iterable[str],
) -> tuple[str, list[tuple[str, str | None]]]:
    texts: list[str] = []
    requested_files: list[tuple[str, str | None]] = []
    if isinstance(content, str):
        texts.append(content)
    else:
        for part in content:
            if isinstance(part, InputText):
                texts.append(part.text)
            elif isinstance(part, InputImage):
                requested_files.append((part.file_id, "image"))
            elif isinstance(part, InputFile):
                requested_files.append((part.file_id, "file"))
            else:
                raise ValueError("unsupported conversation content part")
    requested_files.extend((file_id, None) for file_id in attachment_ids)
    prompt = "\n".join(texts)
    if not prompt.strip():
        raise ValueError("conversation message must contain input_text")
    if any(not file_id for file_id, _ in requested_files):
        raise ValueError("attachment file_id must not be empty")
    return prompt, requested_files


def _conversation_prompt(context: ConversationTurnContext, prompt: str) -> str:
    if not context.first_turn or not context.system_instruction:
        return prompt
    return (
        "System instruction for this entire conversation:\n"
        f"{context.system_instruction}\n\n"
        "User message:\n"
        f"{prompt}"
    )
