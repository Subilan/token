from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO

from src.client.adapters import DEFAULT_ADAPTERS
from src.client.cli import build_parser
from src.client.models import normalize_model_id
from src.client.store import ClientUsageStore
from src.client.sync import sync_usage


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


class ClientAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.home = Path(self.temporary_directory.name)
        self.adapters = {adapter.harness: adapter for adapter in DEFAULT_ADAPTERS}

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def _write_codex_fixture(self) -> None:
        sessions = self.home / ".codex" / "sessions" / "2026" / "12" / "20"
        write_jsonl(
            sessions / "rollout-main.jsonl",
            [
                {
                    "timestamp": "2026-12-19T16:00:00Z",
                    "type": "session_meta",
                    "payload": {"id": "codex-session", "model_provider": "custom"},
                },
                {
                    "timestamp": "2026-12-19T16:29:00Z",
                    "type": "turn_context",
                    "payload": {
                        "turn_id": "turn-1",
                        "model": "deepseek-v4.1-flash",
                    },
                },
                {
                    "timestamp": "2026-12-19T16:30:00Z",
                    "type": "token_usage_record",
                    "payload": {
                        "thread_id": "codex-session",
                        "turn_id": "turn-1",
                        "response_id": "response-1",
                        "usage": {
                            "input_tokens": 100,
                            "cached_input_tokens": 40,
                            "cache_write_input_tokens": 0,
                            "output_tokens": 10,
                            "reasoning_output_tokens": 4,
                            "total_tokens": 110,
                        },
                    },
                },
                {
                    "timestamp": "2026-12-19T16:30:00Z",
                    "type": "token_usage_record",
                    "payload": {
                        "thread_id": "codex-session",
                        "turn_id": "turn-1",
                        "response_id": "response-1",
                        "usage": {
                            "input_tokens": 100,
                            "cached_input_tokens": 40,
                            "cache_write_input_tokens": 0,
                            "output_tokens": 10,
                            "reasoning_output_tokens": 4,
                            "total_tokens": 110,
                        },
                    },
                },
            ],
        )
        archived = self.home / ".codex" / "archived_sessions"
        write_jsonl(
            archived / "rollout-legacy.jsonl",
            [
                {
                    "timestamp": "2026-12-18T09:59:00Z",
                    "type": "session_meta",
                    "payload": {"id": "legacy-session"},
                },
                {
                    "timestamp": "2026-12-18T09:59:30Z",
                    "type": "turn_context",
                    "payload": {"turn_id": "legacy-turn", "model": "gpt-5.4"},
                },
                {
                    "timestamp": "2026-12-18T10:00:00Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "last_token_usage": {
                                "input_tokens": 100,
                                "cached_input_tokens": 40,
                                "cache_write_input_tokens": 0,
                                "output_tokens": 10,
                                "reasoning_output_tokens": 0,
                                "total_tokens": 110,
                            },
                            "total_token_usage": {
                                "input_tokens": 100,
                                "cached_input_tokens": 40,
                                "cache_write_input_tokens": 0,
                                "output_tokens": 10,
                                "reasoning_output_tokens": 0,
                                "total_tokens": 110,
                            },
                        },
                    },
                },
                {
                    "timestamp": "2026-12-18T10:01:00Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "last_token_usage": {
                                "input_tokens": 0,
                                "cached_input_tokens": 0,
                                "cache_write_input_tokens": 0,
                                "output_tokens": 0,
                                "reasoning_output_tokens": 0,
                                "total_tokens": 0,
                            },
                            "total_token_usage": {
                                "input_tokens": 150,
                                "cached_input_tokens": 60,
                                "cache_write_input_tokens": 0,
                                "output_tokens": 20,
                                "reasoning_output_tokens": 0,
                                "total_tokens": 170,
                            },
                        },
                    },
                },
            ],
        )

    def _write_claude_fixture(self) -> None:
        projects = self.home / ".claude" / "projects"
        usage = {
            "input_tokens": 10,
            "cache_creation_input_tokens": 2,
            "cache_read_input_tokens": 20,
            "output_tokens": 5,
        }
        rows = [
            {
                "timestamp": "2026-12-01T02:00:00Z",
                "type": "assistant",
                "message": {
                    "id": "message-1",
                    "role": "assistant",
                    "model": "deepseek-flash",
                    "usage": usage,
                },
            },
            {
                "timestamp": "2026-12-01T03:00:00Z",
                "type": "assistant",
                "message": {
                    "id": "message-1",
                    "role": "assistant",
                    "model": "deepseek-flash",
                    "usage": usage,
                },
            },
            {
                "timestamp": "2026-12-01T04:00:00Z",
                "type": "assistant",
                "message": {
                    "id": "synthetic-1",
                    "role": "assistant",
                    "model": "<synthetic>",
                    "usage": usage,
                },
            },
        ]
        write_jsonl(projects / "project" / "session.jsonl", rows)

    def _write_pi_fixture(self) -> None:
        sessions = self.home / ".pi" / "agent" / "sessions" / "project"
        event = {
            "type": "message",
            "id": "entry-1",
            "timestamp": "2026-12-02T02:00:00Z",
            "message": {
                "role": "assistant",
                "model": "deepseek-v4.1-flash",
                "usage": {
                    "input": 10,
                    "output": 5,
                    "cacheRead": 20,
                    "cacheWrite": 3,
                    "reasoning": 1,
                    "totalTokens": 38,
                },
            },
        }
        write_jsonl(sessions / "one.jsonl", [event])
        write_jsonl(sessions / "copied.jsonl", [event])

    def _write_omp_fixture(self) -> None:
        sessions = self.home / ".omp" / "agent" / "sessions" / "project"
        write_jsonl(
            sessions / "one.jsonl",
            [
                {
                    "type": "message",
                    "id": "omp-entry-1",
                    "timestamp": "2026-12-04T02:00:00Z",
                    "message": {
                        "role": "assistant",
                        "model": "deepseek/deepseek-v4.1-flash",
                        "credentialId": "MUST_NOT_BE_EXPORTED",
                        "providerPayload": {"secret": "MUST_NOT_BE_EXPORTED"},
                        "usage": {
                            "input": 8,
                            "output": 4,
                            "cacheRead": 12,
                            "cacheWrite": 0,
                            "reasoningTokens": 3,
                            "totalTokens": 24,
                        },
                    },
                }
            ],
        )

    def _write_opencode_fixture(self) -> None:
        data_dir = self.home / ".local" / "share" / "opencode"
        data_dir.mkdir(parents=True)
        connection = sqlite3.connect(data_dir / "opencode.db")
        connection.execute(
            """
            CREATE TABLE message (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                time_created INTEGER NOT NULL,
                time_updated INTEGER NOT NULL,
                data TEXT NOT NULL
            )
            """
        )
        assistant = {
            "role": "assistant",
            "providerID": "opencode-go",
            "modelID": "deepseek-v4.1-flash",
            "tokens": {
                "input": 10,
                "output": 5,
                "reasoning": 7,
                "cache": {"read": 20, "write": 3},
                "total": 45,
            },
        }
        zero_error = {
            "role": "assistant",
            "error": {"name": "ProviderError"},
            "tokens": {
                "input": 0,
                "output": 0,
                "reasoning": 0,
                "cache": {"read": 0, "write": 0},
            },
        }
        connection.execute(
            "INSERT INTO message VALUES (?, ?, ?, ?, ?)",
            (
                "message-1",
                "session-1",
                1792549800000,
                1792549800000,
                json.dumps(assistant),
            ),
        )
        connection.execute(
            "INSERT INTO message VALUES (?, ?, ?, ?, ?)",
            (
                "message-2",
                "session-1",
                1792549900000,
                1792549900000,
                json.dumps(zero_error),
            ),
        )
        connection.commit()
        connection.close()
        # An auth file is intentionally planted next to the convention path.
        # Adapters must never open it.
        (data_dir / "auth.json").write_text(
            '{"token": "MUST_NOT_BE_READ"}', encoding="utf-8"
        )

    def _write_all_fixtures(self) -> None:
        self._write_codex_fixture()
        self._write_claude_fixture()
        self._write_pi_fixture()
        self._write_omp_fixture()
        self._write_opencode_fixture()

    def test_default_adapters_cover_all_five_harnesses(self) -> None:
        self.assertEqual(
            [adapter.harness for adapter in DEFAULT_ADAPTERS],
            ["codex", "claude-code", "pi", "oh-my-pi", "opencode"],
        )
        for adapter in DEFAULT_ADAPTERS:
            paths = adapter.convention_paths(self.home)
            self.assertTrue(paths)
            self.assertTrue(all(path == self.home or self.home in path.parents for path in paths))

    def test_qianfan_code_latest_collapses_into_deepseek_flash(self) -> None:
        self.assertEqual(
            normalize_model_id("qianfan-code-latest"),
            "deepseek/deepseek-flash",
        )
        self.assertEqual(
            normalize_model_id("qianfan/qianfan-code-latest"),
            "deepseek/deepseek-flash",
        )

    def test_sync_uses_conventions_normalizes_and_keeps_a_strict_client_schema(self) -> None:
        self._write_all_fixtures()
        store_path = self.home / "usage-client.sqlite3"
        store = ClientUsageStore(store_path)

        report = sync_usage(store, home=self.home, synced_at="2026-12-20T02:00:00+00:00")
        self.assertEqual(
            [(item.harness, item.status) for item in report.harnesses],
            [(adapter.harness, "synced") for adapter in DEFAULT_ADAPTERS],
        )
        self.assertEqual(
            {
                (record.harness, record.date, record.model_id): (
                    record.input_tokens,
                    record.output_tokens,
                    record.cached_tokens,
                )
                for record in store.records()
            },
            {
                ("codex", "2026-12-18", "openai/gpt-5.4"): (150, 20, 60),
                ("codex", "2026-12-20", "deepseek/deepseek-v4.1-flash"): (
                    100,
                    10,
                    40,
                ),
                ("claude-code", "2026-12-01", "deepseek/deepseek-flash"): (
                    32,
                    5,
                    20,
                ),
                ("pi", "2026-12-02", "deepseek/deepseek-v4.1-flash"): (
                    33,
                    5,
                    20,
                ),
                ("oh-my-pi", "2026-12-04", "deepseek/deepseek-v4.1-flash"): (
                    20,
                    4,
                    12,
                ),
                ("opencode", "2026-10-21", "deepseek/deepseek-v4.1-flash"): (
                    33,
                    12,
                    20,
                ),
            },
        )
        exported_text = store_path.read_bytes()
        self.assertNotIn(b"MUST_NOT_BE_READ", exported_text)
        self.assertNotIn(b"MUST_NOT_BE_EXPORTED", exported_text)

        with sqlite3.connect(store_path) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
            usage_columns = [
                row[1]
                for row in connection.execute("PRAGMA table_info(usage_records)")
            ]
            self.assertEqual(
                usage_columns,
                [
                    "harness",
                    "date",
                    "model_id",
                    "input_tokens",
                    "output_tokens",
                    "cached_tokens",
                    "adapter_version",
                    "updated_at",
                ],
            )
            self.assertNotIn("platform", usage_columns)
            self.assertNotIn("provider", usage_columns)
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM sync_log"
                ).fetchone()[0],
                5,
            )
        connection.close()

        second = sync_usage(store, home=self.home, synced_at="2026-12-20T02:01:00+00:00")
        self.assertEqual(
            [(item.harness, item.status) for item in second.harnesses],
            [(adapter.harness, "unchanged") for adapter in DEFAULT_ADAPTERS],
        )

    def test_sync_replaces_the_previous_harness_snapshot(self) -> None:
        self._write_all_fixtures()
        store = ClientUsageStore(self.home / "usage-client.sqlite3")
        sync_usage(store, home=self.home)

        pi_session = (
            self.home / ".pi" / "agent" / "sessions" / "project" / "one.jsonl"
        )
        copied_session = pi_session.with_name("copied.jsonl")
        write_jsonl(pi_session, [])
        write_jsonl(copied_session, [])

        report = sync_usage(store, home=self.home)
        pi_report = next(item for item in report.harnesses if item.harness == "pi")
        self.assertEqual((pi_report.status, pi_report.removed), ("synced", 1))
        self.assertEqual(store.records(harness="pi"), [])
        self.assertTrue(store.records(harness="codex"))

    def test_sync_preserves_server_backfill_until_live_usage_covers_the_key(self) -> None:
        self._write_all_fixtures()
        store_path = self.home / "usage-client.sqlite3"
        store = ClientUsageStore(store_path)
        sync_usage(store, home=self.home)

        with sqlite3.connect(store_path) as connection:
            connection.execute(
                """
                INSERT INTO usage_records (
                    harness, date, model_id, input_tokens, output_tokens,
                    cached_tokens, adapter_version, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "claude-code",
                    "2026-10-01",
                    "deepseek/deepseek-v4-pro",
                    100,
                    20,
                    50,
                    "server-backfill:test",
                    "2026-12-20T03:00:00+00:00",
                ),
            )
            connection.commit()

        preserved = sync_usage(store, home=self.home)
        claude_report = next(
            item for item in preserved.harnesses if item.harness == "claude-code"
        )
        self.assertEqual(claude_report.status, "unchanged")
        backfill_records = [
            record
            for record in store.records(harness="claude-code")
            if record.date == "2026-10-01"
        ]
        self.assertEqual(len(backfill_records), 1)
        self.assertEqual(backfill_records[0].input_tokens, 100)
        with sqlite3.connect(store_path) as connection:
            version = connection.execute(
                """
                SELECT adapter_version FROM usage_records
                WHERE harness = 'claude-code' AND date = '2026-10-01'
                """
            ).fetchone()[0]
            self.assertEqual(version, "server-backfill:test")
        connection.close()

        claude_session = (
            self.home / ".claude" / "projects" / "project" / "session.jsonl"
        )
        with claude_session.open("a", encoding="utf-8") as stream:
            stream.write(
                json.dumps(
                    {
                        "timestamp": "2026-10-01T02:00:00Z",
                        "type": "assistant",
                        "message": {
                            "id": "live-october-message",
                            "role": "assistant",
                            "model": "deepseek-v4-pro",
                            "usage": {
                                "input_tokens": 1000,
                                "cache_read_input_tokens": 200,
                                "output_tokens": 50,
                            },
                        },
                    }
                )
                + "\n"
            )

        replaced = sync_usage(store, home=self.home)
        claude_report = next(
            item for item in replaced.harnesses if item.harness == "claude-code"
        )
        self.assertEqual((claude_report.status, claude_report.updated), ("synced", 1))
        live_record = next(
            record
            for record in store.records(harness="claude-code")
            if record.date == "2026-10-01"
        )
        self.assertEqual(
            (live_record.input_tokens, live_record.output_tokens, live_record.cached_tokens),
            (1200, 50, 200),
        )
        with sqlite3.connect(store_path) as connection:
            version = connection.execute(
                """
                SELECT adapter_version FROM usage_records
                WHERE harness = 'claude-code' AND date = '2026-10-01'
                """
            ).fetchone()[0]
            self.assertEqual(version, "20261220T010000Z")
        connection.close()

    def test_only_sync_is_exposed_and_sources_are_optional(self) -> None:
        parser = build_parser()
        args = parser.parse_args(["sync"])
        self.assertEqual(args.command, "sync")
        self.assertIsNone(args.home)
        self.assertIsNone(args.source)
        with redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit):
                parser.parse_args(["ingest"])


if __name__ == "__main__":
    unittest.main()
