from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dafny_repair.config import (  # noqa: E402
    ModelConfigurationError,
    get_model_profile,
)
from dafny_repair.prompt import SYSTEM_PROMPT  # noqa: E402
from dafny_repair.provider import (  # noqa: E402
    OpenAICompatibleProvider,
    ProviderError,
)


class FakeResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload
        self.closed = False

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")

    def close(self) -> None:
        self.closed = True


class ProviderTests(unittest.TestCase):
    def test_request_matches_author_chat_completion_payload(self) -> None:
        captured: dict[str, object] = {}

        def fake_opener(request: object, timeout: float) -> FakeResponse:
            captured["request"] = request
            captured["timeout"] = timeout
            return FakeResponse(
                {"choices": [{"message": {"content": "return -x;"}}]}
            )

        profile = get_model_profile("gpt-4o-mini")
        provider = OpenAICompatibleProvider(
            profile,
            api_key="local-test-key",
            timeout=12.0,
            opener=fake_opener,
        )
        self.assertEqual(
            provider.complete("code\nfixed line: \n"),
            "return -x;",
        )

        request = captured["request"]
        self.assertEqual(request.full_url, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(captured["timeout"], 12.0)
        headers = {key.lower(): value for key, value in request.header_items()}
        self.assertEqual(headers["authorization"], "Bearer local-test-key")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "gpt-4o-mini-2024-07-18")
        self.assertEqual(payload["temperature"], 0.7)
        self.assertEqual(payload["max_tokens"], 30)
        self.assertEqual(
            payload["messages"],
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "code\nfixed line: \n"},
            ],
        )

    def test_local_profile_uses_lm_studio_endpoint_and_fixed_key(self) -> None:
        profile = get_model_profile("mistral7b")
        provider = OpenAICompatibleProvider(profile, env={})
        self.assertEqual(provider.endpoint, "http://localhost:1234/v1/chat/completions")
        self.assertEqual(provider.api_key, "lm-studio")

    def test_response_without_expected_path_fails(self) -> None:
        def fake_opener(request: object, timeout: float) -> FakeResponse:
            return FakeResponse({"result": "wrong"})

        provider = OpenAICompatibleProvider(
            get_model_profile("llama3"),
            env={},
            opener=fake_opener,
        )
        with self.assertRaises(ProviderError):
            provider.complete("code")

    def test_gpt_profile_requires_environment_key(self) -> None:
        with self.assertRaises(ModelConfigurationError):
            OpenAICompatibleProvider(get_model_profile("gpt-4o-mini"), env={})


if __name__ == "__main__":
    unittest.main()
