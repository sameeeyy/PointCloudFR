from pathlib import Path

from qgis.core import (
    QgsGeometry,
    QgsPointCloudClassifiedRenderer,
    QgsPointCloudLayer,
    QgsPointXY,
    QgsProcessingContext,
    QgsRasterLayer,
)


def _tile_geometry(tile: dict) -> QgsGeometry:
    """Build the tile footprint (outer ring of the first polygon) from GeoJSON."""
    coords = tile["geometry"]["coordinates"]
    ring = coords[0][0] if tile["geometry"].get("type") == "MultiPolygon" else coords[0]
    return QgsGeometry.fromPolygonXY(
        [[QgsPointXY(float(c[0]), float(c[1])) for c in ring]]
    )


class RasterUtils:
    """Utilities for handling raster and point cloud data in QGIS."""

    def __init__(self, logger):
        self.logger = logger

    def _load_on_completion(self, layer, name: str, context):
        """Let Processing add the layer to the project, on the main thread.

        The algorithm usually runs on a background thread, where touching
        QgsProject can crash QGIS.
        """
        if not layer.isValid():
            self.logger.error(f"Failed to load layer {name}")
            return
        layer = context.temporaryLayerStore().addMapLayer(layer)
        context.addLayerToLoadOnCompletion(
            layer.id(),
            QgsProcessingContext.LayerDetails(name, context.project()),
        )

    @staticmethod
    def _open_point_cloud(file_path: str) -> QgsPointCloudLayer:
        options = QgsPointCloudLayer.LayerOptions()
        options.skipIndexGeneration = True
        options.skipStatisticsCalculation = True
        return QgsPointCloudLayer(file_path, Path(file_path).stem, "copc", options)

    def load_point_cloud_layer(self, file_path: str, context):
        """Load a point cloud layer into QGIS project with classified renderer."""
        name = Path(file_path).stem
        layer = self._open_point_cloud(file_path)
        if layer.isValid():
            renderer = QgsPointCloudClassifiedRenderer("Classification")
            renderer.setCategories(QgsPointCloudClassifiedRenderer.defaultCategories())
            layer.setRenderer(renderer)
        self._load_on_completion(layer, name, context)

    def load_raster_layer(self, file_path: str, context):
        """Load a raster layer into QGIS project."""
        name = Path(file_path).stem
        self._load_on_completion(QgsRasterLayer(file_path, name), name, context)

    def merge_rasters_gdal(
        self,
        raster_files: list[str],
        output_folder: Path,
        output_filename: str,
    ) -> str:
        """Merge raster .tif files using GDAL Python API."""
        try:
            from osgeo import gdal

            output_path = output_folder / output_filename

            options = gdal.WarpOptions(
                format="GTiff",
                creationOptions=["COMPRESS=DEFLATE", "PREDICTOR=2", "ZLEVEL=9"],
                outputType=gdal.GDT_Float32,
            )

            # None means failure: checking that the file exists is not enough,
            # it may come from a previous run
            dataset = gdal.Warp(str(output_path), raster_files, options=options)

            if dataset is not None:
                dataset = None  # closes the file, which writes it to disk
                self.logger.debug(
                    f"Merged {len(raster_files)} raster files to: {output_path}"
                )
                return str(output_path)
            else:
                self.logger.error(f"GDAL merge failed: {gdal.GetLastErrorMsg()}")
                return ""

        except Exception as e:
            self.logger.error(f"Error during raster merge: {str(e)}")
            return ""

    def merge_point_clouds(
        self,
        pc_files: list[str],
        output_folder: Path,
        output_filename: str,
        context,
    ) -> str:
        """Merge point cloud files using PDAL via QGIS Processing."""
        try:
            import processing

            output_path = output_folder / output_filename

            # Layers, not paths: QGIS 4.4 crashes when pdal:merge opens COPC files
            # itself on a background thread
            layers = [self._open_point_cloud(path) for path in pc_files]
            params = {
                "LAYERS": layers,
                "FILTER_EXPRESSION": "",
                "FILTER_EXTENT": None,
                "OUTPUT": str(output_path),
            }

            # So that the output of a previous run cannot pass for this one
            output_path.unlink(missing_ok=True)

            feedback = self.logger.feedback
            try:
                processing.run(
                    "pdal:merge",
                    params,
                    context=context,
                    feedback=feedback,
                    is_child_algorithm=True,
                )
            finally:
                # pdal:merge returns normally when canceled, with a truncated file
                if feedback.isCanceled():
                    output_path.unlink(missing_ok=True)

            if feedback.isCanceled():
                return ""

            if output_path.exists():
                self.logger.debug(
                    f"Merged {len(pc_files)} point cloud files to: {output_path}"
                )
                return str(output_path)
            else:
                self.logger.error("PDAL merge completed but output file not found")
                return ""

        except Exception as e:
            self.logger.error(f"Error during point cloud merge: {str(e)}")
            return ""

    def filter_intersecting_tiles(
        self, tiles: list[dict], aoi_geometry: QgsGeometry
    ) -> list[dict]:
        """Filter tiles that actually intersect with AOI geometry."""
        return [
            tile
            for tile in tiles
            if tile["geometry"] and _tile_geometry(tile).intersects(aoi_geometry)
        ]

    def select_best_tiles(
        self, tiles: list[dict], aoi_geometry: QgsGeometry, strategy: int
    ) -> list[dict]:
        """Select all tiles, or only the best one with "Use Most Coverage"."""
        if strategy != 2 or len(tiles) < 2:
            return tiles

        best_tile = max(
            tiles,
            key=lambda tile: _tile_geometry(tile).intersection(aoi_geometry).area(),
        )
        self.logger.debug(f"Selected best tile: {best_tile['name']}")
        return [best_tile]
