from pathlib import Path

from ._pi_sessions import PiSessionAdapter


class PiAdapter(PiSessionAdapter):
    harness = "pi"
    display_name = "Pi"
    version = "20261220T010000Z"

    def convention_paths(self, home: Path) -> tuple[Path, ...]:
        return (home / ".pi" / "agent" / "sessions",)


ADAPTER = PiAdapter()
