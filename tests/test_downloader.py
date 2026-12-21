"""Tests for downloader module."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import pytest

TIFF = b"II*\x00" + b"\x00" * 2048
LAZ = b"LASF" + b"\x00" * 2048
ERROR_PAGE = b"<ServiceExceptionReport>" + b" " * 2048


class TestSanitizeFilename:
    """Test filename sanitization for Windows compatibility."""

    def test_normal_filename(self, mock_logger, mock_feedback):
        from point_cloud_fr.core.downloader import Downloader

        d = Downloader(mock_logger, mock_feedback)
        assert d._sanitize_filename("tile_0001.tif") == "tile_0001.tif"

    def test_special_characters(self, mock_logger, mock_feedback):
        from point_cloud_fr.core.downloader import Downloader

        d = Downloader(mock_logger, mock_feedback)
        result = d._sanitize_filename('tile<>:"/\\|?*.tif')
        assert "<" not in result
        assert ">" not in result
        assert ":" not in result
        assert '"' not in result
        assert "\\" not in result
        assert "|" not in result
        assert "?" not in result
        assert "*" not in result

    def test_long_filename_truncation(self, mock_logger, mock_feedback):
        from point_cloud_fr.core.downloader import Downloader

        d = Downloader(mock_logger, mock_feedback)
        long_name = "a" * 300 + ".tif"
        result = d._sanitize_filename(long_name)
        assert len(result) <= 204  # 200 + len(".tif")
        assert result.endswith(".tif")

    def test_ampersand_replaced(self, mock_logger, mock_feedback):
        from point_cloud_fr.core.downloader import Downloader

        d = Downloader(mock_logger, mock_feedback)
        result = d._sanitize_filename("file&name.tif")
        assert "&" not in result


class TestFileIntegrityValidation:
    """Test file integrity checks."""

    def test_nonexistent_file(self, mock_logger, mock_feedback):
        from point_cloud_fr.core.downloader import Downloader

        d = Downloader(mock_logger, mock_feedback)
        result = d._validate_file_integrity(Path("/nonexistent/file.tif"))
        assert result is False

    def test_too_small_file(self, mock_logger, mock_feedback, tmp_path):
        from point_cloud_fr.core.downloader import Downloader

        d = Downloader(mock_logger, mock_feedback)
        small_file = tmp_path / "small.tif"
        small_file.write_bytes(b"tiny")
        result = d._validate_file_integrity(small_file, expected_min_size=1024)
        assert result is False

    def test_valid_file(self, mock_logger, mock_feedback, tmp_path):
        from point_cloud_fr.core.downloader import Downloader

        d = Downloader(mock_logger, mock_feedback)
        valid_file = tmp_path / "valid.tif"
        valid_file.write_bytes(TIFF)
        result = d._validate_file_integrity(valid_file, expected_min_size=1024)
        assert result is True


class TestDiskSpaceCheck:
    """Test disk space verification."""

    def test_sufficient_space(self, mock_logger, mock_feedback, tmp_path):
        from point_cloud_fr.core.downloader import Downloader

        d = Downloader(mock_logger, mock_feedback)
        # tmp_path should always have enough space for this small requirement
        assert d.check_disk_space(tmp_path, 1) is True

    @patch("point_cloud_fr.core.downloader.shutil.disk_usage")
    def test_insufficient_space(self, mock_usage, mock_logger, mock_feedback, tmp_path):
        from point_cloud_fr.core.downloader import Downloader

        mock_usage.return_value = (1000000, 900000, 50000)  # ~50KB free
        d = Downloader(mock_logger, mock_feedback)
        assert d.check_disk_space(tmp_path, 1024) is False


class TestDownloadProgressTracker:
    """Test the progress tracking mechanism."""

    def test_initial_state(self, mock_feedback):
        from point_cloud_fr.core.downloader import DownloadProgressTracker

        tracker = DownloadProgressTracker(mock_feedback)
        tracker.set_total_files(10)
        assert tracker.total_files == 10
        assert tracker.completed_files == 0

    def test_file_completion(self, mock_feedback):
        from point_cloud_fr.core.downloader import DownloadProgressTracker

        tracker = DownloadProgressTracker(mock_feedback)
        tracker.set_total_files(2)
        tracker.mark_file_completed("file1")
        assert tracker.completed_files == 1

    def test_file_progress_tracking(self, mock_feedback):
        from point_cloud_fr.core.downloader import DownloadProgressTracker

        tracker = DownloadProgressTracker(mock_feedback)
        tracker.set_total_files(1)
        tracker.update_file_progress("file1", 50, 100)
        assert "file1" in tracker.file_progresses
        assert tracker.file_progresses["file1"] == 0.5


class TestTempFileCleanup:
    """Test temporary file management."""

    def test_cleanup_removes_files(self, mock_logger, mock_feedback, tmp_path):
        from point_cloud_fr.core.downloader import Downloader

        d = Downloader(mock_logger, mock_feedback)
        temp_file = tmp_path / "temp_test"
        temp_file.write_bytes(b"test")
        d._temp_files.add(temp_file)

        d.cleanup_temp_files()
        assert not temp_file.exists()
        assert temp_file not in d._temp_files

    def test_cleanup_handles_missing_files(self, mock_logger, mock_feedback):
        from point_cloud_fr.core.downloader import Downloader

        d = Downloader(mock_logger, mock_feedback)
        d._temp_files.add(Path("/nonexistent/temp_file"))

        # Should not raise
        d.cleanup_temp_files()


@pytest.fixture
def tile_server(monkeypatch):
    """Local HTTP server; tests set `.status` and `.body` to choose the response."""
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(self.server.status)
            self.send_header("Content-Length", str(len(self.server.body)))
            self.end_headers()
            self.wfile.write(self.server.body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.status, server.body = 200, TIFF
    server.url = f"http://127.0.0.1:{server.server_port}/wms-r"
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()
    yield server
    server.shutdown()
    thread.join()
    server.server_close()


class TestDownloadFile:
    """Test download_file against a real local HTTP server."""

    @staticmethod
    def _download(server, logger, feedback, folder, name="tile.tif", force=False):
        from point_cloud_fr.core.downloader import Downloader

        return Downloader(logger, feedback).download_file(
            server.url, str(folder), None, force, name
        )

    @pytest.mark.parametrize("name, body", [("t.tif", TIFF), ("t.copc.laz", LAZ)])
    def test_downloads_tile(
        self, tile_server, mock_logger, mock_feedback, tmp_path, name, body
    ):
        tile_server.body = body
        result = self._download(tile_server, mock_logger, mock_feedback, tmp_path, name)
        assert result == (True, str(tmp_path / name))
        assert [f.name for f in tmp_path.iterdir()] == [name]
        assert (tmp_path / name).read_bytes() == body

    def test_failed_forced_download_keeps_existing_file(
        self, tile_server, mock_logger, mock_feedback, tmp_path
    ):
        existing = tmp_path / "tile.tif"
        existing.write_bytes(TIFF)
        tile_server.status = 404
        result = self._download(
            tile_server, mock_logger, mock_feedback, tmp_path, force=True
        )
        assert result == (False, "")
        assert existing.exists()

    def test_forced_download_replaces_existing_file(
        self, tile_server, mock_logger, mock_feedback, tmp_path
    ):
        existing = tmp_path / "tile.tif"
        existing.write_bytes(TIFF)
        tile_server.body = TIFF + b"new"
        result = self._download(
            tile_server, mock_logger, mock_feedback, tmp_path, force=True
        )
        assert result == (True, str(existing))
        assert existing.read_bytes() == TIFF + b"new"

    @pytest.mark.parametrize("name", ["tile.tif", "tile.copc.laz"])
    def test_rejects_error_page_sent_with_status_200(
        self, tile_server, mock_logger, mock_feedback, tmp_path, name
    ):
        tile_server.body = ERROR_PAGE
        result = self._download(tile_server, mock_logger, mock_feedback, tmp_path, name)
        assert result == (False, "")
        assert list(tmp_path.iterdir()) == []

    def test_replaces_cached_error_page(
        self, tile_server, mock_logger, mock_feedback, tmp_path
    ):
        cached = tmp_path / "tile.tif"
        cached.write_bytes(ERROR_PAGE)
        result = self._download(tile_server, mock_logger, mock_feedback, tmp_path)
        assert result == (True, str(cached))
        assert cached.read_bytes() == TIFF
