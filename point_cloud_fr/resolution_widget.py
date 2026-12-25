"""Resolution list of the QGIS dialog, which follows the selected data type.

Imported from initGui only: it needs qgis.gui.
"""

from qgis.gui import (
    QgsAbstractProcessingParameterWidgetWrapper,
    QgsGui,
    QgsProcessingGui,
    QgsProcessingParameterWidgetFactoryInterface,
)
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtWidgets import QComboBox

from .utils.config import POINT_CLOUD, RESOLUTION_WIDGET_TYPE


class ResolutionWidgetWrapper(QgsAbstractProcessingParameterWidgetWrapper):
    """List of the raster resolutions, or a single disabled choice for LIDAR."""

    def __init__(self, parameter, widget_type):
        super().__init__(parameter, widget_type)
        self.data_type = None  # wrapper of the data type, in the same dialog
        self.is_point_cloud = False
        self.raster_index = 0  # kept while LIDAR is selected

    def tr(self, string):
        return QCoreApplication.translate("Processing", string)

    def createWidget(self):
        combobox = QComboBox()
        combobox.setObjectName("resolution")
        self._fill(combobox)
        combobox.currentIndexChanged.connect(self._on_index_changed)
        # Not kept in an attribute: it would become invalid in QGIS 3.34 and 3.40,
        # which make another Python object for the same widget. See wrappedWidget().
        return combobox

    def _fill(self, combobox):
        """Show the choices of the current data type."""
        combobox.blockSignals(True)
        combobox.clear()
        if self.is_point_cloud:
            combobox.addItem(self.tr("Full point cloud (single version)"))
        else:
            combobox.addItems(self.parameterDefinition().options())
            combobox.setCurrentIndex(self.raster_index)
        combobox.setEnabled(not self.is_point_cloud)
        combobox.blockSignals(False)

    def _on_index_changed(self, index):
        self.raster_index = index
        self.widgetValueHasChanged.emit(self)

    def postInitialize(self, wrappers):
        super().postInitialize(wrappers)
        for wrapper in wrappers:
            if wrapper.parameterDefinition().name() == "DATA_TYPE":
                self.data_type = wrapper
                wrapper.widgetValueHasChanged.connect(self._on_data_type_changed)
                self._on_data_type_changed()

    def _on_data_type_changed(self, *args):
        is_point_cloud = self.data_type.parameterValue() == POINT_CLOUD
        if is_point_cloud != self.is_point_cloud:
            self.is_point_cloud = is_point_cloud
            self._fill(self.wrappedWidget())
            self.widgetValueHasChanged.emit(self)

    def widgetValue(self):
        return 0 if self.is_point_cloud else self.raster_index

    def setWidgetValue(self, value, context):
        try:
            index = int(value)
        except (TypeError, ValueError):
            return
        if 0 <= index < len(self.parameterDefinition().options()):
            self.raster_index = index
            self._fill(self.wrappedWidget())
            self.widgetValueHasChanged.emit(self)


class PythonResolutionWidget:
    """Makes the widget up to QGIS 4.2, which calls this class with the parameter."""

    def __new__(cls, parameter, dialog, row=0, col=0, **kwargs):
        dialog_class = type(dialog).__name__
        if dialog_class == "ModelerParametersDialog":
            # The model designer has its own widgets: use the one of any list
            return QgsGui.processingGuiRegistry().createModelerParameterWidget(
                dialog.model, dialog.childId, parameter, dialog.context
            )
        widget_type = QgsProcessingGui.WidgetType.Standard
        if dialog_class == "BatchAlgorithmDialog":
            widget_type = QgsProcessingGui.WidgetType.Batch
        wrapper = ResolutionWidgetWrapper(parameter, widget_type)
        wrapper.setDialog(dialog)
        return wrapper


class ResolutionWidgetFactory(QgsProcessingParameterWidgetFactoryInterface):
    """Makes the widget from QGIS 4.4 on, which selects it by its type."""

    def parameterType(self):
        return RESOLUTION_WIDGET_TYPE

    def createWidgetWrapper(self, parameter, widget_type):
        return ResolutionWidgetWrapper(parameter, widget_type)

    # Model designer: same sources as for any list
    def compatibleParameterTypes(self, parameter=None):
        return ["enum", "string", "number"]

    def compatibleOutputTypes(self, parameter=None):
        return ["outputString", "outputNumber"]
