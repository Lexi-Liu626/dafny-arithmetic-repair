from __future__ import annotations

import contextlib
import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dafny_repair.batch import (  # noqa: E402
    BatchPlanItem,
    BatchRunner,
    ExecutionOutcome,
    SubprocessExecutor,
    main as batch_main,
)
from dafny_repair.config import get_model_profile  # noqa: E402
from dafny_repair.provider import ProviderError  # noqa: E402
from dafny_repair.verifier import VerificationResult  # noqa: E402
from dafny_repair.workflow import RepairExecutionError, RepairWorkflow  # noqa: E402

SOURCE_TEXT = (
    "method abs(x: int) returns (res: int)\n"
    "  ensures x < 0 ==> res == -x\n"
    "{\n"
    "  if x < 0 { return x * 1; }\n"
    "  return x;\n"
    "}\n"
)

REQUIRED_FIELDS = {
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


class ScriptedProvider:
    def __init__(self, responses: list[str | Exception]) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []

    def complete(self, user_prompt: str) -> str:
        self.prompts.append(user_prompt)
        index = len(self.prompts) - 1
        response = self.responses[index] if index < len(self.responses) else self.responses[-1]
        if isinstance(response, Exception):
            raise response
        return response


class ScriptedVerifier:
    def __init__(self, outcomes: list[bool]) -> None:
        self.outcomes = list(outcomes)
        self.candidates: list[str] = []

    def verify(self, candidate_path: Path, working_dir: Path) -> VerificationResult:
        with candidate_path.open(encoding="utf-8", newline="") as stream:
            self.candidates.append(stream.read())
        index = len(self.candidates) - 1
        outcome = self.outcomes[index] if index < len(self.outcomes) else self.outcomes[-1]
        return VerificationResult(
            ok=outcome,
            exit_code=0 if outcome else 4,
            timed_out=False,
            duration_seconds=0.1,
            stdout="ok" if outcome else "failed",
            stderr="",
        )


class InProcessWorkflowExecutor:
    def __init__(
        self,
        *,
        default_responses: list[str | Exception] | None = None,
        default_outcomes: list[bool] | None = None,
        scenarios: dict[str, tuple[list[str | Exception], list[bool]]] | None = None,
    ) -> None:
        self.default_responses = list(default_responses or [])
        self.default_outcomes = list(default_outcomes or [])
        self.scenarios = scenarios or {}
        self.calls: list[tuple[str, str]] = []
        self.providers: list[ScriptedProvider] = []
        self.verifiers: list[ScriptedVerifier] = []

    def __call__(self, item: BatchPlanItem) -> ExecutionOutcome:
        self.calls.append((item.name, item.model_key))
        if item.name in self.scenarios:
            responses, outcomes = self.scenarios[item.name]
            responses = list(responses)
            outcomes = list(outcomes)
        else:
            responses = list(self.default_responses)
            outcomes = list(self.default_outcomes)
        provider = ScriptedProvider(responses)
        verifier = ScriptedVerifier(outcomes)
        self.providers.append(provider)
        self.verifiers.append(verifier)
        started = time.monotonic()
        workflow = RepairWorkflow(
            source_path=item.source_path,
            suspicious_lines=item.suspicious_lines,
            model=get_model_profile(item.model_key),
            provider=provider,
            verifier=verifier,
            work_dir=item.record_path.parent,
            record_path=item.record_path,
            max_attempts=3,
        )
        try:
            result = workflow.run()
        except RepairExecutionError as exc:
            return ExecutionOutcome(
                exit_code=2,
                stdout="",
                stderr=f"ERROR: {exc}",
                duration=round(time.monotonic() - started, 4),
                timed_out=False,
            )
        summary = result.summary_dict()
        return ExecutionOutcome(
            exit_code=0 if result.repaired else 1,
            stdout=json.dumps(summary, ensure_ascii=False),
            stderr="",
            duration=round(time.monotonic() - started, 4),
            timed_out=False,
        )


class BatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.csv = self.root / "faultloc_repro.csv"
        self.source_dir = self.root / "sources"
        self.faultloc_dir = self.root / "faultloc"
        self.work_dir = self.root / "work"
        self.source_dir.mkdir()
        self.faultloc_dir.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_csv(self, rows: list[tuple[str, str]]) -> None:
        with self.csv.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["Name", "LocLines"])
            writer.writeheader()
            for name, loc_lines in rows:
                writer.writerow({"Name": name, "LocLines": loc_lines})

    def add_source(self, name: str, text: str = SOURCE_TEXT) -> Path:
        path = self.source_dir / f"{name}.dfy"
        path.write_text(text, encoding="utf-8")
        return path

    def add_faultloc(self, name: str, text: str) -> Path:
        path = self.faultloc_dir / f"{name}.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def runner(
        self,
        *,
        models: tuple[str, ...] = ("gpt-4o-mini",),
        names: list[str] | None = None,
        limit: int = 0,
        retry_failed: bool = False,
        sample_timeout: float = 5.0,
        executor=None,
    ) -> BatchRunner:
        return BatchRunner(
            csv_path=self.csv,
            source_dir=self.source_dir,
            faultloc_dir=self.faultloc_dir,
            work_dir=self.work_dir,
            model_keys=list(models),
            names=names,
            limit=limit,
            sample_timeout=sample_timeout,
            retry_failed=retry_failed,
            executor=executor,
        )

    def ledger_records(self) -> list[dict[str, object]]:
        path = self.work_dir / "batch_records.jsonl"
        if not path.is_file():
            return []
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def test_repaired_record_fields_and_no_sensitive_content(self) -> None:
        self.write_csv([("sample-a", "4")])
        self.add_source("sample-a")
        raw_response = "```dafny\nreturn -x;\n```"
        executor = InProcessWorkflowExecutor(
            default_responses=[raw_response],
            default_outcomes=[True],
        )
        secret = "sk-secret-batch-test-do-not-leak"
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": secret}, clear=False):
            records = self.runner(executor=executor).run()

        self.assertEqual(len(records), 1)
        record = records[0].to_dict()
        self.assertEqual(set(record), REQUIRED_FIELDS)
        self.assertEqual(record["name"], "sample-a")
        self.assertEqual(record["model_key"], "gpt-4o-mini")
        self.assertEqual(record["status"], "repaired")
        self.assertEqual(record["exit_code"], 0)
        self.assertEqual(record["attempts"], 1)
        self.assertEqual(record["stop_reason"], "verified_candidate")
        self.assertEqual(record["suspicious_lines"], [4])
        self.assertGreaterEqual(record["duration"], 0.0)
        self.assertTrue(Path(record["record_path"]).is_file())
        self.assertLessEqual(len(record["stdout_tail"]), 2000)
        self.assertLessEqual(len(record["stderr_tail"]), 2000)

        serialized = json.dumps(record, ensure_ascii=False)
        for forbidden in (
            "api_key",
            "system_prompt",
            "user_prompt",
            "raw_response",
            secret,
            raw_response,
            "fixed line:",
        ):
            self.assertNotIn(forbidden, serialized)
        self.assertEqual(self.ledger_records(), [record])

    def test_three_failures_are_recorded_as_failed(self) -> None:
        self.write_csv([("sample-fail", "4")])
        self.add_source("sample-fail")
        executor = InProcessWorkflowExecutor(
            default_responses=["return 0;", "return 1;", "return 2;"],
            default_outcomes=[False, False, False],
        )
        records = self.runner(executor=executor).run()

        self.assertEqual(len(records), 1)
        record = records[0].to_dict()
        self.assertEqual(record["status"], "failed")
        self.assertEqual(record["exit_code"], 1)
        self.assertEqual(record["attempts"], 3)
        self.assertEqual(record["stop_reason"], "attempts_exhausted")
        self.assertEqual(len(executor.providers[0].prompts), 3)
        self.assertEqual(len(set(executor.providers[0].prompts)), 1)

    def test_no_localization_never_calls_provider(self) -> None:
        self.write_csv([("sample-no-loc", "")])
        self.add_source("sample-no-loc")
        executor = InProcessWorkflowExecutor(
            default_responses=["unused"],
            default_outcomes=[True],
        )
        records = self.runner(executor=executor).run()

        self.assertEqual(len(records), 1)
        record = records[0].to_dict()
        self.assertEqual(record["status"], "no_localization")
        self.assertIsNone(record["exit_code"])
        self.assertEqual(record["attempts"], 0)
        self.assertEqual(record["suspicious_lines"], [])
        self.assertEqual(record["stop_reason"], "no_localization")
        self.assertEqual(record["record_path"], "")
        self.assertEqual(executor.calls, [])
        self.assertEqual(executor.providers, [])
        self.assertEqual(len(self.ledger_records()), 1)

    def test_model_exception_is_recorded_as_error(self) -> None:
        self.write_csv([("sample-error", "4")])
        self.add_source("sample-error")
        executor = InProcessWorkflowExecutor(
            default_responses=[ProviderError("network down")],
            default_outcomes=[],
        )
        records = self.runner(executor=executor).run()

        self.assertEqual(len(records), 1)
        record = records[0].to_dict()
        self.assertEqual(record["status"], "error")
        self.assertEqual(record["exit_code"], 2)
        self.assertEqual(record["attempts"], 1)
        self.assertEqual(record["stop_reason"], "provider_error")
        self.assertIn("network down", record["stderr_tail"])

    def test_filter_by_names_models_and_limit(self) -> None:
        self.write_csv([("a", "4"), ("b", "4"), ("c", "4")])
        for name in ("a", "b", "c"):
            self.add_source(name)

        plan = self.runner(
            names=["a", "c"],
            models=("gpt-4o-mini", "llama3"),
            limit=1,
        ).build_plan()
        self.assertEqual(
            [(item.name, item.model_key) for item in plan],
            [("a", "gpt-4o-mini"), ("a", "llama3")],
        )

        executor = InProcessWorkflowExecutor(
            default_responses=["```\nreturn -x;\n```"],
            default_outcomes=[True],
        )
        records = self.runner(
            names=["b"],
            models=("mistral7b",),
            executor=executor,
        ).run()
        self.assertEqual(
            [(record.name, record.model_key) for record in records],
            [("b", "mistral7b")],
        )
        self.assertEqual(executor.calls, [("b", "mistral7b")])

    def test_localization_source_precedence(self) -> None:
        self.write_csv(
            [
                ("prefer-txt", "1;2"),
                ("fallback-csv", "4;5"),
                ("empty-all", ""),
            ]
        )
        for name in ("prefer-txt", "fallback-csv", "empty-all"):
            self.add_source(name)
        self.add_faultloc("prefer-txt", "7;8")
        self.add_faultloc("empty-all", "   ")

        plan = self.runner().build_plan()
        by_name = {item.name: item for item in plan}
        self.assertEqual(by_name["prefer-txt"].suspicious_lines, (7, 8))
        self.assertEqual(by_name["prefer-txt"].localization_source, "faultloc_file")
        self.assertEqual(by_name["prefer-txt"].plan_status, "run")
        self.assertEqual(by_name["fallback-csv"].suspicious_lines, (4, 5))
        self.assertEqual(by_name["fallback-csv"].localization_source, "csv")
        self.assertEqual(by_name["empty-all"].plan_status, "no_localization")
        self.assertEqual(by_name["empty-all"].suspicious_lines, ())

    def test_resume_skips_completed_keys_and_retry_failed_reruns(self) -> None:
        self.write_csv([("a", "4"), ("b", "4")])
        for name in ("a", "b"):
            self.add_source(name)

        first = InProcessWorkflowExecutor(
            default_responses=["```\nreturn -x;\n```"],
            default_outcomes=[True],
        )
        first_records = self.runner(executor=first).run()
        self.assertEqual(
            [(record.name, record.model_key) for record in first_records],
            [("a", "gpt-4o-mini"), ("b", "gpt-4o-mini")],
        )

        second = InProcessWorkflowExecutor(
            default_responses=["```\nreturn -x;\n```"],
            default_outcomes=[True],
        )
        second_records = self.runner(executor=second).run()
        self.assertEqual(second_records, [])
        self.assertEqual(second.calls, [])
        self.assertEqual(len(self.ledger_records()), 2)

        failed_record = {
            "name": "a",
            "model_key": "gpt-4o-mini",
            "status": "failed",
            "exit_code": 1,
            "duration": 0.1,
            "suspicious_lines": [4],
            "record_path": "",
            "attempts": 3,
            "stop_reason": "attempts_exhausted",
            "stdout_tail": "",
            "stderr_tail": "",
        }
        ledger_path = self.work_dir / "batch_records.jsonl"
        with ledger_path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(failed_record, ensure_ascii=False) + "\n")

        skipped = InProcessWorkflowExecutor(
            default_responses=["```\nreturn -x;\n```"],
            default_outcomes=[True],
        )
        self.assertEqual(self.runner(executor=skipped).run(), [])
        self.assertEqual(skipped.calls, [])

        retried = InProcessWorkflowExecutor(
            default_responses=["```\nreturn -x;\n```"],
            default_outcomes=[True],
        )
        retry_records = self.runner(
            executor=retried, retry_failed=True
        ).run()
        self.assertEqual(
            [(record.name, record.model_key, record.status) for record in retry_records],
            [("a", "gpt-4o-mini", "repaired")],
        )
        self.assertEqual(retried.calls, [("a", "gpt-4o-mini")])

    def test_timeout_is_recorded_and_batch_continues(self) -> None:
        self.write_csv([("slow", "4"), ("fast", "4")])
        for name in ("slow", "fast"):
            self.add_source(name)

        class TimeoutThenSuccessExecutor:
            def __init__(self) -> None:
                self.calls: list[tuple[str, str]] = []

            def __call__(self, item: BatchPlanItem) -> ExecutionOutcome:
                self.calls.append((item.name, item.model_key))
                if item.name == "slow":
                    return ExecutionOutcome(
                        exit_code=None,
                        stdout="partial",
                        stderr="timed out",
                        duration=0.5,
                        timed_out=True,
                    )
                return ExecutionOutcome(
                    exit_code=0,
                    stdout=json.dumps(
                        {
                            "attempt_count": 1,
                            "stop_reason": "verified_candidate",
                        }
                    ),
                    stderr="",
                    duration=0.2,
                    timed_out=False,
                )

        executor = TimeoutThenSuccessExecutor()
        records = self.runner(executor=executor, sample_timeout=0.5).run()
        self.assertEqual(
            [(record.name, record.status) for record in records],
            [("slow", "timeout"), ("fast", "repaired")],
        )
        self.assertEqual(
            executor.calls,
            [("slow", "gpt-4o-mini"), ("fast", "gpt-4o-mini")],
        )
        timeout_record = records[0].to_dict()
        self.assertIsNone(timeout_record["exit_code"])
        self.assertEqual(timeout_record["stop_reason"], "timeout")
        self.assertEqual(timeout_record["stdout_tail"], "partial")
        self.assertEqual(timeout_record["stderr_tail"], "timed out")

    def test_subprocess_executor_times_out_and_passes_args_as_list(self) -> None:
        slow_script = self.root / "slow_child.py"
        slow_script.write_text("import time\ntime.sleep(10)\n", encoding="utf-8")
        slow_item = BatchPlanItem(
            name="slow",
            model_key="gpt-4o-mini",
            source_path=self.source_dir / "slow.dfy",
            suspicious_lines=(4,),
            localization_source="csv",
            record_path=self.work_dir / "slow" / "gpt-4o-mini" / "repair_record.jsonl",
            plan_status="run",
            skip_reason="",
        )
        started = time.monotonic()
        outcome = SubprocessExecutor(
            script_path=slow_script, timeout=0.3
        )(slow_item)
        elapsed = time.monotonic() - started
        self.assertTrue(outcome.timed_out)
        self.assertIsNone(outcome.exit_code)
        self.assertLess(elapsed, 5.0)

        echo_script = self.root / "echo_child.py"
        echo_script.write_text(
            "import json, sys\n"
            "print(json.dumps({'argv': sys.argv[1:], "
            "'attempt_count': 1, 'stop_reason': 'verified_candidate'}))\n",
            encoding="utf-8",
        )
        spaced_name = "name with space"
        spaced_source = self.source_dir / f"{spaced_name}.dfy"
        spaced_item = BatchPlanItem(
            name=spaced_name,
            model_key="llama3",
            source_path=spaced_source,
            suspicious_lines=(4, 5),
            localization_source="csv",
            record_path=self.work_dir
            / spaced_name
            / "llama3"
            / "repair_record.jsonl",
            plan_status="run",
            skip_reason="",
        )
        ok_outcome = SubprocessExecutor(
            script_path=echo_script, timeout=5
        )(spaced_item)
        self.assertEqual(ok_outcome.exit_code, 0)
        self.assertFalse(ok_outcome.timed_out)
        payload = json.loads(ok_outcome.stdout)
        argv = payload["argv"]
        self.assertIn(str(spaced_item.source_path), argv)
        self.assertIn("4;5", argv)
        self.assertIn("llama3", argv)
        self.assertIn(str(spaced_item.record_path), argv)

    def test_source_missing_is_recorded_without_stopping_batch(self) -> None:
        self.write_csv([("missing", "4"), ("present", "4")])
        self.add_source("present")
        executor = InProcessWorkflowExecutor(
            default_responses=["```\nreturn -x;\n```"],
            default_outcomes=[True],
        )
        records = self.runner(executor=executor).run()

        self.assertEqual(
            [(record.name, record.status) for record in records],
            [("missing", "source_missing"), ("present", "repaired")],
        )
        missing = records[0].to_dict()
        self.assertEqual(set(missing), REQUIRED_FIELDS)
        self.assertIsNone(missing["exit_code"])
        self.assertEqual(missing["attempts"], 0)
        self.assertEqual(missing["stop_reason"], "source_missing")
        self.assertEqual(executor.calls, [("present", "gpt-4o-mini")])
        self.assertEqual(len(self.ledger_records()), 2)

    def test_record_tails_are_truncated_to_2000_chars(self) -> None:
        self.write_csv([("long-output", "4")])
        self.add_source("long-output")
        big_stdout = "S" * 2500 + "TAIL"
        big_stderr = "E" * 2500 + "ERR"

        class BigOutputExecutor:
            def __call__(self, item: BatchPlanItem) -> ExecutionOutcome:
                return ExecutionOutcome(
                    exit_code=1,
                    stdout=big_stdout,
                    stderr=big_stderr,
                    duration=0.3,
                    timed_out=False,
                )

        records = self.runner(executor=BigOutputExecutor()).run()
        record = records[0].to_dict()
        self.assertEqual(set(record), REQUIRED_FIELDS)
        self.assertEqual(record["status"], "failed")
        self.assertEqual(record["stop_reason"], "attempts_exhausted")
        self.assertEqual(len(record["stdout_tail"]), 2000)
        self.assertEqual(len(record["stderr_tail"]), 2000)
        self.assertTrue(record["stdout_tail"].endswith("TAIL"))
        self.assertTrue(record["stderr_tail"].endswith("ERR"))

    def test_cli_missing_csv_or_source_dir_exits_nonzero(self) -> None:
        self.write_csv([("a", "4")])
        self.add_source("a")

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(
            io.StringIO()
        ):
            rc = batch_main(
                [
                    "--csv",
                    str(self.root / "missing.csv"),
                    "--source-dir",
                    str(self.source_dir),
                    "--work-dir",
                    str(self.work_dir),
                ]
            )
        self.assertNotEqual(rc, 0)
        self.assertIn("CSV", stderr.getvalue())

        stderr2 = io.StringIO()
        with contextlib.redirect_stderr(stderr2), contextlib.redirect_stdout(
            io.StringIO()
        ):
            rc2 = batch_main(
                [
                    "--csv",
                    str(self.csv),
                    "--source-dir",
                    str(self.root / "missing-sources"),
                    "--work-dir",
                    str(self.work_dir),
                ]
            )
        self.assertNotEqual(rc2, 0)
        self.assertIn("source directory", stderr2.getvalue().lower())

    def test_cli_dry_run_prints_plan_without_running_or_writing_ledger(self) -> None:
        self.write_csv([("sample-plan", "4")])
        self.add_source("sample-plan")
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = batch_main(
                [
                    "--csv",
                    str(self.csv),
                    "--source-dir",
                    str(self.source_dir),
                    "--faultloc-dir",
                    str(self.faultloc_dir),
                    "--work-dir",
                    str(self.work_dir),
                    "--dry-run",
                ]
            )
        self.assertEqual(rc, 0)
        self.assertEqual(stderr.getvalue(), "")
        text = stdout.getvalue()
        self.assertIn("DRY-RUN", text)
        self.assertIn("sample-plan", text)
        self.assertIn("run", text)
        self.assertFalse((self.work_dir / "batch_records.jsonl").exists())

    def test_script_help_exits_zero(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        completed = subprocess.run(
            [
                sys.executable,
                str(repo_root / "scripts" / "run-batch-repair.py"),
                "--help",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        self.assertEqual(completed.returncode, 0)
        self.assertIn("--sample-timeout", completed.stdout)
        self.assertIn("--dry-run", completed.stdout)


if __name__ == "__main__":
    unittest.main()