from datetime import datetime
from pathlib import Path

from qgis.core import Qgis, QgsMessageLog

from .config import PLUGIN_NAME

MAX_LOG_FILES = 10


class LidarLogger:
    """Log to the Processing feedback, the QGIS message log and a rotated file."""

    def __init__(self, feedback, log_to_file: bool = True):
        self.feedback = feedback
        self.log_file = None
        if log_to_file:
            log_dir = Path.home() / ".qgis" / "lidar_logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            self._rotate_logs(log_dir)
            self.log_file = (
                log_dir / f"lidar_download_{datetime.now():%Y%m%d_%H%M%S}.log"
            )

    def _rotate_logs(self, log_dir: Path):
        """Keep only the most recent log files (their names sort by date)."""
        for old_file in sorted(log_dir.glob("lidar_download_*.log"))[:-MAX_LOG_FILES]:
            try:
                old_file.unlink()
            except OSError as e:
                self.debug(f"Failed to delete old log file {old_file}: {e}")

    def debug(self, message: str):
        """QGIS message log and file only, not shown in the Processing feedback."""
        self._log("DEBUG", Qgis.MessageLevel.Info, message)

    def info(self, message: str):
        self.feedback.pushInfo(message)
        self._log("INFO", Qgis.MessageLevel.Info, message)

    def warning(self, message: str):
        self.feedback.pushWarning(message)
        self._log("WARNING", Qgis.MessageLevel.Warning, message)

    def error(self, message: str):
        self.feedback.reportError(message)
        self._log("ERROR", Qgis.MessageLevel.Critical, message)

    def _log(self, label: str, level, message: str):
        QgsMessageLog.logMessage(message, PLUGIN_NAME, level)
        if self.log_file:
            try:
                with open(self.log_file, "a", encoding="utf-8") as f:
                    f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} [{label}] {message}\n")
            except OSError as e:
                self.feedback.reportError(f"Failed to write to log file: {e}")
