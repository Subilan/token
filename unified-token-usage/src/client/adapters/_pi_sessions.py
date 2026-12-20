from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence

from .._utils import iter_files, iter_jsonl, nonnegative_int, utc8_date
from ..contracts import ClientUsageRecord, HarnessAdapter
from ..models import normalize_model_id


class PiSessionAdapter(HarnessAdapter):
    """Shared parser for Pi-compatible session JSONL files."""

    def collect(self, paths: Sequence[Path]) -> Iterable[ClientUsageRecord]:
        seen_entries: set[str] = set()
        for path in iter_files(paths, suffixes=(".jsonl",)):
            for event in iter_jsonl(path):
                if event.get("type") != "message":
                    continue
                message = event.get("message")
                if not isinstance(message, dict) or message.get("role") != "assistant":
                    continue
                usage = message.get("usage")
                if not isinstance(usage, dict):
                    continue
                entry_id = event.get("id")
                model = str(message.get("model") or "")
                raw_input = nonnegative_int(
                    usage.get("input"),
                    "usage.input",
                    f"{path}: assistant {entry_id}",
                    default_if_missing=0,
                )
                output = nonnegative_int(
                    usage.get("output"),
                    "usage.output",
                    f"{path}: assistant {entry_id}",
                    default_if_missing=0,
                )
                cache_read = nonnegative_int(
                    usage.get("cacheRead"),
                    "usage.cacheRead",
                    f"{path}: assistant {entry_id}",
                    default_if_missing=0,
                )
                cache_write = nonnegative_int(
                    usage.get("cacheWrite"),
                    "usage.cacheWrite",
                    f"{path}: assistant {entry_id}",
                    default_if_missing=0,
                )
                timestamp = event.get("timestamp")
                if timestamp is None:
                    timestamp = message.get("timestamp")
                dedupe_key = (
                    str(entry_id)
                    if entry_id
                    else f"fallback:{path}:{timestamp}:{model}:{usage}"
                )
                if dedupe_key in seen_entries:
                    continue
                seen_entries.add(dedupe_key)

                # Pi-compatible usage.input excludes caches, while totalTokens
                # equals input + output + cacheRead + cacheWrite. reasoning /
                # reasoningTokens is descriptive metadata, not an extra bucket.
                input_tokens = raw_input + cache_read + cache_write
                if input_tokens == 0 and output == 0:
                    continue
                location = f"{self.harness}: {path.name}: {entry_id or timestamp}"
                yield ClientUsageRecord(
                    harness=self.harness,
                    date=utc8_date(timestamp, location),
                    model_id=normalize_model_id(model),
                    input_tokens=input_tokens,
                    output_tokens=output,
                    cached_tokens=cache_read,
                )
