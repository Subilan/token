from pathlib import Path

from ._pi_sessions import PiSessionAdapter


class OhMyPiAdapter(PiSessionAdapter):
    harness = "oh-my-pi"
    display_name = "oh my pi"
    version = "20261220T010000Z"

    def convention_paths(self, home: Path) -> tuple[Path, ...]:
        return (home / ".omp" / "agent" / "sessions",)


ADAPTER = OhMyPiAdapter()
