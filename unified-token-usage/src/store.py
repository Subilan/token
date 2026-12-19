from __future__ import annotations

import csv
import json
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Literal, Sequence

from .contracts import FileAdapter, InputSource, UNKNOWN_MODEL_ID, UsageRecord
from .errors import DataValidationError, StoreError


SCHEMA_VERSION = 3
CSV_COLUMNS = (
    "platform",
    "provider",
    "date",
    "model_id",
    "input_tokens",
    "output_tokens",
    "cached_tokens",
)


@dataclass(frozen=True, slots=True)
class PreparedSource:
    source: InputSource
    adapter: FileAdapter
    content_sha256: str
    records: tuple[UsageRecord, ...]


@dataclass(frozen=True, slots=True)
class AppliedSource:
    source: InputSource
    platform: str
    adapter_version: str
    content_sha256: str
    status: Literal["ingested", "skipped_duplicate"]
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0


class UsageStore:
    """SQLite-backed incremental store with canonical provider/model daily rows."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        try:
            connection = sqlite3.connect(self.path, timeout=30)
        except sqlite3.Error as exc:
            raise StoreError(f"{self.path}: unable to open store: {exc}") from exc
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 30000")
        try:
            yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        try:
            with self._connection() as connection:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    connection.executescript(
                        """
                        CREATE TABLE usage_records (
                            platform TEXT NOT NULL,
                            provider TEXT NOT NULL,
                            date TEXT NOT NULL,
                            model_id TEXT NOT NULL,
                            input_tokens INTEGER NOT NULL CHECK (input_tokens >= 0),
                            output_tokens INTEGER NOT NULL CHECK (output_tokens >= 0),
                            cached_tokens INTEGER NOT NULL CHECK (cached_tokens >= 0),
                            adapter_version TEXT NOT NULL,
                            updated_at TEXT NOT NULL,
                            PRIMARY KEY (platform, date, provider, model_id),
                            CHECK (cached_tokens <= input_tokens)
                        ) WITHOUT ROWID;

                        CREATE TABLE ingestion_log (
                            platform TEXT NOT NULL,
                            adapter_version TEXT NOT NULL,
                            content_sha256 TEXT NOT NULL,
                            source_path TEXT NOT NULL,
                            ingested_at TEXT NOT NULL,
                            record_count INTEGER NOT NULL CHECK (record_count >= 0),
                            PRIMARY KEY (platform, adapter_version, content_sha256)
                        ) WITHOUT ROWID;

                        PRAGMA user_version = 3;
                        """
                    )
                    version = SCHEMA_VERSION
                else:
                    if version == 1:
                        self._migrate_v1_to_v2(connection)
                        version = 2
                    if version == 2:
                        self._migrate_v2_to_v3(connection)
                        version = 3
                if version != SCHEMA_VERSION:
                    raise StoreError(
                        f"{self.path}: unsupported store schema version {version}; "
                        f"expected {SCHEMA_VERSION}"
                    )
        except sqlite3.Error as exc:
            raise StoreError(f"{self.path}: unable to initialize store: {exc}") from exc

    def _migrate_v1_to_v2(self, connection: sqlite3.Connection) -> None:
        """Add the model dimension while preserving pre-existing rows."""

        try:
            connection.executescript(
                """
                BEGIN IMMEDIATE;

                CREATE TABLE usage_records_v2 (
                    platform TEXT NOT NULL,
                    date TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    input_tokens INTEGER NOT NULL CHECK (input_tokens >= 0),
                    output_tokens INTEGER NOT NULL CHECK (output_tokens >= 0),
                    cached_tokens INTEGER NOT NULL CHECK (cached_tokens >= 0),
                    adapter_version TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (platform, date, model_id),
                    CHECK (cached_tokens <= input_tokens)
                ) WITHOUT ROWID;

                INSERT INTO usage_records_v2 (
                    platform, date, model_id, input_tokens, output_tokens,
                    cached_tokens, adapter_version, updated_at
                )
                SELECT
                    platform, date, 'unknown', input_tokens, output_tokens,
                    cached_tokens, adapter_version, updated_at
                FROM usage_records;

                DROP TABLE usage_records;
                ALTER TABLE usage_records_v2 RENAME TO usage_records;
                PRAGMA user_version = 2;
                COMMIT;
                """
            )
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise

    def _migrate_v2_to_v3(self, connection: sqlite3.Connection) -> None:
        """Add provider to the identity while preserving pre-existing rows."""

        try:
            connection.executescript(
                """
                BEGIN IMMEDIATE;

                CREATE TABLE usage_records_v3 (
                    platform TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    date TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    input_tokens INTEGER NOT NULL CHECK (input_tokens >= 0),
                    output_tokens INTEGER NOT NULL CHECK (output_tokens >= 0),
                    cached_tokens INTEGER NOT NULL CHECK (cached_tokens >= 0),
                    adapter_version TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (platform, date, provider, model_id),
                    CHECK (cached_tokens <= input_tokens)
                ) WITHOUT ROWID;

                INSERT INTO usage_records_v3 (
                    platform, provider, date, model_id, input_tokens,
                    output_tokens, cached_tokens, adapter_version, updated_at
                )
                SELECT
                    platform,
                    CASE platform
                        WHEN 'deepseek' THEN 'deepseek'
                        WHEN 'qianfan' THEN 'baidu-qianfan'
                        WHEN 'qianwenai' THEN 'qianwen'
                        ELSE platform
                    END,
                    date, model_id, input_tokens, output_tokens,
                    cached_tokens, adapter_version, updated_at
                FROM usage_records;

                DROP TABLE usage_records;
                ALTER TABLE usage_records_v3 RENAME TO usage_records;
                PRAGMA user_version = 3;
                COMMIT;
                """
            )
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise

    def has_ingestion(
        self, platform: str, adapter_version: str, content_sha256: str
    ) -> bool:
        try:
            with self._connection() as connection:
                row = connection.execute(
                    """
                    SELECT 1
                    FROM ingestion_log
                    WHERE platform = ? AND adapter_version = ? AND content_sha256 = ?
                    """,
                    (platform, adapter_version, content_sha256),
                ).fetchone()
        except sqlite3.Error as exc:
            raise StoreError(f"{self.path}: unable to read ingestion log: {exc}") from exc
        return row is not None

    def apply_batch(
        self,
        prepared_sources: Sequence[PreparedSource],
        *,
        force: bool = False,
        ingested_at: str | None = None,
    ) -> list[AppliedSource]:
        """Apply all parsed sources atomically.

        Each source is a snapshot/partial update. Dates present in the source
        replace the matching platform/date provider/model rows; dates absent
        from it are left untouched. Exact file content already ingested by the
        same adapter version is skipped unless ``force`` is true.
        """

        if not prepared_sources:
            return []
        timestamp = ingested_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
        results: list[AppliedSource] = []

        try:
            with self._connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                try:
                    for item in prepared_sources:
                        platform = item.adapter.platform
                        version = item.adapter.version
                        digest = item.content_sha256
                        already_ingested = connection.execute(
                            """
                            SELECT 1
                            FROM ingestion_log
                            WHERE platform = ? AND adapter_version = ? AND content_sha256 = ?
                            """,
                            (platform, version, digest),
                        ).fetchone()

                        if already_ingested is not None and not force:
                            results.append(
                                AppliedSource(
                                    source=item.source,
                                    platform=platform,
                                    adapter_version=version,
                                    content_sha256=digest,
                                    status="skipped_duplicate",
                                )
                            )
                            continue

                        self._validate_records(item)
                        existing_rows = {
                            (row["date"], row["provider"], row["model_id"]): (
                                row["input_tokens"],
                                row["output_tokens"],
                                row["cached_tokens"],
                            )
                            for row in connection.execute(
                                """
                                SELECT date, provider, model_id, input_tokens,
                                       output_tokens, cached_tokens
                                FROM usage_records
                                WHERE platform = ?
                                """,
                                (platform,),
                            )
                        }

                        inserted = 0
                        updated = 0
                        unchanged = 0
                        entries_by_date: dict[str, set[tuple[str, str]]] = {}
                        for record in item.records:
                            if record.model_id is None:
                                raise DataValidationError(
                                    f"{item.source.path}: record for {record.date} has "
                                    "no resolved model_id"
                                )
                            if record.provider is None:
                                raise DataValidationError(
                                    f"{item.source.path}: record for {record.date} has "
                                    "no resolved provider"
                                )
                            model_id = record.model_id
                            provider = record.provider
                            entries_by_date.setdefault(record.date, set()).add(
                                (provider, model_id)
                            )
                            values = (
                                record.input_tokens,
                                record.output_tokens,
                                record.cached_tokens,
                            )
                            row_key = (record.date, provider, model_id)
                            previous = existing_rows.get(row_key)
                            if previous is None:
                                connection.execute(
                                    """
                                    INSERT INTO usage_records (
                                        platform, provider, date, model_id,
                                        input_tokens, output_tokens, cached_tokens,
                                        adapter_version, updated_at
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                                    """,
                                    (
                                        record.platform,
                                        provider,
                                        record.date,
                                        model_id,
                                        record.input_tokens,
                                        record.output_tokens,
                                        record.cached_tokens,
                                        version,
                                        timestamp,
                                    ),
                                )
                                inserted += 1
                            elif previous != values:
                                connection.execute(
                                    """
                                    UPDATE usage_records
                                    SET input_tokens = ?, output_tokens = ?,
                                        cached_tokens = ?, adapter_version = ?,
                                        updated_at = ?
                                    WHERE platform = ? AND date = ?
                                      AND provider = ? AND model_id = ?
                                    """,
                                    (
                                        record.input_tokens,
                                        record.output_tokens,
                                        record.cached_tokens,
                                        version,
                                        timestamp,
                                        record.platform,
                                        record.date,
                                        provider,
                                        model_id,
                                    ),
                                )
                                updated += 1
                            else:
                                connection.execute(
                                    """
                                    UPDATE usage_records
                                    SET adapter_version = ?, updated_at = ?
                                    WHERE platform = ? AND date = ?
                                      AND provider = ? AND model_id = ?
                                    """,
                                    (
                                        version,
                                        timestamp,
                                        record.platform,
                                        record.date,
                                        provider,
                                        model_id,
                                    ),
                                )
                                unchanged += 1
                            existing_rows[row_key] = values

                        removed = 0
                        stale_keys = [
                            key
                            for key in existing_rows
                            if key[0] in entries_by_date
                            and (key[1], key[2]) not in entries_by_date[key[0]]
                        ]
                        for stale_date, stale_provider, stale_model in stale_keys:
                            connection.execute(
                                """
                                DELETE FROM usage_records
                                WHERE platform = ? AND date = ?
                                  AND provider = ? AND model_id = ?
                                """,
                                (
                                    platform,
                                    stale_date,
                                    stale_provider,
                                    stale_model,
                                ),
                            )
                            existing_rows.pop(
                                (stale_date, stale_provider, stale_model), None
                            )
                            removed += 1

                        connection.execute(
                            """
                            INSERT INTO ingestion_log (
                                platform, adapter_version, content_sha256,
                                source_path, ingested_at, record_count
                            ) VALUES (?, ?, ?, ?, ?, ?)
                            ON CONFLICT (platform, adapter_version, content_sha256)
                            DO UPDATE SET
                                source_path = excluded.source_path,
                                ingested_at = excluded.ingested_at,
                                record_count = excluded.record_count
                            """,
                            (
                                platform,
                                version,
                                digest,
                                str(item.source.path),
                                timestamp,
                                len(item.records),
                            ),
                        )
                        results.append(
                            AppliedSource(
                                source=item.source,
                                platform=platform,
                                adapter_version=version,
                                content_sha256=digest,
                                status="ingested",
                                inserted=inserted,
                                updated=updated,
                                unchanged=unchanged,
                                removed=removed,
                            )
                        )
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
        except StoreError:
            raise
        except sqlite3.Error as exc:
            raise StoreError(f"{self.path}: failed to update store: {exc}") from exc

        return results

    @staticmethod
    def _validate_records(item: PreparedSource) -> None:
        expected_platform = item.adapter.platform
        seen_keys: set[tuple[str, str | None, str | None]] = set()
        for record in item.records:
            if record.platform != expected_platform:
                raise DataValidationError(
                    f"{item.source.path}: adapter {expected_platform!r} returned "
                    f"record for platform {record.platform!r}"
                )
            key = (record.date, record.provider, record.model_id)
            if key in seen_keys:
                provider_description = record.provider or "<unresolved>"
                model_description = record.model_id or "<unresolved>"
                raise DataValidationError(
                    f"{item.source.path}: adapter {expected_platform!r} returned "
                    f"duplicate date/provider/model "
                    f"{record.date}/{provider_description}/{model_description}"
                )
            seen_keys.add(key)

    def records(self, *, platform: str | None = None) -> list[UsageRecord]:
        parameters: tuple[object, ...] = ()
        where = ""
        if platform is not None:
            where = "WHERE platform = ?"
            parameters = (platform,)
        try:
            with self._connection() as connection:
                rows = connection.execute(
                    f"""
                    SELECT platform, provider, date, model_id, input_tokens,
                           output_tokens, cached_tokens
                    FROM usage_records
                    {where}
                    ORDER BY platform, date, provider, model_id
                    """,
                    parameters,
                ).fetchall()
        except sqlite3.Error as exc:
            raise StoreError(f"{self.path}: unable to read records: {exc}") from exc
        return [
            UsageRecord(
                platform=row["platform"],
                date=row["date"],
                input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"],
                cached_tokens=row["cached_tokens"],
                model_id=row["model_id"],
                provider=row["provider"],
            )
            for row in rows
        ]


def write_unified_export(
    store: UsageStore,
    output: Path | str,
    *,
    file_format: str | None = None,
    platform: str | None = None,
) -> int:
    output_path = Path(output).expanduser().resolve()
    selected_format = file_format or (
        "csv" if output_path.suffix.lower() == ".csv" else "jsonl"
    )
    if selected_format not in {"jsonl", "csv"}:
        raise StoreError(f"unsupported export format {selected_format!r}")

    records = store.records(platform=platform)
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        file_descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{output_path.name}.", suffix=".tmp", dir=output_path.parent
        )
    except OSError as exc:
        raise StoreError(f"{output_path}: unable to create export file: {exc}") from exc
    temporary_path = Path(temporary_name)
    try:
        if selected_format == "jsonl":
            with os.fdopen(file_descriptor, "w", encoding="utf-8", newline="\n") as handle:
                for record in records:
                    handle.write(
                        json.dumps(
                            record.as_dict(),
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                    )
                    handle.write("\n")
        else:
            with os.fdopen(file_descriptor, "w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle, fieldnames=CSV_COLUMNS, lineterminator="\n"
                )
                writer.writeheader()
                for record in records:
                    writer.writerow(record.as_dict())
        os.replace(temporary_path, output_path)
    except OSError as exc:
        temporary_path.unlink(missing_ok=True)
        raise StoreError(f"{output_path}: unable to write export: {exc}") from exc
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise
    return len(records)
