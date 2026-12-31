"""Drone video of whales, annotated. The name lives in branding.py; the version is here."""

# The one place the version is set (pyproject.toml reads it from here). MAJOR.MINOR.PATCH: MINOR for new features,
# PATCH for fixes. Before 1.0.0 nothing is kept for older files. See CHANGELOG.md.
__version__ = "0.39.0"
VERSION_DATE = "2026-12-30"

# The Python versions the program is tested with (released ones). Keep in step with pyproject.toml, the start files'
# PY_OK and the README (a test checks they agree).
PYTHON_TESTED = ((3, 10), (3, 14))


def python_supported(v=None) -> bool:
    import sys
    v = v or sys.version_info
    level = getattr(v, "releaselevel", v[3] if len(v) > 3 else "final")
    return PYTHON_TESTED[0] <= tuple(v[:2]) <= PYTHON_TESTED[1] and level == "final"
