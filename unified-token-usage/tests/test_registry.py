from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.server.errors import AdapterRegistryError
from src.server.registry import AdapterRegistry


class RegistryTests(unittest.TestCase):
    def test_builtin_adapters_are_discovered_without_central_registration(self) -> None:
        registry = AdapterRegistry()
        self.assertEqual(
            registry.platforms(),
            ["commandcode", "deepseek", "opencode", "qianfan", "qianwenai"],
        )
        for platform in registry.platforms():
            adapter = registry.resolve(platform)
            self.assertEqual(adapter.platform, platform)
            self.assertRegex(adapter.version, r"^\d{8}T\d{6}Z$")
            pinned = registry.resolve(f"{platform}@{adapter.version}")
            self.assertIs(pinned, adapter)

    def test_drop_in_newer_version_replaces_latest_without_hiding_old_version(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            version_dir = root / "deepseek" / "20261220T000000Z"
            version_dir.mkdir(parents=True)
            (version_dir / "helper.py").write_text("RECORDS = []\n", encoding="utf-8")
            (version_dir / "adapter.py").write_text(
                "from .helper import RECORDS\n"
                "from src.server.contracts import FileAdapter\n"
                "class NewDeepSeekAdapter(FileAdapter):\n"
                "    platform = 'deepseek'\n"
                "    version = '20261220T000000Z'\n"
                "    def parse(self, path):\n"
                "        return RECORDS\n"
                "ADAPTER = NewDeepSeekAdapter()\n",
                encoding="utf-8",
            )

            registry = AdapterRegistry(plugin_roots=[root])

            self.assertEqual(registry.resolve("deepseek").version, "20261220T000000Z")
            self.assertEqual(
                registry.resolve("deepseek@20261219T073004Z").version,
                "20261219T073004Z",
            )

    def test_non_timestamp_version_directory_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            version_dir = root / "demo" / "latest"
            version_dir.mkdir(parents=True)
            (version_dir / "adapter.py").write_text("", encoding="utf-8")

            with self.assertRaises(AdapterRegistryError):
                AdapterRegistry(plugin_roots=[root])


if __name__ == "__main__":
    unittest.main()
