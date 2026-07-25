from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest


GEMINI_ROOT = Path(__file__).resolve().parents[1]
CONTRACT = GEMINI_ROOT / "clients" / "contract" / "api-contract.json"
VERIFY = GEMINI_ROOT / "clients" / "contract" / "verify_clients.py"


class OwnedClientContractTests(unittest.TestCase):
    def test_contract_covers_every_public_client_workflow(self) -> None:
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        self.assertEqual(contract["contract_version"], "1.1.0")
        self.assertIn(
            "audio_input",
            contract["response_fields"]["ModelCapabilities"],
        )
        operations = {operation["name"] for operation in contract["operations"]}
        self.assertEqual(
            {
                "health",
                "listModels",
                "listGeminiModels",
                "uploadFile",
                "getFile",
                "deleteFile",
                "createConversation",
                "getConversation",
                "deleteConversation",
                "sendMessage",
                "streamMessage",
                "createResearch",
                "getResearch",
                "getResearchResponse",
                "createChatCompletion",
                "streamChatCompletion",
                "generateContent",
                "streamGenerateContent",
            },
            operations,
        )

    def test_all_clients_own_the_complete_surface(self) -> None:
        result = subprocess.run(
            [sys.executable, str(VERIFY)],
            cwd=GEMINI_ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertIn("5 repository-owned clients", result.stdout)

    def test_client_defaults_use_stable_family_aliases(self) -> None:
        source_roots = (
            GEMINI_ROOT / "clients" / "python" / "src",
            GEMINI_ROOT / "clients" / "typescript" / "src",
            GEMINI_ROOT / "clients" / "swift" / "Sources",
            GEMINI_ROOT / "clients" / "java" / "src" / "main",
            GEMINI_ROOT / "clients" / "kotlin" / "src" / "main",
        )
        for source_root in source_roots:
            source = "\n".join(
                path.read_text(encoding="utf-8")
                for path in source_root.rglob("*")
                if path.suffix in {".java", ".kt", ".py", ".swift", ".ts"}
            )
            with self.subTest(client=source_root.parent.name):
                self.assertIn("gemini-web-fast", source)
                self.assertIn("gemini-web-pro", source)
                self.assertNotRegex(
                    source,
                    r"gemini-\d+(?:\.\d+)+-(?:flash|thinking|pro)[\"']",
                )


if __name__ == "__main__":
    unittest.main()
