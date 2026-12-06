"""Device Monitor package for Windows 11 network monitoring and web-management access."""

from __future__ import annotations

from pathlib import Path
import tomllib


def _resolve_version() -> str:
    try:
        from . import _build_info as generated  # type: ignore[import-not-found]

        ver = str(getattr(generated, "VERSION", "")).strip()
        if ver:
            return ver
    except Exception:
        pass
    pyproject_path = Path(__file__).resolve().parent.parent / "pyproject.toml"
    if pyproject_path.is_file():
        try:
            data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
            project_table = data.get("project")
            if isinstance(project_table, dict):
                ver = project_table.get("version")
                if isinstance(ver, str) and ver.strip():
                    return ver.strip()
        except Exception:
            pass
    return "0.1.0"


__version__ = _resolve_version()

