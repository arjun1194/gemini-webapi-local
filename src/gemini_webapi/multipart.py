"""Strict, bounded multipart parsing for the public localhost upload route."""

from __future__ import annotations

from dataclasses import dataclass
from email import policy
from email.parser import BytesParser

from .errors import FileTooLargeError, UnsupportedMediaTypeError


@dataclass(frozen=True, slots=True)
class MultipartUpload:
    filename: str
    mime_type: str | None
    data: bytes
    reusable: bool


def parse_file_upload(
    content_type: str,
    body: bytes,
    *,
    max_file_bytes: int,
) -> MultipartUpload:
    """Parse exactly one local file plus an optional boolean reusable field."""

    if not content_type.lower().startswith("multipart/form-data;"):
        raise UnsupportedMediaTypeError(
            "Content-Type must be multipart/form-data with a boundary"
        )
    try:
        message = BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: "
            + content_type.encode("ascii", errors="strict")
            + b"\r\nMIME-Version: 1.0\r\n\r\n"
            + body
        )
    except (UnicodeError, ValueError) as exc:
        raise UnsupportedMediaTypeError("Multipart upload is malformed") from exc
    if not message.is_multipart():
        raise UnsupportedMediaTypeError("Multipart upload is malformed")

    file_value: MultipartUpload | None = None
    reusable = False
    seen_reusable = False
    for part in message.iter_parts():
        if part.get_content_disposition() != "form-data":
            raise UnsupportedMediaTypeError("Multipart part must use form-data")
        name = part.get_param("name", header="content-disposition")
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            raise UnsupportedMediaTypeError("Multipart part is malformed")
        if name == "file":
            if file_value is not None:
                raise UnsupportedMediaTypeError("Upload must contain exactly one file")
            filename = part.get_filename()
            if not isinstance(filename, str) or not filename:
                raise UnsupportedMediaTypeError("Uploaded file must have a filename")
            if len(payload) > max_file_bytes:
                raise FileTooLargeError("Uploaded file exceeds the per-file limit")
            file_value = MultipartUpload(
                filename=filename,
                mime_type=(part.get_content_type() if part.get("Content-Type") else None),
                data=payload,
                reusable=False,
            )
        elif name == "reusable":
            if seen_reusable:
                raise UnsupportedMediaTypeError("reusable may be provided only once")
            seen_reusable = True
            try:
                value = payload.decode("ascii").strip().lower()
            except UnicodeDecodeError as exc:
                raise UnsupportedMediaTypeError("reusable must be a boolean") from exc
            if value not in {"true", "false", "1", "0"}:
                raise UnsupportedMediaTypeError("reusable must be a boolean")
            reusable = value in {"true", "1"}
        else:
            raise UnsupportedMediaTypeError("Multipart upload contains an unknown field")

    if file_value is None:
        raise UnsupportedMediaTypeError("Upload must contain exactly one file")
    return MultipartUpload(
        filename=file_value.filename,
        mime_type=file_value.mime_type,
        data=file_value.data,
        reusable=reusable,
    )
