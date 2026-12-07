from dataclasses import dataclass, field
import os
from typing import Literal


def _parse_csv(raw: str) -> tuple[str, ...]:
    items = []
    for part in raw.split(","):
        cleaned = part.strip()
        if cleaned and cleaned not in items:
            items.append(cleaned)
    return tuple(items)


@dataclass
class AegisConfig:
    """Configuration for AegisFlow SDK clients, read from env by default."""

    base_url: str = "http://127.0.0.1:8000"
    api_key: str = field(default="", repr=False)
    agent_id: str = ""
    fail_mode: Literal["closed", "open"] = "closed"
    fail_open_actions: tuple[str, ...] = ()
    pause_mode: Literal["wait", "raise"] = "wait"
    pause_timeout: float = 120.0
    poll_interval: float = 0.5
    timeout: float = 10.0
    max_retries: int = 2

    def __post_init__(self) -> None:
        self.base_url = self.base_url.rstrip("/")
        if self.fail_mode not in ("closed", "open"):
            raise ValueError(f"Invalid fail_mode '{self.fail_mode}'; expected 'closed' or 'open'")
        if self.pause_mode not in ("wait", "raise"):
            raise ValueError(f"Invalid pause_mode '{self.pause_mode}'; expected 'wait' or 'raise'")

    @classmethod
    def from_env(cls) -> "AegisConfig":
        fail_mode_raw = os.getenv("AEGIS_FAIL_MODE", "closed").strip().lower()
        pause_mode_raw = os.getenv("AEGIS_PAUSE_MODE", "wait").strip().lower()
        return cls(
            base_url=os.getenv("AGENTS_GUARDRAIL_URL", "http://127.0.0.1:8000").strip(),
            api_key=os.getenv("AGENTS_GUARDRAIL_API_KEY", "").strip(),
            agent_id=os.getenv("AGENT_ID", "").strip(),
            fail_mode="open" if fail_mode_raw == "open" else "closed",
            fail_open_actions=_parse_csv(os.getenv("AEGIS_FAIL_OPEN_ACTIONS", "")),
            pause_mode="raise" if pause_mode_raw == "raise" else "wait",
            pause_timeout=float(os.getenv("AEGIS_PAUSE_TIMEOUT", "120")),
            poll_interval=float(os.getenv("AEGIS_POLL_INTERVAL", "0.5")),
            timeout=float(os.getenv("AEGIS_TIMEOUT", "10")),
            max_retries=int(os.getenv("AEGIS_RETRIES", "2")),
        )
