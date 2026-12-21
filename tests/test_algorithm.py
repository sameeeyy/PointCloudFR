"""Tests for the main algorithm module."""

from unittest.mock import MagicMock, patch

import pytest


class TestAlgorithmGeometryCollection:
    """Test the geometry collection and reprojection."""

    @patch("point_cloud_fr.lidar_algorithm.QgsGeometry")
    def test_collect_valid_geometries(
        self, mock_qgs_geometry_class, mock_logger, mock_feedback
    ):
        from point_cloud_fr.lidar_algorithm import LidarDownloaderAlgorithm

        # When QgsGeometry(geom) is called, it should just return the mocked geom
        mock_qgs_geometry_class.side_effect = lambda x: x

        algo = LidarDownloaderAlgorithm()

        valid_geom1 = MagicMock()
        valid_geom1.isEmpty.return_value = False
        valid_geom1.asPoint.return_value = MagicMock(x=lambda: 1)

        valid_geom2 = MagicMock()
        valid_geom2.isEmpty.return_value = False
        valid_geom2.asPoint.return_value = MagicMock(x=lambda: 2)

        empty_geom = MagicMock()
        empty_geom.isEmpty.return_value = True

        feature1 = MagicMock()
        feature1.geometry.return_value = valid_geom1
        feature2 = MagicMock()
        feature2.geometry.return_value = empty_geom
        feature3 = MagicMock()
        feature3.geometry.return_value = valid_geom2

        source = MagicMock()
        source.getFeatures.return_value = [feature1, feature2, feature3]

        # Transform is None
        geometries = algo._collect_geometries(source, transform=None)

        assert len(geometries) == 2
        # Check if coordinates match
        assert geometries[0].asPoint().x() == 1
        assert geometries[1].asPoint().x() == 2

    @patch("point_cloud_fr.lidar_algorithm.QgsGeometry")
    def test_collect_with_transform(
        self, mock_qgs_geometry_class, mock_logger, mock_feedback
    ):
        from point_cloud_fr.lidar_algorithm import LidarDownloaderAlgorithm

        algo = LidarDownloaderAlgorithm()
        algo.logger = mock_logger
        algo.feedback = mock_feedback

        mock_geom = MagicMock()
        mock_geom.isEmpty.return_value = False

        feature = MagicMock()
        feature.geometry.return_value = mock_geom

        source = MagicMock()
        source.getFeatures.return_value = [feature]

        mock_qgs_geometry_instance = MagicMock()
        mock_qgs_geometry_class.return_value = mock_qgs_geometry_instance

        mock_transform = MagicMock()

        algo._collect_geometries(source, transform=mock_transform)

        # Ensure transform was called on the copy
        mock_qgs_geometry_instance.transform.assert_called_once_with(mock_transform)


class TestQueryTilesForGeometries:
    """Test the WFS querying for multiple features with deduplication."""

    @patch("point_cloud_fr.lidar_algorithm.query_wfs_tiles")
    def test_query_tiles_deduplication(self, mock_query, mock_logger, mock_feedback):
        from point_cloud_fr.lidar_algorithm import LidarDownloaderAlgorithm

        algo = LidarDownloaderAlgorithm()
        algo.logger = mock_logger
        algo.feedback = mock_feedback

        geom1 = MagicMock()
        geom2 = MagicMock()
        geometries = [geom1, geom2]

        # Geom 1 returns tile A and tile B
        tiles_g1 = [
            {"name": "tile_A", "url": "url_A"},
            {"name": "tile_B", "url": "url_B"},
        ]

        # Geom 2 returns tile B (overlap) and tile C
        tiles_g2 = [
            {"name": "tile_B", "url": "url_B"},
            {"name": "tile_C", "url": "url_C"},
        ]

        mock_query.side_effect = [tiles_g1, tiles_g2]

        territory = {"srsname": "EPSG:2154", "urn": "urn:ogc:def:crs:EPSG::2154"}

        result = algo._query_tiles_for_geometries(geometries, "url_mnt", territory)

        assert len(result) == 3
        names = [t["name"] for t in result]
        assert "tile_A" in names
        assert "tile_B" in names
        assert "tile_C" in names
        assert mock_query.call_count == 2
        mock_query.assert_called_with(
            geom2, "url_mnt", mock_logger, territory, None, True
        )

    @patch("point_cloud_fr.lidar_algorithm.query_wfs_tiles")
    def test_query_tiles_cancellation(self, mock_query, mock_logger, mock_feedback):
        from point_cloud_fr.lidar_algorithm import LidarDownloaderAlgorithm

        algo = LidarDownloaderAlgorithm()
        algo.logger = mock_logger
        algo.feedback = mock_feedback

        geometries = [MagicMock(), MagicMock(), MagicMock()]

        # Cancel after the first feature
        mock_feedback.isCanceled.side_effect = [False, True, True]

        mock_query.return_value = [{"name": "tile_A", "url": "url_A"}]

        result = algo._query_tiles_for_geometries(geometries, "url_mnt", {})

        assert len(result) == 1
        assert mock_query.call_count == 1


class TestDataTypeMapping:
    """Test data type configuration and mapping in algorithm."""

    def test_all_options_have_properties(self):
        from point_cloud_fr.utils.config import (
            DATA_TYPE_OPTIONS,
            DATA_TYPE_PROPERTY_MAP,
        )

        for idx in range(len(DATA_TYPE_OPTIONS)):
            assert idx in DATA_TYPE_PROPERTY_MAP
            assert isinstance(DATA_TYPE_PROPERTY_MAP[idx], str)
            assert DATA_TYPE_PROPERTY_MAP[idx].startswith("url_")

    def test_process_algorithm_invalid_data_type(self, mock_logger, mock_feedback):
        from point_cloud_fr.lidar_algorithm import LidarDownloaderAlgorithm

        algo = LidarDownloaderAlgorithm()

        algo.parameterAsSource = MagicMock()
        algo.parameterAsEnum = MagicMock(return_value=999)
        algo.parameterAsInt = MagicMock(return_value=4)
        algo.parameterAsString = MagicMock(return_value="")
        algo.parameterAsBool = MagicMock(return_value=False)

        from qgis.core import QgsProcessingException

        # Must raise (not return {}) so Model Builder stops downstream steps
        with pytest.raises(QgsProcessingException, match="Invalid data type: 999"):
            algo.processAlgorithm({}, MagicMock(), mock_feedback)


class TestProcessAlgorithmDownloads:
    """Run processAlgorithm with a stubbed WFS and stubbed downloads."""

    @pytest.fixture
    def run(self, monkeypatch, mock_logger, mock_feedback, tmp_path):
        from point_cloud_fr import lidar_algorithm as module

        def _run(failing=(), merge_strategy=0):
            tiles = [{"name": f"t{i}.tif", "url": f"http://x/{i}"} for i in range(3)]
            raster_utils = MagicMock()
            raster_utils.filter_intersecting_tiles.return_value = tiles
            raster_utils.select_best_tiles.return_value = tiles
            raster_utils.merge_rasters_gdal.return_value = "merged.tif"

            def download(self, url, folder, tracker, force, name):
                return (False, "") if name in failing else (True, name)

            monkeypatch.setattr(module, "LidarLogger", lambda feedback: mock_logger)
            monkeypatch.setattr(module, "RasterUtils", lambda logger: raster_utils)
            monkeypatch.setattr(module, "query_wfs_tiles", lambda *args: tiles)
            monkeypatch.setattr(module.Downloader, "download_file", download)
            monkeypatch.setattr(
                module.Downloader, "check_disk_space", lambda *args: True
            )
            monkeypatch.setattr(module, "get_qgis_proxies", lambda url: None)

            geometry = MagicMock()
            geometry.isEmpty.return_value = False
            feature = MagicMock()
            feature.geometry.return_value = geometry
            source = MagicMock()
            source.getFeatures.return_value = [feature]

            algo = module.LidarDownloaderAlgorithm()
            enums = {algo.DATA_TYPE: 0, algo.MERGE_STRATEGY: merge_strategy}
            algo.parameterAsSource = lambda *args: source
            algo.parameterAsEnum = lambda params, name, context: enums[name]
            algo.parameterAsInt = lambda *args: 2
            algo.parameterAsBool = lambda *args: True
            algo.parameterAsString = lambda *args: str(tmp_path)
            context = MagicMock()
            result = algo.processAlgorithm({}, context, mock_feedback)
            return result, raster_utils, context

        return _run

    @pytest.mark.parametrize("merge_strategy", [0, 1])
    def test_missing_tile_aborts_the_run(self, run, merge_strategy):
        from qgis.core import QgsProcessingException

        with pytest.raises(QgsProcessingException, match=r"1/3 .*t1\.tif"):
            run(failing=("t1.tif",), merge_strategy=merge_strategy)

    def test_all_tiles_are_loaded_through_the_context(self, run):
        result, raster_utils, context = run()
        assert sorted(result["OUTPUT_FILES"].split(";")) == [
            "t0.tif",
            "t1.tif",
            "t2.tif",
        ]
        calls = [call.args for call in raster_utils.load_raster_layer.call_args_list]
        assert sorted(name for name, _ in calls) == ["t0.tif", "t1.tif", "t2.tif"]
        assert all(ctx is context for _, ctx in calls)
