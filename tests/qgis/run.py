"""Run the integration tests in real QGIS versions, one Docker container each.

python tests/qgis/run.py             # every version
python tests/qgis/run.py 3.34 4.4    # only these ones
"""

import argparse
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

VERSIONS = ["3.34", "3.40", "3.44", "4.2", "4.4"]
HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
TIMEOUT = 600  # seconds, for the tests of one version


def call(command: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        **kwargs,
    )


def get_image(version: str) -> str:
    """Return the image to run, built first for QGIS 4 (see the Dockerfile)."""
    if version.startswith("3."):
        return f"qgis/qgis:{version}"
    image = f"pointcloudfr-tests:{version}"
    build = ["docker", "build", "-t", image, "--build-arg", f"QGIS_VERSION={version}"]
    result = call([*build, str(HERE)])
    if result.returncode != 0:
        raise RuntimeError(f"Cannot build {image}:\n{result.stdout}")
    return image


def summarize(output: str) -> str:
    """Return the line that sums up the output: the one of pytest, or the last."""
    lines = output.strip().splitlines() or [""]
    totals = [
        line.strip("= ") for line in lines if " passed" in line and " in " in line
    ]
    if totals and "QGIS crashed" not in lines[-1]:
        return totals[-1]
    return lines[-1]


def run_tests(version: str) -> tuple[bool, str]:
    """Return whether the tests passed, and their output."""
    name = f"pointcloudfr-tests-{version}-{time.time_ns()}"
    try:
        image = get_image(version)
        # No network: the tests bring their own WFS server and tiles
        result = call(
            ["docker", "run", "--rm", "--name", name, "--network", "none"]
            + ["--mount", f"type=bind,source={REPO},target=/src,readonly"]
            + ["-e", "QT_QPA_PLATFORM=offscreen", "-e", "PYTHONDONTWRITEBYTECODE=1"]
            + ["-e", "PYTHONPATH=/usr/share/qgis/python:/usr/share/qgis/python/plugins"]
            + ["-w", "/tmp", image, "python3", "-m", "pytest", "/src/tests/qgis"]
            # Keep the mocks of tests/conftest.py out
            + ["--confcutdir=/src/tests/qgis", "-p", "no:cacheprovider", "-v", "-rs"],
            timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired as e:
        call(["docker", "rm", "-f", name])
        output = e.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        return False, f"{output}\nStopped after {TIMEOUT} seconds"
    except (OSError, RuntimeError) as e:
        return False, str(e)
    output = result.stdout
    if result.returncode > 128:
        output += f"\nQGIS crashed (signal {result.returncode - 128})"
    return result.returncode == 0, output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("versions", nargs="*", metavar="version", default=VERSIONS)
    versions = parser.parse_args().versions
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    results = {}
    with ThreadPoolExecutor() as executor:
        futures = {executor.submit(run_tests, version): version for version in versions}
        for future in as_completed(futures):
            version = futures[future]
            passed, output = future.result()
            results[version] = passed, summarize(output)
            print(f"\n===== QGIS {version} =====\n{output}", flush=True)

    print("\n===== Summary =====")
    for version in versions:
        passed, summary = results[version]
        print(f"QGIS {version:5} {'OK  ' if passed else 'FAIL'} {summary}")
    return 0 if all(passed for passed, _ in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
