from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from .contracts import InputSource
from .errors import UnifiedTokenUsageError
from .pipeline import ingest_sources
from .registry import AdapterRegistry
from .store import UsageStore, write_unified_export


def _registry(args: argparse.Namespace) -> AdapterRegistry:
    return AdapterRegistry(plugin_roots=args.plugin_dir or ())


def _list_adapters(args: argparse.Namespace) -> int:
    registry = _registry(args)
    for item in registry.list_adapters():
        print(f"{item.platform}\t{item.version}\t{item.source}")
    return 0


def _ingest(args: argparse.Namespace) -> int:
    registry = _registry(args)
    store = UsageStore(args.store)
    sources = [
        InputSource(path=Path(path), platform_format=platform_format)
        for path, platform_format in args.input
    ]
    report = ingest_sources(sources, store=store, registry=registry, force=args.force)
    for source in report.sources:
        detail = (
            "skipped exact duplicate"
            if source.status == "skipped_duplicate"
            else (
                f"inserted={source.inserted}, updated={source.updated}, "
                f"unchanged={source.unchanged}"
            )
        )
        print(
            f"[{source.status}] {source.platform}@{source.adapter_version} "
            f"{source.source.path}: {detail}"
        )
    print(
        f"total: inserted={report.inserted}, updated={report.updated}, "
        f"unchanged={report.unchanged}, skipped={report.skipped}"
    )
    return 0


def _export(args: argparse.Namespace) -> int:
    store = UsageStore(args.store)
    count = write_unified_export(
        store,
        args.output,
        file_format=args.file_format,
        platform=args.platform,
    )
    print(f"exported {count} record(s) to {Path(args.output).expanduser().resolve()}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="unified-token-usage",
        description=(
            "Normalize explicit (file path, platform format) token usage inputs "
            "through versioned adapters."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    adapters = subparsers.add_parser(
        "adapters", help="List discovered platform adapters and versions."
    )
    adapters.add_argument(
        "--plugin-dir",
        action="append",
        type=Path,
        help="Additional adapter root using <platform>/<timestamp>/adapter.py.",
    )
    adapters.set_defaults(handler=_list_adapters)

    ingest = subparsers.add_parser(
        "ingest",
        help="Incrementally ingest one or more explicit path/format input pairs.",
    )
    ingest.add_argument("--store", required=True, type=Path, help="SQLite store path.")
    ingest.add_argument(
        "--input",
        nargs=2,
        action="append",
        required=True,
        metavar=("PATH", "FORMAT"),
        help=(
            "Input pair. Repeat for multiple files. FORMAT is a platform such as "
            "'deepseek' (latest version) or 'deepseek@20261219T073004Z'."
        ),
    )
    ingest.add_argument(
        "--plugin-dir",
        action="append",
        type=Path,
        help="Additional adapter root using <platform>/<timestamp>/adapter.py.",
    )
    ingest.add_argument(
        "--force",
        action="store_true",
        help="Re-parse even if identical file content was already ingested.",
    )
    ingest.set_defaults(handler=_ingest)

    export = subparsers.add_parser(
        "export", help="Export canonical records from the store."
    )
    export.add_argument("--store", required=True, type=Path, help="SQLite store path.")
    export.add_argument("--output", required=True, type=Path, help="Output file path.")
    export.add_argument(
        "--file-format",
        choices=("jsonl", "csv"),
        help="Output format; inferred from .csv suffix, otherwise jsonl.",
    )
    export.add_argument(
        "--platform",
        help="Export only one platform while using the same canonical schema.",
    )
    export.set_defaults(handler=_export)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except UnifiedTokenUsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
