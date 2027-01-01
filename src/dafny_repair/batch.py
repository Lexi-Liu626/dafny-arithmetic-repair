"""Batch experiment runner for member A's paper repair workflow."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import csv
import json
import os
import signal
import subprocess
import sys
import time
from typing import Callable, Iterable, Sequence

from .config import PAPER_MODELS, REPO_ROOT
from .prompt import load_suspicious_lines, parse_suspicious_lines

DEFAULT_CSV = REPO_ROOT / "results" / "dataset" / "faultloc_repro.csv"
DEFAULT_FAULTLOC_DIR = REPO_ROOT / "results" / "faultloc"
DEFAULT_WORK_DIR = REPO_ROOT / "runs" / "batch-repair"
DEFAULT_MODEL_KEYS = ("gpt-4o-mini",)
DEFAULT_SAMPLE_TIMEOUT = 1800.0
LEDGER_FILENAME = "batch_records.jsonl"
TAIL_LIMIT = 2000

STATUS_REPAIRED = "repaired"
STATUS_FAILED = "failed"
STATUS_ERROR = "error"
STATUS_TIMEOUT = "timeout"
STATUS_NO_LOCALIZATION = "no_localization"
STATUS_SOURCE_MISSING = "source_missing"
STATUSES = (
    STATUS_REPAIRED,
    STATUS_FAILED,
    STATUS_ERROR,
    STATUS_TIMEOUT,
    STATUS_NO_LOCALIZATION,
    STATUS_SOURCE_MISSING,
)
RETRYABLE_STATUSES = frozenset(
    {STATUS_FAILED, STATUS_ERROR, STATUS_TIMEOUT}
)

PLAN_RUN = "run"
PLAN_SKIP = "skip"
PLAN_NO_LOCALIZATION = STATUS_NO_LOCALIZATION
PLAN_SOURCE_MISSING = STATUS_SOURCE_MISSING

_WINDOWS_BAD_CHARS = set('<>:"/\\|?*')
_UPSTREAM_NAME = "APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main"


class BatchInputError(ValueError):
    """Raised when batch inputs or options are invalid."""


@dataclass(frozen=True)
class CsvSample:
    name: str
    loc_lines: str


@dataclass(frozen=True)
class BatchPlanItem:
    name: str
    model_key: str
    source_path: Path
    suspicious_lines: tuple[int, ...]
    localization_source: str
    record_path: Path
    plan_status: str
    skip_reason: str = ""


@dataclass(frozen=True)
class ExecutionOutcome:
    exit_code: int | None
    stdout: str = ""
    stderr: str = ""
    duration: float = 0.0
    timed_out: bool = False


@dataclass(frozen=True)
class BatchRecord:
    name: str
    model_key: str
    status: str
    exit_code: int | None
    duration: float
    suspicious_lines: tuple[int, ...]
    record_path: str
    attempts: int
    stop_reason: str
    stdout_tail: str
    stderr_tail: str

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "model_key": self.model_key,
            "status": self.status,
            "exit_code": self.exit_code,
            "duration": self.duration,
            "suspicious_lines": list(self.suspicious_lines),
            "record_path": self.record_path,
            "attempts": self.attempts,
            "stop_reason": self.stop_reason,
            "stdout_tail": self.stdout_tail,
            "stderr_tail": self.stderr_tail,
        }


Executor = Callable[[BatchPlanItem], ExecutionOutcome]


def _default_source_dir() -> Path:
    relative_candidates = (
        Path("dataset") / "EvaluationDataset" / "hints_removed" / "All_Bugs_Code" / "Code",
        Path("dataset") / "All_Bugs_Code" / "Code",
    )
    roots: list[Path] = []
    env_work = os.environ.get("APR_WORKDIR")
    if env_work:
        roots.append(Path(env_work))
    for rel in ("", "upstream", "..", "../.."):
        base = (REPO_ROOT / rel).resolve() if rel else REPO_ROOT
        roots.append(base / _UPSTREAM_NAME)
    roots.append(REPO_ROOT)
    for root in roots:
        for suffix in relative_candidates:
            candidate = root / suffix
            if candidate.is_dir():
                return candidate
    return REPO_ROOT / relative_candidates[0]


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


def _valid_sample_name(name: str) -> bool:
    return (
        bool(name)
        and name not in (".", "..")
        and "/" not in name
        and "\\" not in name
        and "\0" not in name
    )


def _safe_component(text: str) -> str:
    cleaned = "".join(
        "_" if (ch in _WINDOWS_BAD_CHARS or ord(ch) < 32) else ch for ch in text
    )
    cleaned = cleaned.rstrip(" .")
    if not cleaned or cleaned in (".", ".."):
        return "_"
    return cleaned


def _require_input_file(path: Path, label: str) -> None:
    if not path.is_file():
        raise BatchInputError(f"{label} file not found: {path}")


def _require_input_dir(path: Path, label: str) -> None:
    if not path.is_dir():
        raise BatchInputError(f"{label} directory not found: {path}")


def read_csv_samples(csv_path: Path) -> list[CsvSample]:
    path = Path(csv_path)
    _require_input_file(path, "CSV")
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            fieldnames = reader.fieldnames or []
            if "Name" not in fieldnames:
                raise BatchInputError(
                    f"CSV file is missing required 'Name' column: {path}"
                )
            samples: list[CsvSample] = []
            seen: set[str] = set()
            for row in reader:
                raw_name = row.get("Name")
                name = "" if raw_name is None else str(raw_name).strip()
                if not name or name in seen:
                    continue
                seen.add(name)
                samples.append(
                    CsvSample(
                        name=name,
                        loc_lines=str(row.get("LocLines") or ""),
                    )
                )
    except OSError as exc:
        raise BatchInputError(f"Cannot read CSV file {path}: {exc}") from exc
    if not samples:
        raise BatchInputError(f"CSV file contains no samples: {path}")
    return samples


def _resolve_localization(
    name: str, loc_lines: str, faultloc_dir: Path | None
) -> tuple[tuple[int, ...], str]:
    if faultloc_dir is not None and _valid_sample_name(name):
        candidates = (
            faultloc_dir / f"{name}.txt",
            faultloc_dir / name / "out" / f"{name}.txt",
        )
        for candidate in candidates:
            if not candidate.is_file():
                continue
            try:
                parsed = tuple(load_suspicious_lines(candidate))
            except (OSError, ValueError):
                parsed = ()
            if parsed:
                return parsed, "faultloc_file"
    parsed = tuple(parse_suspicious_lines(loc_lines or ""))
    if parsed:
        return parsed, "csv"
    return (), "none"


def load_ledger(path: Path) -> dict[tuple[str, str], str]:
    statuses: dict[tuple[str, str], str] = {}
    ledger_path = Path(path)
    if not ledger_path.is_file():
        return statuses
    try:
        with ledger_path.open("r", encoding="utf-8", errors="replace") as stream:
            for raw_line in stream:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    parsed = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(parsed, dict):
                    continue
                name = parsed.get("name")
                model_key = parsed.get("model_key")
                status = parsed.get("status")
                if (
                    isinstance(name, str)
                    and isinstance(model_key, str)
                    and isinstance(status, str)
                ):
                    statuses[(name, model_key)] = status
    except OSError as exc:
        raise BatchInputError(f"Cannot read ledger file {ledger_path}: {exc}") from exc
    return statuses


def append_record(path: Path, record: BatchRecord) -> None:
    ledger_path = Path(path)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(
            json.dumps(record.to_dict(), ensure_ascii=False, separators=(",", ":"))
            + "\n"
        )
        stream.flush()


def _tail(text: str | None, limit: int = TAIL_LIMIT) -> str:
    if not text:
        return ""
    if len(text) <= limit:
        return text
    return text[-limit:]


def _extract_summary(stdout: str) -> dict[str, object]:
    text = (stdout or "").strip()
    if not text:
        return {}
    decoder = json.JSONDecoder()
    last: dict[str, object] = {}
    index = text.find("{")
    while index != -1:
        try:
            parsed, end = decoder.raw_decode(text, index)
        except json.JSONDecodeError:
            index = text.find("{", index + 1)
            continue
        if isinstance(parsed, dict):
            last = parsed
        index = text.find("{", end)
    return last


def _count_record_lines(path: Path) -> int:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as stream:
            return sum(1 for line in stream if line.strip())
    except OSError:
        return 0


def _last_attempt_status(path: Path) -> str:
    last_status = ""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as stream:
            for raw_line in stream:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    parsed = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict) and isinstance(parsed.get("status"), str):
                    last_status = str(parsed["status"])
    except OSError:
        return ""
    return last_status


def _resolve_attempts(summary: dict[str, object], record_path: Path) -> int:
    value = summary.get("attempt_count")
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, float) and value.is_integer() and value >= 0:
        return int(value)
    return _count_record_lines(record_path)


def _resolve_stop_reason(
    summary: dict[str, object], status: str, record_path: Path
) -> str:
    value = summary.get("stop_reason")
    if isinstance(value, str) and value:
        return value
    if status == STATUS_TIMEOUT:
        return STATUS_TIMEOUT
    if status == STATUS_ERROR:
        attempt_status = _last_attempt_status(record_path)
        return attempt_status or STATUS_ERROR
    if status == STATUS_REPAIRED:
        return "verified_candidate"
    if status == STATUS_FAILED:
        return "attempts_exhausted"
    return status


def map_outcome_status(outcome: ExecutionOutcome) -> str:
    if outcome.timed_out:
        return STATUS_TIMEOUT
    if outcome.exit_code == 0:
        return STATUS_REPAIRED
    if outcome.exit_code == 1:
        return STATUS_FAILED
    return STATUS_ERROR


def _build_record(item: BatchPlanItem, outcome: ExecutionOutcome) -> BatchRecord:
    status = map_outcome_status(outcome)
    summary = _extract_summary(outcome.stdout)
    return BatchRecord(
        name=item.name,
        model_key=item.model_key,
        status=status,
        exit_code=outcome.exit_code,
        duration=round(float(outcome.duration), 4),
        suspicious_lines=item.suspicious_lines,
        record_path=str(item.record_path),
        attempts=_resolve_attempts(summary, item.record_path),
        stop_reason=_resolve_stop_reason(summary, status, item.record_path),
        stdout_tail=_tail(outcome.stdout),
        stderr_tail=_tail(outcome.stderr),
    )


def _build_skipped_input_record(
    item: BatchPlanItem, status: str
) -> BatchRecord:
    return BatchRecord(
        name=item.name,
        model_key=item.model_key,
        status=status,
        exit_code=None,
        duration=0.0,
        suspicious_lines=item.suspicious_lines,
        record_path="",
        attempts=0,
        stop_reason=status,
        stdout_tail="",
        stderr_tail="",
    )


def _kill_process_tree(process: subprocess.Popen[str]) -> None:
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                capture_output=True,
                timeout=10,
                check=False,
            )
        except Exception:
            process.kill()
        return
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            process.kill()
        except OSError:
            pass


class SubprocessExecutor:
    """Run one sample through scripts/run-repair.py with a hard timeout."""

    def __init__(
        self,
        *,
        script_path: str | Path | None = None,
        python_executable: str | None = None,
        timeout: float | None = DEFAULT_SAMPLE_TIMEOUT,
    ) -> None:
        self.script_path = (
            Path(script_path)
            if script_path is not None
            else REPO_ROOT / "scripts" / "run-repair.py"
        )
        self.python_executable = python_executable or sys.executable
        self.timeout = timeout

    def build_command(self, item: BatchPlanItem) -> list[str]:
        return [
            self.python_executable,
            str(self.script_path),
            "--source",
            str(item.source_path),
            "--lines",
            ";".join(str(line) for line in item.suspicious_lines),
            "--model",
            item.model_key,
            "--max-attempts",
            "3",
            "--work-dir",
            str(item.record_path.parent),
            "--record",
            str(item.record_path),
        ]

    def __call__(self, item: BatchPlanItem) -> ExecutionOutcome:
        command = self.build_command(item)
        started = time.monotonic()
        popen_kwargs: dict[str, object] = {}
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
        else:
            popen_kwargs["start_new_session"] = True
        try:
            process = subprocess.Popen(
                command,
                cwd=str(REPO_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                **popen_kwargs,
            )
        except OSError as exc:
            return ExecutionOutcome(
                exit_code=2,
                stdout="",
                stderr=f"ERROR: Failed to start repair process: {exc}",
                duration=round(time.monotonic() - started, 4),
                timed_out=False,
            )

        timeout = self.timeout if (self.timeout and self.timeout > 0) else None
        timed_out = False
        try:
            stdout, stderr = process.communicate(timeout=timeout)
            exit_code: int | None = process.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_process_tree(process)
            try:
                stdout, stderr = process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    process.kill()
                except OSError:
                    pass
                stdout, stderr = "", ""
            exit_code = None
        return ExecutionOutcome(
            exit_code=exit_code,
            stdout=stdout or "",
            stderr=stderr or "",
            duration=round(time.monotonic() - started, 4),
            timed_out=timed_out,
        )


class BatchRunner:
    """Plan, execute, and resume a batch repair experiment."""

    def __init__(
        self,
        *,
        csv_path: str | Path = DEFAULT_CSV,
        source_dir: str | Path = _default_source_dir(),
        faultloc_dir: str | Path | None = DEFAULT_FAULTLOC_DIR,
        work_dir: str | Path = DEFAULT_WORK_DIR,
        model_keys: Sequence[str] | None = None,
        names: Iterable[str] | None = None,
        limit: int = 0,
        sample_timeout: float = DEFAULT_SAMPLE_TIMEOUT,
        retry_failed: bool = False,
        executor: Executor | None = None,
    ) -> None:
        self.csv_path = Path(csv_path)
        self.source_dir = Path(source_dir)
        self.faultloc_dir = Path(faultloc_dir) if faultloc_dir is not None else None
        self.work_dir = Path(work_dir)
        normalized_models = _split_values(
            model_keys if model_keys is not None else DEFAULT_MODEL_KEYS
        )
        self.model_keys = normalized_models or list(DEFAULT_MODEL_KEYS)
        self.names = _split_values(names)
        self.limit = limit
        self.sample_timeout = sample_timeout
        self.retry_failed = retry_failed
        self.executor = executor
        self.ledger_path = self.work_dir / LEDGER_FILENAME

    def _validate(self) -> None:
        if self.limit < 0:
            raise BatchInputError(f"--limit must be >= 0: {self.limit}")
        if self.sample_timeout is not None and self.sample_timeout < 0:
            raise BatchInputError(
                f"--sample-timeout must be >= 0: {self.sample_timeout}"
            )
        valid_models = {profile.key for profile in PAPER_MODELS}
        for model_key in self.model_keys:
            if model_key not in valid_models:
                supported = ", ".join(sorted(valid_models))
                raise BatchInputError(
                    f"Unknown model {model_key!r}; supported models: {supported}"
                )
        _require_input_file(self.csv_path, "CSV")
        _require_input_dir(self.source_dir, "Source")

    def build_plan(self) -> list[BatchPlanItem]:
        self._validate()
        samples = read_csv_samples(self.csv_path)
        if self.names:
            wanted = set(self.names)
            samples = [sample for sample in samples if sample.name in wanted]
            if not samples:
                raise BatchInputError(
                    "No CSV samples matched the requested names: "
                    + ", ".join(self.names)
                )
        if self.limit > 0:
            samples = samples[: self.limit]
        ledger = load_ledger(self.ledger_path)
        source_dir = self.source_dir
        items: list[BatchPlanItem] = []
        for sample in samples:
            suspicious_lines, loc_source = _resolve_localization(
                sample.name, sample.loc_lines, self.faultloc_dir
            )
            if _valid_sample_name(sample.name):
                source_path = source_dir / f"{sample.name}.dfy"
            else:
                source_path = source_dir / "_invalid_sample_name_.dfy"
            source_exists = _valid_sample_name(sample.name) and source_path.is_file()
            safe_name = _safe_component(sample.name)
            for model_key in self.model_keys:
                record_path = (
                    self.work_dir
                    / safe_name
                    / _safe_component(model_key)
                    / "repair_record.jsonl"
                )
                existing = ledger.get((sample.name, model_key))
                if existing is not None and not (
                    self.retry_failed and existing in RETRYABLE_STATUSES
                ):
                    items.append(
                        BatchPlanItem(
                            name=sample.name,
                            model_key=model_key,
                            source_path=source_path,
                            suspicious_lines=suspicious_lines,
                            localization_source=loc_source,
                            record_path=record_path,
                            plan_status=PLAN_SKIP,
                            skip_reason=existing,
                        )
                    )
                    continue
                if not source_exists:
                    plan_status = PLAN_SOURCE_MISSING
                elif not suspicious_lines:
                    plan_status = PLAN_NO_LOCALIZATION
                else:
                    plan_status = PLAN_RUN
                items.append(
                    BatchPlanItem(
                        name=sample.name,
                        model_key=model_key,
                        source_path=source_path,
                        suspicious_lines=suspicious_lines,
                        localization_source=loc_source,
                        record_path=record_path,
                        plan_status=plan_status,
                    )
                )
        return items

    def run(self, *, dry_run: bool = False) -> list[BatchRecord] | list[BatchPlanItem]:
        items = self.build_plan()
        if dry_run:
            return items
        timeout = (
            self.sample_timeout
            if self.sample_timeout and self.sample_timeout > 0
            else None
        )
        executor = self.executor or SubprocessExecutor(timeout=timeout)
        records: list[BatchRecord] = []
        for item in items:
            if item.plan_status == PLAN_SKIP:
                continue
            if item.plan_status == PLAN_SOURCE_MISSING:
                record = _build_skipped_input_record(item, STATUS_SOURCE_MISSING)
            elif item.plan_status == PLAN_NO_LOCALIZATION:
                record = _build_skipped_input_record(item, STATUS_NO_LOCALIZATION)
            else:
                try:
                    outcome = executor(item)
                except Exception as exc:
                    outcome = ExecutionOutcome(
                        exit_code=2,
                        stdout="",
                        stderr=f"ERROR: {type(exc).__name__}: {exc}",
                        duration=0.0,
                        timed_out=False,
                    )
                record = _build_record(item, outcome)
            append_record(self.ledger_path, record)
            records.append(record)
        return records


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run member A's paper repair workflow over the fault localization CSV "
            "and write per-sample JSONL records."
        )
    )
    parser.add_argument(
        "--csv",
        default=str(DEFAULT_CSV),
        help="Fault localization CSV (default: results/dataset/faultloc_repro.csv)",
    )
    parser.add_argument(
        "--source-dir",
        default=str(_default_source_dir()),
        help="Directory containing <Name>.dfy source files",
    )
    parser.add_argument(
        "--faultloc-dir",
        default=str(DEFAULT_FAULTLOC_DIR),
        help=(
            "Directory containing <Name>.txt suspicious-line files; missing files "
            "fall back to the CSV LocLines column"
        ),
    )
    parser.add_argument(
        "--models",
        "--model",
        dest="models",
        action="append",
        help=(
            "Paper model key(s), comma-separated or repeated "
            "(default: gpt-4o-mini; choices: "
            + ", ".join(profile.key for profile in PAPER_MODELS)
            + ")"
        ),
    )
    parser.add_argument(
        "--names",
        "--name",
        dest="names",
        action="append",
        help="Sample name(s) to run, comma-separated or repeated",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Limit the number of samples after filtering (0 = no limit)",
    )
    parser.add_argument(
        "--work-dir",
        default=str(DEFAULT_WORK_DIR),
        help="Batch work directory; ledger is <work-dir>/batch_records.jsonl",
    )
    parser.add_argument(
        "--sample-timeout",
        type=float,
        default=DEFAULT_SAMPLE_TIMEOUT,
        help=(
            "Per-sample timeout in seconds (default: "
            f"{DEFAULT_SAMPLE_TIMEOUT}; 0 = no timeout)"
        ),
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Re-run keys recorded as failed/error/timeout",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the plan without calling any model or writing the ledger",
    )
    return parser


def _format_plan_item(item: BatchPlanItem) -> str:
    lines = ";".join(str(line) for line in item.suspicious_lines) or "-"
    extra = f" (recorded={item.skip_reason})" if item.plan_status == PLAN_SKIP else ""
    return (
        f"  [{item.plan_status}] {item.name} [{item.model_key}] "
        f"source={item.source_path} lines={lines} record={item.record_path}{extra}"
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        runner = BatchRunner(
            csv_path=Path(args.csv).expanduser().resolve(),
            source_dir=Path(args.source_dir).expanduser().resolve(),
            faultloc_dir=(
                Path(args.faultloc_dir).expanduser().resolve()
                if args.faultloc_dir
                else None
            ),
            work_dir=Path(args.work_dir).expanduser().resolve(),
            model_keys=args.models,
            names=args.names,
            limit=args.limit,
            sample_timeout=args.sample_timeout,
            retry_failed=args.retry_failed,
        )
        if args.dry_run:
            items = runner.run(dry_run=True)
            print(f"DRY-RUN: {len(items)} planned task(s)")
            for item in items:
                print(_format_plan_item(item))
            return 0
        records = runner.run()
        assert isinstance(records, list)
        print(
            f"Batch complete: {len(records)} record(s) -> {runner.ledger_path}"
        )
        counts: dict[str, int] = {}
        for record in records:
            counts[record.status] = counts.get(record.status, 0) + 1
            print(
                f"  {record.name} [{record.model_key}] -> {record.status} "
                f"attempts={record.attempts} exit={record.exit_code}"
            )
        print(
            json.dumps(
                {
                    "records": len(records),
                    "status_counts": counts,
                    "ledger": str(runner.ledger_path),
                },
                ensure_ascii=False,
            )
        )
        return 0
    except BatchInputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())