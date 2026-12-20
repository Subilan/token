from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Iterable, Sequence
from urllib.parse import quote

from .._utils import nonnegative_int, utc8_date
from ..contracts import ClientUsageRecord, HarnessAdapter
from ..errors import AdapterError
from ..models import normalize_model_id


class OpenCodeAdapter(HarnessAdapter):
    """Read assistant token usage from OpenCode's local message SQLite table."""

    harness = "opencode"
    display_name = "OpenCode"
    version = "20261220T010000Z"

    def convention_paths(self, home: Path) -> tuple[Path, ...]:
        return (home / ".local" / "share" / "opencode" / "opencode.db",)

    def collect(self, paths: Sequence[Path]) -> Iterable[ClientUsageRecord]:
        seen_databases: set[Path] = set()
        for candidate in paths:
            database = candidate / "opencode.db" if candidate.is_dir() else candidate
            resolved = database.resolve()
            if resolved in seen_databases or not resolved.is_file():
                continue
            seen_databases.add(resolved)
            yield from self._collect_database(resolved)

    def _collect_database(self, database: Path) -> Iterable[ClientUsageRecord]:
        uri = f"file:{quote(str(database))}?mode=ro"
        try:
            connection = sqlite3.connect(uri, uri=True, timeout=10)
        except sqlite3.Error as exc:
            raise AdapterError(f"{database}: unable to open OpenCode database: {exc}") from exc
        try:
            connection.execute("PRAGMA busy_timeout = 10000")
            connection.execute("PRAGMA query_only = ON")
            rows = connection.execute(
                """
                SELECT
                    time_created,
                    json_extract(data, '$.modelID'),
                    json_extract(data, '$.tokens.input'),
                    json_extract(data, '$.tokens.output'),
                    json_extract(data, '$.tokens.reasoning'),
                    json_extract(data, '$.tokens.cache.read'),
                    json_extract(data, '$.tokens.cache.write')
                FROM message
                WHERE json_extract(data, '$.role') = 'assistant'
                """
            ).fetchall()
        except sqlite3.Error as exc:
            raise AdapterError(
                f"{database}: unable to read OpenCode usage messages: {exc}"
            ) from exc
        finally:
            connection.close()

        for (
            time_created,
            raw_model,
            raw_input,
            raw_output,
            raw_reasoning,
            raw_cache_read,
            raw_cache_write,
        ) in rows:
            location = f"{database}: assistant message {time_created}"
            input_part = nonnegative_int(
                raw_input, "tokens.input", location, default_if_missing=0
            )
            output_part = nonnegative_int(
                raw_output, "tokens.output", location, default_if_missing=0
            )
            reasoning = nonnegative_int(
                raw_reasoning,
                "tokens.reasoning",
                location,
                default_if_missing=0,
            )
            cache_read = nonnegative_int(
                raw_cache_read,
                "tokens.cache.read",
                location,
                default_if_missing=0,
            )
            cache_write = nonnegative_int(
                raw_cache_write,
                "tokens.cache.write",
                location,
                default_if_missing=0,
            )
            input_tokens = input_part + cache_read + cache_write
            # OpenCode's stored total treats reasoning as additive to output.
            # Fold it into output_tokens so the client schema preserves totals.
            output_tokens = output_part + reasoning
            if input_tokens == 0 and output_tokens == 0:
                continue
            yield ClientUsageRecord(
                harness=self.harness,
                date=utc8_date(time_created, location),
                model_id=normalize_model_id(
                    raw_model if isinstance(raw_model, str) else None
                ),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_tokens=cache_read,
            )


ADAPTER = OpenCodeAdapter()
