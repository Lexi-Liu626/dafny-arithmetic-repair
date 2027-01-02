"""Offline end-to-end integration tests: faultloc fixture -> A-1 -> A-2 reports.

The whole chain (CSV/faultloc txt, Dafny sources, batch planning, per-sample
repair records, batch ledger, CSV/Markdown summary) runs with Scripted
Provider/Verifier doubles, no network, no real model and no real Dafny.
"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import cast
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from dafny_repair import cli as cli_module  # noqa: E402
from dafny_repair import provider as provider_module  # noqa: E402
from dafny_repair import verifier as verifier_module  # noqa: E402
from dafny_repair.batch import (  # noqa: E402
    LEDGER_FILENAME,
    STATUSES,
    BatchPlanItem,
    BatchRecord,
    BatchRunner,
    ExecutionOutcome,
    SubprocessExecutor,
)
from dafny_repair.config import get_model_profile  # noqa: E402
from dafny_repair.summary import (  # noqa: E402
    CSV_COLUMNS,
    SummaryReport,
    summarize_ledger,
    write_csv_report,
    write_markdown_report,
)
from dafny_repair.verifier import VerificationResult  # noqa: E402
from dafny_repair.workflow import RepairWorkflow  # noqa: E402

MODEL_KEY = "gpt-4o-mini"

SOURCE_TEXT = (
    "method abs(x: int) returns (res: int)\n"
    "  ensures x < 0 ==> res == -x\n"
    "{\n"
    "  if x < 0 { return x * 1; }\n"
    "  return x;\n"
    "}\n"
)

# (Name, LocLines, GtLine) — LocLines feeds A-1, GtLine feeds A-2.
CSV_ROWS = (
    ("sample-repaired", "1;2", "4"),
    ("sample-repaired-mismatch", "5", "4"),
    ("sample-corrupt", "4", "4"),
    ("sample-fail", "4", "10"),
    ("sample-timeout", "4", "7"),
    ("sample-no-loc", "", "3"),
    ("sample-source-missing", "4", "8"),
    ("sample-missing", "4", "9"),
)

# sample-repaired gets a faultloc txt file ("4") that must win over CSV "1;2".
FAULTLOC_FILES = {"sample-repaired": "4"}

SOURCE_MISSING = {"sample-source-missing"}

A1_LEDGER_FIELDS = {
    "name",
    "model_key",
    "status",
    "exit_code",
    "duration",
    "suspicious_lines",
    "record_path",
    "attempts",
    "stop_reason",
    "stdout_tail",
    "stderr_tail",
}

# Fields A-2 reads from every A-1 ledger record.
A2_REQUIRED_INPUT_FIELDS = {"name", "model_key", "status", "record_path", "attempts"}

RECORDED_STATUSES = {"repaired", "failed", "error", "timeout"}

EXPECTED_STATUS_BY_SAMPLE = {
    "sample-repaired": "repaired",
    "sample-repaired-mismatch": "repaired",
    "sample-corrupt": "repaired",
    "sample-fail": "failed",
    "sample-timeout": "timeout",
    "sample-no-loc": "no_localization",
    "sample-source-missing": "source_missing",
    "sample-missing": "repaired",
}

EXPECTED_METRICS = {
    "model_key": MODEL_KEY,
    "total_records": "8",
    "repaired": "4",
    "failed": "1",
    "error": "0",
    "timeout": "1",
    "no_localization": "1",
    "source_missing": "1",
    "repair_success_rate": "0.500000",
    "repaired_attempts_sum": "7",
    "avg_attempts_repaired": "1.750000",
    "successful_line_attempts_sum": "5",
    "successful_line_attempts_checked": "3",
    "avg_successful_line_attempts": "1.666667",
    "successful_line_attempt_1": "1",
    "successful_line_attempt_2": "2",
    "successful_line_attempt_3": "0",
    "successful_line_attempt_unavailable": "1",
    "fault_line_checked": "3",
    "fault_line_modified": "2",
    "fault_line_mismatch": "1",
    "fault_line_unavailable": "1",
    "fault_line_rate": "0.666667",
    "missing_records": "1",
    "corrupt_record_lines": "2",
    "invalid_samples": "1",
}


class ScriptedProvider:
    def __init__(self, responses: list[str | Exception]) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []

    def complete(self, user_prompt: str) -> str:
        self.prompts.append(user_prompt)
        index = len(self.prompts) - 1
        response = (
            self.responses[index] if index < len(self.responses) else self.responses[-1]
        )
        if isinstance(response, Exception):
            raise response
        return response


class ScriptedVerifier:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = list(outcomes)
        self.candidates: list[str] = []

    def verify(self, candidate_path: Path, working_dir: Path) -> VerificationResult:
        self.candidates.append(candidate_path.read_text(encoding="utf-8"))
        index = len(self.candidates) - 1
        outcome = (
            self.outcomes[index] if index < len(self.outcomes) else self.outcomes[-1]
        )
        if isinstance(outcome, VerificationResult):
            return outcome
        ok = bool(outcome)
        return VerificationResult(
            ok=ok,
            exit_code=0 if ok else 4,
            timed_out=False,
            duration_seconds=0.1,
            stdout="ok" if ok else "failed",
            stderr="",
        )


def timed_out_verification() -> VerificationResult:
    return VerificationResult(
        ok=False,
        exit_code=None,
        timed_out=True,
        duration_seconds=0.1,
        stdout="",
        stderr="verification timed out",
    )


SCENARIOS: dict[str, dict[str, object]] = {
    # second attempt verifies -> repaired with attempts=2.
    "sample-repaired": {
        "responses": ["`return -x;`", "`return -x + 1;`"],
        "outcomes": [False, True],
    },
    # verified on the CSV fallback line 5, GtLine is 4 -> fault line mismatch.
    "sample-repaired-mismatch": {
        "responses": ["`return 0;`"],
        "outcomes": [True],
    },
    # repaired, record file later receives corrupt JSONL lines.
    "sample-corrupt": {
        "responses": ["`return -x;`", "`return -x + 1;`"],
        "outcomes": [False, True],
    },
    # three failed verifications across a single suspicious line -> failed.
    "sample-fail": {
        "responses": ["`return 0;`", "`return 1;`", "`return 2;`"],
        "outcomes": [False, False, False],
    },
    # verifier timeout is simulated by the execution layer returning timed_out=True.
    "sample-timeout": {
        "responses": ["`return -x;`"],
        "outcomes": [timed_out_verification()],
        "max_attempts": 1,
        "timed_out": True,
    },
    # repaired, record file deleted before A-2 runs -> missing_records.
    "sample-missing": {
        "responses": ["`return -x;`", "`return -x + 1;`"],
        "outcomes": [False, True],
    },
}


class ScriptedWorkflowExecutor:
    """In-process executor that drives a real RepairWorkflow with doubles."""

    def __init__(self, scenarios: dict[str, dict[str, object]]) -> None:
        self.scenarios = scenarios
        self.calls: list[tuple[str, str]] = []
        self.providers: list[ScriptedProvider] = []
        self.verifiers: list[ScriptedVerifier] = []

    def __call__(self, item: BatchPlanItem) -> ExecutionOutcome:
        self.calls.append((item.name, item.model_key))
        spec = self.scenarios[item.name]
        provider = ScriptedProvider(list(spec["responses"]))  # type: ignore[arg-type]
        verifier = ScriptedVerifier(list(spec["outcomes"]))  # type: ignore[arg-type]
        self.providers.append(provider)
        self.verifiers.append(verifier)
        started = time.monotonic()
        result = RepairWorkflow(
            source_path=item.source_path,
            suspicious_lines=item.suspicious_lines,
            model=get_model_profile(item.model_key),
            provider=provider,
            verifier=verifier,
            work_dir=item.record_path.parent,
            record_path=item.record_path,
            max_attempts=cast(int, spec.get("max_attempts", 3)),
        ).run()
        if spec.get("timed_out"):
            return ExecutionOutcome(
                exit_code=None,
                stdout="",
                stderr="sample timed out",
                duration=round(time.monotonic() - started, 4),
                timed_out=True,
            )
        return ExecutionOutcome(
            exit_code=0 if result.repaired else 1,
            stdout=json.dumps(result.summary_dict(), ensure_ascii=False),
            stderr="",
            duration=round(time.monotonic() - started, 4),
            timed_out=False,
        )


class E2EFixture:
    """Minimal temp-directory fixture for the faultloc -> A-1 -> A-2 chain."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.csv_path = root / "faultloc_repro.csv"
        self.source_dir = root / "sources"
        self.faultloc_dir = root / "faultloc"
        self.work_dir = root / "work"
        self.out_dir = root / "out"
        self.source_dir.mkdir(parents=True, exist_ok=True)
        self.faultloc_dir.mkdir(parents=True, exist_ok=True)

    @property
    def ledger_path(self) -> Path:
        return self.work_dir / LEDGER_FILENAME

    def write(self) -> None:
        with self.csv_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=["Name", "LocLines", "GtLine"]
            )
            writer.writeheader()
            for name, loc_lines, gt_line in CSV_ROWS:
                writer.writerow(
                    {"Name": name, "LocLines": loc_lines, "GtLine": gt_line}
                )
        for name, _, _ in CSV_ROWS:
            if name in SOURCE_MISSING:
                continue
            (self.source_dir / f"{name}.dfy").write_text(
                SOURCE_TEXT, encoding="utf-8"
            )
        for name, lines in FAULTLOC_FILES.items():
            (self.faultloc_dir / f"{name}.txt").write_text(
                lines, encoding="utf-8"
            )

    def record_path(self, name: str) -> Path:
        return self.work_dir / name / MODEL_KEY / "repair_record.jsonl"

    def build_executor(self) -> ScriptedWorkflowExecutor:
        return ScriptedWorkflowExecutor(SCENARIOS)

    def run_batch(
        self, executor: ScriptedWorkflowExecutor | None = None
    ) -> tuple[list[BatchRecord], ScriptedWorkflowExecutor]:
        executor = executor or self.build_executor()
        runner = BatchRunner(
            csv_path=self.csv_path,
            source_dir=self.source_dir,
            faultloc_dir=self.faultloc_dir,
            work_dir=self.work_dir,
            model_keys=[MODEL_KEY],
            sample_timeout=5.0,
            executor=executor,
        )
        records = cast(list[BatchRecord], runner.run())
        return records, executor

    def corrupt_artifacts(self) -> None:
        corrupt_record = self.record_path("sample-corrupt")
        with corrupt_record.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write("{not-json\n")
            stream.write("[1, 2, 3]\n")
        with self.ledger_path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write("not a json line\n")
            stream.write(
                json.dumps(
                    {"name": "invalid-no-status", "model_key": MODEL_KEY},
                    ensure_ascii=False,
                )
                + "\n"
            )
        self.record_path("sample-missing").unlink()

    def summarize(
        self, out_dir: Path | None = None
    ) -> tuple[SummaryReport, Path, Path]:
        target_dir = out_dir or self.out_dir
        report = summarize_ledger(self.work_dir, faultloc_csv=self.csv_path)
        csv_out = target_dir / "repair_summary.csv"
        md_out = target_dir / "repair_summary.md"
        write_csv_report(report, csv_out)
        write_markdown_report(report, md_out)
        return report, csv_out, md_out

    def full_pipeline(
        self,
        *,
        corrupt: bool = True,
        executor: ScriptedWorkflowExecutor | None = None,
    ) -> tuple[list[BatchRecord], ScriptedWorkflowExecutor, SummaryReport, Path, Path]:
        records, executor = self.run_batch(executor=executor)
        if corrupt:
            self.corrupt_artifacts()
        report, csv_out, md_out = self.summarize()
        return records, executor, report, csv_out, md_out

    def clear_outputs(self) -> None:
        for directory in (self.work_dir, self.out_dir):
            if not directory.exists():
                continue
            for path in sorted(directory.rglob("*"), reverse=True):
                if path.is_file() or path.is_symlink():
                    path.unlink()
                elif path.is_dir():
                    path.rmdir()
            directory.rmdir()


class E2EIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.fixture = E2EFixture(Path(self.tmp.name))
        self.fixture.write()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def ledger_records(self) -> list[dict[str, object]]:
        path = self.fixture.ledger_path
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def test_a1_batch_writes_ledger_and_records_with_a2_contract_fields(self) -> None:
        records, executor, _, _, _ = self.fixture.full_pipeline(corrupt=False)
        self.assertEqual(
            [record.name for record in records],
            [name for name, _, _ in CSV_ROWS],
        )
        by_name = {record.name: record.to_dict() for record in records}
        for name, record in by_name.items():
            self.assertEqual(set(record), A1_LEDGER_FIELDS, name)
            self.assertTrue(A2_REQUIRED_INPUT_FIELDS <= set(record), name)
            self.assertEqual(record["model_key"], MODEL_KEY)
            self.assertIn(record["status"], STATUSES)

        self.assertEqual(
            {name: record["status"] for name, record in by_name.items()},
            EXPECTED_STATUS_BY_SAMPLE,
        )

        # Localization: faultloc txt wins over CSV; CSV is the fallback.
        self.assertEqual(by_name["sample-repaired"]["suspicious_lines"], [4])
        self.assertEqual(
            by_name["sample-repaired-mismatch"]["suspicious_lines"], [5]
        )
        self.assertEqual(by_name["sample-no-loc"]["suspicious_lines"], [])
        self.assertEqual(by_name["sample-no-loc"]["record_path"], "")
        self.assertEqual(by_name["sample-source-missing"]["record_path"], "")

        for name, record in by_name.items():
            status = record["status"]
            if status == "repaired":
                self.assertEqual(record["exit_code"], 0, name)
                self.assertEqual(record["stop_reason"], "verified_candidate", name)
            elif status == "failed":
                self.assertEqual(record["exit_code"], 1, name)
                self.assertEqual(record["stop_reason"], "attempts_exhausted", name)
            elif status == "timeout":
                self.assertIsNone(record["exit_code"], name)
                self.assertEqual(record["stop_reason"], "timeout", name)
            elif status == "no_localization":
                self.assertEqual(record["attempts"], 0, name)
                self.assertEqual(record["stop_reason"], "no_localization", name)
            elif status == "source_missing":
                self.assertEqual(record["attempts"], 0, name)
                self.assertEqual(record["stop_reason"], "source_missing", name)

        expected_attempts = {
            "sample-repaired": 2,
            "sample-repaired-mismatch": 1,
            "sample-corrupt": 2,
            "sample-fail": 3,
            "sample-timeout": 1,
            "sample-missing": 2,
        }
        for name, attempts in expected_attempts.items():
            record = by_name[name]
            self.assertEqual(record["attempts"], attempts, name)
            record_file = Path(str(record["record_path"]))
            self.assertTrue(record_file.is_file(), name)
            self.assertTrue(record_file.is_relative_to(self.fixture.root), name)
            attempts_rows = [
                json.loads(line)
                for line in record_file.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            self.assertEqual(len(attempts_rows), attempts, name)
            for row in attempts_rows:
                self.assertIn("suspicious_line", row)
                self.assertIn("verified", row)

        # Skipped plan items never reach the executor.
        executed = sorted(name for name, _ in executor.calls)
        self.assertEqual(
            executed,
            sorted(expected_attempts),
        )

        ledger_lines = [
            json.loads(line)
            for line in self.fixture.ledger_path.read_text(
                encoding="utf-8"
            ).splitlines()
            if line.strip()
        ]
        self.assertEqual(len(ledger_lines), len(CSV_ROWS))
        self.assertEqual(ledger_lines, list(by_name.values()))

    def test_e2e_scenarios_feed_a2_counts_and_anomaly_counters(self) -> None:
        _, _, report, _, _ = self.fixture.full_pipeline()
        self.assertEqual([model.model_key for model in report.models], [MODEL_KEY])
        model = report.models[0]
        self.assertEqual(
            dict(model.counts),
            {
                "repaired": 4,
                "failed": 1,
                "error": 0,
                "timeout": 1,
                "no_localization": 1,
                "source_missing": 1,
            },
        )
        self.assertEqual(model.total_records, 8)
        self.assertEqual(sum(model.counts.values()), model.total_records)
        self.assertEqual(model.repaired_attempts_sum, 7)
        self.assertEqual(model.successful_line_attempts_sum, 5)
        self.assertEqual(model.successful_line_attempts_checked, 3)
        self.assertEqual(model.successful_line_attempt_1, 1)
        self.assertEqual(model.successful_line_attempt_2, 2)
        self.assertEqual(model.successful_line_attempt_3, 0)
        self.assertEqual(model.successful_line_attempt_unavailable, 1)
        self.assertEqual(model.fault_line_checked, 3)
        self.assertEqual(model.fault_line_modified, 2)
        self.assertEqual(model.fault_line_mismatch, 1)
        self.assertEqual(model.fault_line_unavailable, 1)

        # Seven required scenarios: repaired, three failures, timeout,
        # no_localization, source_missing, missing record, corrupt JSONL.
        self.assertGreater(model.counts["repaired"], 0)
        self.assertEqual(model.counts["failed"], 1)
        self.assertEqual(model.counts["timeout"], 1)
        self.assertEqual(model.counts["no_localization"], 1)
        self.assertEqual(model.counts["source_missing"], 1)
        self.assertEqual(model.missing_records, 1)
        self.assertEqual(model.corrupt_record_lines, 2)
        self.assertEqual(model.invalid_samples, 1)
        self.assertEqual(report.missing_records, 1)
        self.assertEqual(report.corrupt_record_lines, 2)
        self.assertEqual(report.invalid_samples, 1)
        self.assertEqual(report.corrupt_ledger_lines, 1)
        self.assertEqual(report.invalid_ledger_records, 0)
        self.assertEqual(report.invalid_gt_rows, 0)

    def test_a2_report_formulas_denominators_and_files(self) -> None:
        _, _, report, csv_out, md_out = self.fixture.full_pipeline()
        with csv_out.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            self.assertEqual(tuple(reader.fieldnames or ()), CSV_COLUMNS)
            rows = list(reader)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0], EXPECTED_METRICS)

        model = report.models[0]
        self.assertEqual(
            model.repair_success_rate, model.repaired / model.total_records
        )
        self.assertEqual(
            model.avg_attempts_repaired,
            model.repaired_attempts_sum / model.repaired,
        )
        self.assertEqual(
            model.avg_successful_line_attempts,
            model.successful_line_attempts_sum
            / model.successful_line_attempts_checked,
        )
        self.assertEqual(
            model.fault_line_rate,
            model.fault_line_modified / model.fault_line_checked,
        )
        self.assertEqual(model.repair_success_rate, 0.5)
        self.assertEqual(model.avg_attempts_repaired, 1.75)
        self.assertEqual(model.avg_successful_line_attempts, 5 / 3)

        markdown = md_out.read_text(encoding="utf-8")
        expected_row = (
            "| " + " | ".join(EXPECTED_METRICS[column] for column in CSV_COLUMNS) + " |"
        )
        expected_markdown_snippets = (
            "Repair Success Rate = repaired / total_records; denominator = total_records",
            "Cumulative Attempts (successful repairs) = sum(all attempts recorded for repaired samples) / repaired; denominator = repaired.",
            "Paper-compatible Avg Attempts / Success = sum(verified attempt index of successful line, 1..3) / successful_line_attempts_checked; denominator = repaired samples",
            "Real Fault Line Rate = fault_line_modified / fault_line_checked; denominator = repaired records",
            expected_row,
            "- corrupt_ledger_lines: 1",
            "- invalid_ledger_records (model unassigned): 0",
            "- invalid_samples: 1",
            "- missing_records: 1",
            "- corrupt_record_lines: 2",
            "- invalid_gt_rows: 0",
        )
        for snippet in expected_markdown_snippets:
            self.assertIn(snippet, markdown)

    def test_summary_script_consumes_a1_ledger_and_matches_module_report(self) -> None:
        _, _, _, module_csv, module_md = self.fixture.full_pipeline()
        script_out = self.fixture.root / "script-out"
        completed = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "summarize-repair.py"),
                "--input-dir",
                str(self.fixture.work_dir),
                "--faultloc-csv",
                str(self.fixture.csv_path),
                "--output-dir",
                str(script_out),
                "--models",
                MODEL_KEY,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        script_csv = script_out / "repair_summary.csv"
        script_md = script_out / "repair_summary.md"
        self.assertTrue(script_csv.is_file())
        self.assertTrue(script_md.is_file())
        self.assertEqual(script_csv.read_bytes(), module_csv.read_bytes())
        self.assertEqual(script_md.read_bytes(), module_md.read_bytes())
        with script_csv.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(rows, [EXPECTED_METRICS])

    def test_repeated_summary_reports_are_byte_identical(self) -> None:
        _, _, _, csv_first, md_first = self.fixture.full_pipeline()
        first_bytes = (csv_first.read_bytes(), md_first.read_bytes())

        self.fixture.clear_outputs()
        _, _, _, csv_second, md_second = self.fixture.full_pipeline()
        second_bytes = (csv_second.read_bytes(), md_second.read_bytes())

        self.assertEqual(first_bytes, second_bytes)

    def test_offline_guards_and_reports_omit_secrets_prompts_raw_responses(
        self,
    ) -> None:
        secret = "sk-e2e-offline-secret"
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": secret}, clear=False):
            with (
                mock.patch.object(
                    provider_module.OpenAICompatibleProvider,
                    "complete",
                    side_effect=AssertionError("real model call is forbidden"),
                ),
                mock.patch.object(
                    verifier_module.DafnyCliVerifier,
                    "verify",
                    side_effect=AssertionError("real Dafny call is forbidden"),
                ),
                mock.patch.object(
                    cli_module,
                    "load_dotenv",
                    side_effect=AssertionError(".env must not be read"),
                ),
                mock.patch.object(
                    SubprocessExecutor,
                    "__call__",
                    side_effect=AssertionError(
                        "subprocess executor must not be used"
                    ),
                ),
            ):
                _, executor, _, csv_out, md_out = self.fixture.full_pipeline()
        self.assertTrue(executor.providers)
        self.assertTrue(all(provider.prompts for provider in executor.providers))

        ledger_text = self.fixture.ledger_path.read_text(encoding="utf-8")
        report_text = csv_out.read_text(encoding="utf-8") + md_out.read_text(
            encoding="utf-8"
        )
        for text in (ledger_text, report_text):
            for forbidden in (
                "api_key",
                "OPENAI_API_KEY",
                "user_prompt",
                "system_prompt",
                "raw_response",
                "Prompt",
                secret,
                "`return -x;`",
                "`return -x + 1;`",
                "`return 0;`",
            ):
                self.assertNotIn(forbidden, text)

        for record_file in sorted(self.fixture.work_dir.rglob("repair_record.jsonl")):
            record_text = record_file.read_text(encoding="utf-8")
            self.assertNotIn(secret, record_text)
            self.assertNotIn("api_key", record_text)

    def test_fixture_files_stay_in_temp_dir_and_are_cleaned_up(self) -> None:
        repo_entries_before = {path.name for path in REPO_ROOT.iterdir()}
        temp_root = Path(tempfile.mkdtemp())
        try:
            fixture = E2EFixture(temp_root)
            fixture.write()
            fixture.full_pipeline()
            self.assertTrue(fixture.work_dir.is_relative_to(temp_root))
            self.assertTrue(fixture.csv_path.is_relative_to(temp_root))
            self.assertTrue(fixture.ledger_path.is_file())
        finally:
            for path in sorted(temp_root.rglob("*"), reverse=True):
                if path.is_file() or path.is_symlink():
                    path.unlink()
                elif path.is_dir():
                    path.rmdir()
            temp_root.rmdir()
        self.assertFalse(temp_root.exists())
        self.assertEqual(
            {path.name for path in REPO_ROOT.iterdir()}, repo_entries_before
        )


if __name__ == "__main__":
    unittest.main()
