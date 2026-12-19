# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Generate a deterministic _build_info.py module for Python desktop builds.

Collects application version, build number, UTC timestamp, and Git commit hash
(including dirty state) with safe local/dev fallbacks when Git or CI variables
are unavailable.
"""

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import re
import subprocess
import tomllib

DEFAULT_VERSION = "0.1.0"
DEFAULT_GIT_COMMIT = "dev"
LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class BuildInfo:
    """Structured build metadata written into the generated Python module."""

    version: str
    build_number: str
    git_commit: str
    is_dirty: bool
    build_timestamp_utc: str


def _run_git_command(args: list[str], repo_root: Path) -> str | None:
    """Run a Git command in the repository root and return stdout on success."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (FileNotFoundError, OSError, subprocess.SubprocessError) as exc:
        LOGGER.warning("Git command %s failed: %s", args, exc)
        return None

    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _read_pyproject_version(repo_root: Path) -> str:
    """Read the project version from pyproject.toml if present."""
    pyproject_path = repo_root / "pyproject.toml"
    if not pyproject_path.is_file():
        return DEFAULT_VERSION

    try:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        LOGGER.warning("Could not read version from %s: %s", pyproject_path, exc)
        return DEFAULT_VERSION

    project_table = data.get("project")
    if isinstance(project_table, dict):
        version = project_table.get("version")
        if isinstance(version, str) and version.strip():
            return version.strip()
    return DEFAULT_VERSION


def collect_build_info(
    repo_root: Path,
    version_override: str | None = None,
    build_number_override: str | None = None,
) -> BuildInfo:
    """Collect deterministic build metadata with local fallbacks."""
    now_utc = datetime.now(timezone.utc)
    timestamp_utc = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    version = version_override or _read_pyproject_version(repo_root)
    env_build_number = os.environ.get("BUILD_NUMBER") or os.environ.get("GITHUB_RUN_NUMBER")
    if build_number_override:
        build_number = build_number_override
    elif env_build_number:
        build_number = env_build_number
    else:
        commit_date = _run_git_command(
            ["log", "-1", "--format=%cd", "--date=format:%Y.%m.%d"], repo_root
        )
        commit_count = _run_git_command(["rev-list", "--count", "HEAD"], repo_root)
        if commit_date and commit_count:
            build_number = f"{commit_date}.{commit_count}"
        else:
            build_number = f"{now_utc.strftime('%Y.%m.%d.%H%M')}-local"

    git_commit = _run_git_command(["rev-parse", "--short", "HEAD"], repo_root) or DEFAULT_GIT_COMMIT
    git_status = _run_git_command(["status", "--porcelain"], repo_root)
    is_dirty = bool(git_status)

    return BuildInfo(
        version=version,
        build_number=build_number,
        git_commit=git_commit,
        is_dirty=is_dirty,
        build_timestamp_utc=timestamp_utc,
    )


def render_build_info_module(info: BuildInfo) -> str:
    """Render Python source code for the generated _build_info.py module."""
    commit_display = f"{info.git_commit}-dirty" if info.is_dirty else info.git_commit
    return (
        '"""Auto-generated build metadata. Do not edit manually."""\n\n'
        f"VERSION = {info.version!r}\n"
        f"BUILD_NUMBER = {info.build_number!r}\n"
        f"GIT_COMMIT = {info.git_commit!r}\n"
        f"IS_DIRTY = {info.is_dirty!r}\n"
        f"GIT_COMMIT_DISPLAY = {commit_display!r}\n"
        f"BUILD_TIMESTAMP_UTC = {info.build_timestamp_utc!r}\n"
    )


def write_build_info(output_path: Path, info: BuildInfo) -> None:
    """Write the rendered _build_info.py module to disk."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_build_info_module(info), encoding="utf-8")
    LOGGER.info("Wrote build metadata to %s", output_path)


def normalize_manifest_version(version: str) -> str:
    """Convert a project version (e.g. '0.4.0' or '1.2.3-rc1') to 4-part Windows manifest format."""
    core = version.strip().split("-", 1)[0].split("+", 1)[0]
    parts = [p for p in core.split(".") if p.isdigit()]
    while len(parts) < 4:
        parts.append("0")
    return ".".join(parts[:4])


_MANIFEST_VERSION_RE = re.compile(
    r'(<assemblyIdentity\b[^>]*\bversion=")([^"]+)(")',
    re.IGNORECASE,
)


def sync_app_manifest_version(manifest_path: Path, version: str) -> bool:
    """Sync <assemblyIdentity version="..."> in app.manifest to match `version`.

    Returns True if the manifest file was updated, False if already in sync or missing.
    """
    if not manifest_path.is_file():
        return False
    target_ver = normalize_manifest_version(version)
    original = manifest_path.read_text(encoding="utf-8")
    updated, count = _MANIFEST_VERSION_RE.subn(rf"\g<1>{target_ver}\g<3>", original, count=1)
    if count == 0 or updated == original:
        return False
    manifest_path.write_text(updated, encoding="utf-8")
    LOGGER.info("Synced %s assemblyIdentity version to %s", manifest_path, target_ver)
    return True


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate _build_info.py for Python desktop builds.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("device_monitor") / "_build_info.py",
        help="Destination path for the generated _build_info.py file.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path.cwd(),
        help="Repository root used to read pyproject.toml and Git metadata.",
    )
    parser.add_argument("--version", type=str, default=None, help="Explicit version override.")
    parser.add_argument(
        "--build-number",
        type=str,
        default=None,
        help="Explicit build number override.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Optional app.manifest path to keep assemblyIdentity version in sync (defaults to <repo-root>/app.manifest).",
    )
    return parser.parse_args()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = _parse_args()
    repo_root = args.repo_root.resolve()
    info = collect_build_info(
        repo_root=repo_root,
        version_override=args.version,
        build_number_override=args.build_number,
    )
    write_build_info(args.output, info)
    manifest_path = args.manifest if args.manifest is not None else (repo_root / "app.manifest")
    sync_app_manifest_version(manifest_path, info.version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
