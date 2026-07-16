"""Opt-in owner-session smoke test; never discovered by the default tests/ command."""

from __future__ import annotations

import binascii
import os
import struct
import unittest
import zlib

from gemini_webapi import GeminiClient, InputImage, InputText
from gemini_webapi.errors import FileNotFoundError


RUN_LIVE = os.environ.get("GEMINI_WEB_RUN_LIVE") == "1"


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", binascii.crc32(kind + data) & 0xFFFFFFFF)
    )


def two_color_screenshot() -> bytes:
    width, height = 320, 160
    rows = []
    for _ in range(height):
        left = b"\xff\x00\xff" * (width // 2)
        right = b"\x00\xff\xff" * (width // 2)
        rows.append(b"\x00" + left + right)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + _png_chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
        + _png_chunk(b"IEND", b"")
    )


def marker_pdf(marker: str) -> bytes:
    stream = f"BT /F1 24 Tf 72 720 Td ({marker}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    document = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(document))
        document.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(document)
    document.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    document.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        document.extend(f"{offset:010d} 00000 n \n".encode())
    document.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(document)


@unittest.skipUnless(RUN_LIVE, "set GEMINI_WEB_RUN_LIVE=1 to use the owner session")
class LiveMultimodalConversationTests(unittest.TestCase):
    def test_original_image_pdf_followup_stream_and_cleanup(self) -> None:
        marker = "LIVE-PDF-CODE-84729"
        client = GeminiClient()
        pdf = client.upload_file(
            marker_pdf(marker),
            filename="synthetic-original.pdf",
            mime_type="application/pdf",
        )
        image = client.upload_file(
            two_color_screenshot(),
            filename="synthetic-screenshot.png",
            mime_type="image/png",
        )
        chat = client.conversation(
            model="gemini-3.5-flash",
            extended_thinking=True,
            system_instruction=(
                "Begin every answer with COPILOT-LIVE. Preserve Markdown. "
                "For a coding or system-design question include a valid fenced Mermaid diagram."
            ),
            attachment_ids=[pdf.id],
        )
        try:
            pdf_answer = chat.send(
                "What exact code is printed inside the attached original PDF?"
            ).text
            self.assertIn("COPILOT-LIVE", pdf_answer)
            self.assertIn(marker, pdf_answer)

            image_answer = chat.send(
                [
                    InputText(
                        "Identify the left and right colors in this original screenshot."
                    ),
                    InputImage(image.id),
                ]
            ).text
            self.assertIn("COPILOT-LIVE", image_answer)
            self.assertIn("magenta", image_answer.lower())
            self.assertIn("cyan", image_answer.lower())

            streamed = "".join(
                event.delta
                for event in chat.stream(
                    "Repeat the PDF code and the color that was on the left. "
                    "Then show a tiny system-design flow."
                )
            )
            self.assertIn("COPILOT-LIVE", streamed)
            self.assertIn(marker, streamed)
            self.assertIn("magenta", streamed.lower())
            self.assertIn("```mermaid", streamed)
        finally:
            chat.delete()

        with self.assertRaises(FileNotFoundError):
            client.get_file(pdf.id)
        with self.assertRaises(FileNotFoundError):
            client.get_file(image.id)


if __name__ == "__main__":
    unittest.main()
