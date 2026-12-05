# ADR-0001: Python 3.11 via uv

**Status:** Accepted (built).

**Context.** Homebrew's Python 3.11 is broken on macOS 26: its `pyexpat` module links to an older
system `libexpat` (`Symbol not found: _XML_SetAllocTrackerActivationThreshold`). This broke `venv`
creation (pip bootstrap crashed on an empty macOS version string).

**Decision.** Install Python 3.11 with `uv python install 3.11` and create the venv with
`uv venv --python 3.11 .venv`. Install packages with `uv pip install`.

**Consequences.** uv's Python bundles its own libraries, so it does not depend on the system.
3.11 matches the Lambda and SageMaker Python 3.11 runtimes. The venv has no `pip`; we use `uv pip`.
