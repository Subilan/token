from __future__ import annotations

import hashlib
import importlib.util
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Iterable, Sequence

from .contracts import ADAPTER_API_VERSION, FileAdapter, PLATFORM_NAME_PATTERN
from .errors import AdapterRegistryError


VERSION_PATTERN = re.compile(r"^\d{8}T\d{6}Z$")
VERSION_FORMAT = "%Y%m%dT%H%M%SZ"
ADAPTER_FILENAME = "adapter.py"
BUILTIN_ADAPTER_ROOT = Path(__file__).resolve().parent / "adapters"


@dataclass(frozen=True, slots=True)
class AdapterListing:
    platform: str
    version: str
    source: Path


class AdapterRegistry:
    """Discover versioned adapter modules without central registration.

    A plugin root follows ``<root>/<platform>/<YYYYMMDDTHHMMSSZ>/adapter.py``.
    The latest timestamp is selected when only a platform name is supplied;
    ``platform@version`` pins a specific implementation.
    """

    def __init__(
        self,
        plugin_roots: Iterable[Path | str] = (),
        *,
        include_builtin: bool = True,
    ) -> None:
        roots: list[Path] = []
        if include_builtin:
            roots.append(BUILTIN_ADAPTER_ROOT)
        roots.extend(Path(root).expanduser().resolve() for root in plugin_roots)

        self._adapters: dict[str, dict[str, FileAdapter]] = {}
        self._sources: dict[tuple[str, str], Path] = {}
        seen_roots: set[Path] = set()
        for root in roots:
            if root in seen_roots:
                continue
            seen_roots.add(root)
            self._discover_root(root)

    def _discover_root(self, root: Path) -> None:
        if not root.exists() or not root.is_dir():
            raise AdapterRegistryError(f"adapter root is not a directory: {root}")

        for platform_dir in sorted(root.iterdir(), key=lambda item: item.name):
            if not platform_dir.is_dir() or platform_dir.name == "__pycache__":
                continue
            platform = platform_dir.name
            if not PLATFORM_NAME_PATTERN.fullmatch(platform):
                raise AdapterRegistryError(
                    f"{platform_dir}: invalid platform directory name {platform!r}"
                )

            for version_dir in sorted(platform_dir.iterdir(), key=lambda item: item.name):
                if not version_dir.is_dir() or version_dir.name == "__pycache__":
                    continue
                version = version_dir.name
                self._validate_version(platform, version, version_dir)
                adapter_file = version_dir / ADAPTER_FILENAME
                if not adapter_file.is_file():
                    raise AdapterRegistryError(
                        f"{version_dir}: missing {ADAPTER_FILENAME}"
                    )
                self._register(platform, version, adapter_file)

    @staticmethod
    def _validate_version(platform: str, version: str, path: Path) -> None:
        if not VERSION_PATTERN.fullmatch(version):
            raise AdapterRegistryError(
                f"{path}: adapter version directory must be a UTC timestamp "
                f"named YYYYMMDDTHHMMSSZ, got {version!r}"
            )
        try:
            parsed = datetime.strptime(version, VERSION_FORMAT)
        except ValueError as exc:
            raise AdapterRegistryError(
                f"{path}: adapter version {platform}@{version} is not a valid timestamp"
            ) from exc
        if parsed.strftime(VERSION_FORMAT) != version:
            raise AdapterRegistryError(
                f"{path}: adapter version {platform}@{version} is not canonical"
            )

    def _register(self, platform: str, version: str, adapter_file: Path) -> None:
        key = (platform, version)
        if key in self._sources:
            raise AdapterRegistryError(
                f"duplicate adapter {platform}@{version}: "
                f"{self._sources[key]} and {adapter_file}"
            )

        module = self._load_module(platform, version, adapter_file)
        adapter = getattr(module, "ADAPTER", None)
        if not isinstance(adapter, FileAdapter):
            raise AdapterRegistryError(
                f"{adapter_file}: must export ADAPTER as a FileAdapter instance"
            )
        if adapter.api_version != ADAPTER_API_VERSION:
            raise AdapterRegistryError(
                f"{adapter_file}: adapter API version {adapter.api_version!r} "
                f"is unsupported; expected {ADAPTER_API_VERSION}"
            )
        if adapter.platform != platform:
            raise AdapterRegistryError(
                f"{adapter_file}: adapter platform {adapter.platform!r} does not "
                f"match directory {platform!r}"
            )
        if adapter.version != version:
            raise AdapterRegistryError(
                f"{adapter_file}: adapter version {adapter.version!r} does not "
                f"match directory {version!r}"
            )

        self._adapters.setdefault(platform, {})[version] = adapter
        self._sources[key] = adapter_file

    @staticmethod
    def _load_module(platform: str, version: str, adapter_file: Path) -> ModuleType:
        digest = hashlib.sha256(str(adapter_file).encode("utf-8")).hexdigest()[:12]
        module_name = f"_unified_token_usage_plugin_{platform}_{version}_{digest}"
        spec = importlib.util.spec_from_file_location(
            module_name,
            adapter_file,
            submodule_search_locations=[str(adapter_file.parent)],
        )
        if spec is None or spec.loader is None:
            raise AdapterRegistryError(f"{adapter_file}: unable to create module spec")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            sys.modules.pop(module_name, None)
            raise AdapterRegistryError(
                f"{adapter_file}: failed to load adapter: {exc}"
            ) from exc
        return module

    def list_adapters(self) -> list[AdapterListing]:
        return [
            AdapterListing(platform, version, self._sources[(platform, version)])
            for platform in sorted(self._adapters)
            for version in sorted(self._adapters[platform])
        ]

    def platforms(self) -> list[str]:
        return sorted(self._adapters)

    def versions(self, platform: str) -> list[str]:
        return sorted(self._adapters.get(platform, {}))

    def resolve(self, platform_format: str) -> FileAdapter:
        selector = platform_format.strip()
        if not selector:
            raise AdapterRegistryError("platform format cannot be empty")
        if "@" in selector:
            platform, version = selector.split("@", 1)
            if not platform or not version:
                raise AdapterRegistryError(
                    f"invalid platform format selector {platform_format!r}"
                )
            try:
                return self._adapters[platform][version]
            except KeyError as exc:
                raise AdapterRegistryError(
                    f"unknown adapter {platform_format!r}; available: {self._selector_list()}"
                ) from exc

        versions = self.versions(selector)
        if not versions:
            raise AdapterRegistryError(
                f"unknown platform format {platform_format!r}; available: "
                f"{self._selector_list()}"
            )
        return self._adapters[selector][versions[-1]]

    def _selector_list(self) -> str:
        selectors: Sequence[str] = [
            f"{item.platform}@{item.version}" for item in self.list_adapters()
        ]
        return ", ".join(selectors) if selectors else "(none)"
