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

from .contracts import FileAdapter, InputSource, UsageRecord
from .errors import DataValidationError, StoreError


SCHEMA_VERSION = 1
CSV_COLUMNS = (
    "platform",
    "date",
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


class UsageStore:
    """SQLite-backed incremental store with one canonical row per platform/day."""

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
                            date TEXT NOT NULL,
                            input_tokens INTEGER NOT NULL CHECK (input_tokens >= 0),
                            output_tokens INTEGER NOT NULL CHECK (output_tokens >= 0),
                            cached_tokens INTEGER NOT NULL CHECK (cached_tokens >= 0),
                            adapter_version TEXT NOT NULL,
                            updated_at TEXT NOT NULL,
                            PRIMARY KEY (platform, date),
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

                        PRAGMA user_version = 1;
                        """
                    )
                elif version != SCHEMA_VERSION:
                    raise StoreError(
                        f"{self.path}: unsupported store schema version {version}; "
                        f"expected {SCHEMA_VERSION}"
                    )
        except sqlite3.Error as exc:
            raise StoreError(f"{self.path}: unable to initialize store: {exc}") from exc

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
        replace the matching platform/date row; dates absent from it are left
        untouched. Exact file content already ingested by the same adapter
        version is skipped unless ``force`` is true.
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
                            row["date"]: (
                                row["input_tokens"],
                                row["output_tokens"],
                                row["cached_tokens"],
                            )
                            for row in connection.execute(
                                """
                                SELECT date, input_tokens, output_tokens, cached_tokens
                                FROM usage_records
                                WHERE platform = ?
                                """,
                                (platform,),
                            )
                        }

                        inserted = 0
                        updated = 0
                        unchanged = 0
                        for record in item.records:
                            values = (
                                record.input_tokens,
                                record.output_tokens,
                                record.cached_tokens,
                            )
                            previous = existing_rows.get(record.date)
                            if previous is None:
                                connection.execute(
                                    """
                                    INSERT INTO usage_records (
                                        platform, date, input_tokens, output_tokens,
                                        cached_tokens, adapter_version, updated_at
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                                    """,
                                    (
                                        record.platform,
                                        record.date,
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
                                    """,
                                    (
                                        record.input_tokens,
                                        record.output_tokens,
                                        record.cached_tokens,
                                        version,
                                        timestamp,
                                        record.platform,
                                        record.date,
                                    ),
                                )
                                updated += 1
                            else:
                                connection.execute(
                                    """
                                    UPDATE usage_records
                                    SET adapter_version = ?, updated_at = ?
                                    WHERE platform = ? AND date = ?
                                    """,
                                    (version, timestamp, record.platform, record.date),
                                )
                                unchanged += 1
                            existing_rows[record.date] = values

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
        seen_dates: set[str] = set()
        for record in item.records:
            if record.platform != expected_platform:
                raise DataValidationError(
                    f"{item.source.path}: adapter {expected_platform!r} returned "
                    f"record for platform {record.platform!r}"
                )
            if record.date in seen_dates:
                raise DataValidationError(
                    f"{item.source.path}: adapter {expected_platform!r} returned "
                    f"duplicate date {record.date}"
                )
            seen_dates.add(record.date)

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
                    SELECT platform, date, input_tokens, output_tokens, cached_tokens
                    FROM usage_records
                    {where}
                    ORDER BY platform, date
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
