from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence

from .._utils import iter_files, iter_jsonl, nonnegative_int, utc8_date
from ..contracts import ClientUsageRecord, HarnessAdapter
from ..errors import DataValidationError
from ..models import normalize_model_id


class ClaudeCodeAdapter(HarnessAdapter):
    """Read Claude Code project transcripts and deduplicate repeated content blocks."""

    harness = "claude-code"
    display_name = "Claude Code"
    version = "20261220T010000Z"

    def convention_paths(self, home: Path) -> tuple[Path, ...]:
        return (home / ".claude" / "projects",)

    def collect(self, paths: Sequence[Path]) -> Iterable[ClientUsageRecord]:
        # Claude Code repeats one assistant response for each content block.
        # message.id identifies the API response; keep its latest timestamp and
        # latest usage snapshot when a streamed row is rewritten.
        by_message: dict[str, tuple[tuple[str, int, int, int], str]] = {}
        for path in iter_files(paths, suffixes=(".jsonl",)):
            for event in iter_jsonl(path):
                message = event.get("message")
                if not isinstance(message, dict) or message.get("role") != "assistant":
                    continue
                usage = message.get("usage")
                if not isinstance(usage, dict):
                    continue
                location = f"{path}: assistant {event.get('timestamp')}"
                raw_input = nonnegative_int(
                    usage.get("input_tokens"),
                    "input_tokens",
                    location,
                    default_if_missing=0,
                )
                cache_create = nonnegative_int(
                    usage.get("cache_creation_input_tokens"),
                    "cache_creation_input_tokens",
                    location,
                    default_if_missing=0,
                )
                cache_read = nonnegative_int(
                    usage.get("cache_read_input_tokens"),
                    "cache_read_input_tokens",
                    location,
                    default_if_missing=0,
                )
                output = nonnegative_int(
                    usage.get("output_tokens"),
                    "output_tokens",
                    location,
                    default_if_missing=0,
                )
                raw_model = str(message.get("model") or "")
                if raw_model.casefold() == "<synthetic>":
                    continue
                signature = (
                    raw_model,
                    raw_input + cache_create + cache_read,
                    output,
                    cache_read,
                )
                timestamp = str(event.get("timestamp") or "")
                message_id = message.get("id")
                key = (
                    str(message_id)
                    if message_id
                    else f"fallback:{timestamp}:{signature}"
                )
                previous = by_message.get(key)
                if previous is None or timestamp >= previous[1]:
                    by_message[key] = (signature, timestamp)

        for signature, timestamp in sorted(
            by_message.values(), key=lambda item: (item[1], item[0])
        ):
            raw_model, input_tokens, output_tokens, cached_tokens = signature
            if input_tokens == 0 and output_tokens == 0:
                continue
            location = f"{self.harness}: response {timestamp}"
            yield ClientUsageRecord(
                harness=self.harness,
                date=utc8_date(timestamp, location),
                model_id=normalize_model_id(raw_model),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_tokens=cached_tokens,
            )


ADAPTER = ClaudeCodeAdapter()
