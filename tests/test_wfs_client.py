"""Tests for WFS client module."""

from unittest.mock import MagicMock, patch

import pytest

from point_cloud_fr.core.wfs_client import set_tile_resolution
from point_cloud_fr.utils.config import RESOLUTION_OPTIONS, RESOLUTIONS


class TestParseWfsFeatures:
    """Test the _parse_wfs_features helper."""

    def test_parse_valid_features(self, sample_wfs_response):
        from point_cloud_fr.core.wfs_client import _parse_wfs_features

        tiles = _parse_wfs_features(sample_wfs_response, "url_mnt")
        assert len(tiles) == 2
        assert tiles[0]["name"] == "tile_001.tif"
        assert tiles[0]["url"] == "https://data.geopf.fr/wms-r?FILENAME=tile_001.tif"
        assert tiles[0]["geometry"] is not None

    def test_parse_empty_features(self):
        from point_cloud_fr.core.wfs_client import _parse_wfs_features

        tiles = _parse_wfs_features({"features": []}, "url_mnt")
        assert tiles == []

    def test_parse_no_features_key(self):
        from point_cloud_fr.core.wfs_client import _parse_wfs_features

        tiles = _parse_wfs_features({}, "url_mnt")
        assert tiles == []

    def test_parse_skips_features_without_url(self):
        from point_cloud_fr.core.wfs_client import _parse_wfs_features

        data = {
            "features": [
                {"properties": {"coordonnees_nw": "test"}, "geometry": None},  # No URL
                {"properties": {"url_mnt": "http://x.com/f.tif"}, "geometry": None},
            ]
        }
        tiles = _parse_wfs_features(data, "url_mnt")
        assert len(tiles) == 1
        assert tiles[0]["name"] == "f.tif"

    def test_parse_uses_coordonnees_fallback(self):
        """The WFS parser falls back to coordonnees_nw if filename cannot be determined."""
        from point_cloud_fr.core.wfs_client import _parse_wfs_features

        data = {
            "features": [
                {
                    "properties": {
                        "url_mnt": "http://x.com/wms-r",
                        "coordonnees_nw": "0649-6860",
                    },
                    "geometry": None,
                },
            ]
        }
        tiles = _parse_wfs_features(data, "url_mnt")
        assert tiles[0]["name"] == "tile_0649-6860_url_mnt"

    def test_parse_copc_laz_filename(self):
        """Extract filename from COPC LAZ url for point cloud product."""
        from point_cloud_fr.core.wfs_client import _parse_wfs_features

        data = {
            "features": [
                {
                    "properties": {
                        "url_npl": (
                            "https://data.geopf.fr/annexes/ressources/point-cloud/"
                            "LIDARHD_0649_6860.copc.laz"
                        ),
                        "coordonnees_nw": "0649-6860",
                    },
                    "geometry": None,
                }
            ]
        }
        tiles = _parse_wfs_features(data, "url_npl")
        assert len(tiles) == 1
        assert tiles[0]["name"] == "LIDARHD_0649_6860.copc.laz"
        assert (
            tiles[0]["url"]
            == "https://data.geopf.fr/annexes/ressources/point-cloud/LIDARHD_0649_6860.copc.laz"
        )

    def test_parse_wms_r_filename_parameter(self):
        """Extract filename from FILENAME parameter in WMS-R url."""
        from point_cloud_fr.core.wfs_client import _parse_wfs_features

        data = {
            "features": [
                {
                    "properties": {
                        "url_mns": (
                            "https://data.geopf.fr/wms-r?SERVICE=WMS&"
                            "FILENAME=LIDARHD_MNS_0649_6860.tif&FORMAT=image/tiff"
                        ),
                        "coordonnees_nw": "0649-6860",
                    },
                    "geometry": None,
                }
            ]
        }
        tiles = _parse_wfs_features(data, "url_mns")
        assert len(tiles) == 1
        assert tiles[0]["name"] == "LIDARHD_MNS_0649_6860.tif"

    def test_parse_wms_r_case_insensitive_filename(self):
        """Extract filename even if parameter is lowercase filename=."""
        from point_cloud_fr.core.wfs_client import _parse_wfs_features

        data = {
            "features": [
                {
                    "properties": {
                        "url_mnt": (
                            "https://data.geopf.fr/wms-r?service=wms&"
                            "filename=LIDARHD_MNT_0649_6860.tif"
                        ),
                        "coordonnees_nw": "0649-6860",
                    },
                    "geometry": None,
                }
            ]
        }
        tiles = _parse_wfs_features(data, "url_mnt")
        assert len(tiles) == 1
        assert tiles[0]["name"] == "LIDARHD_MNT_0649_6860.tif"


class TestQueryWfsTiles:
    """Test the query_wfs_tiles function with mocked HTTP responses."""

    def _make_mock_geometry(self):
        """Create a mock QgsGeometry with a bounding box."""
        geom = MagicMock()
        bbox = MagicMock()
        bbox.xMinimum.return_value = 100.0
        bbox.yMinimum.return_value = 200.0
        bbox.xMaximum.return_value = 1100.0
        bbox.yMaximum.return_value = 1200.0
        geom.boundingBox.return_value = bbox
        return geom

    @patch("point_cloud_fr.core.wfs_client.requests.get")
    def test_single_page_query(self, mock_get, mock_logger, sample_wfs_response):
        """Query with fewer results than page size should make one request."""
        mock_response = MagicMock()
        mock_response.json.return_value = sample_wfs_response
        mock_response.raise_for_status = MagicMock()
        mock_get.return_value.__enter__ = MagicMock(return_value=mock_response)
        mock_get.return_value = mock_response

        from point_cloud_fr.core.wfs_client import query_wfs_tiles
        from point_cloud_fr.utils.config import WFS_LAYER_NAME

        tiles = query_wfs_tiles(
            self._make_mock_geometry(),
            "url_mnt",
            mock_logger,
            "EPSG:2154",
        )

        assert len(tiles) == 2
        assert mock_get.call_count == 1

        # Verify pagination params were sent
        call_kwargs = mock_get.call_args[1]
        params = call_kwargs["params"]
        assert call_kwargs["verify"] is True  # SSL verification on by default
        assert params["TYPENAME"] == WFS_LAYER_NAME
        assert params["STARTINDEX"] == 0
        assert params["SRSNAME"] == "EPSG:2154"
        assert params["BBOX"].endswith(",urn:ogc:def:crs:EPSG::2154")

    @patch("point_cloud_fr.core.wfs_client.requests.get")
    def test_multi_page_query(self, mock_get, mock_logger, sample_wfs_response):
        """Query requiring multiple pages."""
        from point_cloud_fr.core.wfs_client import WFS_PAGE_SIZE

        # First request returns full page
        full_page_response = MagicMock()
        full_page_response.json.return_value = {
            "features": [
                {
                    "properties": {
                        "url_mnt": f"http://test.com/tile_{i}.tif",
                        "coordonnees_nw": f"t_{i}",
                    }
                }
                for i in range(WFS_PAGE_SIZE)
            ]
        }
        full_page_response.raise_for_status = MagicMock()

        # Second request returns partial page
        partial_page_response = MagicMock()
        partial_page_response.json.return_value = {
            "features": [
                {
                    "properties": {
                        "url_mnt": "http://test.com/tile_last.tif",
                        "coordonnees_nw": "last",
                    }
                }
            ]
        }
        partial_page_response.raise_for_status = MagicMock()

        mock_get.side_effect = [full_page_response, partial_page_response]

        from point_cloud_fr.core.wfs_client import query_wfs_tiles

        tiles = query_wfs_tiles(
            self._make_mock_geometry(),
            "url_mnt",
            mock_logger,
            "EPSG:2154",
        )

        assert mock_get.call_count == 2
        assert len(tiles) == WFS_PAGE_SIZE + 1

    @patch("point_cloud_fr.core.wfs_client.requests.get")
    def test_multi_page_with_partial_feature_matches(self, mock_get, mock_logger):
        """Query continues to next page even if page 1 has fewer matching tiles than WFS_PAGE_SIZE."""
        from point_cloud_fr.core.wfs_client import WFS_PAGE_SIZE

        # Page 1 has WFS_PAGE_SIZE raw features, but only 1 has url_npl
        page1_features = [
            {
                "properties": {
                    "url_npl": f"http://test.com/pc_{i}.laz" if i == 0 else None,
                    "coordonnees_nw": f"c_{i}",
                }
            }
            for i in range(WFS_PAGE_SIZE)
        ]
        page1_response = MagicMock()
        page1_response.json.return_value = {"features": page1_features}
        page1_response.raise_for_status = MagicMock()

        # Page 2 has 1 feature with url_npl
        page2_features = [
            {
                "properties": {
                    "url_npl": "http://test.com/pc_last.laz",
                    "coordonnees_nw": "c_last",
                }
            }
        ]
        page2_response = MagicMock()
        page2_response.json.return_value = {"features": page2_features}
        page2_response.raise_for_status = MagicMock()

        mock_get.side_effect = [page1_response, page2_response]

        from point_cloud_fr.core.wfs_client import query_wfs_tiles

        tiles = query_wfs_tiles(
            self._make_mock_geometry(),
            "url_npl",
            mock_logger,
            "EPSG:2154",
        )

        # Must have requested page 2 because raw features in page 1 == WFS_PAGE_SIZE
        assert mock_get.call_count == 2
        assert len(tiles) == 2

    @patch("point_cloud_fr.core.wfs_client.requests.get")
    def test_query_no_results(self, mock_get, mock_logger):
        """WFS returning no features should return empty list."""
        mock_response = MagicMock()
        mock_response.json.return_value = {"features": []}
        mock_response.raise_for_status = MagicMock()
        mock_get.return_value = mock_response

        from point_cloud_fr.core.wfs_client import query_wfs_tiles

        tiles = query_wfs_tiles(
            self._make_mock_geometry(),
            "url_mnt",
            mock_logger,
            "EPSG:2154",
        )

        assert mock_get.call_count == 1
        assert len(tiles) == 0

    @patch("point_cloud_fr.core.wfs_client.requests.get")
    def test_query_http_error(self, mock_get, mock_logger):
        """HTTP error must abort the run, not return partial tiles."""
        import requests

        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
            "404 Not Found"
        )
        mock_get.return_value = mock_response

        from point_cloud_fr.core.wfs_client import query_wfs_tiles

        with pytest.raises(RuntimeError, match="HTTP Error"):
            query_wfs_tiles(
                self._make_mock_geometry(),
                "url_mnt",
                mock_logger,
                "EPSG:2154",
            )

    @patch("point_cloud_fr.core.wfs_client.requests.get")
    def test_query_400_error(self, mock_get, mock_logger):
        """400 error should have a specific log message."""
        import requests

        mock_response = MagicMock()
        mock_response.status_code = 400
        http_error = requests.exceptions.HTTPError(
            "400 Bad Request", response=mock_response
        )
        mock_response.raise_for_status.side_effect = http_error
        mock_get.return_value = mock_response

        from point_cloud_fr.core.wfs_client import query_wfs_tiles

        with pytest.raises(RuntimeError, match="400 Error"):
            query_wfs_tiles(
                self._make_mock_geometry(),
                "url_mnt",
                mock_logger,
                "EPSG:2154",
            )

    @patch("point_cloud_fr.core.wfs_client.requests.get")
    def test_query_connection_error(self, mock_get, mock_logger):
        """Connection error must abort the run, not return partial tiles."""
        import requests

        mock_get.side_effect = requests.exceptions.ConnectionError("No internet")

        from point_cloud_fr.core.wfs_client import query_wfs_tiles

        with pytest.raises(RuntimeError, match="Connection error"):
            query_wfs_tiles(
                self._make_mock_geometry(),
                "url_mnt",
                mock_logger,
                "EPSG:2154",
            )

    @patch("point_cloud_fr.core.wfs_client.requests.get")
    def test_query_response_is_not_json(self, mock_get, mock_logger):
        """An HTML page sent with status 200 is not a connection error."""
        import requests

        response = requests.Response()
        response.status_code = 200
        response._content = b"<html>maintenance</html>"
        mock_get.return_value = response

        from point_cloud_fr.core.wfs_client import query_wfs_tiles

        with pytest.raises(RuntimeError, match="Error parsing WFS response"):
            query_wfs_tiles(MagicMock(), "url_mnt", mock_logger, "EPSG:2154")


class TestTileResolution:
    """Test the change of resolution of the raster tiles."""

    WMS_TILE = {
        "url": "https://x/wms-r?BBOX=0,0,1000,1000&WIDTH=2000&HEIGHT=2000"
        "&FILENAME=LHD_FXX_0650_6861_MNT_O_0M50_LAMB93_IGN69.tif",
        "name": "LHD_FXX_0650_6861_MNT_O_0M50_LAMB93_IGN69.tif",
    }

    @pytest.mark.parametrize(
        "resolution, size, code", [(1, 1000, "1M00"), (2, 500, "2M00")]
    )
    def test_wms_tile_is_resized_and_renamed(self, resolution, size, code):
        tile = set_tile_resolution(self.WMS_TILE, resolution)
        assert f"&WIDTH={size}&HEIGHT={size}&" in tile["url"]
        assert "BBOX=0,0,1000,1000" in tile["url"]
        assert tile["name"] == f"LHD_FXX_0650_6861_MNT_O_{code}_LAMB93_IGN69.tif"

    def test_reunion_tile_follows_the_grid_of_the_server(self):
        url = (
            "https://x/wms-r?CRS=EPSG:2975&BBOX=345999.75,7660000.25,346999.75,"
            "7661000.25&WIDTH=2000&HEIGHT=2000"
        )
        tile = {"url": url, "name": "tile.tif"}
        assert (
            "BBOX=346000.25,7659999.75,347000.25,7660999.75&WIDTH=1000"
            in set_tile_resolution(tile, 1)["url"]
        )
        assert set_tile_resolution(tile, 0.5) == tile

    def test_native_resolution_changes_nothing(self):
        assert set_tile_resolution(self.WMS_TILE, 0.5) == self.WMS_TILE

    def test_name_without_resolution_gets_one(self):
        tile = set_tile_resolution({**self.WMS_TILE, "name": "tile.tif"}, 1)
        assert tile["name"] == "tile_1M00.tif"

    @pytest.mark.parametrize(
        "url", ["https://x/tile_0M50_.tif?apikey=y", "https://x?WIDTH=2001&HEIGHT=2000"]
    )
    def test_tile_that_cannot_be_resized(self, url):
        assert set_tile_resolution({"url": url, "name": "tile.tif"}, 1) is None

    def test_options_match_the_resolutions(self):
        assert [float(option.split(" m")[0]) for option in RESOLUTION_OPTIONS] == (
            RESOLUTIONS
        )
