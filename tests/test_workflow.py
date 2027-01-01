from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dafny_repair.config import get_model_profile  # noqa: E402
from dafny_repair.prompt import replace_line  # noqa: E402
from dafny_repair.provider import ProviderError  # noqa: E402
from dafny_repair.verifier import VerificationResult  # noqa: E402
from dafny_repair.workflow import (  # noqa: E402
    RepairExecutionError,
    RepairWorkflow,
)


class ScriptedProvider:
    def __init__(self, responses: list[str | Exception]) -> None:
        self.responses = responses
        self.prompts: list[str] = []

    def complete(self, user_prompt: str) -> str:
        self.prompts.append(user_prompt)
        response = self.responses[len(self.prompts) - 1]
        if isinstance(response, Exception):
            raise response
        return response


class ScriptedVerifier:
    def __init__(self, outcomes: list[bool]) -> None:
        self.outcomes = outcomes
        self.candidates: list[str] = []

    def verify(self, candidate_path: Path, working_dir: Path) -> VerificationResult:
        with candidate_path.open(encoding="utf-8", newline="") as stream:
            self.candidates.append(stream.read())
        outcome = self.outcomes[len(self.candidates) - 1]
        return VerificationResult(
            ok=outcome,
            exit_code=0 if outcome else 4,
            timed_out=False,
            duration_seconds=0.1,
            stdout="ok" if outcome else "failed",
            stderr="",
        )


class WorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root / "sample.dfy"
        self.source.write_text(
            "method abs(x: int) returns (res: int)\n"
            "  ensures x < 0 ==> res == -x\n"
            "{\n"
            "  if x < 0 { return x * 1; }\n"
            "  return x;\n"
            "}\n",
            encoding="utf-8",
        )
        self.source_text = self.source.read_text(encoding="utf-8")
        self.fixed_clock = lambda: datetime(
            2026, 12, 30, 12, 0, tzinfo=timezone.utc
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def workflow(self, provider, verifier, lines=(4,)) -> RepairWorkflow:
        return RepairWorkflow(
            source_path=self.source,
            suspicious_lines=lines,
            model=get_model_profile("gpt-4o-mini"),
            provider=provider,
            verifier=verifier,
            work_dir=self.root / "work",
            clock=self.fixed_clock,
        )

    def records(self) -> list[dict[str, object]]:
        path = self.root / "work" / "repair_record.jsonl"
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
        ]

    def test_first_verified_candidate_is_accepted(self) -> None:
        provider = ScriptedProvider(["return -x;"])
        verifier = ScriptedVerifier([True])
        result = self.workflow(provider, verifier).run()

        self.assertTrue(result.repaired)
        self.assertEqual(result.selected_line, 4)
        self.assertEqual(result.selected_candidate, "return -x;")
        self.assertEqual(len(result.attempts), 1)
        self.assertEqual(
            verifier.candidates[0],
            replace_line(self.source_text, 4, "return -x;"),
        )
        records = self.records()
        self.assertEqual(records[0]["attempt"], 1)
        self.assertEqual(records[0]["author_attempt_index"], 0)
        self.assertEqual(records[0]["status"], "verified")
        self.assertNotIn("api_key", records[0])

    def test_retry_uses_same_prompt_without_feedback(self) -> None:
        provider = ScriptedProvider(
            ["return 0;", "return 1;", "return -x;"]
        )
        verifier = ScriptedVerifier([False, False, True])
        result = self.workflow(provider, verifier).run()

        self.assertTrue(result.repaired)
        self.assertEqual(len(result.attempts), 3)
        self.assertEqual(len(provider.prompts), 3)
        self.assertEqual(len(set(provider.prompts)), 1)
        self.assertNotIn("failed", provider.prompts[1])

    def test_three_failures_move_to_next_suspicious_line(self) -> None:
        provider = ScriptedProvider(
            ["return 0;", "return 1;", "return 2;", "return x;"]
        )
        verifier = ScriptedVerifier([False, False, False, True])
        result = self.workflow(provider, verifier, lines=(4, 5)).run()

        self.assertTrue(result.repaired)
        self.assertEqual(result.selected_line, 5)
        self.assertEqual(len(result.attempts), 4)
        self.assertEqual(
            [record["suspicious_line"] for record in self.records()],
            [4, 4, 4, 5],
        )
        self.assertEqual(
            [record["attempt"] for record in self.records()],
            [1, 2, 3, 1],
        )

    def test_first_success_stops_whole_workflow(self) -> None:
        provider = ScriptedProvider(["return -x;", "unused"])
        verifier = ScriptedVerifier([True])
        result = self.workflow(provider, verifier, lines=(4, 5)).run()

        self.assertTrue(result.repaired)
        self.assertEqual(result.selected_line, 4)
        self.assertEqual(len(provider.prompts), 1)
        self.assertEqual(result.suspicious_lines, (4, 5))

    def test_provider_error_aborts_instead_of_retrying(self) -> None:
        provider = ScriptedProvider([ProviderError("network down"), "unused"])
        verifier = ScriptedVerifier([True])
        with self.assertRaises(RepairExecutionError):
            self.workflow(provider, verifier).run()
        self.assertEqual(len(provider.prompts), 1)
        self.assertEqual(len(verifier.candidates), 0)
        self.assertEqual(self.records()[0]["status"], "provider_error")

    def test_no_suspicious_lines_returns_without_calls(self) -> None:
        provider = ScriptedProvider([])
        verifier = ScriptedVerifier([])
        result = self.workflow(provider, verifier, lines=()).run()
        self.assertFalse(result.repaired)
        self.assertEqual(result.stop_reason, "no_suspicious_lines")


if __name__ == "__main__":
    unittest.main()
