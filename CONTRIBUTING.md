# Contributing

Thank you for your interest in improving Ridgeline for Home Assistant.

## Code style and quality

- Strong typing everywhere; do not introduce untyped code or “Any” without necessity.
- Python 3.14 syntax: `type` aliases and PEP 695 generics, `except A, B:`, `Final` on module constants, `@override` on every overriding method, and never `from __future__ import annotations`.
- No bare `except` and no `except Exception`; catch explicit exceptions and chain them with `raise ... from err`.
- Docstrings required for modules, classes, and functions.
- Keep comments and docs in English.
- Avoid home-grown abstractions where Home Assistant helpers exist (e.g., DataUpdateCoordinator, Debouncer, Store).
- Validation schemas use `probatio`.
- The computation modules (`const.py`, `models.py`, `svg.py`, `terrain.py`, `relief.py`, `ephemeris.py`, `render.py`) import nothing from Home Assistant: keep them pure, so they run in the executor and are tested on their own.
- Everything written into the SVG is a number, a color built from integers or a text escaped with `xml.sax.saxutils.escape`: never a script, an event attribute or a link to another site, since Home Assistant serves the image on its own origin.
- Raise `RELIEF_VERSION` in `const.py` with any change of the relief computation, so that the reliefs stored by earlier releases are computed again.
- Never log the precise location.
- Keep `quality_scale.yaml` in sync: update the status of a rule in the same PR that implements it.

## Static checks and linters

- Ruff: the configuration of Home Assistant core applies when the repository is checked out as the `config` folder of a core devcontainer (`tests/ruff.toml` extends the core one): `ruff check .` and `ruff format .`
- mypy: `.venv/bin/mypy` (strict options of Home Assistant, configured in `pyproject.toml`)
- hassfest: `python3 -m script.hassfest` (from a HA devcontainer or CI)
- Optional: `pyright`/`pylance` locally in your IDE

## Tests

- Tests use [`pytest-homeassistant`](https://pypi.org/project/pytest-homeassistant/), released with Home Assistant; its version in `requirements_test.txt` matches the minimum supported Home Assistant version (`homeassistant` in `hacs.json`), and numpy the version pinned by the package constraints of that release. Renovate only proposes the patch releases of `pytest-homeassistant` and none of numpy; raise both by hand together with that minimum version, and regenerate the snapshots.
- The tests never download anything: `tests/synthetic.py` builds an analytic alpine terrain as an SRTM tile, served at the HTTP level through `aioclient_mock`, and the rays are shortened to 30 km so that a single tile is involved.
- The test site is a neutral location (latitude 45.5, longitude 6.5, the center of tile N45E006, time zone Europe/Paris) with a frozen clock: never commit a real location, a real tile or the panorama of a real site.
- Entity states and documents are checked with snapshots (`tests/snapshots`); after an intended change, regenerate them with `.venv/bin/pytest --snapshot-update` and review the diff.
- Run them in a dedicated virtual environment, installed with the package constraints of the same Home Assistant release as `pytest-homeassistant`:

  ```shell
  uv venv .venv --python 3.14
  VIRTUAL_ENV=.venv uv pip install -r requirements_test.txt \
    -c https://raw.githubusercontent.com/home-assistant/core/2026.11.3/homeassistant/package_constraints.txt
  .venv/bin/pytest --cov
  ```

- The config flow must stay fully covered, and every module above 95% (branch coverage).

## Local development

- Use a Home Assistant devcontainer or a test HA instance.
- Install dev requirements if needed (linters, mypy).
- Run Home Assistant with this custom integration under `custom_components/ridgeline/`.
- The first setup downloads real tiles into `.cache/ridgeline` of the configuration folder; delete that folder to go through the download again.

## Commit and PR guidelines

- Use descriptive commit messages.
- Reference issues in commits/PRs when applicable.
- One feature/fix per PR is preferred.
- Add or update tests with every change and update docs (README, translations) as relevant.

## Security

- Do not submit secrets, real credentials, private keys or real locations in issues or PRs.
- Redact sensitive values in logs and examples.

## Reporting issues

- Use the issue templates provided.
- Include HA version, integration version, hardware, steps to reproduce, and logs with `custom_components.ridgeline: debug` enabled.
