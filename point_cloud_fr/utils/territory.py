"""Detect which French territory an AOI belongs to, and its official CRS."""

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsGeometry,
    QgsProject,
)

# (name, native CRS, WGS84 bounding box: lon_min, lat_min, lon_max, lat_max)
TERRITORIES = [
    ("Guadeloupe", "EPSG:5490", (-62.0, 15.8, -60.9, 16.6)),
    ("Martinique", "EPSG:5490", (-61.3, 14.3, -60.8, 14.9)),
    ("Guyane", "EPSG:2972", (-55.0, 2.0, -51.5, 6.0)),
    ("La Réunion", "EPSG:2975", (55.1, -21.5, 55.9, -20.8)),
    ("Mayotte", "EPSG:4471", (44.9, -13.1, 45.4, -12.5)),
    ("France métropolitaine", "EPSG:2154", (-5.5, 41.0, 10.0, 51.5)),
]
DEFAULT_CRS = "EPSG:2154"


def detect_territory(
    geometry: QgsGeometry, source_crs: QgsCoordinateReferenceSystem, logger
) -> str:
    """Return the native CRS (e.g. "EPSG:2154") of the territory containing the
    centroid of the geometry, or Métropole's if there is none.
    """
    try:
        centroid = geometry.centroid()
        if source_crs.isValid() and source_crs.authid() != "EPSG:4326":
            wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
            centroid.transform(
                QgsCoordinateTransform(source_crs, wgs84, QgsProject.instance())
            )
        point = centroid.asPoint()
        lon, lat = point.x(), point.y()
    except Exception as e:
        logger.warning(
            f"Error during territory detection: {e}. Defaulting to {DEFAULT_CRS}."
        )
        return DEFAULT_CRS

    for name, crs, (lon_min, lat_min, lon_max, lat_max) in TERRITORIES:
        if lon_min <= lon <= lon_max and lat_min <= lat <= lat_max:
            logger.info(f"Detected territory: {name} (CRS: {crs})")
            return crs

    logger.warning(
        f"AOI centroid ({lon:.4f}, {lat:.4f}) is outside every known French "
        f"territory. Defaulting to {DEFAULT_CRS}."
    )
    return DEFAULT_CRS
