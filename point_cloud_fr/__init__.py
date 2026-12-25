from pathlib import Path

from qgis.core import QgsApplication, QgsSettings
from qgis.gui import QgsGui
from qgis.PyQt.QtCore import QCoreApplication, QTranslator
from qgis.PyQt.QtWidgets import QMessageBox

from .utils.config import PLUGIN_NAME, get_plugin_version, has_python_widgets

WELCOME_SHOWN_KEY = f"plugins/{PLUGIN_NAME}/ever_installed"


class LidarPlugin:
    """Main plugin class."""

    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.widget_factory = None
        self.translator = QTranslator()

        locale = QgsSettings().value("locale/userLocale", "en")[0:2]
        qm_file = Path(__file__).parent / "i18n" / f"{PLUGIN_NAME}_{locale}.qm"
        if qm_file.exists():
            self.translator.load(str(qm_file))
            QCoreApplication.installTranslator(self.translator)

    def tr(self, string):
        return QCoreApplication.translate("LidarPlugin", string)

    def initGui(self):
        """Register the Processing provider."""
        from .lidar_provider import LidarProcessingProvider

        if not has_python_widgets():
            from .resolution_widget import ResolutionWidgetFactory

            self.widget_factory = ResolutionWidgetFactory()
            QgsGui.processingGuiRegistry().addParameterWidgetFactory(
                self.widget_factory
            )
        self.provider = LidarProcessingProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)
        self._show_welcome_message()

    def _show_welcome_message(self):
        """Tell where the tool is, on the first ever installation only."""
        settings = QgsSettings()
        if settings.value(WELCOME_SHOWN_KEY, False):
            return
        settings.setValue(WELCOME_SHOWN_KEY, True)
        QMessageBox.information(
            None,
            f"{PLUGIN_NAME} v{get_plugin_version()}",
            self.tr("Welcome to PointCloudFR!")
            + "\n\n"
            + self.tr(
                "You can find the tools in the Processing Toolbox "
                "under 'PointCloudFR'."
            ),
        )

    def unload(self):
        """Unregister the Processing provider."""
        if self.provider:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None
        if self.widget_factory:
            QgsGui.processingGuiRegistry().removeParameterWidgetFactory(
                self.widget_factory
            )
            self.widget_factory = None


def classFactory(iface):
    """Load PointCloudFR class."""
    return LidarPlugin(iface)
