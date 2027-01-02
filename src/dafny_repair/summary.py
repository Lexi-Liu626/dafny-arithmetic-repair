"""Offline summary of batch repair experiment ledgers and per-sample records."""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from typing import Iterable, Mapping, Sequence

from .batch import (
    LEDGER_FILENAME,
    STATUS_ERROR,
    STATUS_FAILED,
    STATUS_NO_LOCALIZATION,
    STATUS_REPAIRED,
    STATUS_SOURCE_MISSING,
    STATUS_TIMEOUT,
    STATUSES,
)
from .config import REPO_ROOT

DEFAULT_INPUT_DIR = REPO_ROOT / "runs" / "batch-repair"
DEFAULT_FAULTLOC_CSV = REPO_ROOT / "results" / "dataset" / "faultloc_repro.csv"
RECORDED_STATUSES = frozenset(
    {STATUS_REPAIRED, STATUS_FAILED, STATUS_ERROR, STATUS_TIMEOUT}
)
CSV_COLUMNS = (
    "model_key",
    "total_records",
    "repaired",
    "failed",
    "error",
    "timeout",
    "no_localization",
    "source_missing",
    "repair_success_rate",
    "repaired_attempts_sum",
    "avg_attempts_repaired",
    "successful_line_attempts_sum",
    "successful_line_attempts_checked",
    "avg_successful_line_attempts",
    "successful_line_attempt_1",
    "successful_line_attempt_2",
    "successful_line_attempt_3",
    "successful_line_attempt_unavailable",
    "fault_line_checked",
    "fault_line_modified",
    "fault_line_mismatch",
    "fault_line_unavailable",
    "fault_line_rate",
    "missing_records",
    "corrupt_record_lines",
    "invalid_samples",
)


class SummaryInputError(ValueError):
    """Raised when summary inputs are missing or invalid."""


@dataclass(frozen=True)
class ModelSummary:
    model_key: str
    counts: Mapping[str, int]
    repaired_attempts_sum: int
    successful_line_attempts_sum: int
    successful_line_attempts_checked: int
    successful_line_attempt_1: int
    successful_line_attempt_2: int
    successful_line_attempt_3: int
    successful_line_attempt_unavailable: int
    fault_line_checked: int
    fault_line_modified: int
    fault_line_mismatch: int
    fault_line_unavailable: int
    missing_records: int
    corrupt_record_lines: int
    invalid_samples: int

    @property
    def total_records(self) -> int:
        return sum(self.counts.get(status, 0) for status in STATUSES)

    @property
    def repaired(self) -> int:
        return self.counts.get(STATUS_REPAIRED, 0)

    @property
    def repair_success_rate(self) -> float | None:
        if self.total_records == 0:
            return None
        return self.repaired / self.total_records

    @property
    def avg_attempts_repaired(self) -> float | None:
        if self.repaired == 0:
            return None
        return self.repaired_attempts_sum / self.repaired

    @property
    def avg_successful_line_attempts(self) -> float | None:
        if self.successful_line_attempts_checked == 0:
            return None
        return (
            self.successful_line_attempts_sum
            / self.successful_line_attempts_checked
        )

    @property
    def fault_line_rate(self) -> float | None:
        if self.fault_line_checked == 0:
            return None
        return self.fault_line_modified / self.fault_line_checked


@dataclass(frozen=True)
class SummaryReport:
    models: tuple[ModelSummary, ...]
    corrupt_ledger_lines: int
    invalid_ledger_records: int
    invalid_gt_rows: int
    ledger_path: str
    faultloc_csv: str

    @property
    def missing_records(self) -> int:
        return sum(model.missing_records for model in self.models)

    @property
    def corrupt_record_lines(self) -> int:
        return sum(model.corrupt_record_lines for model in self.models)

    @property
    def invalid_samples(self) -> int:
        return sum(model.invalid_samples for model in self.models)


def _split_values(values: Iterable[str] | None) -> list[str] | None:
    if values is None:
        return None
    result: list[str] = []
    for value in values:
        for part in str(value).split(","):
            part = part.strip()
            if part and part not in result:
                result.append(part)
    return result


def _coerce_nonnegative_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, float) and value.is_integer() and value >= 0:
        return int(value)
    return None


def _coerce_line(value: object) -> int | None:
    parsed = _coerce_nonnegative_int(value)
    if parsed is None and isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            parsed = int(text)
    if parsed is None or parsed <= 0:
        return None
    return parsed


def _is_valid_ledger_record(row: object) -> bool:
    if not isinstance(row, dict):
        return False
    name = row.get("name")
    model_key = row.get("model_key")
    status = row.get("status")
    return (
        isinstance(name, str)
        and bool(name.strip())
        and isinstance(model_key, str)
        and bool(model_key.strip())
        and isinstance(status, str)
        and status in STATUSES
    )


def _read_ledger(
    path: Path, selected_models: set[str] | None
) -> tuple[dict[tuple[str, str], dict[str, object]], int, int, dict[str, int]]:
    records: dict[tuple[str, str], dict[str, object]] = {}
    corrupt_lines = 0
    unassigned_invalid = 0
    invalid_by_model: dict[str, int] = {}
    with path.open("r", encoding="utf-8", errors="replace") as stream:
        for raw_line in stream:
            line = raw_line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                corrupt_lines += 1
                continue
            if not isinstance(parsed, dict):
                corrupt_lines += 1
                continue
            model_key = parsed.get("model_key")
            valid_model = isinstance(model_key, str) and bool(model_key.strip())
            if selected_models is not None and (
                not valid_model or model_key not in selected_models
            ):
                if not valid_model:
                    unassigned_invalid += 1
                continue
            if not _is_valid_ledger_record(parsed):
                if valid_model:
                    invalid_by_model[model_key] = (
                        invalid_by_model.get(model_key, 0) + 1
                    )
                else:
                    unassigned_invalid += 1
                continue
            key = (str(parsed["name"]), str(model_key))
            records[key] = parsed
    return records, corrupt_lines, unassigned_invalid, invalid_by_model


def _load_gt_lines(path: Path) -> tuple[dict[str, int], int]:
    gt_lines: dict[str, int] = {}
    invalid_rows = 0
    if not path.is_file():
        return gt_lines, invalid_rows
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            fieldnames = reader.fieldnames or []
            if "Name" not in fieldnames or "GtLine" not in fieldnames:
                return gt_lines, 1
            for row in reader:
                raw_name = row.get("Name")
                name = "" if raw_name is None else str(raw_name).strip()
                line = _coerce_line(row.get("GtLine"))
                if not name or line is None:
                    invalid_rows += 1
                    continue
                if name not in gt_lines:
                    gt_lines[name] = line
    except OSError as exc:
        raise SummaryInputError(
            f"Cannot read fault localization CSV {path}: {exc}"
        ) from exc
    return gt_lines, invalid_rows


def _read_attempts(path: Path) -> tuple[list[dict[str, object]], int]:
    attempts: list[dict[str, object]] = []
    corrupt_lines = 0
    with path.open("r", encoding="utf-8", errors="replace") as stream:
        for raw_line in stream:
            line = raw_line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                corrupt_lines += 1
                continue
            if not isinstance(parsed, dict):
                corrupt_lines += 1
                continue
            attempts.append(parsed)
    return attempts, corrupt_lines


def _is_verified_attempt(attempt: dict[str, object]) -> bool:
    verified = attempt.get("verified")
    if verified is True:
        return True
    if verified is False:
        return False
    return attempt.get("status") == "verified"


def _verified_suspicious_line(attempts: Sequence[dict[str, object]]) -> int | None:
    for attempt in attempts:
        if _is_verified_attempt(attempt):
            line = _coerce_line(attempt.get("suspicious_line"))
            if line is not None:
                return line
    return None


def _verified_attempt_number(
    attempts: Sequence[dict[str, object]],
) -> int | None:
    for attempt in attempts:
        if _is_verified_attempt(attempt):
            value = _coerce_nonnegative_int(attempt.get("attempt"))
            if value is not None:
                return value
    return None


def _resolve_record_path(raw_path: object, input_dir: Path) -> Path | None:
    if not isinstance(raw_path, str):
        return None
    text = raw_path.strip()
    if not text:
        return None
    path = Path(text)
    if path.is_absolute():
        return path
    return input_dir / path


@dataclass
class _MutableModelStats:
    model_key: str
    counts: dict[str, int]
    repaired_attempts_sum: int = 0
    successful_line_attempts_sum: int = 0
    successful_line_attempts_checked: int = 0
    successful_line_attempt_1: int = 0
    successful_line_attempt_2: int = 0
    successful_line_attempt_3: int = 0
    successful_line_attempt_unavailable: int = 0
    fault_line_checked: int = 0
    fault_line_modified: int = 0
    fault_line_mismatch: int = 0
    fault_line_unavailable: int = 0
    missing_records: int = 0
    corrupt_record_lines: int = 0
    invalid_samples: int = 0


def _summarize_model_records(
    stats: _MutableModelStats,
    records: list[dict[str, object]],
    input_dir: Path,
    gt_lines: Mapping[str, int],
) -> None:
    for record in records:
        status = str(record["status"])
        stats.counts[status] = stats.counts.get(status, 0) + 1
        attempts_list: list[dict[str, object]] | None = None
        if status in RECORDED_STATUSES:
            record_path = _resolve_record_path(record.get("record_path"), input_dir)
            if record_path is None or not record_path.is_file():
                stats.missing_records += 1
            else:
                try:
                    attempts_list, corrupt = _read_attempts(record_path)
                    stats.corrupt_record_lines += corrupt
                except OSError:
                    stats.missing_records += 1
        if status != STATUS_REPAIRED:
            continue
        attempts = _coerce_nonnegative_int(record.get("attempts"))
        if attempts is None:
            attempts = len(attempts_list) if attempts_list is not None else 0
        stats.repaired_attempts_sum += attempts
        successful_attempt = (
            _verified_attempt_number(attempts_list)
            if attempts_list is not None
            else None
        )
        if successful_attempt in (1, 2, 3):
            stats.successful_line_attempts_sum += successful_attempt
            stats.successful_line_attempts_checked += 1
            if successful_attempt == 1:
                stats.successful_line_attempt_1 += 1
            elif successful_attempt == 2:
                stats.successful_line_attempt_2 += 1
            else:
                stats.successful_line_attempt_3 += 1
        else:
            stats.successful_line_attempt_unavailable += 1
        verified_line = (
            _verified_suspicious_line(attempts_list)
            if attempts_list is not None
            else None
        )
        gt_line = gt_lines.get(str(record["name"]))
        if verified_line is None or gt_line is None:
            stats.fault_line_unavailable += 1
            continue
        stats.fault_line_checked += 1
        if verified_line == gt_line:
            stats.fault_line_modified += 1
        else:
            stats.fault_line_mismatch += 1


def summarize_ledger(
    input_dir: str | Path,
    *,
    faultloc_csv: str | Path = DEFAULT_FAULTLOC_CSV,
    ledger_path: str | Path | None = None,
    models: Iterable[str] | None = None,
) -> SummaryReport:
    base_dir = Path(input_dir).expanduser()
    ledger = (
        Path(ledger_path).expanduser()
        if ledger_path is not None
        else base_dir / LEDGER_FILENAME
    )
    if not ledger.is_file():
        raise SummaryInputError(f"Ledger file not found: {ledger}")
    csv_path = Path(faultloc_csv).expanduser()
    selected_models = _split_values(models)
    selected_set = set(selected_models) if selected_models is not None else None
    try:
        records, corrupt_lines, invalid_unassigned, invalid_by_model = _read_ledger(
            ledger, selected_set
        )
    except OSError as exc:
        raise SummaryInputError(f"Cannot read ledger file {ledger}: {exc}") from exc
    gt_lines, invalid_gt_rows = _load_gt_lines(csv_path)

    grouped: dict[str, list[dict[str, object]]] = {}
    for (_, model_key), record in records.items():
        grouped.setdefault(model_key, []).append(record)

    summaries: list[ModelSummary] = []
    model_keys = sorted(set(grouped) | set(invalid_by_model))
    for model_key in model_keys:
        stats = _MutableModelStats(
            model_key=model_key,
            counts={status: 0 for status in STATUSES},
            invalid_samples=invalid_by_model.get(model_key, 0),
        )
        _summarize_model_records(
            stats, grouped.get(model_key, []), base_dir, gt_lines
        )
        summaries.append(
            ModelSummary(
                model_key=model_key,
                counts=dict(stats.counts),
                repaired_attempts_sum=stats.repaired_attempts_sum,
                successful_line_attempts_sum=(
                    stats.successful_line_attempts_sum
                ),
                successful_line_attempts_checked=(
                    stats.successful_line_attempts_checked
                ),
                successful_line_attempt_1=stats.successful_line_attempt_1,
                successful_line_attempt_2=stats.successful_line_attempt_2,
                successful_line_attempt_3=stats.successful_line_attempt_3,
                successful_line_attempt_unavailable=(
                    stats.successful_line_attempt_unavailable
                ),
                fault_line_checked=stats.fault_line_checked,
                fault_line_modified=stats.fault_line_modified,
                fault_line_mismatch=stats.fault_line_mismatch,
                fault_line_unavailable=stats.fault_line_unavailable,
                missing_records=stats.missing_records,
                corrupt_record_lines=stats.corrupt_record_lines,
                invalid_samples=stats.invalid_samples,
            )
        )
    return SummaryReport(
        models=tuple(summaries),
        corrupt_ledger_lines=corrupt_lines,
        invalid_ledger_records=invalid_unassigned,
        invalid_gt_rows=invalid_gt_rows,
        ledger_path=str(ledger),
        faultloc_csv=str(csv_path),
    )


def _format_float(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:.6f}"


def _csv_row(model: ModelSummary) -> dict[str, str]:
    return {
        "model_key": model.model_key,
        "total_records": str(model.total_records),
        "repaired": str(model.counts.get(STATUS_REPAIRED, 0)),
        "failed": str(model.counts.get(STATUS_FAILED, 0)),
        "error": str(model.counts.get(STATUS_ERROR, 0)),
        "timeout": str(model.counts.get(STATUS_TIMEOUT, 0)),
        "no_localization": str(model.counts.get(STATUS_NO_LOCALIZATION, 0)),
        "source_missing": str(model.counts.get(STATUS_SOURCE_MISSING, 0)),
        "repair_success_rate": _format_float(model.repair_success_rate),
        "repaired_attempts_sum": str(model.repaired_attempts_sum),
        "avg_attempts_repaired": _format_float(model.avg_attempts_repaired),
        "successful_line_attempts_sum": str(
            model.successful_line_attempts_sum
        ),
        "successful_line_attempts_checked": str(
            model.successful_line_attempts_checked
        ),
        "avg_successful_line_attempts": _format_float(
            model.avg_successful_line_attempts
        ),
        "successful_line_attempt_1": str(model.successful_line_attempt_1),
        "successful_line_attempt_2": str(model.successful_line_attempt_2),
        "successful_line_attempt_3": str(model.successful_line_attempt_3),
        "successful_line_attempt_unavailable": str(
            model.successful_line_attempt_unavailable
        ),
        "fault_line_checked": str(model.fault_line_checked),
        "fault_line_modified": str(model.fault_line_modified),
        "fault_line_mismatch": str(model.fault_line_mismatch),
        "fault_line_unavailable": str(model.fault_line_unavailable),
        "fault_line_rate": _format_float(model.fault_line_rate),
        "missing_records": str(model.missing_records),
        "corrupt_record_lines": str(model.corrupt_record_lines),
        "invalid_samples": str(model.invalid_samples),
    }


def write_csv_report(report: SummaryReport, path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=CSV_COLUMNS, lineterminator="\n"
        )
        writer.writeheader()
        for model in report.models:
            writer.writerow(_csv_row(model))


def write_markdown_report(report: SummaryReport, path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = [
        "# Repair Experiment Summary",
        "",
        f"- Ledger: `{report.ledger_path}`",
        f"- Fault localization CSV: `{report.faultloc_csv}`",
        "",
        "## Formulas and denominators（公式与分母）",
        "",
        "- Repair Success Rate = repaired / total_records; denominator = total_records (all valid deduplicated ledger records for the model).",
        "- Cumulative Attempts (successful repairs) = sum(all attempts recorded for repaired samples) / repaired; denominator = repaired. This counts attempts across every suspicious line, not only the final successful line.",
        "- Paper-compatible Avg Attempts / Success = sum(verified attempt index of successful line, 1..3) / successful_line_attempts_checked; denominator = repaired samples with a parseable verified attempt. The author result file stores this successful-line index as 0/1/2, corresponding to 1/2/3 attempts.",
        "- Real Fault Line Rate = fault_line_modified / fault_line_checked; denominator = repaired records that have both a verified suspicious_line and a valid CSV GtLine.",
        "- Status counts sum to total_records; ledger records are deduplicated by (Name, model_key), keeping the last valid record.",
        "- Anomalies: missing_records = records expected to have a per-sample file but missing; corrupt_record_lines = malformed per-sample JSONL lines; invalid_samples = ledger records failing schema/status validation; corrupt_ledger_lines = malformed ledger JSONL lines.",
        "",
        "## Per-model metrics",
        "",
        "| model_key | total | repaired | failed | error | timeout | no_localization | source_missing | success_rate | cumulative_attempts_sum | avg_cumulative_attempts | successful_line_attempts_sum | successful_line_attempts_checked | avg_successful_line_attempts | attempt_1_successes | attempt_2_successes | attempt_3_successes | successful_attempt_unavailable | fault_line_checked | fault_line_modified | fault_line_mismatch | fault_line_unavailable | fault_line_rate | missing_records | corrupt_record_lines | invalid_samples |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for model in report.models:
        row = _csv_row(model)
        lines.append(
            "| "
            + " | ".join(
                row[column]
                for column in (
                    "model_key",
                    "total_records",
                    "repaired",
                    "failed",
                    "error",
                    "timeout",
                    "no_localization",
                    "source_missing",
                    "repair_success_rate",
                    "repaired_attempts_sum",
                    "avg_attempts_repaired",
                    "successful_line_attempts_sum",
                    "successful_line_attempts_checked",
                    "avg_successful_line_attempts",
                    "successful_line_attempt_1",
                    "successful_line_attempt_2",
                    "successful_line_attempt_3",
                    "successful_line_attempt_unavailable",
                    "fault_line_checked",
                    "fault_line_modified",
                    "fault_line_mismatch",
                    "fault_line_unavailable",
                    "fault_line_rate",
                    "missing_records",
                    "corrupt_record_lines",
                    "invalid_samples",
                )
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Anomaly totals",
            "",
            f"- corrupt_ledger_lines: {report.corrupt_ledger_lines}",
            f"- invalid_ledger_records (model unassigned): {report.invalid_ledger_records}",
            f"- invalid_samples: {report.invalid_samples}",
            f"- missing_records: {report.missing_records}",
            f"- corrupt_record_lines: {report.corrupt_record_lines}",
            f"- invalid_gt_rows: {report.invalid_gt_rows}",
            "",
            "## Output boundary",
            "",
            "- The report includes aggregate counts only; it does not output API keys, prompts, or raw model responses.",
            "",
        ]
    )
    target.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Summarize batch repair ledger and per-sample repair records into "
            "CSV and Markdown reports (offline, standard library only)."
        )
    )
    parser.add_argument(
        "--input-dir",
        default=str(DEFAULT_INPUT_DIR),
        help=(
            "Batch work directory containing batch_records.jsonl "
            "(default: runs/batch-repair)"
        ),
    )
    parser.add_argument(
        "--ledger",
        default=None,
        help="Explicit ledger JSONL path (default: <input-dir>/batch_records.jsonl)",
    )
    parser.add_argument(
        "--faultloc-csv",
        default=str(DEFAULT_FAULTLOC_CSV),
        help=(
            "Fault localization CSV with Name/GtLine "
            "(default: results/dataset/faultloc_repro.csv)"
        ),
    )
    parser.add_argument(
        "--models",
        "--model",
        dest="models",
        action="append",
        help="Model key(s) to include, comma-separated or repeated",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory for repair_summary.csv and repair_summary.md (default: input-dir)",
    )
    parser.add_argument(
        "--output-csv",
        default=None,
        help="Explicit CSV output path (overrides --output-dir)",
    )
    parser.add_argument(
        "--output-md",
        default=None,
        help="Explicit Markdown output path (overrides --output-dir)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    input_dir = Path(args.input_dir).expanduser().resolve()
    ledger_path = (
        Path(args.ledger).expanduser().resolve()
        if args.ledger is not None
        else None
    )
    output_dir = (
        Path(args.output_dir).expanduser().resolve()
        if args.output_dir is not None
        else input_dir
    )
    csv_out = (
        Path(args.output_csv).expanduser().resolve()
        if args.output_csv is not None
        else output_dir / "repair_summary.csv"
    )
    md_out = (
        Path(args.output_md).expanduser().resolve()
        if args.output_md is not None
        else output_dir / "repair_summary.md"
    )
    try:
        report = summarize_ledger(
            input_dir,
            faultloc_csv=Path(args.faultloc_csv).expanduser().resolve(),
            ledger_path=ledger_path,
            models=args.models,
        )
        write_csv_report(report, csv_out)
        write_markdown_report(report, md_out)
    except (SummaryInputError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(
        f"Summary written: {len(report.models)} model(s) -> {csv_out} ; {md_out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
