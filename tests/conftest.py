"""Shared test setup.

LightGBM (risk model) and PyTorch (search models) each bring their own OpenMP library. In one process
on macOS, loading PyTorch first and LightGBM second crashes (segmentation fault). The app avoids this
by running them in separate processes; the test suite loads LightGBM first, which works.
"""

import lightgbm  # noqa: F401  (imported for its side effect: load LightGBM's OpenMP first)
