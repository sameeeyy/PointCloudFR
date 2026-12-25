"""Tests for downloader module."""

import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

TIFF = b"II*\x00" + b"\x00" * 2048
LAZ = b"LASF" + b"\x00" * 2048
ERROR_PAGE = b"<ServiceExceptionReport>" + b" " * 2048


class TestSanitizeFilename:
    """Test filename sanitization for Windows compatibility."""

    @pytest.mark.parametrize(
        "name, expected",
        [
            ("tile_0001.copc.laz", "tile_0001.copc.laz"),
            ('a<>:"/\\|?*&\n.tif', "a___________.tif"),
            ("a" * 300 + ".tif", "a" * 196 + ".tif"),
        ],
    )
    def test_sanitize(self, name, expected):
        from point_cloud_fr.core.downloader import sanitize_filename

        assert sanitize_filename(name) == expected


@pytest.mark.parametrize("free_mb, expected", [(2000, True), (500, False)])
def test_disk_space(mock_logger, tmp_path, free_mb, expected):
    from point_cloud_fr.core import downloader

    with patch.object(downloader.shutil, "disk_usage") as disk_usage:
        disk_usage.return_value.free = free_mb * 1024 * 1024
        assert downloader.has_enough_disk_space(tmp_path, 1024, mock_logger) is expected


def test_unreadable_disk_space_does_not_abort(mock_logger, mock_feedback, tmp_path):
    from point_cloud_fr.core import downloader

    with patch.object(downloader.shutil, "disk_usage", side_effect=OSError("no")):
        assert downloader.has_enough_disk_space(tmp_path, 1024, mock_logger) is True
    mock_feedback.pushWarning.assert_called_once()


def test_progress_counts_completed_and_partial_files(mock_feedback):
    from point_cloud_fr.core.downloader import DownloadProgressTracker

    tracker = DownloadProgressTracker(mock_feedback, 2)
    tracker.update_file_progress("a", 50, 100)
    tracker.mark_file_completed("a")
    tracker.update_file_progress("b", 50, 100)
    tracker.update_file_progress("b", 10, 0)  # unknown size: ignored
    tracker.mark_file_completed("b")
    values = [call.args[0] for call in mock_feedback.setProgress.call_args_list]
    assert values == [25, 50, 75, 100]


@pytest.fixture
def tile_server(monkeypatch):
    """Local HTTP server; tests set `.status` and `.body` to choose the response."""
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.requests += 1
            self.send_response(self.server.status)
            self.send_header("Content-Length", str(len(self.server.body)))
            self.end_headers()
            self.wfile.write(self.server.body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.status, server.body, server.requests = 200, TIFF, 0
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
            server.url, folder, name, MagicMock(), force
        )

    @pytest.mark.parametrize("name, body", [("t.tif", TIFF), ("t.copc.laz", LAZ)])
    def test_downloads_tile(
        self, tile_server, mock_logger, mock_feedback, tmp_path, name, body
    ):
        tile_server.body = body
        result = self._download(tile_server, mock_logger, mock_feedback, tmp_path, name)
        assert result == str(tmp_path / name)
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
        assert result == ""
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
        assert result == str(existing)
        assert existing.read_bytes() == TIFF + b"new"

    def _assert_locked_file_is_kept(self, server, logger, feedback, folder):
        existing = folder / "tile.tif"
        assert self._download(server, logger, feedback, folder, force=True) == ""
        assert server.requests == 0  # no point in downloading what cannot be saved
        assert existing.read_bytes() == TIFF
        assert "layer" in feedback.reportError.call_args.args[0]

    def test_file_in_use_is_reported_before_downloading(
        self, tile_server, mock_logger, mock_feedback, tmp_path
    ):
        (tmp_path / "tile.tif").write_bytes(TIFF)
        with patch.object(Path, "replace", side_effect=PermissionError("in use")):
            self._assert_locked_file_is_kept(
                tile_server, mock_logger, mock_feedback, tmp_path
            )

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows file locking")
    def test_open_file_is_reported_before_downloading(
        self, tile_server, mock_logger, mock_feedback, tmp_path
    ):
        (tmp_path / "tile.tif").write_bytes(TIFF)
        with open(tmp_path / "tile.tif", "rb"):
            self._assert_locked_file_is_kept(
                tile_server, mock_logger, mock_feedback, tmp_path
            )

    def test_briefly_locked_file_is_replaced(
        self, tile_server, mock_logger, mock_feedback, tmp_path
    ):
        existing = tmp_path / "tile.tif"
        existing.write_bytes(TIFF)
        tile_server.body = TIFF + b"new"
        replace, failures = Path.replace, [PermissionError("antivirus")]

        def flaky_replace(path, target):
            if path != existing and failures:
                raise failures.pop()
            return replace(path, target)

        with patch.object(Path, "replace", flaky_replace):
            result = self._download(
                tile_server, mock_logger, mock_feedback, tmp_path, force=True
            )
        assert result == str(existing)
        assert existing.read_bytes() == TIFF + b"new"

    @pytest.mark.parametrize("name", ["tile.tif", "tile.copc.laz"])
    def test_rejects_error_page_sent_with_status_200(
        self, tile_server, mock_logger, mock_feedback, tmp_path, name
    ):
        tile_server.body = ERROR_PAGE
        result = self._download(tile_server, mock_logger, mock_feedback, tmp_path, name)
        assert result == ""
        assert list(tmp_path.iterdir()) == []

    def test_replaces_cached_error_page(
        self, tile_server, mock_logger, mock_feedback, tmp_path
    ):
        cached = tmp_path / "tile.tif"
        cached.write_bytes(ERROR_PAGE)
        result = self._download(tile_server, mock_logger, mock_feedback, tmp_path)
        assert result == str(cached)
        assert cached.read_bytes() == TIFF

    def test_too_small_file_is_rejected(
        self, tile_server, mock_logger, mock_feedback, tmp_path
    ):
        tile_server.body = TIFF[:100]
        assert self._download(tile_server, mock_logger, mock_feedback, tmp_path) == ""
        assert list(tmp_path.iterdir()) == []

    def test_valid_cached_file_is_not_downloaded_again(
        self, tile_server, mock_logger, mock_feedback, tmp_path
    ):
        cached = tmp_path / "tile.tif"
        cached.write_bytes(TIFF)
        tile_server.status = 404
        result = self._download(tile_server, mock_logger, mock_feedback, tmp_path)
        assert result == str(cached)

    def test_cancellation_leaves_no_file(
        self, tile_server, mock_logger, mock_feedback, tmp_path
    ):
        mock_feedback.isCanceled.side_effect = [False, True]
        assert self._download(tile_server, mock_logger, mock_feedback, tmp_path) == ""
        assert list(tmp_path.iterdir()) == []

    def test_missing_extension_is_added(
        self, tile_server, mock_logger, mock_feedback, tmp_path
    ):
        result = self._download(
            tile_server, mock_logger, mock_feedback, tmp_path, name="tile_1"
        )
        assert result == str(tmp_path / "tile_1.tif")
