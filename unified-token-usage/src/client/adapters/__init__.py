from .claude_code import ClaudeCodeAdapter
from .codex import CodexAdapter
from .oh_my_pi import OhMyPiAdapter
from .opencode import OpenCodeAdapter
from .pi import PiAdapter


DEFAULT_ADAPTERS = (
    CodexAdapter(),
    ClaudeCodeAdapter(),
    PiAdapter(),
    OhMyPiAdapter(),
    OpenCodeAdapter(),
)

__all__ = [
    "ClaudeCodeAdapter",
    "CodexAdapter",
    "DEFAULT_ADAPTERS",
    "OhMyPiAdapter",
    "OpenCodeAdapter",
    "PiAdapter",
]
