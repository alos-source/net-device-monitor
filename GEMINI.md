# Python Development Rules

## Package & Environment Management (`uv`)
- Always use **`uv`** for Python project and package management instead of raw `pip`, `venv`, `poetry`, or `conda`.
- **Project Initialization**: Use `uv init` when creating new Python projects.
- **Dependency Management**: Use `uv add <package>` and `uv remove <package>` to manage dependencies in `pyproject.toml` and `uv.lock`.
- **Running Code & Tests**: Execute Python scripts, entry points, and test suites via `uv run` (e.g., `uv run main.py`, `uv run python -m unittest`, `uv run pytest`).

