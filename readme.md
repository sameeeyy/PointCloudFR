<div align="center">

<img src="point_cloud_fr/icon.png" alt="PointCloudFR icon" width="96">

# PointCloudFR

**Download IGN LiDAR HD point clouds and elevation rasters directly from QGIS**

[![QGIS Version](https://img.shields.io/badge/QGIS-3.34%20|%204.x-589632?logo=qgis&logoColor=white)](https://qgis.org/)
[![Release](https://img.shields.io/github/v/release/sameeeyy/PointCloudFR)](https://github.com/sameeeyy/PointCloudFR/releases)
[![License](https://img.shields.io/badge/License-GPLv2+-blue.svg)](LICENSE)

</div>

PointCloudFR is a QGIS Processing plugin. Give it an area of interest in France: it finds the matching [LiDAR HD](https://geoservices.ign.fr/lidarhd) tiles on the IGN Géoplateforme, downloads them in parallel, merges them if you want, and loads the result into your project.

![The PointCloudFR dialog in QGIS](interface.png)

## Available data

Tiles cover 1 km x 1 km.

| Data type | Content | Resolution | Format |
| :--- | :--- | :--- | :--- |
| `MNT` | Digital Terrain Model: bare earth | 0.50 m, 1 m or 2 m | GeoTIFF |
| `MNS` | Digital Surface Model: ground, vegetation and buildings | 0.50 m, 1 m or 2 m | GeoTIFF |
| `MNH` | Digital Height Model: height of objects above the ground | 0.50 m, 1 m or 2 m | GeoTIFF |
| `LIDAR` | Classified point cloud | At least 10 pulses/m² (5 above 3200 m of altitude) | COPC LAZ |

### Choosing a raster resolution

| Resolution | Content |
| :--- | :--- |
| **0.50 m** | Native resolution of the IGN rasters (default) |
| **1 m** | Average of 2 x 2 native pixels |
| **2 m** | Average of 4 x 4 native pixels |

- The choice applies to `MNT`, `MNS` and `MNH`. `LIDAR` has a single version, always downloaded in full.
- The IGN server computes the 1 m and 2 m rasters, so a coarser resolution also means a faster download.
- The resolution is part of the file name (`0M50`, `1M00`, `2M00`): several resolutions can share an output folder.
- Averaging smooths the highest and lowest values, such as treetops and roof edges. Keep 0.50 m to measure heights.
- Guadeloupe is only available at 0.50 m. The plugin says so in the log and downloads that resolution.

### Coverage

The plugin covers mainland France and the overseas territories wherever IGN has published LiDAR HD data. It works in the official projection of the territory (Lambert-93 in mainland France) and reprojects your area of interest if needed.

## Installation

**From QGIS (recommended):** open `Plugins → Manage and Install Plugins`, search for **PointCloudFR** and click `Install Plugin`.

**From a ZIP file:** download `point_cloud_fr.X.Y.Z.zip` from the [releases page](https://github.com/sameeeyy/PointCloudFR/releases), then use `Plugins → Manage and Install Plugins → Install from ZIP`.

## Usage

1. Load a layer that contains your area of interest.
2. Open `Processing Toolbox → PointCloudFR → Download LiDAR and derived products data`.
3. Choose the data type, the resolution and the output folder.
4. Click **Run**.

The tool also works in batch mode, in the Model Builder and from Python:

```python
import processing

processing.run("PointCloudfr:download", {
    "INPUT": "area.gpkg",
    "DATA_TYPE": 0,        # 0 = MNT, 1 = MNS, 2 = MNH, 3 = LIDAR
    "RESOLUTION": 1,       # 0 = 0.50 m, 1 = 1 m, 2 = 2 m (rasters only)
    "MERGE_STRATEGY": 1,   # 0 = download all, 1 = merge all, 2 = most coverage
    "OUTPUT_FOLDER": "lidar",
})
```

### Parameters

| Parameter | Description | Default |
| :--- | :--- | :--- |
| **Input AOI layer** | Layer that contains the area of interest | |
| **Data type to download** | `MNT`, `MNS`, `MNH` or `LIDAR` | `MNT` |
| **Resolution** | 0.50 m, 1 m or 2 m; the list follows the data type, and `LIDAR` has a single version | 0.50 m |
| **Strategy for multiple tiles** | *Download All*: keep separate tiles<br>*Merge All*: combine them into one file<br>*Most Coverage*: only the tile that covers most of the area | Download All |
| **Load data after download** | Add the result to the project | Yes |
| **Output folder** | Tiles go into its `downloads` subfolder, merged files at its root | Temporary folder |

Under **Advanced Parameters**:

| Parameter | Description | Default |
| :--- | :--- | :--- |
| **Maximum concurrent downloads** | From 1 to 10 | 4 |
| **Force download** | Download again the tiles already in the output folder | No |
| **Verify SSL certificates** | Untick only behind a proxy that inspects SSL | Yes |

### Good to know

- **Large areas:** above 50 tiles (50 km²), split the area into several runs.
- **Interrupted downloads:** run the tool again with the same output folder; complete tiles are reused.
- **Merged point clouds:** they are saved but not loaded automatically. Drag the file into QGIS to display it.
- **Several territories:** use one run per territory, because the first geometry of the layer decides the projection.

### Corporate networks

The plugin uses the proxy set in `Settings → Options → Network`, including its credentials. If the proxy inspects SSL traffic, untick **Verify SSL certificates**, or set the environment variable `POINTCLOUDFR_SSL_VERIFY=0` to untick it by default. Downloads are then no longer protected against tampering.

## Development

```bash
git clone https://github.com/sameeeyy/PointCloudFR
cd PointCloudFR

python setup.py install -f     # copy the plugin into the default QGIS profile (-p <profile> for another)
python setup.py install -fe    # or symlink it (on Windows, needs Developer Mode)

python -m pip install pytest requests pre-commit
python -m pytest tests/        # unit tests, without QGIS
python tests/qgis/run.py       # integration tests in real QGIS 3.x and 4.x versions, needs Docker
pre-commit run --all-files     # formatting, lint and security checks
```

Pushing a `vX.Y.Z` tag builds the plugin, creates the GitHub release and publishes it on plugins.qgis.org with [qgis-plugin-ci](https://github.com/qgis/qgis-plugin-ci). Changes are listed in the [changelog](CHANGELOG.md).

Bug reports and ideas are welcome in the [issues](https://github.com/sameeeyy/PointCloudFR/issues), and so are pull requests.

## Data source and license

The data comes from the **Institut national de l'information géographique et forestière (IGN)**, through the [Géoplateforme WFS](https://data.geopf.fr/wfs/ows) (layer `IGNF_LIDAR-HD_METADONNEE:metadata`). All rights to the data belong to IGN.

The plugin is distributed under the [GNU General Public License v2.0 or later](LICENSE).

---

<div align="center">
<i>In loving memory of Mounir Redjimi, a profoundly inspiring professor.</i>
</div>
