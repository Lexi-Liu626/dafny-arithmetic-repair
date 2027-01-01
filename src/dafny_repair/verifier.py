"""Candidate verification through the author-modified Dafny executable."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import time
from typing import Mapping, Protocol

from .config import REPO_ROOT

UPSTREAM_NAME = "APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main"


class VerifierUnavailable(RuntimeError):
    """Raised when the configured Dafny executable cannot be started."""


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    exit_code: int | None
    timed_out: bool
    duration_seconds: float
    stdout: str
    stderr: str


class Verifier(Protocol):
    def verify(
        self, candidate_path: Path, working_dir: Path
    ) -> VerificationResult: ...


def discover_dafny_exe(
    explicit: str | Path | None = None, repo_root: Path | None = None
) -> Path:
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if path.is_file():
            return path
        raise VerifierUnavailable(f"Dafny executable does not exist: {path}")

    root = (repo_root or REPO_ROOT).resolve()
    candidates: list[Path] = []
    env_work = os.environ.get("APR_WORKDIR")
    if env_work:
        candidates.append(
            Path(env_work) / "dafny" / "Binaries" / "net6.0" / "Dafny.exe"
        )
    for base in (root, root / "upstream", root.parent, root.parent.parent):
        candidates.append(
            base / UPSTREAM_NAME / "dafny" / "Binaries" / "net6.0" / "Dafny.exe"
        )
    candidates.append(root / "dafny" / "Binaries" / "net6.0" / "Dafny.exe")
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    searched = "\n  ".join(str(path) for path in candidates)
    raise VerifierUnavailable(
        "Cannot find the author-built Dafny.exe. Set APR_WORKDIR or pass "
        f"--dafny-exe. Searched:\n  {searched}"
    )


class DafnyCliVerifier:
    """Run ``Dafny.exe verify`` with isolation for member A integration."""

    def __init__(
        self,
        dafny_exe: str | Path,
        *,
        verification_time_limit: int | None = 20,
        process_timeout: float = 900.0,
        base_env: Mapping[str, str] | None = None,
    ) -> None:
        self.dafny_exe = Path(dafny_exe).resolve()
        if not self.dafny_exe.is_file():
            raise VerifierUnavailable(f"Dafny executable does not exist: {self.dafny_exe}")
        self.verification_time_limit = verification_time_limit
        self.process_timeout = process_timeout
        self.base_env = dict(os.environ if base_env is None else base_env)

    def build_command(self, candidate_path: Path) -> list[str]:
        command = [str(self.dafny_exe), "verify"]
        if self.verification_time_limit is not None:
            command.extend(
                ["--verification-time-limit", str(self.verification_time_limit)]
            )
        command.append(str(candidate_path.resolve()))
        return command

    def build_env(self, working_dir: Path) -> dict[str, str]:
        env = dict(self.base_env)
        env.update(
            {
                "DOTNET_ROLL_FORWARD": "LatestMajor",
                "APR_REPAIR_OFF": "1",
                # The optional patch 0002 makes this a pure verifier call.
                "APR_FAULT_LOC_OFF": "1",
                "APR_FAULTLOC_DIR": str((working_dir / "faultloc").resolve()),
            }
        )
        return env

    def verify(
        self, candidate_path: Path, working_dir: Path
    ) -> VerificationResult:
        candidate_path = candidate_path.resolve()
        working_dir = working_dir.resolve()
        command = self.build_command(candidate_path)
        env = self.build_env(working_dir)
        started = time.monotonic()
        try:
            completed = subprocess.run(
                command,
                cwd=working_dir,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.process_timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            duration = time.monotonic() - started
            stdout = _decode_output(exc.stdout)
            stderr = _decode_output(exc.stderr)
            return VerificationResult(
                ok=False,
                exit_code=None,
                timed_out=True,
                duration_seconds=round(duration, 4),
                stdout=stdout,
                stderr=stderr,
            )
        except OSError as exc:
            raise VerifierUnavailable(
                f"Failed to start Dafny verifier {self.dafny_exe}: {exc}"
            ) from exc
        duration = time.monotonic() - started
        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        return VerificationResult(
            ok=completed.returncode == 0,
            exit_code=completed.returncode,
            timed_out=False,
            duration_seconds=round(duration, 4),
            stdout=stdout,
            stderr=stderr,
        )


def _decode_output(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value
