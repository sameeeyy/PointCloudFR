from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputFile,
    QgsProcessingOutputFolder,
    QgsProcessingOutputString,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterDefinition,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterFolderDestination,
    QgsProcessingParameterNumber,
    QgsProject,
)
from qgis.PyQt.QtCore import QCoreApplication

from .core.downloader import (
    Downloader,
    DownloadProgressTracker,
    has_enough_disk_space,
)
from .core.raster_utils import RasterUtils
from .core.wfs_client import query_wfs_tiles, resolution_code, set_tile_resolution
from .utils.config import (
    DATA_TYPE_OPTIONS,
    DATA_TYPE_PROPERTY_MAP,
    MAX_TILES_RECOMMENDED,
    MIN_DISK_SPACE_MB,
    NATIVE_RESOLUTION,
    POINT_CLOUD,
    RESOLUTION_OPTIONS,
    RESOLUTIONS,
    STRATEGY_OPTIONS,
    WFS_URL,
    get_qgis_proxies,
    resolution_widget_metadata,
    ssl_verify,
)
from .utils.logger import LidarLogger
from .utils.territory import detect_territory


class LidarDownloaderAlgorithm(QgsProcessingAlgorithm):
    """QGIS Processing algorithm for downloading LiDAR tiles using WFS service."""

    # Constants for parameters
    INPUT = "INPUT"
    OUTPUT_FOLDER = "OUTPUT_FOLDER"
    DATA_TYPE = "DATA_TYPE"
    RESOLUTION = "RESOLUTION"
    MAX_DOWNLOADS = "MAX_DOWNLOADS"
    FORCE_DOWNLOAD = "FORCE_DOWNLOAD"
    MERGE_STRATEGY = "MERGE_STRATEGY"
    LOAD_LAYER = "LOAD_LAYER"
    VERIFY_SSL = "VERIFY_SSL"

    def __init__(self):
        super().__init__()
        self.logger = None
        self.feedback = None
        self.proxies = None
        self.verify_ssl = True

    def tr(self, string):
        """Returns a translatable string with the self.tr() function."""
        return QCoreApplication.translate("Processing", string)

    def createInstance(self):
        return LidarDownloaderAlgorithm()

    def name(self):
        return "download"

    def displayName(self):
        return self.tr("Download LiDAR and derived products data")

    def shortHelpString(self):
        return self.tr("""
Downloads the French IGN LiDAR HD tiles (1 km x 1 km) that intersect your Area of Interest (AOI).

<b>Data types</b>
- MNT: Digital Terrain Model (bare earth elevation)
- MNS: Digital Surface Model (surface with vegetation/buildings)
- MNH: Digital Height Model (object heights above terrain)
- LIDAR: classified point cloud (COPC LAZ)

<b>Resolution</b>
- MNT, MNS and MNH: 0.50 m per pixel (native). At 1 m and 2 m, each pixel averages the native ones.
- LIDAR: always the full point cloud, at least 10 pulses/m² (5 above 3200 m of altitude).
- Guadeloupe: only available at 0.50 m.

<b>Multiple tiles</b>
- Download All: keep the tiles as they are
- Merge All: combine them into a single file
- Most Coverage: only the tile that covers most of the AOI

Copyright © 2025-2026 Samy KHELIL
License: GNU General Public License v2.0 or later
Repository: https://github.com/sameeeyy/PointCloudFR
""")

    def _add_advanced_parameter(self, parameter):
        """Add a parameter to the collapsed "Advanced parameters" section."""
        parameter.setFlags(
            parameter.flags() | QgsProcessingParameterDefinition.Flag.FlagAdvanced
        )
        self.addParameter(parameter)

    def initAlgorithm(self, config=None):
        """Initialize the algorithm parameters."""
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT,
                self.tr("Input AOI layer"),
                [QgsProcessing.SourceType.TypeVectorAnyGeometry],
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.DATA_TYPE,
                self.tr("Data type to download"),
                options=[self.tr(option) for option in DATA_TYPE_OPTIONS],
                defaultValue=0,
            )
        )
        resolution = QgsProcessingParameterEnum(
            self.RESOLUTION,
            self.tr("Resolution"),
            options=[self.tr(option) for option in RESOLUTION_OPTIONS],
            defaultValue=0,
        )
        # A list that follows the data type
        resolution.setMetadata(resolution_widget_metadata())
        self.addParameter(resolution)
        self.addParameter(
            QgsProcessingParameterFolderDestination(
                self.OUTPUT_FOLDER, self.tr("Output folder")
            )
        )
        self._add_advanced_parameter(
            QgsProcessingParameterNumber(
                self.MAX_DOWNLOADS,
                self.tr("Maximum concurrent downloads"),
                type=QgsProcessingParameterNumber.Type.Integer,
                defaultValue=4,
                minValue=1,
                maxValue=10,
                optional=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.MERGE_STRATEGY,
                self.tr("Strategy for multiple tiles"),
                options=[self.tr(option) for option in STRATEGY_OPTIONS],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.LOAD_LAYER,
                self.tr("Load data after download"),
                defaultValue=True,
            )
        )
        self._add_advanced_parameter(
            QgsProcessingParameterBoolean(
                self.FORCE_DOWNLOAD,
                self.tr("Force download (ignore existing files)"),
                defaultValue=False,
            )
        )
        self._add_advanced_parameter(
            QgsProcessingParameterBoolean(
                self.VERIFY_SSL,
                self.tr(
                    "Verify SSL certificates (untick behind an SSL-inspecting proxy)"
                ),
                # POINTCLOUDFR_SSL_VERIFY=0 changes the default for every run
                defaultValue=ssl_verify(),
            )
        )
        self.addOutput(
            QgsProcessingOutputFolder("OUTPUT_DIRECTORY", self.tr("Download directory"))
        )
        self.addOutput(QgsProcessingOutputFile("OUTPUT_FILE", self.tr("Data file")))
        self.addOutput(
            QgsProcessingOutputString(
                "OUTPUT_FILES",
                self.tr("Data files for iteration (semicolon separated)"),
            )
        )

    def _query_tiles_for_geometries(self, geometries, property_key, crs):
        """Query WFS for each geometry individually and deduplicate tiles by name."""
        all_tiles = {}
        total = len(geometries)

        for i, geom in enumerate(geometries):
            if self.feedback.isCanceled():
                break

            if total > 1:
                self.logger.info(f"Searching tiles for feature {i + 1}/{total}...")

            tiles = query_wfs_tiles(
                geom, property_key, self.logger, crs, self.proxies, self.verify_ssl
            )
            for tile in tiles:
                all_tiles[tile["name"]] = tile

        return list(all_tiles.values())

    def _read_aoi(self, source):
        """Return the non-empty AOI geometries, in the native CRS of their territory."""
        geometries = [
            feature.geometry()
            for feature in source.getFeatures()
            if feature.hasGeometry() and not feature.geometry().isEmpty()
        ]
        if not geometries:
            raise QgsProcessingException("No valid geometries found in input layer")

        source_crs = source.sourceCrs()
        crs = detect_territory(geometries[0], source_crs, self.logger)
        if source_crs.authid() != crs:
            self.logger.debug(f"Reprojecting from {source_crs.authid()} to {crs}")
            transform = QgsCoordinateTransform(
                source_crs, QgsCoordinateReferenceSystem(crs), QgsProject.instance()
            )
            for geometry in geometries:
                geometry.transform(transform)
        return geometries, crs

    def _find_tiles(self, geometries, property_key, crs, strategy):
        """Return the tiles to download for the AOI."""
        self.logger.info("Searching for tiles...")
        tiles = self._query_tiles_for_geometries(geometries, property_key, crs)

        combined_aoi = geometries[0]
        for geometry in geometries[1:]:
            combined_aoi = combined_aoi.combine(geometry)

        raster_utils = RasterUtils(self.logger)
        tiles = raster_utils.filter_intersecting_tiles(tiles, combined_aoi)
        if not tiles:
            self.logger.info("No tiles found for this area")
            return []

        self.logger.info(f"Found {len(tiles)} tiles")
        if len(tiles) > MAX_TILES_RECOMMENDED:
            self.logger.warning(
                f"Large download: {len(tiles)} tiles. "
                f"Consider splitting your AOI into smaller areas."
            )
        return raster_utils.select_best_tiles(tiles, combined_aoi, strategy)

    def _set_resolution(self, tiles, resolution):
        """Return the raster tiles at this resolution, and the one really obtained.

        All the tiles stay at the native resolution if one has no other: mixed
        resolutions would be misleading.
        """
        resized = [set_tile_resolution(tile, resolution) for tile in tiles]
        if None in resized:
            self.logger.warning(
                f"IGN provides this area at {NATIVE_RESOLUTION} m only: "
                f"downloading at {NATIVE_RESOLUTION} m instead of {resolution:g} m."
            )
            resized, resolution = tiles, NATIVE_RESOLUTION
        self.logger.info(f"Raster resolution: {resolution:g} m")
        return resized, resolution

    def _download_tiles(self, tiles, folder, max_downloads, force_download):
        """Download the tiles in parallel and return their paths.

        Raises if any tile is missing: a partial result would leave holes in the
        merge or the project.
        """
        self.logger.info(f"Downloading {len(tiles)} tiles...")
        downloader = Downloader(
            self.logger, self.feedback, self.proxies, self.verify_ssl
        )
        tracker = DownloadProgressTracker(self.feedback, len(tiles))
        downloaded_files = []
        failed_tiles = []

        with ThreadPoolExecutor(max_workers=max_downloads) as executor:
            futures = {
                executor.submit(
                    downloader.download_file,
                    tile["url"],
                    folder,
                    tile["name"],
                    tracker,
                    force_download,
                ): tile
                for tile in tiles
            }
            for future in as_completed(futures):
                if self.feedback.isCanceled():
                    self.logger.info("Cancellation requested — stopping downloads...")
                    executor.shutdown(cancel_futures=True)
                    return []

                tile = futures[future]
                file_path = future.result()
                if file_path:
                    downloaded_files.append(file_path)
                else:
                    failed_tiles.append(tile["name"])
                tracker.mark_file_completed(tile["url"])

        if failed_tiles:
            raise QgsProcessingException(
                f"{len(failed_tiles)}/{len(tiles)} tiles could not be downloaded: "
                f"{', '.join(sorted(failed_tiles))}\n"
                f"Run again to retry: tiles already downloaded are kept."
            )
        self.logger.info(f"Downloaded {len(downloaded_files)}/{len(tiles)} files")
        return downloaded_files

    def _merge(self, files, output_folder, data_type, resolution, context):
        """Merge the files and return the merged one, or all of them on failure."""
        raster_utils = RasterUtils(self.logger)
        label = DATA_TYPE_OPTIONS[data_type].split(" (")[0]
        if data_type == POINT_CLOUD:
            self.logger.info("Merging point clouds...")
            merged_file = raster_utils.merge_point_clouds(
                files, output_folder, f"merged_{label}.laz", context
            )
        else:
            self.logger.info("Merging rasters...")
            if resolution != NATIVE_RESOLUTION:
                label += f"_{resolution_code(resolution)}"
            merged_file = raster_utils.merge_rasters_gdal(
                files, output_folder, f"merged_{label}.tif"
            )
        if merged_file:
            return [merged_file]
        if self.feedback.isCanceled():
            return []
        self.logger.warning("Merge failed, using individual files")
        return files

    def _load_layers(self, files, data_type, context):
        """Load the files into the project."""
        self.logger.info("Loading layers into project...")
        raster_utils = RasterUtils(self.logger)
        for file_path in files:
            if data_type != POINT_CLOUD:
                raster_utils.load_raster_layer(file_path, context)
            elif file_path.lower().endswith(".copc.laz"):
                raster_utils.load_point_cloud_layer(file_path, context)
            else:
                self.logger.warning(
                    "Auto-loading is disabled for merged point cloud files. "
                    "Drag and drop the file into QGIS to visualize."
                )

    def processAlgorithm(self, parameters, context, feedback):
        """Main processing algorithm with WFS integration."""
        self.feedback = feedback
        self.logger = LidarLogger(feedback)
        try:
            return self._run(parameters, context)
        except QgsProcessingException as e:
            # Processing shows the message itself; keep a trace in the file log
            self.logger.debug(f"Aborted: {e}")
            raise
        except Exception as e:
            error_msg = f"Critical error: {e}"
            self.logger.debug(error_msg)
            if self.logger.log_file:
                error_msg += f"\nDetailed log saved to: {self.logger.log_file}"
            # Raising (not returning {}) stops downstream steps in the Model Builder
            raise QgsProcessingException(error_msg) from e

    def _run(self, parameters, context):
        source = self.parameterAsSource(parameters, self.INPUT, context)
        data_type = self.parameterAsEnum(parameters, self.DATA_TYPE, context)
        max_downloads = self.parameterAsInt(parameters, self.MAX_DOWNLOADS, context)
        force_download = self.parameterAsBool(parameters, self.FORCE_DOWNLOAD, context)
        strategy = self.parameterAsEnum(parameters, self.MERGE_STRATEGY, context)
        load_layer = self.parameterAsBool(parameters, self.LOAD_LAYER, context)
        output_folder = Path(
            self.parameterAsString(parameters, self.OUTPUT_FOLDER, context)
        )
        self.verify_ssl = self.parameterAsBool(parameters, self.VERIFY_SSL, context)
        if not self.verify_ssl:
            self.logger.warning(
                "SSL certificate verification is disabled: "
                "downloads are not protected against tampering."
            )

        property_key = DATA_TYPE_PROPERTY_MAP.get(data_type)
        if not property_key:
            raise QgsProcessingException(f"Invalid data type: {data_type}")
        resolution = RESOLUTIONS[
            self.parameterAsEnum(parameters, self.RESOLUTION, context)
        ]
        self.logger.debug(
            f"Data type property: {property_key}, strategy: {STRATEGY_OPTIONS[strategy]}, "
            f"max downloads: {max_downloads}, force download: {force_download}"
        )

        downloads_dir = output_folder / "downloads"
        try:
            downloads_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise QgsProcessingException(
                f"Cannot create output folder '{downloads_dir}': {e}"
            ) from e
        if not has_enough_disk_space(output_folder, MIN_DISK_SPACE_MB, self.logger):
            raise QgsProcessingException("Insufficient disk space")

        # shortcut: proxy resolved once for the WFS host; tiles are served from the same host
        self.proxies = get_qgis_proxies(WFS_URL)
        if self.proxies:
            self.logger.debug("Using proxy from QGIS network settings")

        geometries, crs = self._read_aoi(source)
        tiles = self._find_tiles(geometries, property_key, crs, strategy)
        files = []
        if data_type == POINT_CLOUD:
            if resolution != NATIVE_RESOLUTION:
                self.logger.warning(
                    "The resolution has no effect on LIDAR: "
                    "downloading the full point clouds."
                )
        elif tiles:
            tiles, resolution = self._set_resolution(tiles, resolution)
        if tiles:
            files = self._download_tiles(
                tiles, downloads_dir, max_downloads, force_download
            )
        if strategy == 1 and len(files) > 1 and not self.feedback.isCanceled():
            files = self._merge(files, output_folder, data_type, resolution, context)
        if not files or self.feedback.isCanceled():
            return {"OUTPUT_DIRECTORY": str(downloads_dir), "OUTPUT_FILES": ""}

        if load_layer:
            self._load_layers(files, data_type, context)

        self.logger.info("Done!")
        return {
            "OUTPUT_DIRECTORY": str(downloads_dir),
            "OUTPUT_FILE": files[0],
            "OUTPUT_FILES": ";".join(files),
        }
