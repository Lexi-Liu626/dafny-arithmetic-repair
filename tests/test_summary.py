from __future__ import annotations

import contextlib
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dafny_repair.summary import (  # noqa: E402
    main as summary_main,
    summarize_ledger,
    write_csv_report,
    write_markdown_report,
)


def write_jsonl(path: Path, rows: list[object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            if isinstance(row, str):
                stream.write(row + "\n")
            else:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def ledger_record(
    name: str,
    model_key: str,
    status: str,
    *,
    record_path: str = "",
    attempts: int = 0,
    suspicious_lines: list[int] | None = None,
) -> dict[str, object]:
    return {
        "name": name,
        "model_key": model_key,
        "status": status,
        "exit_code": 0 if status == "repaired" else 1,
        "duration": 0.0,
        "suspicious_lines": suspicious_lines or [],
        "record_path": record_path,
        "attempts": attempts,
        "stop_reason": status,
        "stdout_tail": "",
        "stderr_tail": "",
    }


class SummaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.input_dir = self.root / "input"
        self.input_dir.mkdir()
        self.csv_path = self.root / "faultloc_repro.csv"
        with self.csv_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["Name", "GtLine"])
            writer.writeheader()
            writer.writerow({"Name": "sample-ok", "GtLine": "4"})
            writer.writerow({"Name": "sample-fail", "GtLine": "10"})
            writer.writerow({"Name": "sample-timeout", "GtLine": "7"})
            writer.writerow({"Name": "sample-missing", "GtLine": "9"})
            writer.writerow({"Name": "sample-corrupt", "GtLine": "12"})

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def record_file(self, sample: str, model: str) -> Path:
        return self.input_dir / sample / model / "repair_record.jsonl"

    def report_for(self, models: list[str] | None = None):
        return summarize_ledger(
            self.input_dir,
            faultloc_csv=self.csv_path,
            models=models,
        )

    def test_success_records_repaired_rate_attempts_and_fault_line_hit(self) -> None:
        record_path = self.record_file("sample-ok", "gpt-4o-mini")
        write_jsonl(
            record_path,
            [
                {
                    "model_key": "gpt-4o-mini",
                    "suspicious_line": 4,
                    "attempt": 1,
                    "verified": True,
                    "status": "verified",
                }
            ],
        )
        write_jsonl(
            self.input_dir / "batch_records.jsonl",
            [
                ledger_record(
                    "sample-ok",
                    "gpt-4o-mini",
                    "repaired",
                    record_path=str(record_path),
                    attempts=1,
                    suspicious_lines=[4],
                )
            ],
        )
        report = self.report_for()
        self.assertEqual(len(report.models), 1)
        model = report.models[0]
        self.assertEqual(model.total_records, 1)
        self.assertEqual(model.counts["repaired"], 1)
        self.assertEqual(model.repair_success_rate, 1.0)
        self.assertEqual(model.avg_attempts_repaired, 1.0)
        self.assertEqual(model.successful_line_attempts_sum, 1)
        self.assertEqual(model.successful_line_attempts_checked, 1)
        self.assertEqual(model.avg_successful_line_attempts, 1.0)
        self.assertEqual(model.successful_line_attempt_1, 1)
        self.assertEqual(model.successful_line_attempt_2, 0)
        self.assertEqual(model.successful_line_attempt_3, 0)
        self.assertEqual(model.successful_line_attempt_unavailable, 0)
        self.assertEqual(model.fault_line_checked, 1)
        self.assertEqual(model.fault_line_modified, 1)
        self.assertEqual(model.fault_line_rate, 1.0)
        self.assertEqual(model.missing_records, 0)
        self.assertEqual(model.corrupt_record_lines, 0)

    def test_three_failures_are_counted_as_failed(self) -> None:
        record_path = self.record_file("sample-fail", "llama3")
        write_jsonl(
            record_path,
            [
                {"suspicious_line": 10, "attempt": i, "verified": False,
                 "status": "verification_failed"}
                for i in (1, 2, 3)
            ],
        )
        write_jsonl(
            self.input_dir / "batch_records.jsonl",
            [
                ledger_record(
                    "sample-fail",
                    "llama3",
                    "failed",
                    record_path=str(record_path),
                    attempts=3,
                    suspicious_lines=[10],
                )
            ],
        )
        model = self.report_for().models[0]
        self.assertEqual(model.total_records, 1)
        self.assertEqual(model.counts["failed"], 1)
        self.assertEqual(model.counts["repaired"], 0)
        self.assertEqual(model.repair_success_rate, 0.0)
        self.assertIsNone(model.avg_attempts_repaired)
        self.assertIsNone(model.avg_successful_line_attempts)
        self.assertEqual(model.successful_line_attempts_checked, 0)
        self.assertEqual(model.fault_line_checked, 0)

    def test_timeout_is_counted_and_record_is_read(self) -> None:
        record_path = self.record_file("sample-timeout", "mistral7b")
        write_jsonl(
            record_path,
            [
                {"suspicious_line": 7, "attempt": 1, "verified": False,
                 "timed_out": True, "status": "verification_failed"}
            ],
        )
        write_jsonl(
            self.input_dir / "batch_records.jsonl",
            [
                ledger_record(
                    "sample-timeout",
                    "mistral7b",
                    "timeout",
                    record_path=str(record_path),
                    attempts=1,
                    suspicious_lines=[7],
                )
            ],
        )
        model = self.report_for().models[0]
        self.assertEqual(model.counts["timeout"], 1)
        self.assertEqual(model.missing_records, 0)
        self.assertEqual(model.total_records, 1)

    def test_missing_record_file_is_counted_without_crashing(self) -> None:
        missing_path = self.record_file("sample-missing", "gpt-4o-mini")
        write_jsonl(
            self.input_dir / "batch_records.jsonl",
            [
                ledger_record(
                    "sample-missing",
                    "gpt-4o-mini",
                    "repaired",
                    record_path=str(missing_path),
                    attempts=2,
                    suspicious_lines=[9],
                )
            ],
        )
        model = self.report_for().models[0]
        self.assertEqual(model.counts["repaired"], 1)
        self.assertEqual(model.missing_records, 1)
        self.assertEqual(model.avg_attempts_repaired, 2.0)
        self.assertIsNone(model.avg_successful_line_attempts)
        self.assertEqual(model.successful_line_attempts_checked, 0)
        self.assertEqual(model.successful_line_attempt_unavailable, 1)
        self.assertEqual(model.fault_line_unavailable, 1)
        self.assertEqual(model.fault_line_checked, 0)

    def test_paper_attempt_metric_uses_final_successful_line(self) -> None:
        record_path = self.record_file("sample-ok", "gpt-4o-mini")
        write_jsonl(
            record_path,
            [
                {"suspicious_line": 4, "attempt": 1, "verified": False,
                 "status": "verification_failed"},
                {"suspicious_line": 4, "attempt": 2, "verified": False,
                 "status": "verification_failed"},
                {"suspicious_line": 4, "attempt": 3, "verified": False,
                 "status": "verification_failed"},
                {"suspicious_line": 5, "attempt": 1, "verified": False,
                 "status": "verification_failed"},
                {"suspicious_line": 5, "attempt": 2, "verified": True,
                 "status": "verified"},
            ],
        )
        write_jsonl(
            self.input_dir / "batch_records.jsonl",
            [
                ledger_record(
                    "sample-ok",
                    "gpt-4o-mini",
                    "repaired",
                    record_path=str(record_path),
                    attempts=5,
                    suspicious_lines=[4, 5],
                )
            ],
        )
        model = self.report_for().models[0]

        # Preserve the existing cumulative-attempt metric.
        self.assertEqual(model.repaired_attempts_sum, 5)
        self.assertEqual(model.avg_attempts_repaired, 5.0)

        # Author-compatible metric: only the attempt index of successful line 5.
        self.assertEqual(model.successful_line_attempts_sum, 2)
        self.assertEqual(model.successful_line_attempts_checked, 1)
        self.assertEqual(model.avg_successful_line_attempts, 2.0)
        self.assertEqual(model.successful_line_attempt_2, 1)
        self.assertEqual(model.successful_line_attempt_unavailable, 0)

    def test_successful_line_attempt_distribution_counts_1_2_and_3(self) -> None:
        ledger_rows = []
        for sample, final_attempt in (
            ("sample-ok", 1),
            ("sample-fail", 2),
            ("sample-timeout", 3),
        ):
            record_path = self.record_file(sample, "gpt-4o-mini")
            attempts = [
                {
                    "suspicious_line": 4,
                    "attempt": number,
                    "verified": number == final_attempt,
                    "status": (
                        "verified"
                        if number == final_attempt
                        else "verification_failed"
                    ),
                }
                for number in range(1, final_attempt + 1)
            ]
            write_jsonl(record_path, attempts)
            ledger_rows.append(
                ledger_record(
                    sample,
                    "gpt-4o-mini",
                    "repaired",
                    record_path=str(record_path),
                    attempts=final_attempt,
                )
            )
        write_jsonl(self.input_dir / "batch_records.jsonl", ledger_rows)

        model = self.report_for().models[0]
        self.assertEqual(model.successful_line_attempts_sum, 6)
        self.assertEqual(model.successful_line_attempts_checked, 3)
        self.assertEqual(model.avg_successful_line_attempts, 2.0)
        self.assertEqual(model.successful_line_attempt_1, 1)
        self.assertEqual(model.successful_line_attempt_2, 1)
        self.assertEqual(model.successful_line_attempt_3, 1)
        self.assertEqual(model.successful_line_attempt_unavailable, 0)

    def test_corrupt_record_lines_and_ledger_lines_are_counted(self) -> None:
        record_path = self.record_file("sample-corrupt", "gpt-4o-mini")
        write_jsonl(
            record_path,
            [
                "{not-json",
                "[1, 2, 3]",
                {"suspicious_line": 12, "attempt": 2, "verified": True,
                 "status": "verified"},
            ],
        )
        ledger_path = self.input_dir / "batch_records.jsonl"
        write_jsonl(
            ledger_path,
            [
                "not a json line",
                {"name": "invalid-no-status", "model_key": "gpt-4o-mini"},
                ledger_record(
                    "sample-corrupt",
                    "gpt-4o-mini",
                    "repaired",
                    record_path=str(record_path),
                    attempts=2,
                    suspicious_lines=[12],
                ),
            ],
        )
        report = self.report_for()
        model = report.models[0]
        self.assertEqual(model.total_records, 1)
        self.assertEqual(model.counts["repaired"], 1)
        self.assertEqual(model.corrupt_record_lines, 2)
        self.assertEqual(model.invalid_samples, 1)
        self.assertEqual(report.corrupt_ledger_lines, 1)
        self.assertEqual(model.fault_line_checked, 1)
        self.assertEqual(model.fault_line_modified, 1)

    def test_invalid_only_model_counts_are_not_lost(self) -> None:
        write_jsonl(
            self.input_dir / "batch_records.jsonl",
            [
                {"name": "invalid-no-status-1", "model_key": "only-invalid"},
                {"name": "invalid-no-status-2", "model_key": "only-invalid"},
            ],
        )
        report = self.report_for()
        self.assertEqual([m.model_key for m in report.models], ["only-invalid"])
        model = report.models[0]
        self.assertEqual(model.total_records, 0)
        self.assertEqual(model.counts["repaired"], 0)
        self.assertEqual(model.invalid_samples, 2)
        self.assertEqual(report.invalid_samples, 2)

    def test_report_omits_sensitive_prompt_and_raw_response_fields(self) -> None:
        record_path = self.record_file("sample-ok", "gpt-4o-mini")
        secret = "sk-test-secret-do-not-output"
        write_jsonl(
            record_path,
            [
                {
                    "suspicious_line": 4,
                    "attempt": 1,
                    "verified": True,
                    "status": "verified",
                    "raw_response": "RAW_RESPONSE_SENTINEL " + secret,
                    "user_prompt": "PROMPT_SENTINEL " + secret,
                    "system_prompt": "SYSTEM_SENTINEL " + secret,
                    "api_key": secret,
                }
            ],
        )
        write_jsonl(
            self.input_dir / "batch_records.jsonl",
            [
                ledger_record(
                    "sample-ok",
                    "gpt-4o-mini",
                    "repaired",
                    record_path=str(record_path),
                    attempts=1,
                    suspicious_lines=[4],
                )
            ],
        )
        report = self.report_for()
        csv_out = self.root / "out" / "summary.csv"
        md_out = self.root / "out" / "summary.md"
        write_csv_report(report, csv_out)
        write_markdown_report(report, md_out)
        combined = csv_out.read_text(encoding="utf-8") + md_out.read_text(
            encoding="utf-8"
        )
        for forbidden in (
            "RAW_RESPONSE_SENTINEL",
            "PROMPT_SENTINEL",
            "SYSTEM_SENTINEL",
            secret,
            "raw_response",
            "user_prompt",
        ):
            self.assertNotIn(forbidden, combined)
        self.assertIn("Repair Success Rate", md_out.read_text(encoding="utf-8"))
        self.assertIn("分母", md_out.read_text(encoding="utf-8"))

    def test_model_filter_and_repeated_run_outputs_are_identical(self) -> None:
        rows = []
        for model in ("gpt-4o-mini", "llama3"):
            record_path = self.record_file("sample-ok", model)
            write_jsonl(
                record_path,
                [{"suspicious_line": 4, "attempt": 1, "verified": True,
                  "status": "verified"}],
            )
            rows.append(
                ledger_record(
                    "sample-ok",
                    model,
                    "repaired",
                    record_path=str(record_path),
                    attempts=1,
                    suspicious_lines=[4],
                )
            )
        write_jsonl(self.input_dir / "batch_records.jsonl", rows)
        filtered = self.report_for(models=["llama3"])
        self.assertEqual([m.model_key for m in filtered.models], ["llama3"])

        report1 = self.report_for()
        csv1 = self.root / "run1.csv"
        md1 = self.root / "run1.md"
        write_csv_report(report1, csv1)
        write_markdown_report(report1, md1)

        report2 = self.report_for()
        csv2 = self.root / "run2.csv"
        md2 = self.root / "run2.md"
        write_csv_report(report2, csv2)
        write_markdown_report(report2, md2)
        self.assertEqual(csv1.read_bytes(), csv2.read_bytes())
        self.assertEqual(md1.read_bytes(), md2.read_bytes())

    def test_cli_writes_csv_and_markdown_and_errors_on_missing_ledger(self) -> None:
        record_path = self.record_file("sample-ok", "gpt-4o-mini")
        write_jsonl(
            record_path,
            [{"suspicious_line": 4, "attempt": 1, "verified": True,
              "status": "verified"}],
        )
        write_jsonl(
            self.input_dir / "batch_records.jsonl",
            [
                ledger_record(
                    "sample-ok",
                    "gpt-4o-mini",
                    "repaired",
                    record_path=str(record_path),
                    attempts=1,
                    suspicious_lines=[4],
                )
            ],
        )
        out_dir = self.root / "cli-out"
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = summary_main(
                [
                    "--input-dir",
                    str(self.input_dir),
                    "--faultloc-csv",
                    str(self.csv_path),
                    "--output-dir",
                    str(out_dir),
                    "--models",
                    "gpt-4o-mini",
                ]
            )
        self.assertEqual(rc, 0)
        self.assertTrue((out_dir / "repair_summary.csv").is_file())
        self.assertTrue((out_dir / "repair_summary.md").is_file())
        with (out_dir / "repair_summary.csv").open(
            encoding="utf-8", newline=""
        ) as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["model_key"], "gpt-4o-mini")
        self.assertEqual(rows[0]["repaired"], "1")

        stderr2 = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(
            stderr2
        ):
            rc2 = summary_main(
                [
                    "--input-dir",
                    str(self.root / "missing-dir"),
                    "--output-dir",
                    str(out_dir),
                ]
            )
        self.assertNotEqual(rc2, 0)
        self.assertIn("ledger", stderr2.getvalue().lower())

    def test_script_help_exits_zero(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        completed = subprocess.run(
            [
                sys.executable,
                str(repo_root / "scripts" / "summarize-repair.py"),
                "--help",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        self.assertEqual(completed.returncode, 0)
        self.assertIn("--input-dir", completed.stdout)
        self.assertIn("--models", completed.stdout)


if __name__ == "__main__":
    unittest.main()
