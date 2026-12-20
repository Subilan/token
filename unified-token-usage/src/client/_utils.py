from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any, Iterator, Sequence

from .errors import AdapterError, DataValidationError


UTC8 = timezone(timedelta(hours=8))


def nonnegative_int(
    value: Any,
    field: str,
    location: str,
    *,
    default_if_missing: int | None = None,
) -> int:
    if value is None and default_if_missing is not None:
        return default_if_missing
    if isinstance(value, bool):
        raise DataValidationError(
            f"{location}: {field} must be a non-negative integer, got {value!r}"
        )
    if isinstance(value, int):
        number = value
    elif isinstance(value, str):
        try:
            number = int(value.strip(), 10)
        except ValueError as exc:
            raise DataValidationError(
                f"{location}: {field} must be a non-negative integer, got {value!r}"
            ) from exc
    else:
        raise DataValidationError(
            f"{location}: {field} must be a non-negative integer, got {value!r}"
        )
    if number < 0:
        raise DataValidationError(
            f"{location}: {field} must be a non-negative integer, got {value!r}"
        )
    return number


def utc8_date(value: Any, location: str) -> str:
    """Convert an ISO UTC string or Unix millisecond timestamp to a UTC+8 day."""

    try:
        if isinstance(value, bool):
            raise ValueError("boolean is not a timestamp")
        if isinstance(value, (int, float)):
            moment = datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        elif isinstance(value, str):
            text = value.strip()
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            moment = datetime.fromisoformat(text)
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
        else:
            raise ValueError("unsupported timestamp type")
        return moment.astimezone(UTC8).date().isoformat()
    except (OverflowError, TypeError, ValueError) as exc:
        raise DataValidationError(
            f"{location}: invalid timestamp {value!r}"
        ) from exc


def iter_binary_lines(path: Path) -> Iterator[bytes]:
    if path.name.endswith(".zst"):
        executable = shutil.which("zstd")
        if executable is None:
            raise AdapterError(
                f"{path}: zstd is required to read compressed local session logs"
            )
        process = subprocess.Popen(
            [executable, "-qdc", str(path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        assert process.stdout is not None
        try:
            yield from process.stdout
        finally:
            process.stdout.close()
            code = process.wait()
        if code != 0:
            raise AdapterError(f"{path}: zstd decompression failed with exit code {code}")
        return
    try:
        with path.open("rb") as stream:
            yield from stream
    except OSError as exc:
        raise AdapterError(f"{path}: unable to read local usage source: {exc}") from exc


def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    """Yield complete JSON objects, tolerating a partially written final line."""

    for raw in iter_binary_lines(path):
        if not raw.strip():
            continue
        try:
            event = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(event, dict):
            yield event


def iter_files(
    paths: Sequence[Path],
    *,
    suffixes: tuple[str, ...],
) -> Iterator[Path]:
    seen: set[Path] = set()
    for root in paths:
        if root.is_file():
            candidates = (root,)
        elif root.is_dir():
            candidates = tuple(sorted(p for p in root.rglob("*") if p.is_file()))
        else:
            continue
        for path in candidates:
            if not path.name.endswith(suffixes):
                continue
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            yield path
