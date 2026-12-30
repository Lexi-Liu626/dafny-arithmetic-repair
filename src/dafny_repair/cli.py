"""Command-line entry point for member A's paper repair module."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from .config import (
    PAPER_MODELS,
    REPO_ROOT,
    get_model_profile,
)
from .prompt import load_suspicious_lines, parse_line_numbers
from .provider import build_paper_provider
from .verifier import DafnyCliVerifier, discover_dafny_exe
from .workflow import RepairExecutionError, RepairWorkflow


def load_dotenv(path: Path, *, override: bool = False) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if not key:
            continue
        if override or key not in os.environ:
            os.environ[key] = value


def build_parser() -> argparse.ArgumentParser:
    choices = [profile.key for profile in PAPER_MODELS]
    parser = argparse.ArgumentParser(
        description="Reproduce the paper's LLM repair loop without DeepSeek extensions."
    )
    parser.add_argument("--source", required=True, help="Original Dafny source file")
    parser.add_argument(
        "--lines",
        help=(
            "Suspicious-line text file from member B, or inline values such as '10;12'. "
            "Default: results/faultloc/<source-stem>.txt"
        ),
    )
    parser.add_argument("--model", choices=choices, default="gpt-4o-mini")
    parser.add_argument("--endpoint", help="Override the paper model base URL")
    parser.add_argument(
        "--dafny-exe",
        help="Path to the author-built Dafny.exe; otherwise APR_WORKDIR/auto-detect is used",
    )
    parser.add_argument("--verification-time-limit", type=int, default=20)
    parser.add_argument("--process-timeout", type=float, default=900.0)
    parser.add_argument("--max-attempts", type=int, default=3)
    parser.add_argument(
        "--work-dir",
        help="Verification working directory; default runs/repair/<source-stem>",
    )
    parser.add_argument(
        "--record",
        help="JSONL record path; default <work-dir>/repair_record.jsonl",
    )
    parser.add_argument(
        "--env-file",
        help="Optional dotenv file; defaults to repository .env when present",
    )
    return parser


def _resolve_lines(source: Path, value: str | None) -> list[int]:
    if value is None:
        default = REPO_ROOT / "results" / "faultloc" / f"{source.stem}.txt"
        if not default.is_file():
            raise FileNotFoundError(
                f"Localization file not found: {default}. Pass --lines explicitly."
            )
        return load_suspicious_lines(default)
    candidate = Path(value)
    if candidate.is_file():
        return load_suspicious_lines(candidate)
    return parse_line_numbers([value])


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    env_path = Path(args.env_file) if args.env_file else REPO_ROOT / ".env"
    if args.env_file and not env_path.is_file():
        print(f"ERROR: env file does not exist: {env_path}", file=sys.stderr)
        return 2
    load_dotenv(env_path)
    try:
        profile = get_model_profile(args.model)
        source = Path(args.source).resolve()
        suspicious_lines = _resolve_lines(source, args.lines)
        dafny_exe = discover_dafny_exe(args.dafny_exe, REPO_ROOT)
        provider = build_paper_provider(
            profile, base_url=args.endpoint
        )
        verifier = DafnyCliVerifier(
            dafny_exe,
            verification_time_limit=args.verification_time_limit,
            process_timeout=args.process_timeout,
        )
        work_dir = (
            Path(args.work_dir).resolve()
            if args.work_dir
            else REPO_ROOT / "runs" / "repair" / source.stem
        )
        record_path = Path(args.record).resolve() if args.record else None
        result = RepairWorkflow(
            source_path=source,
            suspicious_lines=suspicious_lines,
            model=profile,
            provider=provider,
            verifier=verifier,
            work_dir=work_dir,
            record_path=record_path,
            max_attempts=args.max_attempts,
        ).run()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    summary = result.summary_dict()
    summary["record"] = str(
        record_path
        if record_path is not None
        else work_dir / "repair_record.jsonl"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if result.repaired else 1


if __name__ == "__main__":
    raise SystemExit(main())
