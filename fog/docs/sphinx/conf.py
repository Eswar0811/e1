"""Sphinx configuration for the EH-CLAP v3 fog node API reference.

Build with:

    .venv/bin/pip install -e ".[docs]"
    .venv/bin/sphinx-build -b html fog/docs/sphinx fog/docs/sphinx/_build/html
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make `fog` importable without an editable install being strictly required.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

project = "EH-CLAP v3 Fog Node"
copyright = "EH-CLAP v3 project"
author = "EH-CLAP v3 project"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.napoleon",  # Google/NumPy-style docstrings
    "sphinx.ext.viewcode",
    "sphinx.ext.intersphinx",
]

autosummary_generate = True
autodoc_default_options = {
    "members": True,
    "undoc-members": False,
    "show-inheritance": True,
}
autodoc_typehints = "description"
napoleon_google_docstring = True
napoleon_numpy_docstring = False

templates_path: list[str] = []
exclude_patterns: list[str] = ["_build", "Thumbs.db", ".DS_Store"]

html_theme = "sphinx_rtd_theme"
html_static_path: list[str] = []

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "pandas": ("https://pandas.pydata.org/docs", None),
}
