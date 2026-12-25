"""Tests for the main algorithm module."""

from unittest.mock import MagicMock, patch

import pytest


class TestReadAoi:
    """Test the geometry collection and reprojection."""

    @staticmethod
    def _read(monkeypatch, logger, geometries, source_crs):
        from point_cloud_fr import lidar_algorithm as module

        monkeypatch.setattr(module, "detect_territory", lambda *args: "EPSG:2154")
        source = MagicMock()
        source.getFeatures.return_value = [
            MagicMock(**{"geometry.return_value": g}) for g in geometries
        ]
        source.sourceCrs.return_value.authid.return_value = source_crs
        algo = module.LidarDownloaderAlgorithm()
        algo.logger = logger
        return algo._read_aoi(source)

    @staticmethod
    def _geometry(empty=False):
        return MagicMock(**{"isEmpty.return_value": empty})

    def test_empty_geometries_are_skipped(self, monkeypatch, mock_logger):
        empty, valid = self._geometry(empty=True), self._geometry()
        result = self._read(monkeypatch, mock_logger, [empty, valid], "EPSG:2154")
        assert result == ([valid], "EPSG:2154")
        valid.transform.assert_not_called()

    def test_geometries_are_reprojected(self, monkeypatch, mock_logger):
        geometry = self._geometry()
        self._read(monkeypatch, mock_logger, [geometry], "EPSG:4326")
        geometry.transform.assert_called_once()

    def test_no_valid_geometry_aborts(self, monkeypatch, mock_logger):
        from qgis.core import QgsProcessingException

        with pytest.raises(QgsProcessingException, match="No valid geometries"):
            self._read(
                monkeypatch, mock_logger, [self._geometry(empty=True)], "EPSG:2154"
            )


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

        result = algo._query_tiles_for_geometries(geometries, "url_mnt", "EPSG:2154")

        assert len(result) == 3
        names = [t["name"] for t in result]
        assert "tile_A" in names
        assert "tile_B" in names
        assert "tile_C" in names
        assert mock_query.call_count == 2
        mock_query.assert_called_with(
            geom2, "url_mnt", mock_logger, "EPSG:2154", None, True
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

        result = algo._query_tiles_for_geometries(geometries, "url_mnt", "EPSG:2154")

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

        def _run(failing=(), merge_strategy=0, merged="merged.tif", cancel_merge=False):
            tiles = [{"name": f"t{i}.tif", "url": f"http://x/{i}"} for i in range(3)]
            raster_utils = MagicMock()
            raster_utils.filter_intersecting_tiles.return_value = tiles
            raster_utils.select_best_tiles.return_value = tiles

            def merge(*args):
                mock_feedback.isCanceled.return_value = cancel_merge
                return merged

            raster_utils.merge_rasters_gdal.side_effect = merge

            def download(self, url, folder, name, tracker, force):
                return "" if name in failing else name

            monkeypatch.setattr(module, "LidarLogger", lambda feedback: mock_logger)
            monkeypatch.setattr(module, "RasterUtils", lambda logger: raster_utils)
            monkeypatch.setattr(module, "query_wfs_tiles", lambda *args: tiles)
            monkeypatch.setattr(module.Downloader, "download_file", download)
            monkeypatch.setattr(module, "has_enough_disk_space", lambda *args: True)
            monkeypatch.setattr(module, "get_qgis_proxies", lambda url: None)
            monkeypatch.setattr(module, "detect_territory", lambda *args: "EPSG:2154")

            geometry = MagicMock()
            geometry.isEmpty.return_value = False
            feature = MagicMock()
            feature.geometry.return_value = geometry
            source = MagicMock()
            source.getFeatures.return_value = [feature]

            algo = module.LidarDownloaderAlgorithm()
            enums = {
                algo.DATA_TYPE: 0,
                algo.RESOLUTION: 0,
                algo.MERGE_STRATEGY: merge_strategy,
            }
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

    @pytest.mark.parametrize(
        "merged, expected",
        [("merged.tif", ["merged.tif"]), ("", ["t0.tif", "t1.tif", "t2.tif"])],
    )
    def test_merge_falls_back_to_individual_files(self, run, merged, expected):
        result, raster_utils, _ = run(merge_strategy=1, merged=merged)
        assert sorted(result["OUTPUT_FILES"].split(";")) == expected
        calls = [call.args for call in raster_utils.load_raster_layer.call_args_list]
        assert sorted(name for name, _ in calls) == expected

    @pytest.mark.parametrize("merged", ["merged.tif", ""])
    def test_cancel_during_merge_returns_and_loads_nothing(
        self, run, mock_feedback, merged
    ):
        result, raster_utils, _ = run(
            merge_strategy=1, merged=merged, cancel_merge=True
        )
        assert result["OUTPUT_FILES"] == ""
        assert "OUTPUT_FILE" not in result
        raster_utils.load_raster_layer.assert_not_called()
        mock_feedback.pushWarning.assert_not_called()  # not a failed merge
