"""Build the portable Apple Silicon binary and secret-free distribution ZIP."""

from __future__ import annotations

import argparse
from pathlib import Path
import platform
import shutil
import subprocess
import sys


PRODUCT_NAME = "Gemini-Web-API-macOS-arm64"
BINARY_NAME = "GeminiWebAPIServer"


def build(project_root: Path) -> Path:
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError("This distribution must be built on Apple Silicon macOS")

    dist_root = project_root / "dist"
    work_root = project_root / "build" / "pyinstaller-macos-arm64"
    spec_root = project_root / "build" / "pyinstaller-spec"
    package_root = dist_root / PRODUCT_NAME
    binary_path = dist_root / BINARY_NAME

    shutil.rmtree(package_root, ignore_errors=True)
    binary_path.unlink(missing_ok=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--onefile",
            "--console",
            "--name",
            BINARY_NAME,
            "--distpath",
            str(dist_root),
            "--workpath",
            str(work_root),
            "--specpath",
            str(spec_root),
            "--paths",
            str(project_root / "src"),
            "--collect-all",
            "curl_cffi",
            "--add-data",
            f"{project_root / 'src' / 'gemini_webapi' / 'diagnostic_app'}:gemini_webapi/diagnostic_app",
            str(project_root / "src" / "gemini_webapi" / "packaged_server.py"),
        ],
        cwd=project_root,
        check=True,
    )

    package_root.mkdir(parents=True)
    packaged_binary = package_root / BINARY_NAME
    shutil.move(binary_path, packaged_binary)
    packaged_binary.chmod(0o755)

    source_extension = project_root / "chrome-extension"
    packaged_extension = package_root / "chrome-extension"
    shutil.copytree(
        source_extension,
        packaged_extension,
        ignore=shutil.ignore_patterns("config.js"),
    )
    shutil.copy2(
        source_extension / "config.example.js",
        packaged_extension / "config.js",
    )
    subprocess.run(
        ["codesign", "--force", "--deep", "--sign", "-", str(packaged_binary)],
        check=True,
    )

    archive = shutil.make_archive(
        str(dist_root / PRODUCT_NAME),
        "zip",
        root_dir=dist_root,
        base_dir=PRODUCT_NAME,
    )
    return Path(archive)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )
    args = parser.parse_args()
    archive = build(args.project_root.resolve())
    print(archive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
