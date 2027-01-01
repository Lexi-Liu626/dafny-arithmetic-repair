"""Candidate repair loop faithful to the author's Repair classes."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Callable, Protocol, Sequence

from .config import (
    REQUEST_SETTINGS,
    ModelProfile,
)
from .prompt import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    build_user_prompt,
    mark_buggy_line,
    replace_line,
)
from .response import extract_candidate
from .verifier import VerificationResult, Verifier


class CompletionProvider(Protocol):
    def complete(self, user_prompt: str) -> str: ...


class RepairExecutionError(RuntimeError):
    """Raised when the author baseline would abort instead of retrying."""


@dataclass(frozen=True)
class AttemptRecord:
    timestamp_utc: str
    model_key: str
    model_id: str
    prompt_version: str
    temperature: float
    max_tokens: int
    suspicious_line: int
    attempt: int
    author_attempt_index: int
    system_prompt: str
    user_prompt: str
    raw_response: str | None
    candidate: str | None
    verification_file: str
    verified: bool
    exit_code: int | None
    timed_out: bool
    verification_seconds: float | None
    verifier_stdout: str
    verifier_stderr: str
    status: str
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class RepairRunResult:
    source_path: str
    model_key: str
    model_id: str
    suspicious_lines: tuple[int, ...]
    attempts: tuple[AttemptRecord, ...]
    repaired: bool
    selected_line: int | None
    selected_candidate: str | None
    stop_reason: str

    def summary_dict(self) -> dict[str, object]:
        return {
            "source_path": self.source_path,
            "model_key": self.model_key,
            "model_id": self.model_id,
            "suspicious_lines": list(self.suspicious_lines),
            "attempt_count": len(self.attempts),
            "repaired": self.repaired,
            "selected_line": self.selected_line,
            "selected_candidate": self.selected_candidate,
            "stop_reason": self.stop_reason,
        }


class JsonlRecordWriter:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, record: AttemptRecord) -> None:
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(
                json.dumps(record.to_dict(), ensure_ascii=False, separators=(",", ":"))
                + "\n"
            )


class RepairWorkflow:
    """Run the original paper repair loop.

    The loop deliberately keeps the author implementation's behavior:

    - up to three attempts for each suspicious line;
    - every retry sends the same marked original source and no feedback;
    - model/API exceptions abort the run;
    - the first verified candidate ends the whole workflow.
    """

    def __init__(
        self,
        *,
        source_path: Path,
        suspicious_lines: Sequence[int],
        model: ModelProfile,
        provider: CompletionProvider,
        verifier: Verifier,
        work_dir: Path,
        record_path: Path | None = None,
        max_attempts: int = 3,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.source_path = Path(source_path).resolve()
        self.suspicious_lines = tuple(dict.fromkeys(int(v) for v in suspicious_lines))
        self.model = model
        self.provider = provider
        self.verifier = verifier
        self.work_dir = Path(work_dir).resolve()
        self.record_path = (
            Path(record_path).resolve()
            if record_path is not None
            else self.work_dir / "repair_record.jsonl"
        )
        self.max_attempts = max_attempts
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._writer = JsonlRecordWriter(self.record_path)

    def run(self) -> RepairRunResult:
        if not self.source_path.is_file():
            raise RepairExecutionError(f"Source file does not exist: {self.source_path}")
        self.work_dir.mkdir(parents=True, exist_ok=True)
        source_text = self.source_path.read_text(encoding="utf-8-sig")
        if not self.suspicious_lines:
            return RepairRunResult(
                source_path=str(self.source_path),
                model_key=self.model.key,
                model_id=self.model.model_id,
                suspicious_lines=(),
                attempts=(),
                repaired=False,
                selected_line=None,
                selected_candidate=None,
                stop_reason="no_suspicious_lines",
            )

        attempts: list[AttemptRecord] = []
        candidate_path = self.work_dir / "check.dfy"

        for suspicious_line in self.suspicious_lines:
            for attempt in range(1, self.max_attempts + 1):
                started = time.monotonic()
                marked = mark_buggy_line(source_text, suspicious_line)
                user_prompt = build_user_prompt(marked)
                base = self._base_record(
                    suspicious_line, attempt, user_prompt, candidate_path
                )
                try:
                    raw_response = self.provider.complete(user_prompt)
                except Exception as exc:
                    record = AttemptRecord(
                        **base,
                        raw_response=None,
                        candidate=None,
                        verified=False,
                        exit_code=None,
                        timed_out=False,
                        verification_seconds=None,
                        verifier_stdout="",
                        verifier_stderr="",
                        status="provider_error",
                        error=f"{type(exc).__name__}: {exc}",
                    )
                    self._writer.append(record)
                    attempts.append(record)
                    raise RepairExecutionError(
                        f"Model call failed for line {suspicious_line}, "
                        f"attempt {attempt}: {exc}"
                    ) from exc

                try:
                    candidate = extract_candidate(raw_response)
                    candidate_source = replace_line(
                        source_text, suspicious_line, candidate
                    )
                    with candidate_path.open(
                        "w", encoding="utf-8", newline=""
                    ) as stream:
                        stream.write(candidate_source)
                except Exception as exc:
                    record = AttemptRecord(
                        **base,
                        raw_response=raw_response,
                        candidate=None,
                        verified=False,
                        exit_code=None,
                        timed_out=False,
                        verification_seconds=None,
                        verifier_stdout="",
                        verifier_stderr="",
                        status="candidate_error",
                        error=f"{type(exc).__name__}: {exc}",
                    )
                    self._writer.append(record)
                    attempts.append(record)
                    raise RepairExecutionError(
                        f"Candidate construction failed for line {suspicious_line}: {exc}"
                    ) from exc

                try:
                    verification = self.verifier.verify(candidate_path, self.work_dir)
                except Exception as exc:
                    elapsed = round(time.monotonic() - started, 4)
                    record = AttemptRecord(
                        **base,
                        raw_response=raw_response,
                        candidate=candidate,
                        verified=False,
                        exit_code=None,
                        timed_out=False,
                        verification_seconds=elapsed,
                        verifier_stdout="",
                        verifier_stderr="",
                        status="verifier_error",
                        error=f"{type(exc).__name__}: {exc}",
                    )
                    self._writer.append(record)
                    attempts.append(record)
                    raise RepairExecutionError(
                        f"Verification failed to run for line {suspicious_line}: {exc}"
                    ) from exc

                record = AttemptRecord(
                    **base,
                    raw_response=raw_response,
                    candidate=candidate,
                    verified=verification.ok,
                    exit_code=verification.exit_code,
                    timed_out=verification.timed_out,
                    verification_seconds=verification.duration_seconds,
                    verifier_stdout=verification.stdout,
                    verifier_stderr=verification.stderr,
                    status="verified" if verification.ok else "verification_failed",
                )
                self._writer.append(record)
                attempts.append(record)
                if verification.ok:
                    return RepairRunResult(
                        source_path=str(self.source_path),
                        model_key=self.model.key,
                        model_id=self.model.model_id,
                        suspicious_lines=self.suspicious_lines,
                        attempts=tuple(attempts),
                        repaired=True,
                        selected_line=suspicious_line,
                        selected_candidate=candidate,
                        stop_reason="verified_candidate",
                    )

        return RepairRunResult(
            source_path=str(self.source_path),
            model_key=self.model.key,
            model_id=self.model.model_id,
            suspicious_lines=self.suspicious_lines,
            attempts=tuple(attempts),
            repaired=False,
            selected_line=None,
            selected_candidate=None,
            stop_reason="attempts_exhausted",
        )

    def _base_record(
        self,
        suspicious_line: int,
        attempt: int,
        user_prompt: str,
        candidate_path: Path,
    ) -> dict[str, object]:
        return {
            "timestamp_utc": self._clock().astimezone(timezone.utc).isoformat(),
            "model_key": self.model.key,
            "model_id": self.model.model_id,
            "prompt_version": PROMPT_VERSION,
            "temperature": REQUEST_SETTINGS.temperature,
            "max_tokens": REQUEST_SETTINGS.max_tokens,
            "suspicious_line": suspicious_line,
            "attempt": attempt,
            "author_attempt_index": attempt - 1,
            "system_prompt": SYSTEM_PROMPT,
            "user_prompt": user_prompt,
            "verification_file": str(candidate_path),
        }
