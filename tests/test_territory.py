"""Tests for territory detection module."""

from unittest.mock import MagicMock


class TestTerritoryDetection:
    """Test the detect_territory function with various locations."""

    def _make_mock_geometry(self, x, y):
        """Create a mock QgsGeometry with a centroid at (x, y)."""
        mock_geom = MagicMock()
        mock_centroid = MagicMock()
        mock_point = MagicMock()
        mock_point.x.return_value = x
        mock_point.y.return_value = y
        mock_centroid.asPoint.return_value = mock_point
        mock_centroid.transform = MagicMock()
        mock_geom.centroid.return_value = mock_centroid
        return mock_geom

    def _make_mock_crs(self, authid="EPSG:4326"):
        """Create a mock CRS."""
        crs = MagicMock()
        crs.authid.return_value = authid
        crs.isValid.return_value = True
        return crs

    def test_detect_metropole(self, mock_logger):
        """Centroid in mainland France should return EPSG:2154."""
        from point_cloud_fr.utils.territory import detect_territory

        geom = self._make_mock_geometry(2.35, 48.85)  # Paris
        crs = self._make_mock_crs("EPSG:4326")

        result = detect_territory(geom, crs, mock_logger)
        assert result == "EPSG:2154"

    def test_detect_guadeloupe(self, mock_logger):
        """Centroid in Guadeloupe should return EPSG:5490."""
        from point_cloud_fr.utils.territory import detect_territory

        geom = self._make_mock_geometry(-61.5, 16.2)
        crs = self._make_mock_crs("EPSG:4326")

        result = detect_territory(geom, crs, mock_logger)
        assert result == "EPSG:5490"

    def test_detect_martinique(self, mock_logger):
        """Centroid in Martinique should return EPSG:5490."""
        from point_cloud_fr.utils.territory import detect_territory

        geom = self._make_mock_geometry(-61.0, 14.6)
        crs = self._make_mock_crs("EPSG:4326")

        result = detect_territory(geom, crs, mock_logger)
        assert result == "EPSG:5490"

    def test_detect_guyane(self, mock_logger):
        """Centroid in Guyane should return EPSG:2972."""
        from point_cloud_fr.utils.territory import detect_territory

        geom = self._make_mock_geometry(-53.0, 4.0)
        crs = self._make_mock_crs("EPSG:4326")

        result = detect_territory(geom, crs, mock_logger)
        assert result == "EPSG:2972"

    def test_detect_reunion(self, mock_logger):
        """Centroid in La Réunion should return EPSG:2975."""
        from point_cloud_fr.utils.territory import detect_territory

        geom = self._make_mock_geometry(55.5, -21.1)
        crs = self._make_mock_crs("EPSG:4326")

        result = detect_territory(geom, crs, mock_logger)
        assert result == "EPSG:2975"

    def test_detect_mayotte(self, mock_logger):
        """Centroid in Mayotte should return EPSG:4471."""
        from point_cloud_fr.utils.territory import detect_territory

        geom = self._make_mock_geometry(45.15, -12.8)
        crs = self._make_mock_crs("EPSG:4326")

        result = detect_territory(geom, crs, mock_logger)
        assert result == "EPSG:4471"

    def test_fallback_unknown_location(self, mock_logger):
        """Centroid outside all known territories should default to métropole."""
        from point_cloud_fr.utils.territory import detect_territory

        geom = self._make_mock_geometry(100.0, 50.0)  # Asia
        crs = self._make_mock_crs("EPSG:4326")

        result = detect_territory(geom, crs, mock_logger)
        assert result == "EPSG:2154"

    def test_exception_returns_default(self, mock_logger):
        """Any exception during detection should return the default CRS."""
        from point_cloud_fr.utils.territory import detect_territory

        geom = MagicMock()
        geom.centroid.side_effect = Exception("Geometry error")
        crs = self._make_mock_crs("EPSG:4326")

        result = detect_territory(geom, crs, mock_logger)
        assert result == "EPSG:2154"

    def test_bbox_limits_are_included(self, mock_logger):
        from point_cloud_fr.utils.territory import detect_territory

        geom = self._make_mock_geometry(-55.0, 2.0)  # corner of the Guyane box
        crs = self._make_mock_crs("EPSG:4326")

        assert detect_territory(geom, crs, mock_logger) == "EPSG:2972"
