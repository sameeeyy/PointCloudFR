"""Tests for raster_utils module."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# ─── Helpers ──────────────────────────────────────────────────────────────────


def _mock_qgs_geometry_from_polygon(coords):
    """Create a mock that simulates QgsGeometry.fromPolygonXY behavior."""
    mock_geom = MagicMock()

    # Simple bounding-box-based intersection check
    xs = [c[0] for c in coords]
    ys = [c[1] for c in coords]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    def intersects(other):
        # Check if bounding boxes overlap
        other_bbox = other._bbox if hasattr(other, "_bbox") else None
        if other_bbox:
            o_min_x, o_min_y, o_max_x, o_max_y = other_bbox
            return not (
                max_x < o_min_x or min_x > o_max_x or max_y < o_min_y or min_y > o_max_y
            )
        return True  # Default to True if we can't check

    def intersection(other):
        result = MagicMock()
        if intersects(other):
            # Approximate intersection area
            other_bbox = other._bbox if hasattr(other, "_bbox") else None
            if other_bbox:
                o_min_x, o_min_y, o_max_x, o_max_y = other_bbox
                ix = max(0, min(max_x, o_max_x) - max(min_x, o_min_x))
                iy = max(0, min(max_y, o_max_y) - max(min_y, o_min_y))
                result.area.return_value = ix * iy
            else:
                result.area.return_value = 1000.0
        else:
            result.area.return_value = 0.0
        return result

    mock_geom.intersects = intersects
    mock_geom.intersection = intersection
    mock_geom._bbox = (min_x, min_y, max_x, max_y)

    return mock_geom


# ─── Tests ────────────────────────────────────────────────────────────────────


class TestFilterIntersectingTiles:
    """Test tile intersection filtering."""

    @patch("point_cloud_fr.core.raster_utils.QgsGeometry")
    @patch("point_cloud_fr.core.raster_utils.QgsPointXY")
    def test_filters_non_intersecting_tiles(
        self, MockPointXY, MockGeometry, mock_logger, sample_tiles
    ):
        """Tile C (far away) should be filtered out."""
        from point_cloud_fr.core.raster_utils import RasterUtils

        # Make QgsPointXY just return a tuple-like object
        MockPointXY.side_effect = lambda x, y: (x, y)

        # AOI covers [0, 0] to [1500, 500]
        aoi = _mock_qgs_geometry_from_polygon(
            [(0, 0), (1500, 0), (1500, 500), (0, 500)]
        )

        # Make fromPolygonXY return mock geometries based on coordinates
        def mock_from_polygon(rings):
            coords = [(p[0], p[1]) for p in rings[0]]
            return _mock_qgs_geometry_from_polygon(coords)

        MockGeometry.fromPolygonXY.side_effect = mock_from_polygon

        utils = RasterUtils(mock_logger)
        result = utils.filter_intersecting_tiles(sample_tiles, aoi)

        names = [t["name"] for t in result]
        assert "tile_A.tif" in names
        assert "tile_B.tif" in names
        assert "tile_C.tif" not in names

    def test_empty_tiles_list(self, mock_logger):
        """Empty tile list should return empty."""
        from point_cloud_fr.core.raster_utils import RasterUtils

        utils = RasterUtils(mock_logger)
        aoi = MagicMock()
        result = utils.filter_intersecting_tiles([], aoi)
        assert result == []


class TestSelectBestTiles:
    """Test tile selection strategies."""

    def test_strategy_download_all(self, mock_logger, sample_tiles):
        """Strategy 0 should return all tiles."""
        from point_cloud_fr.core.raster_utils import RasterUtils

        utils = RasterUtils(mock_logger)
        aoi = MagicMock()
        result = utils.select_best_tiles(sample_tiles, aoi, strategy=0)
        assert len(result) == 3

    def test_strategy_merge_all(self, mock_logger, sample_tiles):
        """Strategy 1 should return all tiles."""
        from point_cloud_fr.core.raster_utils import RasterUtils

        utils = RasterUtils(mock_logger)
        aoi = MagicMock()
        result = utils.select_best_tiles(sample_tiles, aoi, strategy=1)
        assert len(result) == 3

    @patch("point_cloud_fr.core.raster_utils.QgsGeometry")
    @patch("point_cloud_fr.core.raster_utils.QgsPointXY")
    def test_strategy_most_coverage(
        self, MockPointXY, MockGeometry, mock_logger, sample_tiles
    ):
        """Strategy 2 should return only the tile with the most coverage."""
        from point_cloud_fr.core.raster_utils import RasterUtils

        MockPointXY.side_effect = lambda x, y: (x, y)

        # AOI that overlaps more with tile_A than tile_B
        aoi = _mock_qgs_geometry_from_polygon([(0, 0), (800, 0), (800, 800), (0, 800)])

        def mock_from_polygon(rings):
            coords = [(p[0], p[1]) for p in rings[0]]
            return _mock_qgs_geometry_from_polygon(coords)

        MockGeometry.fromPolygonXY.side_effect = mock_from_polygon

        utils = RasterUtils(mock_logger)
        result = utils.select_best_tiles(sample_tiles, aoi, strategy=2)

        assert len(result) == 1
        assert result[0]["name"] == "tile_A.tif"

    def test_single_tile_no_selection(self, mock_logger):
        """Single tile should be returned as-is regardless of strategy."""
        from point_cloud_fr.core.raster_utils import RasterUtils

        utils = RasterUtils(mock_logger)
        single = [
            {
                "name": "only_tile",
                "geometry": None,
                "url": "http://x.com",
                "properties": {},
            }
        ]
        result = utils.select_best_tiles(single, MagicMock(), strategy=2)
        assert len(result) == 1

    def test_empty_tiles(self, mock_logger):
        """Empty tile list should return empty."""
        from point_cloud_fr.core.raster_utils import RasterUtils

        utils = RasterUtils(mock_logger)
        result = utils.select_best_tiles([], MagicMock(), strategy=0)
        assert result == []


class TestLoadLayers:
    """Layers are created on a worker thread: only Processing may add them."""

    @pytest.mark.parametrize(
        "method, layer_class",
        [
            ("load_raster_layer", "QgsRasterLayer"),
            ("load_point_cloud_layer", "QgsPointCloudLayer"),
        ],
    )
    def test_layer_is_handed_over_to_processing(self, mock_logger, method, layer_class):
        from point_cloud_fr.core import raster_utils

        context = MagicMock()
        project = sys.modules["qgis.core"].QgsProject.instance.return_value
        project.addMapLayer.reset_mock()
        with patch.object(raster_utils, layer_class) as layer_type:
            layer = layer_type.return_value
            loader = getattr(raster_utils.RasterUtils(mock_logger), method)
            loader("/data/tile.tif", context)

        project.addMapLayer.assert_not_called()
        store = context.temporaryLayerStore.return_value
        store.addMapLayer.assert_called_once_with(layer)
        context.addLayerToLoadOnCompletion.assert_called_once()
        assert context.addLayerToLoadOnCompletion.call_args[0][0] is (
            store.addMapLayer.return_value.id.return_value
        )

    def test_invalid_layer_is_reported_and_not_loaded(self, mock_logger, mock_feedback):
        from point_cloud_fr.core import raster_utils

        context = MagicMock()
        with patch.object(raster_utils, "QgsRasterLayer") as layer_type:
            layer_type.return_value.isValid.return_value = False
            utils = raster_utils.RasterUtils(mock_logger)
            utils.load_raster_layer("/data/tile.tif", context)
        context.addLayerToLoadOnCompletion.assert_not_called()
        mock_feedback.reportError.assert_called_once()


class TestMerge:
    """A failed merge must not return the output of a previous run."""

    @pytest.fixture
    def gdal(self, monkeypatch):
        osgeo = MagicMock()
        monkeypatch.setitem(sys.modules, "osgeo", osgeo)
        return osgeo.gdal

    def test_failed_raster_merge_ignores_previous_output(
        self, gdal, mock_logger, tmp_path
    ):
        from point_cloud_fr.core.raster_utils import RasterUtils

        (tmp_path / "merged.tif").write_bytes(b"old")
        gdal.Warp.return_value = None  # GDAL failure without gdal.UseExceptions()
        utils = RasterUtils(mock_logger)
        assert utils.merge_rasters_gdal(["a", "b"], tmp_path, "merged.tif") == ""

    def test_raster_merge_returns_output(self, gdal, mock_logger, tmp_path):
        from point_cloud_fr.core.raster_utils import RasterUtils

        def warp(path, *args, **kwargs):
            Path(path).write_bytes(b"new")
            return MagicMock()

        gdal.Warp.side_effect = warp
        utils = RasterUtils(mock_logger)
        result = utils.merge_rasters_gdal(["a", "b"], tmp_path, "merged.tif")
        assert result == str(tmp_path / "merged.tif")

    @pytest.mark.parametrize("pdal_works", [True, False])
    def test_point_cloud_merge_ignores_previous_output(
        self, monkeypatch, mock_logger, tmp_path, pdal_works
    ):
        from point_cloud_fr.core.raster_utils import RasterUtils

        output = tmp_path / "merged.laz"
        output.write_bytes(b"old")

        def run(algorithm, params, **kwargs):
            if pdal_works:  # a PDAL error does not always raise
                Path(params["OUTPUT"]).write_bytes(b"new")

        processing = MagicMock()
        processing.run.side_effect = run
        monkeypatch.setitem(sys.modules, "processing", processing)
        utils = RasterUtils(mock_logger)
        result = utils.merge_point_clouds(
            ["a", "b"], tmp_path, "merged.laz", MagicMock()
        )
        assert result == (str(output) if pdal_works else "")

    @pytest.mark.parametrize("error", [None, RuntimeError("killed")])
    def test_canceled_point_cloud_merge_leaves_no_file(
        self, monkeypatch, mock_logger, mock_feedback, tmp_path, error
    ):
        from point_cloud_fr.core.raster_utils import RasterUtils

        output = tmp_path / "merged.laz"

        def run(algorithm, params, **kwargs):
            # pdal:merge is killed, and returns normally, when canceled
            output.write_bytes(b"incomplete")
            mock_feedback.isCanceled.return_value = True
            if error:
                raise error

        processing = MagicMock()
        processing.run.side_effect = run
        monkeypatch.setitem(sys.modules, "processing", processing)
        utils = RasterUtils(mock_logger)
        result = utils.merge_point_clouds(
            ["a", "b"], tmp_path, "merged.laz", MagicMock()
        )
        assert result == ""
        assert not output.exists()

    def test_point_clouds_are_opened_without_statistics(
        self, monkeypatch, mock_logger, tmp_path
    ):
        """QGIS crashes if pdal:merge opens COPC files itself on a worker thread."""
        from point_cloud_fr.core import raster_utils

        processing, context = MagicMock(), MagicMock()
        monkeypatch.setitem(sys.modules, "processing", processing)
        with patch.object(raster_utils, "QgsPointCloudLayer") as layer_type:
            layers = [MagicMock(), MagicMock()]
            layer_type.side_effect = layers
            utils = raster_utils.RasterUtils(mock_logger)
            utils.merge_point_clouds(["a", "b"], tmp_path, "merged.laz", context)

        assert layer_type.LayerOptions.return_value.skipStatisticsCalculation is True
        call = processing.run.call_args
        assert call.args[1]["LAYERS"] == layers
        assert call.kwargs["context"] is context
