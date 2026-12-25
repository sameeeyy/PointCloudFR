# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

PointCloudFR is a QGIS Processing plugin (QGIS 3.34 – 4.x) that downloads IGN LiDAR HD point clouds (LAZ/COPC) and derived rasters (MNT/MNS/MNH) intersecting a user AOI, via the IGN Géoplateforme WFS (`https://data.geopf.fr/wfs/ows`, layer `IGNF_LIDAR-HD_METADONNEE:metadata`). The plugin package itself is the `point_cloud_fr/` directory (that name is the package name on plugins.qgis.org, plugin ID 3704 — never rename it); everything at repo root is tooling.

## Commands

```bash
# Tests (no QGIS install needed — qgis/processing modules are mocked in tests/conftest.py)
python -m pip install pytest requests
python -m pytest tests/ -v
python -m pytest tests/test_wfs_client.py -v                 # single file
python -m pytest tests/test_wfs_client.py::test_name -v      # single test

# Integration tests in real QGIS versions (needs Docker, one container per version).
# MANDATORY after every code change, see "Integration tests" below
python tests/qgis/run.py             # 3.34, 3.40, 3.44, 4.2 and 4.4
python tests/qgis/run.py 3.34 4.4    # only these ones

# Lint & security (pre-commit: formatting + Flake8, Bandit, detect-secrets, file checks;
# the same families of checks as the plugins.qgis.org scan). CI fails if any hook fails.
python -m pip install pre-commit
pre-commit install            # run the hooks on every commit
pre-commit run --all-files

# Build the QGIS plugin ZIP like CI (qgis-plugin-ci uses `git archive`: only committed files are packaged)
python -m pip install qgis-plugin-ci
python scripts/changelog_for_qgis.py  # otherwise QGIS shows the raw Markdown of the changelog
qgis-plugin-ci package latest --allow-uncommitted-changes   # or an explicit version, e.g. 2.3.2
git checkout CHANGELOG.md             # never commit the converted file
qgis-plugin-ci changelog 2.3.2       # release notes extracted from CHANGELOG.md

# Install into the local QGIS profile (-e symlink, -f overwrite, -p <profile>)
python setup.py install -fe
python setup.py uninstall
```

## Architecture

Flow: `__init__.py:classFactory` → `LidarPlugin.initGui` registers `lidar_provider.LidarProcessingProvider` → exposes the single algorithm `lidar_algorithm.LidarDownloaderAlgorithm` (id `PointCloudfr:download`).

`LidarDownloaderAlgorithm.processAlgorithm` handles errors and `_run` orchestrates the whole pipeline, one method per step:
1. `utils/territory.detect_territory` picks the French territory (Métropole or a DOM-TOM) from the centroid of the **first valid** geometry; this decides the native CRS (EPSG:2154, 5490, 2972, 2975, 4471) all geometries are reprojected to.
2. `core/wfs_client.query_wfs_tiles` is called **per feature**, paginated by `WFS_PAGE_SIZE`; results are deduplicated by tile `name`. Each tile dict is `{url, name, geometry, properties}`; the URL comes from the attribute in `DATA_TYPE_PROPERTY_MAP` (`url_mnt`/`url_mns`/`url_mnh`/`url_npl`) and the filename is extracted from the `FILENAME` query param (case-insensitive) or URL path.
3. `core/raster_utils.RasterUtils` filters tiles against the combined AOI and applies the strategy (0 = Download All, 1 = Merge All, 2 = Most Coverage).
4. `core/downloader.Downloader.download_file` runs in a `ThreadPoolExecutor`; `DownloadProgressTracker` reports progress.
5. Post-processing: rasters merged with GDAL, point clouds merged via `processing`; layers loaded into the project.

Key conventions:
- Enum indices are positional and shared across modules: data type `3` == LIDAR is `POINT_CLOUD` in `utils/config.py`, and the strategy indices are hard-coded in `lidar_algorithm.py` and `raster_utils.py`; keep `DATA_TYPE_OPTIONS`, `DATA_TYPE_PROPERTY_MAP` and `STRATEGY_OPTIONS` in `utils/config.py` in sync with any such checks.
- Raster resolution: `RESOLUTION_OPTIONS`/`RESOLUTIONS` in `utils/config.py` share their order. `wfs_client.set_tile_resolution` changes `WIDTH`/`HEIGHT` in the WMS URLs; Guadeloupe has static files, so the whole run stays at 0.50 m. Do not add 5 m or 10 m that way: the IGN server averages exactly at 1 m and 2 m only (checked in December 2026). In La Réunion its averaged grid is offset by one native pixel, hence `SHIFTED_GRID_CRS`.
- The resolution list follows the data type thanks to `resolution_widget.py`, a widget factory selected by the parameter metadata (`widget_type`). Do not use `processing.gui.wrappers` for that: QGIS 4.4 removed it.
- **Thread safety**: download worker threads must not touch QGIS UI/project APIs or call `QCoreApplication.processEvents()` (this caused crashes fixed in 2.3.0). The algorithm itself usually runs on a background thread too, so it never adds layers to `QgsProject`: `RasterUtils` hands them to Processing (`context.temporaryLayerStore()` + `context.addLayerToLoadOnCompletion()`), which loads them on the main thread. Open point clouds with `RasterUtils._open_point_cloud` (no statistics), also as `pdal:merge` inputs: QGIS 4.4 crashes when it opens COPC paths itself on a background thread.
- Logging goes through `utils/logger.LidarLogger`: `info/warning/error` reach the Processing feedback panel; `debug` goes only to the QGIS message log and the rotated file log in `~/.qgis/lidar_logs/`. Tests use `LidarLogger(feedback, log_to_file=False)`.
- Proxy: `utils/config.get_qgis_proxies` converts the QGIS network settings into a `requests` proxies dict; it is resolved once on the algorithm thread and passed to the WFS client and `Downloader`.
- SSL verification: the `VERIFY_SSL` checkbox (default from `utils/config.ssl_verify`, i.e. on unless env `POINTCLOUDFR_SSL_VERIFY=0`) is read on the algorithm thread and passed to the WFS client and `Downloader`, like the proxies.
- Errors abort the run with `QgsProcessingException` (never `return {}`), so Model Builder stops downstream steps; `query_wfs_tiles` raises `RuntimeError` rather than returning partial results, and a single failed tile download aborts the run.
- `requests` is the only third-party dependency and is expected from the QGIS Python environment (no pip install at load time).
- Any module importing `qgis.*` must remain importable under the `MagicMock` stubs in `tests/conftest.py`; add new QGIS/PyQt submodules to its mock list if you import them.
- Translations: `point_cloud_fr/i18n/PointCloudFR_fr.ts` / `.qm` (the `.qm` is committed; recompile it with Qt `lrelease` after editing the `.ts`); user-facing strings go through `self.tr(...)`, and `tests/test_translations.py` fails if the `.ts` does not match them.

## Integration tests (`tests/qgis/`)

**Mandatory: after every code change, run `python tests/qgis/run.py` on all the versions, and do not call the work done, commit or push until they all pass.** The CI does not run these tests (to keep it light), so nothing else catches a break in a real QGIS. If Docker is not available, say clearly that they were not run. Changes to documentation only do not need them.

`tests/qgis/run.py` runs `test_integration.py` in the official `qgis/qgis` images, without network: `conftest.py` serves a local WFS and two adjacent tiles (rasters made on the fly, 500-point COPC files in `data/`). Each run of the algorithm is tested on the main thread and in a `QgsProcessingAlgRunnerTask`, like the QGIS dialog does. A QGIS crash fails its version only.

- `tests/conftest.py` leaves this folder out of `pytest tests/`, and `run.py` keeps the mocks out of it (`--confcutdir`).
- The official images are built without PDAL. QGIS 4 has the `pdal:*` algorithms but not `pdal_wrench`, which `tests/qgis/Dockerfile` builds (the first run takes a few minutes). QGIS 3 has neither, so there only the fallback (separate tiles) is tested, not the point cloud merge.
- They run on Linux only.
- To support a new QGIS version, add its image tag to `VERSIONS` in `run.py`.

## Versioning & release

Releases use [qgis-plugin-ci](https://github.com/qgis/qgis-plugin-ci), configured in `.qgis-plugin-ci`.

- `CHANGELOG.md` is the single source of release notes: each version is `## [X.Y.Z] - YYYY-MM-DD`. qgis-plugin-ci ends an entry at the next `##`, so **never use `##`/`###` headings inside an entry** (use `**bold**` lines), and do not add an "Unreleased" section. No emojis.
- At packaging time qgis-plugin-ci rewrites `version=` in `metadata.txt` from the tag and fills `changelog=` with the last 3 CHANGELOG entries; keep `changelog=` empty in the source. QGIS shows that field as plain text, so CI first runs `scripts/changelog_for_qgis.py` on its checkout of `CHANGELOG.md` (strips bold, links, code spans; keeps the `## [X.Y.Z]` headings) and packages with `--allow-uncommitted-changes`; the GitHub release notes are extracted before that conversion and keep the Markdown. Write `CHANGELOG.md` in Markdown as usual. `version=` in the source is still read at runtime by `utils/config.get_plugin_version`, so bump it with each release.
- A release = add the CHANGELOG section, bump `version=` in `metadata.txt`, commit, then push tag `vX.Y.Z`. A suffix such as `v2.4.0-rc1` publishes an experimental version.
- CI (`.github/workflows/build-plugin.yml`, runs on pushes to `main`, PRs and `v*` tags): `lint` (pre-commit) and `test` (pytest, on Linux and Windows) run in parallel, then `package` (`qgis-plugin-ci package latest` + a check that the ZIP has no hidden or compiled files). On a `v*` tag, `release` creates the GitHub Release (notes from `qgis-plugin-ci changelog`) and runs `qgis-plugin-ci release`, which attaches the ZIP and uploads it to plugins.qgis.org when the `QGIS_PLUGIN_TOKEN` secret is set (otherwise it warns and skips the upload). Dependabot keeps the actions up to date.
- Fake credentials in tests need a `# pragma: allowlist secret` comment, or detect-secrets fails.
