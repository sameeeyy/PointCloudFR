from pathlib import Path

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .lidar_algorithm import LidarDownloaderAlgorithm


class LidarProcessingProvider(QgsProcessingProvider):
    def icon(self):
        return QIcon(str(Path(__file__).parent / "icon.png"))

    def loadAlgorithms(self):
        self.addAlgorithm(LidarDownloaderAlgorithm())

    def id(self):
        # Part of the algorithm id used by models and scripts: never change it
        return "PointCloudfr"

    def name(self):
        return "PointCloudFR"
