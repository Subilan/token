from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence

from .._utils import iter_files, iter_jsonl, nonnegative_int, utc8_date
from ..contracts import ClientUsageRecord, HarnessAdapter
from ..errors import DataValidationError
from ..models import normalize_model_id


TOKEN_KEYS = (
    "input_tokens",
    "cached_input_tokens",
    "cache_write_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "total_tokens",
)


def _usage_values(value: object, location: str) -> dict[str, int]:
    if not isinstance(value, dict):
        raise DataValidationError(f"{location}: token usage is not an object")
    return {
        key: nonnegative_int(value.get(key), key, location)
        for key in TOKEN_KEYS
    }


class CodexAdapter(HarnessAdapter):
    """Read Codex rollout sessions and their legacy cumulative token counters."""

    harness = "codex"
    display_name = "Codex"
    version = "20261220T010000Z"

    def convention_paths(self, home: Path) -> tuple[Path, ...]:
        return (
            home / ".codex" / "sessions",
            home / ".codex" / "archived_sessions",
        )

    def collect(self, paths: Sequence[Path]) -> Iterable[ClientUsageRecord]:
        seen_responses: set[str] = set()
        seen_legacy_events: set[tuple[object, ...]] = set()
        for path in iter_files(paths, suffixes=(".jsonl", ".zst")):
            yield from self._collect_file(
                path,
                seen_responses=seen_responses,
                seen_legacy_events=seen_legacy_events,
            )

    def _collect_file(
        self,
        path: Path,
        *,
        seen_responses: set[str],
        seen_legacy_events: set[tuple[object, ...]],
    ) -> Iterable[ClientUsageRecord]:
        meta: dict | None = None
        turn_models: dict[str, str] = {}
        turn_contexts: list[tuple[str, str | None]] = []
        file_records: list[dict] = []
        token_counts: list[tuple[object, dict]] = []

        for event in iter_jsonl(path):
            event_type = event.get("type")
            payload = event.get("payload")
            if not isinstance(payload, dict):
                continue
            if event_type == "session_meta" and meta is None:
                meta = payload
            elif event_type == "turn_context":
                turn_id = payload.get("turn_id")
                model = payload.get("model")
                if isinstance(turn_id, str) and isinstance(model, str):
                    turn_models[turn_id] = model
                timestamp = event.get("timestamp")
                if isinstance(timestamp, str):
                    turn_contexts.append(
                        (timestamp, model if isinstance(model, str) else None)
                    )
            elif event_type == "token_usage_record":
                file_records.append(event)
            elif event_type == "event_msg" and payload.get("type") == "token_count":
                info = payload.get("info")
                if isinstance(info, dict):
                    token_counts.append((event.get("timestamp"), info))

        if file_records:
            for event in file_records:
                payload = event.get("payload")
                if not isinstance(payload, dict):
                    continue
                timestamp = event.get("timestamp")
                location = f"{path}: token_usage_record {timestamp}"
                usage = _usage_values(payload.get("usage"), location)
                if usage["input_tokens"] == 0 and usage["output_tokens"] == 0:
                    continue
                response_id = payload.get("response_id")
                response_key = (
                    str(response_id)
                    if response_id
                    else (
                        f"{payload.get('thread_id')}:{payload.get('turn_id')}:"
                        f"{timestamp}:{usage['total_tokens']}"
                    )
                )
                if response_key in seen_responses:
                    continue
                seen_responses.add(response_key)

                raw_model = payload.get("model")
                if not isinstance(raw_model, str) or not raw_model:
                    raw_model = turn_models.get(str(payload.get("turn_id") or ""))
                yield ClientUsageRecord(
                    harness=self.harness,
                    date=utc8_date(timestamp, location),
                    model_id=normalize_model_id(raw_model),
                    input_tokens=usage["input_tokens"],
                    output_tokens=usage["output_tokens"],
                    cached_tokens=usage["cached_input_tokens"],
                )
            return

        # Older Codex rollouts expose cumulative counters plus a last response
        # snapshot. Use monotonic cumulative deltas, except when the very first
        # snapshot contains inherited fork history, where only last_token_usage
        # belongs to the new response.
        previous_total: dict[str, int] | None = None
        context_index = -1
        session_id = (meta or {}).get("id") or (meta or {}).get("session_id")
        for timestamp, info in token_counts:
            location = f"{path}: token_count {timestamp}"
            last = _usage_values(info.get("last_token_usage"), location + " last")
            total = _usage_values(info.get("total_token_usage"), location + " total")
            if previous_total is None:
                inherited = any(total[key] > last[key] for key in TOKEN_KEYS)
                increment = last if inherited else dict(total)
            else:
                delta = {
                    key: total[key] - previous_total[key] for key in TOKEN_KEYS
                }
                increment = last if any(value < 0 for value in delta.values()) else delta
            previous_total = total

            if increment["input_tokens"] == 0 and increment["output_tokens"] == 0:
                continue
            fingerprint = (
                session_id,
                timestamp,
                *(total[key] for key in TOKEN_KEYS),
            )
            if fingerprint in seen_legacy_events:
                continue
            seen_legacy_events.add(fingerprint)

            while (
                context_index + 1 < len(turn_contexts)
                and turn_contexts[context_index + 1][0] <= str(timestamp)
            ):
                context_index += 1
            raw_model = (
                turn_contexts[context_index][1] if context_index >= 0 else None
            )
            yield ClientUsageRecord(
                harness=self.harness,
                date=utc8_date(timestamp, location),
                model_id=normalize_model_id(raw_model),
                input_tokens=increment["input_tokens"],
                output_tokens=increment["output_tokens"],
                cached_tokens=increment["cached_input_tokens"],
            )


ADAPTER = CodexAdapter()
