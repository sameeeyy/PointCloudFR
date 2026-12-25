"""Fixtures of the integration tests: a real QGIS and a local copy of the IGN server.

Run them with `python tests/qgis/run.py`.
"""

import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

import pytest

# Before QGIS starts: an empty profile
os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).parents[2]))

from osgeo import gdal, osr  # noqa: E402
from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsProcessingAlgRunnerTask,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QEventLoop, QTimer  # noqa: E402

DATA = Path(__file__).parent / "data"
# Two adjacent 1 km tiles: name -> (x_min, y_min, x_max, y_max), raster value
TILES = {
    "tile_west": ((650000, 6860000, 651000, 6861000), 10),
    "tile_east": ((651000, 6860000, 652000, 6861000), 20),
}
RASTER_SIZE = 100  # pixels, at the native resolution


@pytest.fixture(scope="session", autouse=True)
def qgis_app():
    app = QgsApplication([], True)
    app.initQgis()
    from processing.core.Processing import Processing

    Processing.initialize()
    yield app
    QgsProject.instance().clear()
    # Like the real QGIS: without it, the process may crash when it ends
    app.exitQgis()


@pytest.fixture
def plugin(qgis_app):
    """The plugin, loaded like QGIS does."""
    from qgis.core import QgsSettings

    import point_cloud_fr

    # The welcome message would wait for a click
    QgsSettings().setValue(point_cloud_fr.WELCOME_SHOWN_KEY, True)
    plugin = point_cloud_fr.classFactory(None)
    plugin.initGui()
    yield plugin
    plugin.unload()


class IgnServer(ThreadingHTTPServer):
    """WFS and tile server. `errors` maps a path to a (status, body) to send."""

    def __init__(self, folder: Path):
        super().__init__(("127.0.0.1", 0), _Handler)
        # name -> content of the tiles, the only files served
        self.files = {
            path.name: path.read_bytes()
            for path in (*folder.iterdir(), *DATA.iterdir())
        }
        self.url = f"http://127.0.0.1:{self.server_port}"
        self.wfs_requests = []
        self.errors = {}
        self.resizable = True  # False: files at the native resolution only

    def features(self, params: dict) -> list[dict]:
        """The tiles that intersect the BBOX of the request."""
        x_min, y_min, x_max, y_max = map(float, params["BBOX"].split(",")[:4])
        features = []
        for name, ((left, bottom, right, top), _) in TILES.items():
            if left > x_max or right < x_min or bottom > y_max or top < y_min:
                continue
            ring = [
                [left, bottom],
                [right, bottom],
                [right, top],
                [left, top],
                [left, bottom],
            ]
            raster_url = f"{self.url}/raster?TILE={name}&FILENAME={name}.tif"
            if self.resizable:
                raster_url += f"&WIDTH={RASTER_SIZE}&HEIGHT={RASTER_SIZE}"
            features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "url_mnt": raster_url,
                        "url_mns": raster_url,
                        "url_mnh": raster_url,
                        "url_npl": f"{self.url}/{name}.copc.laz",
                    },
                    "geometry": {"type": "Polygon", "coordinates": [ring]},
                }
            )
        return features


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlparse(self.path)
        params = dict(parse_qsl(url.query))
        status, body = 200, b""
        if url.path in self.server.errors:
            status, body = self.server.errors[url.path]
        elif url.path == "/wfs":
            self.server.wfs_requests.append(params)
            features = self.server.features(params)
            body = json.dumps({"type": "FeatureCollection", "features": features})
            body = body.encode()
        elif url.path == "/raster":
            size = params.get("WIDTH", RASTER_SIZE)
            body = self.server.files[f"{params['TILE']}_{size}.tif"]
        else:
            body = self.server.files[url.path.strip("/")]
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def ign_server(tmp_path, monkeypatch):
    """A local IGN server, used by the plugin instead of the real one."""
    from point_cloud_fr import lidar_algorithm
    from point_cloud_fr.core import wfs_client

    folder = tmp_path / "server"
    folder.mkdir()
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(2154)
    for name, ((left, _, _, top), value) in TILES.items():
        for size in (RASTER_SIZE, RASTER_SIZE // 2, RASTER_SIZE // 4):
            path = str(folder / f"{name}_{size}.tif")
            dataset = gdal.GetDriverByName("GTiff").Create(
                path, size, size, 1, gdal.GDT_Float32
            )
            dataset.SetGeoTransform((left, 1000 / size, 0, top, 0, -1000 / size))
            dataset.SetProjection(srs.ExportToWkt())
            dataset.GetRasterBand(1).Fill(value)
            dataset = None  # closes the file

    server = IgnServer(folder)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(wfs_client, "WFS_URL", f"{server.url}/wfs")
    monkeypatch.setattr(lidar_algorithm, "WFS_URL", f"{server.url}/wfs")
    yield server
    server.shutdown()
    server.server_close()


def make_aoi(*rectangles, crs: str = "EPSG:2154") -> QgsVectorLayer:
    """A layer with one polygon per (x_min, y_min, x_max, y_max)."""
    layer = QgsVectorLayer(f"Polygon?crs={crs}", "aoi", "memory")
    features = []
    for rectangle in rectangles:
        feature = QgsFeature()
        feature.setGeometry(QgsGeometry.fromRect(QgsRectangle(*rectangle)))
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    layer.updateExtents()
    return layer


class Run:
    """Result of one execution of the algorithm."""

    def __init__(self, ok, results, context, feedback):
        self.ok = ok
        self.files = [
            Path(file) for file in results.get("OUTPUT_FILES", "").split(";") if file
        ]
        self.log = feedback.textLog()
        self.layers = [
            context.temporaryLayerStore().mapLayer(layer_id)
            for layer_id in context.layersToLoadOnCompletion()
        ]
        self.context = context  # owns the layers


@pytest.fixture(params=["foreground", "background"])
def run_algorithm(request, plugin, ign_server, tmp_path):
    """Run the algorithm on the main thread, or in a task like the QGIS dialog does."""

    def run(aoi, **parameters) -> Run:
        algorithm = QgsApplication.processingRegistry().createAlgorithmById(
            "PointCloudfr:download"
        )
        # The task finds the AOI by its id: it must be in the project
        QgsProject.instance().addMapLayer(aoi)
        parameters = {
            "INPUT": aoi.id(),
            "OUTPUT_FOLDER": str(tmp_path / "output"),
            **parameters,
        }
        context = QgsProcessingContext()
        context.setProject(QgsProject.instance())
        feedback = QgsProcessingFeedback(False)
        valid, message = algorithm.checkParameterValues(parameters, context)
        assert valid, message

        if request.param == "foreground":
            results, ok = algorithm.run(parameters, context, feedback)
            return Run(ok, results, context, feedback)

        outcome = []
        loop = QEventLoop()
        task = QgsProcessingAlgRunnerTask(algorithm, parameters, context, feedback)
        task.executed.connect(lambda *args: (outcome.extend(args), loop.quit()))
        QTimer.singleShot(60000, loop.quit)
        QgsApplication.taskManager().addTask(task)
        if not outcome:
            loop.exec()
        assert outcome, "The task did not end within 60 seconds"
        ok, results = outcome
        return Run(ok, results, context, feedback)

    yield run
    QgsProject.instance().clear()
