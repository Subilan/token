from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from .contracts import InputSource
from .errors import DataValidationError, UnifiedTokenUsageError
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
    metadata_by_platform: dict[str, list[Path]] = {}
    for platform_format, metadata_path in args.models or []:
        adapter = registry.resolve(platform_format)
        metadata_by_platform.setdefault(adapter.platform, []).append(
            Path(metadata_path)
        )

    sources: list[InputSource] = []
    used_metadata_platforms: set[str] = set()
    for path, platform_format in args.input:
        adapter = registry.resolve(platform_format)
        metadata_paths = tuple(metadata_by_platform.get(adapter.platform, ()))
        if metadata_paths:
            used_metadata_platforms.add(adapter.platform)
        sources.append(
            InputSource(
                path=Path(path),
                platform_format=platform_format,
                metadata_paths=metadata_paths,
            )
        )
    unused_metadata = sorted(set(metadata_by_platform) - used_metadata_platforms)
    if unused_metadata:
        raise DataValidationError(
            "--models was supplied for platform(s) without a matching --input: "
            + ", ".join(unused_metadata)
        )

    report = ingest_sources(
        sources,
        store=store,
        registry=registry,
        force=args.force,
        fallback_model=args.fallback_model,
    )
    for source in report.sources:
        detail = (
            "skipped exact duplicate"
            if source.status == "skipped_duplicate"
            else (
                f"inserted={source.inserted}, updated={source.updated}, "
                f"unchanged={source.unchanged}, removed={source.removed}"
            )
        )
        print(
            f"[{source.status}] {source.platform}@{source.adapter_version} "
            f"{source.source.path}: {detail}"
        )
    print(
        f"total: inserted={report.inserted}, updated={report.updated}, "
        f"unchanged={report.unchanged}, removed={report.removed}, "
        f"skipped={report.skipped}"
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
        prog="unified-token-usage-server",
        description=(
            "Deprecated: normalize server-side token usage exports through "
            "versioned platform adapters. Use 'unified-token-usage sync' for "
            "local client harness data."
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
        "--models",
        nargs=2,
        action="append",
        metavar=("FORMAT", "PATH"),
        help=(
            "Explicit companion model metadata for inputs of FORMAT, for example "
            "'--models qianwenai token-data-raw/qianwenai/models.json'."
        ),
    )
    ingest.add_argument(
        "--fallback-model",
        metavar="VENDOR/MODEL",
        help=(
            "Model ID used when an input row has no determinable model. "
            "Without this option such rows are stored as 'unknown'."
        ),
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
    print(
        "warning: the server-side export module is deprecated; "
        "use 'unified-token-usage sync' for local client usage",
        file=sys.stderr,
    )
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except UnifiedTokenUsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
