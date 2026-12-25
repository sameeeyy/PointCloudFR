"""Integration tests of the plugin in a real QGIS, on data served locally.

The point clouds in data/ hold 500 random points each. To make them again, run
`pdal pipeline` with readers.faux (mode "uniform", count 500, bounds of the tile
in conftest.TILES), filters.assign ("Classification = 2") and writers.copc.
"""

import gc
import struct

import pytest
from conftest import make_aoi
from osgeo import gdal
from qgis.core import (
    Qgis,
    QgsApplication,
    QgsPointCloudClassifiedRenderer,
    QgsPointCloudLayer,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingModelAlgorithm,
    QgsProcessingModelChildAlgorithm,
    QgsProcessingModelChildParameterSource,
    QgsProcessingParameterDefinition,
    QgsProject,
    QgsRasterLayer,
    QgsSettings,
)
from qgis.gui import QgsGui
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtWidgets import QComboBox, QMessageBox

import point_cloud_fr

MNT, LIDAR = 0, 3
ONE_METER, TWO_METERS = 1, 2
DOWNLOAD_ALL, MERGE_ALL, MOST_COVERAGE = 0, 1, 2

# 200 m on the west tile, 600 m on the east one
BOTH_TILES = (650800, 6860200, 651600, 6860800)
WEST_ONLY = (650200, 6860200, 650800, 6860800)

# The QGIS 3 images are built without PDAL: they have no pdal:* algorithm
QGIS_3 = Qgis.QGIS_VERSION_INT < 40000


def names(files):
    return sorted(file.name for file in files)


def point_count(path) -> int:
    """Number of points, from the LAS 1.4 header."""
    header = path.read_bytes()[:375]
    assert header[:4] == b"LASF"
    return struct.unpack_from("<Q", header, 247)[0] or (
        struct.unpack_from("<I", header, 107)[0]
    )


# ─── Plugin ───────────────────────────────────────────────────────────────────


def test_plugin_registers_and_unregisters_its_algorithm():
    registry = QgsApplication.processingRegistry()
    QgsSettings().setValue(point_cloud_fr.WELCOME_SHOWN_KEY, True)
    plugin = point_cloud_fr.classFactory(None)

    plugin.initGui()
    algorithm = registry.algorithmById("PointCloudfr:download")
    assert algorithm is not None
    assert algorithm.shortHelpString()
    assert not algorithm.icon().isNull()
    assert {p.name() for p in algorithm.parameterDefinitions()} == {
        "INPUT",
        "OUTPUT_FOLDER",
        "DATA_TYPE",
        "RESOLUTION",
        "MAX_DOWNLOADS",
        "FORCE_DOWNLOAD",
        "MERGE_STRATEGY",
        "LOAD_LAYER",
        "VERIFY_SSL",
    }
    advanced = QgsProcessingParameterDefinition.Flag.FlagAdvanced
    assert {
        p.name() for p in algorithm.parameterDefinitions() if p.flags() & advanced
    } == {"MAX_DOWNLOADS", "FORCE_DOWNLOAD", "VERIFY_SSL"}

    plugin.unload()
    assert registry.algorithmById("PointCloudfr:download") is None


def test_welcome_message_is_shown_once(monkeypatch):
    messages = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: messages.append(args))
    QgsSettings().remove(point_cloud_fr.WELCOME_SHOWN_KEY)
    for _ in range(2):
        plugin = point_cloud_fr.classFactory(None)
        plugin.initGui()
        plugin.unload()
    assert len(messages) == 1


def test_french_translation():
    settings = QgsSettings()
    settings.setValue("locale/userLocale", "fr_FR")
    plugin = point_cloud_fr.classFactory(None)
    try:
        translated = QCoreApplication.translate("Processing", "Input AOI layer")
        assert translated != "Input AOI layer"
    finally:
        QCoreApplication.removeTranslator(plugin.translator)
        settings.remove("locale/userLocale")


# ─── Dialog ───────────────────────────────────────────────────────────────────


@pytest.fixture
def algorithm(plugin):
    return QgsApplication.processingRegistry().createAlgorithmById(
        "PointCloudfr:download"
    )


@pytest.fixture
def dialog(algorithm):
    try:
        from processing.gui.AlgorithmDialog import AlgorithmDialog as Dialog
    except ImportError:  # QGIS 4.2
        from processing.gui.algorithm_widget import AlgorithmWidget as Dialog

    # Without a layer, the dialog has no valid parameters to return
    QgsProject.instance().addMapLayer(make_aoi(WEST_ONLY))
    dialog = Dialog(algorithm)
    gc.collect()  # the widgets must not depend on Python references
    yield dialog
    dialog.close()
    QgsProject.instance().clear()


def data_type_list(dialog) -> QComboBox:
    (combobox,) = (
        box
        for box in dialog.findChildren(QComboBox)
        if box.count() == 4 and box.itemText(0).startswith("MNT")
    )
    return combobox


def items(combobox) -> list[str]:
    return [combobox.itemText(i) for i in range(combobox.count())]


def test_resolution_list_follows_the_data_type(dialog):
    data_type = data_type_list(dialog)
    resolution = dialog.findChild(QComboBox, "resolution")
    rasters = ["0.50 m (native)", "1 m", "2 m"]

    def value():  # QGIS may leave the default value out
        return dialog.createProcessingParameters().get("RESOLUTION", 0)

    assert items(resolution) == rasters and resolution.isEnabled()
    resolution.setCurrentIndex(TWO_METERS)
    assert value() == TWO_METERS

    data_type.setCurrentIndex(LIDAR)
    assert items(resolution) == ["Full point cloud (single version)"]
    assert not resolution.isEnabled()
    assert value() == 0

    data_type.setCurrentIndex(MNT)
    assert items(resolution) == rasters and resolution.isEnabled()
    assert value() == TWO_METERS  # the previous choice is back


def test_dialog_restores_a_previous_run(dialog):
    resolution = dialog.findChild(QComboBox, "resolution")
    dialog.setParameters({"RESOLUTION": ONE_METER, "DATA_TYPE": MNT})
    assert resolution.currentText() == "1 m"
    dialog.setParameters({"RESOLUTION": ONE_METER, "DATA_TYPE": LIDAR})
    assert not resolution.isEnabled()


def test_batch_dialog_opens(algorithm):
    from processing.gui.BatchAlgorithmDialog import BatchAlgorithmDialog

    dialog = BatchAlgorithmDialog(algorithm)
    assert dialog.findChild(QComboBox, "resolution") is not None
    dialog.close()


def test_resolution_in_the_model_designer(algorithm):
    model = QgsProcessingModelAlgorithm()
    child = QgsProcessingModelChildAlgorithm("PointCloudfr:download")
    child_id = model.addChildAlgorithm(child)
    context = QgsProcessingContext()
    widget = QgsGui.processingGuiRegistry().createModelerParameterWidget(
        model, child_id, algorithm.parameterDefinition("RESOLUTION"), context
    )
    source = QgsProcessingModelChildParameterSource.fromStaticValue(ONE_METER)
    widget.setWidgetValue(source)
    assert widget.value().staticValue() == ONE_METER


def test_model_designer_dialog_opens(algorithm):
    module = pytest.importorskip(
        "processing.modeler.ModelerParametersDialog", reason="made in C++"
    )
    dialog = module.ModelerParametersDialog(algorithm, QgsProcessingModelAlgorithm())
    gc.collect()
    child = dialog.createAlgorithm()
    (source,) = child.parameterSources()["RESOLUTION"]
    assert source.staticValue() == 0
    dialog.close()


# ─── Rasters ──────────────────────────────────────────────────────────────────


def test_download_all_rasters(run_algorithm):
    run = run_algorithm(
        make_aoi(BOTH_TILES), DATA_TYPE=MNT, MERGE_STRATEGY=DOWNLOAD_ALL
    )
    assert run.ok, run.log
    assert names(run.files) == ["tile_east.tif", "tile_west.tif"]
    assert sorted(layer.name() for layer in run.layers) == ["tile_east", "tile_west"]
    for layer in run.layers:
        assert isinstance(layer, QgsRasterLayer) and layer.isValid()
        assert layer.crs().authid() == "EPSG:2154"


def test_merge_rasters(run_algorithm):
    run = run_algorithm(make_aoi(BOTH_TILES), DATA_TYPE=MNT, MERGE_STRATEGY=MERGE_ALL)
    assert run.ok, run.log
    assert names(run.files) == ["merged_MNT.tif"]
    dataset = gdal.Open(str(run.files[0]))
    assert (dataset.RasterXSize, dataset.RasterYSize) == (200, 100)
    (layer,) = run.layers
    provider = layer.dataProvider()
    assert provider.sample(QgsPointXY(650500, 6860500), 1) == (10, True)
    assert provider.sample(QgsPointXY(651500, 6860500), 1) == (20, True)


def test_most_coverage(run_algorithm):
    run = run_algorithm(
        make_aoi(BOTH_TILES), DATA_TYPE=MNT, MERGE_STRATEGY=MOST_COVERAGE
    )
    assert run.ok, run.log
    assert names(run.files) == ["tile_east.tif"]


def test_layers_are_not_loaded_when_unticked(run_algorithm):
    run = run_algorithm(make_aoi(WEST_ONLY), DATA_TYPE=MNT, LOAD_LAYER=False)
    assert run.ok, run.log
    assert names(run.files) == ["tile_west.tif"]
    assert run.layers == []


def test_merge_rasters_at_a_coarser_resolution(run_algorithm):
    run = run_algorithm(
        make_aoi(BOTH_TILES),
        DATA_TYPE=MNT,
        RESOLUTION=TWO_METERS,
        MERGE_STRATEGY=MERGE_ALL,
    )
    assert run.ok, run.log
    assert names(run.files) == ["merged_MNT_2M00.tif"]
    dataset = gdal.Open(str(run.files[0]))
    assert (dataset.RasterXSize, dataset.RasterYSize) == (50, 25)


def test_each_resolution_has_its_own_file(run_algorithm):
    for resolution, name, size in [
        (0, "tile_west.tif", 100),
        (ONE_METER, "tile_west_1M00.tif", 50),
    ]:
        run = run_algorithm(make_aoi(WEST_ONLY), DATA_TYPE=MNT, RESOLUTION=resolution)
        assert run.ok, run.log
        assert names(run.files) == [name]
        assert gdal.Open(str(run.files[0])).RasterXSize == size


def test_native_resolution_when_there_is_no_other(run_algorithm, ign_server):
    ign_server.resizable = False
    run = run_algorithm(
        make_aoi(BOTH_TILES),
        DATA_TYPE=MNT,
        RESOLUTION=ONE_METER,
        MERGE_STRATEGY=MERGE_ALL,
    )
    assert run.ok, run.log
    assert "downloading at 0.5 m instead of 1 m" in run.log
    assert names(run.files) == ["merged_MNT.tif"]


# ─── Point clouds ─────────────────────────────────────────────────────────────


def test_download_point_clouds(run_algorithm):
    run = run_algorithm(make_aoi(BOTH_TILES), DATA_TYPE=LIDAR)
    assert run.ok, run.log
    assert names(run.files) == ["tile_east.copc.laz", "tile_west.copc.laz"]
    assert len(run.layers) == 2
    for layer in run.layers:
        assert isinstance(layer, QgsPointCloudLayer) and layer.isValid()
        assert layer.pointCount() == 500
        assert layer.crs().authid() == "EPSG:2154"
        assert isinstance(layer.renderer(), QgsPointCloudClassifiedRenderer)


def test_resolution_has_no_effect_on_point_clouds(run_algorithm):
    run = run_algorithm(make_aoi(WEST_ONLY), DATA_TYPE=LIDAR, RESOLUTION=TWO_METERS)
    assert run.ok, run.log
    assert "The resolution has no effect on LIDAR" in run.log
    assert names(run.files) == ["tile_west.copc.laz"]


@pytest.mark.skipif(QGIS_3, reason="no pdal:merge in the QGIS 3 Docker images")
def test_merge_point_clouds(run_algorithm):
    run = run_algorithm(make_aoi(BOTH_TILES), DATA_TYPE=LIDAR, MERGE_STRATEGY=MERGE_ALL)
    assert run.ok, run.log
    assert names(run.files) == ["merged_LIDAR.laz"], run.log
    assert point_count(run.files[0]) == 1000


@pytest.mark.skipif(not QGIS_3, reason="pdal:merge is available")
def test_merge_point_clouds_without_pdal_keeps_the_tiles(run_algorithm):
    run = run_algorithm(make_aoi(BOTH_TILES), DATA_TYPE=LIDAR, MERGE_STRATEGY=MERGE_ALL)
    assert run.ok, run.log
    assert "Merge failed, using individual files" in run.log
    assert names(run.files) == ["tile_east.copc.laz", "tile_west.copc.laz"]


# ─── AOI ──────────────────────────────────────────────────────────────────────


def test_aoi_is_reprojected(run_algorithm, ign_server):
    # Around (650500, 6860500) in Lambert-93
    aoi = make_aoi((2.325, 48.841, 2.327, 48.843), crs="EPSG:4326")
    run = run_algorithm(aoi, DATA_TYPE=MNT)
    assert run.ok, run.log
    assert ign_server.wfs_requests[0]["SRSNAME"] == "EPSG:2154"
    assert names(run.files) == ["tile_west.tif"]


def test_overseas_aoi_uses_its_own_crs(run_algorithm, ign_server):
    aoi = make_aoi((55.50, -21.12, 55.51, -21.11), crs="EPSG:4326")
    run = run_algorithm(aoi, DATA_TYPE=MNT)
    assert run.ok, run.log
    (request,) = ign_server.wfs_requests
    assert request["SRSNAME"] == "EPSG:2975"
    assert request["BBOX"].endswith("urn:ogc:def:crs:EPSG::2975")
    assert run.files == []


def test_tiles_shared_by_features_are_downloaded_once(run_algorithm, ign_server):
    run = run_algorithm(make_aoi(WEST_ONLY, BOTH_TILES), DATA_TYPE=MNT)
    assert run.ok, run.log
    assert len(ign_server.wfs_requests) == 2
    assert names(run.files) == ["tile_east.tif", "tile_west.tif"]


# ─── Errors ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "path, status, body, message",
    [
        ("/wfs", 500, b"", "HTTP Error during WFS request"),
        ("/wfs", 200, b"<html>maintenance</html>", "Error parsing WFS response"),
        ("/raster", 404, b"", "2/2 tiles could not be downloaded"),
        ("/raster", 200, b"<html>" + b" " * 2000, "2/2 tiles could not be downloaded"),
    ],
)
def test_server_errors_abort_the_run(
    run_algorithm, ign_server, path, status, body, message
):
    ign_server.errors[path] = (status, body)
    run = run_algorithm(make_aoi(BOTH_TILES), DATA_TYPE=MNT)
    assert not run.ok
    assert message in run.log
    assert run.files == []
