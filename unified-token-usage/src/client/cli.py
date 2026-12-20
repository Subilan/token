from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Mapping, Sequence

from .errors import ClientUsageError
from .store import ClientUsageStore
from .sync import sync_usage


DEFAULT_STORE = Path(__file__).resolve().parents[3] / "usage-client.sqlite3"


def _parse_sources(values: Sequence[str] | None) -> dict[str, tuple[Path, ...]]:
    overrides: dict[str, list[Path]] = {}
    for value in values or ():
        if "=" not in value:
            raise ClientUsageError(
                f"invalid --source {value!r}; expected HARNESS=PATH"
            )
        harness, raw_path = value.split("=", 1)
        harness = harness.strip()
        raw_path = raw_path.strip()
        if not harness or not raw_path:
            raise ClientUsageError(
                f"invalid --source {value!r}; expected HARNESS=PATH"
            )
        overrides.setdefault(harness, []).append(Path(raw_path))
    return {
        harness: tuple(paths)
        for harness, paths in overrides.items()
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="unified-token-usage",
        description=(
            "Aggregate local coding-harness usage from their convention "
            "locations into a client-side SQLite store."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    sync = subparsers.add_parser(
        "sync",
        help="Scan local harness conventions and sync the latest state.",
    )
    sync.add_argument(
        "--store",
        type=Path,
        default=DEFAULT_STORE,
        help=f"Client SQLite store path (default: {DEFAULT_STORE}).",
    )
    sync.add_argument(
        "--home",
        type=Path,
        default=None,
        help="Home directory used to discover harness conventions (default: ~).",
    )
    sync.add_argument(
        "--source",
        action="append",
        metavar="HARNESS=PATH",
        help=(
            "Optional local source override for one harness. Repeat or pass "
            "multiple paths as needed; convention paths are used by default."
        ),
    )
    sync.set_defaults(handler=_sync)
    return parser


def _sync(args: argparse.Namespace) -> int:
    overrides: Mapping[str, Sequence[Path]] = _parse_sources(args.source)
    store = ClientUsageStore(args.store)
    report = sync_usage(
        store,
        home=args.home,
        source_overrides=overrides,
    )
    for item in report.harnesses:
        if item.status == "missing":
            detail = "convention path not found; skipped"
        elif item.status == "unchanged":
            detail = f"unchanged rows={item.record_count}"
        else:
            detail = (
                f"rows={item.record_count}, inserted={item.inserted}, "
                f"updated={item.updated}, unchanged={item.unchanged}, "
                f"removed={item.removed}"
            )
        print(
            f"[{item.status}] {item.harness}@{item.adapter_version}: {detail}"
        )
    print(f"store: {store.path}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except ClientUsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
