import re
import shutil
import threading
import time
import uuid
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter, Retry

# First bytes of valid files: a server error page can be sent with status 200
_TIFF_MAGIC = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
_LAS_MAGIC = (b"LASF",)
FILE_MAGIC = {
    ".tif": _TIFF_MAGIC,
    ".tiff": _TIFF_MAGIC,
    ".laz": _LAS_MAGIC,
    ".las": _LAS_MAGIC,
}


class DownloadProgressTracker:
    """Thread-safe progress bar counting completed files and partial downloads."""

    def __init__(self, feedback, total_files: int):
        self.feedback = feedback
        self.total_files = total_files
        self.completed_files = 0
        self.file_progresses = {}
        self._lock = threading.Lock()

    def update_file_progress(
        self, file_id: str, downloaded_bytes: int, total_bytes: int
    ):
        """Update the progress of a file being downloaded."""
        if total_bytes <= 0:  # size not sent by the server
            return
        with self._lock:
            self.file_progresses[file_id] = min(downloaded_bytes / total_bytes, 1.0)
            self._update_progress()

    def mark_file_completed(self, file_id: str):
        """Count a file as done, whether its download succeeded or not."""
        with self._lock:
            self.file_progresses.pop(file_id, None)
            self.completed_files += 1
            self._update_progress()

    def _update_progress(self):
        done = self.completed_files + sum(self.file_progresses.values())
        self.feedback.setProgress(int(min(done / self.total_files * 100, 100)))


def has_enough_disk_space(directory: Path, required_mb: int, logger) -> bool:
    try:
        available_mb = shutil.disk_usage(directory).free / (1024 * 1024)
    except OSError as e:  # some network drives do not report it
        logger.warning(f"Could not check disk space: {e}")
        return True
    if available_mb < required_mb:
        logger.error(
            f"Insufficient disk space. Required: {required_mb}MB, "
            f"Available: {available_mb:.1f}MB"
        )
        return False
    return True


def sanitize_filename(filename: str) -> str:
    """Make a filename valid on Windows, and at most 200 characters long."""
    path = Path(re.sub(r'[<>:"/\\|?*&\x00-\x1f]', "_", filename))
    return path.stem[: 200 - len(path.suffix)] + path.suffix


def replace_file(source: Path, target: Path):
    """Move source over target, waiting for a brief lock (antivirus) to end."""
    for attempt in range(3):
        try:
            source.replace(target)
            return
        except PermissionError as e:
            if attempt == 2:
                raise PermissionError(
                    f"cannot replace {target}: {e}. "
                    f"If it is open in QGIS, remove its layer from the project."
                ) from e
            time.sleep(0.1)


class Downloader:
    """Download files with progress tracking, cancellation and content checks."""

    def __init__(self, logger, feedback, proxies: dict = None, verify_ssl: bool = True):
        self.logger = logger
        self.feedback = feedback
        self.proxies = proxies
        self.verify_ssl = verify_ssl

    def _is_valid_file(self, file_path: Path, min_size: int = 1024) -> bool:
        """Check the size and the first bytes of a downloaded file."""
        file_size = file_path.stat().st_size
        if file_size < min_size:
            self.logger.error(f"File too small ({file_size} bytes): {file_path}")
            return False

        magic = FILE_MAGIC.get(file_path.suffix.lower())
        if magic:
            with open(file_path, "rb") as f:
                if not f.read(4).startswith(magic):
                    self.logger.error(f"Unexpected file content: {file_path}")
                    return False
        return True

    def download_file(
        self,
        url: str,
        output_folder: Path,
        tile_name: str,
        progress_tracker: DownloadProgressTracker,
        force_download: bool = False,
    ) -> str:
        """Download a tile and return its path, or "" if it failed or was canceled."""
        filename = sanitize_filename(tile_name)
        if not filename.lower().endswith((".tif", ".tiff", ".laz", ".las", ".asc")):
            is_las = url.split("?")[0].lower().endswith((".laz", ".las"))
            filename += ".laz" if is_las else ".tif"
        output_file = output_folder / filename
        # Same suffix as the final file, which tells which content to expect
        temp_file = output_folder / f"download_{uuid.uuid4().hex}{output_file.suffix}"

        try:
            if self.feedback.isCanceled():
                return ""

            if output_file.exists() and not force_download:
                if self._is_valid_file(output_file):
                    self.logger.info(f"Using existing valid file: {output_file}")
                    return str(output_file)

            if output_file.exists():
                # Windows refuses to rename a file in use, even to its own name:
                # find out before downloading
                replace_file(output_file, output_file)

            if not self._fetch(url, temp_file, progress_tracker):
                return ""
            if not self._is_valid_file(temp_file):
                return ""

            # An existing file is only replaced once its new version is complete
            replace_file(temp_file, output_file)
            self.logger.debug(f"Successfully downloaded: {output_file}")
            return str(output_file)
        except Exception as e:
            self.logger.error(f"Error downloading {url}: {e}")
            return ""
        finally:
            try:
                temp_file.unlink(missing_ok=True)
            except OSError as e:
                self.logger.warning(f"Failed to delete {temp_file}: {e}")

    def _fetch(self, url: str, path: Path, progress_tracker) -> bool:
        """Write the content of the URL to a file. False if canceled."""
        retry = Retry(total=3, status_forcelist=[429, 500, 502, 503, 504])
        with requests.Session() as session:
            session.mount("http://", HTTPAdapter(max_retries=retry))
            session.mount("https://", HTTPAdapter(max_retries=retry))
            with session.get(
                url,
                stream=True,
                timeout=(10, 30),
                verify=self.verify_ssl,
                proxies=self.proxies,
            ) as response, open(path, "wb") as f:
                response.raise_for_status()
                total_bytes = int(response.headers.get("content-length", 0))
                downloaded_bytes = 0
                for data in response.iter_content(chunk_size=8192):
                    if self.feedback.isCanceled():
                        return False
                    f.write(data)
                    downloaded_bytes += len(data)
                    progress_tracker.update_file_progress(
                        url, downloaded_bytes, total_bytes
                    )
        return True
