"""Build traceability, environment detection, and startup logging utilities."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import platform
import subprocess
import sys
import tomllib

from . import __version__

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
TEMPORARY_ENVIRONMENT = "Temporary"
ENVIRONMENTS: tuple[str, ...] = ("Home", "Lab", "Office", TEMPORARY_ENVIRONMENT)
VALID_ENVIRONMENTS = set(ENVIRONMENTS)
_ENV_ALIASES: dict[str, str] = {
    "home": "Home",
    "local": "Home",
    "prod": "Home",
    "lab": "Lab",
    "test": "Lab",
    "office": "Office",
    "temporary": TEMPORARY_ENVIRONMENT,
    "temp": TEMPORARY_ENVIRONMENT,
}


def is_temporary_environment(raw: str) -> bool:
    """Return True if the environment name resolves to the ephemeral Temporary mode."""
    return _ENV_ALIASES.get((raw or "").strip().lower(), "Home") == TEMPORARY_ENVIRONMENT
APP_DIR = Path(__file__).resolve().parent.parent
APP_DATA_DIR_NAME = "DeviceMonitor"


def get_resource_dir() -> Path:
    """Return directory containing bundled read-only resources (Nuitka, PyInstaller, or repo root)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(meipass)
    if "__compiled__" in globals() or getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "mac_vendors.json").is_file() or (exe_dir / "assets").is_dir():
            return exe_dir
    return APP_DIR


def _read_pyproject_version(repo_root: Path = APP_DIR) -> str:
    """Read project version from pyproject.toml when available."""
    pyproject_path = repo_root / "pyproject.toml"
    if not pyproject_path.is_file():
        return __version__
    try:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        project_table = data.get("project")
        if isinstance(project_table, dict):
            version = project_table.get("version")
            if isinstance(version, str) and version.strip():
                return version.strip()
    except Exception:
        pass
    return __version__


def _load_generated_build_info() -> dict[str, str]:
    """Load build-time generated metadata from device_monitor._build_info when packaged.

    Source checkouts always resolve live version & Git metadata instead of a potentially
    stale local `_build_info.py` left over from an earlier `build.ps1` run.
    """
    is_packaged = bool(getattr(sys, "frozen", False) or "__compiled__" in globals())
    if not is_packaged:
        return {}
    try:
        from . import _build_info as generated  # type: ignore[import-not-found]

        return {
            "version": str(getattr(generated, "VERSION", "")).strip(),
            "build_number": str(getattr(generated, "BUILD_NUMBER", "")).strip(),
            "git_commit": str(
                getattr(generated, "GIT_COMMIT_DISPLAY", "")
                or getattr(generated, "GIT_COMMIT", "")
            ).strip(),
            "build_timestamp_utc": str(
                getattr(generated, "BUILD_TIMESTAMP_UTC", "")
            ).strip(),
        }
    except Exception:
        return {}


def normalize_environment(raw: str) -> str:
    """Normalize an environment name, preserving custom user-defined names."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return "Home"
    low = cleaned.lower()
    if low in _ENV_ALIASES:
        return _ENV_ALIASES[low]
    return cleaned


def get_app_data_dir() -> Path:
    """Return the per-user application data directory (%LocalAppData%\\DeviceMonitor on Windows)."""
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        return Path(local_app_data) / APP_DATA_DIR_NAME
    app_data = os.environ.get("APPDATA", "").strip()
    if app_data:
        return Path(app_data) / APP_DATA_DIR_NAME
    return Path.home() / ".local" / "share" / APP_DATA_DIR_NAME


DEFAULT_LOG_PATH = get_app_data_dir() / "device_monitor.log"


@dataclass(frozen=True)
class BuildInfo:
    """Immutable build and runtime metadata for traceability."""

    version: str
    build_number: str
    git_commit: str
    environment: str
    python_version: str
    os_info: str
    tk_version: str = ""
    log_path: str = str(DEFAULT_LOG_PATH)
    config_path: str = ""
    build_timestamp_utc: str = ""

    @property
    def status_bar_text(self) -> str:
        """Compact one-line representation for the bottom status bar."""
        return f"v{self.version} • Build {self.build_number} • {self.git_commit}"

    def format_system_info(self) -> str:
        """Detailed multi-line metadata suitable for clipboard and About view."""
        lines = [
            f"Application:  Network Device Monitor v{self.version}",
            f"Build:        {self.build_number}",
            f"Git Commit:   {self.git_commit}",
        ]
        if self.build_timestamp_utc:
            lines.append(f"Built (UTC):  {self.build_timestamp_utc}")
        lines.extend(
            [
                f"Environment:  {self.environment}",
                f"Python:       {self.python_version}",
                f"OS:           {self.os_info}",
            ]
        )
        if self.tk_version:
            lines.append(f"Tk/Tcl:       {self.tk_version}")
        if self.config_path:
            lines.append(f"Config File:  {self.config_path}")
        lines.append(f"Log File:     {self.log_path}")
        return "\n".join(lines)


def _run_git_command(args: list[str], cwd: Path = APP_DIR) -> str:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=2,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return ""


def detect_environment(persisted_env: str = "") -> str:
    """Resolve target environment (Home, Lab, Office) from env var or persisted settings."""
    env_override = os.environ.get("DEVICE_MONITOR_ENV", "").strip().lower()
    if env_override in _ENV_ALIASES:
        return _ENV_ALIASES[env_override]
    persisted = (persisted_env or "").strip().lower()
    if persisted in _ENV_ALIASES:
        return _ENV_ALIASES[persisted]
    return "Home"


def get_build_info(
    tk_version: str = "",
    log_path: Path | None = None,
    config_path: Path | str | None = None,
    environment: str = "",
) -> BuildInfo:
    """Collect version, build number, git commit hash, environment, and runtime info."""
    generated = _load_generated_build_info()

    version = generated.get("version") or _read_pyproject_version()

    commit = os.environ.get("DEVICE_MONITOR_COMMIT", "").strip() or generated.get("git_commit", "")
    if not commit:
        raw_commit = _run_git_command(["rev-parse", "--short", "HEAD"])
        if raw_commit:
            is_dirty = bool(_run_git_command(["status", "--porcelain"]))
            commit = f"{raw_commit}-dirty" if is_dirty else raw_commit
        else:
            commit = "dev"

    build_number = os.environ.get("DEVICE_MONITOR_BUILD", "").strip() or generated.get("build_number", "")
    if not build_number:
        commit_date = _run_git_command(["log", "-1", "--format=%cd", "--date=format:%Y.%m.%d"])
        commit_count = _run_git_command(["rev-list", "--count", "HEAD"])
        if commit_date and commit_count:
            build_number = f"{commit_date}.{commit_count}"
        else:
            build_number = f"{datetime.now(timezone.utc).strftime('%Y.%m.%d.%H%M')}-local"

    build_timestamp_utc = generated.get("build_timestamp_utc", "")

    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    os_info = f"{platform.system()} {platform.release()} ({platform.version()})"

    return BuildInfo(
        version=version,
        build_number=build_number,
        git_commit=commit,
        environment=detect_environment(persisted_env=environment),
        python_version=py_ver,
        os_info=os_info,
        tk_version=tk_version,
        log_path=str(log_path or DEFAULT_LOG_PATH),
        config_path=str(config_path) if config_path else "",
        build_timestamp_utc=build_timestamp_utc,
    )


def configure_logging(build_info: BuildInfo, log_path: Path | None = None) -> logging.Logger:
    """Configure application file logging and record startup build/runtime metadata."""
    logger = logging.getLogger("device_monitor")
    logger.setLevel(logging.INFO)

    target_path = Path(log_path) if log_path is not None else Path(build_info.log_path)
    has_file_handler = any(
        isinstance(h, logging.FileHandler)
        and Path(getattr(h, "baseFilename", "")) == target_path.resolve()
        for h in logger.handlers
    )
    if not has_file_handler:
        try:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(
                target_path,
                maxBytes=512 * 1024,
                backupCount=3,
                encoding="utf-8",
            )
            handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
            )
            logger.addHandler(handler)
        except OSError:
            pass

    logger.info(
        "Startup | %s | Env=%s | Python=%s | Tk=%s | OS=%s",
        build_info.status_bar_text,
        build_info.environment,
        build_info.python_version,
        build_info.tk_version or "n/a",
        build_info.os_info,
    )
    return logger
