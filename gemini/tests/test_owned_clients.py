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


if __name__ == "__main__":
    unittest.main()
