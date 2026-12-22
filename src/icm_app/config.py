"""Environment and workspace configuration for the ICM runner."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_DEEPSEEK_MODEL = "deepseek-chat"


@dataclass(frozen=True)
class Settings:
    workspace_root: Path
    deepseek_api_key: str | None
    deepseek_base_url: str = DEFAULT_DEEPSEEK_BASE_URL
    deepseek_model: str = DEFAULT_DEEPSEEK_MODEL

    def require_api_key(self) -> str:
        if not self.deepseek_api_key or self.deepseek_api_key == "your_deepseek_api_key_here":
            raise RuntimeError(
                "DEEPSEEK_API_KEY is not configured. "
                f"Copy {self.workspace_root / '.env.example'} to {self.workspace_root / '.env'} "
                "and set DEEPSEEK_API_KEY=<your-key>."
            )
        return self.deepseek_api_key


def find_workspace_root(start: Path | None = None) -> Path:
    """Locate the ICM workspace root containing WORKSPACE.md and stages/."""
    candidate = (start or Path.cwd()).resolve()
    for parent in (candidate, *candidate.parents):
        if (parent / "WORKSPACE.md").is_file() and (parent / "stages").is_dir():
            return parent
    return candidate


def load_settings(workspace_root: Path | None = None) -> Settings:
    """Load settings from workspace .env and environment variables."""
    root = (workspace_root or find_workspace_root()).resolve()
    env_file = root / ".env"
    if env_file.is_file():
        load_dotenv(env_file, override=False)

    return Settings(
        workspace_root=root,
        deepseek_api_key=os.getenv("DEEPSEEK_API_KEY") or None,
        deepseek_base_url=os.getenv("DEEPSEEK_BASE_URL") or DEFAULT_DEEPSEEK_BASE_URL,
        deepseek_model=os.getenv("DEEPSEEK_MODEL") or DEFAULT_DEEPSEEK_MODEL,
    )
