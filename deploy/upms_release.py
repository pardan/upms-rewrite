#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import sysconfig
import tarfile
from collections.abc import Callable, Sequence
from pathlib import Path

ROOT = Path("/opt/upms")
SERVICES_TARGET = "upms.target"
KEEP_RELEASES = 3
PREVIOUS_FILE = "PREVIOUS"
VERSION_FILE = "VERSION"

Runner = Callable[[Sequence[str]], None]


class ReleaseError(Exception):
    pass


def run(arguments: Sequence[str]) -> None:
    subprocess.run(list(arguments), check=True, timeout=600, stdin=subprocess.DEVNULL)


def extract_safely(archive: tarfile.TarFile, target: Path) -> None:
    if hasattr(tarfile, "data_filter"):
        archive.extractall(target, filter="data")
        return
    root = target.resolve()
    for member in archive.getmembers():
        inside = (root / member.name).resolve().is_relative_to(root)
        if not inside or not (member.isfile() or member.isdir()):
            raise ReleaseError(f"unsafe archive member {member.name!r}")
    archive.extractall(target)


class Releases:
    def __init__(
        self,
        root: Path = ROOT,
        runner: Runner = run,
        python: str = sys.executable,
        offline: bool = False,
    ):
        self.root = root
        self.offline = offline
        self.releases = root / "releases"
        self.current = root / "current"
        self._run = runner
        self._python = python

    def current_version(self) -> str | None:
        return self.current.resolve().name if self.current.is_symlink() else None

    def versions(self) -> list[str]:
        if not self.releases.is_dir():
            return []
        return sorted(path.name for path in self.releases.iterdir() if path.is_dir())

    def install(self, artifact: Path) -> str:
        staging = self.releases / ".staging"
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        try:
            version = self._unpack(artifact, staging)
            target = self.releases / version
            if target.exists():
                raise ReleaseError(f"release {version} already installed")
            self._create_venv(staging, target)
            staging.rename(target)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        previous = self.current_version()
        if previous:
            (target / PREVIOUS_FILE).write_text(previous + "\n")
        if self.offline:
            self._point_current(version)
            self._prune()
            return version
        try:
            self._migrate(target)
        except subprocess.CalledProcessError as error:
            shutil.rmtree(target)
            raise ReleaseError(f"migration failed for {version}; release removed") from error
        self._activate(version, fallback=previous)
        self._prune()
        return version

    def rollback(self, version: str | None = None) -> str:
        current = self.current_version()
        if version is None:
            if current is None:
                raise ReleaseError("no current release")
            previous_file = self.releases / current / PREVIOUS_FILE
            if not previous_file.exists():
                raise ReleaseError(f"release {current} has no previous release")
            version = previous_file.read_text().strip()
        if not (self.releases / version).is_dir():
            raise ReleaseError(f"release {version} is not installed")
        if self.offline:
            self._point_current(version)
        else:
            self._activate(version, fallback=current)
        return version

    def _unpack(self, artifact: Path, staging: Path) -> str:
        with tarfile.open(artifact) as archive:
            extract_safely(archive, staging)
        version_file = staging / VERSION_FILE
        if not version_file.is_file():
            raise ReleaseError("artifact has no VERSION file")
        version = version_file.read_text().strip()
        if not version or "/" in version or version.startswith("."):
            raise ReleaseError(f"invalid version {version!r}")
        if not (staging / "site-packages").is_dir():
            raise ReleaseError("artifact has no site-packages")
        return version

    def _create_venv(self, staging: Path, release: Path) -> None:
        venv = staging / "venv"
        self._run([self._python, "-m", "venv", str(venv)])
        purelib = Path(
            sysconfig.get_path("purelib", vars={"base": str(venv), "platbase": str(venv)})
        )
        purelib.mkdir(parents=True, exist_ok=True)
        (purelib / "upms-release.pth").write_text(str(release / "site-packages") + "\n")

    def _migrate(self, release: Path) -> None:
        python = release / "venv" / "bin" / "python"
        self._run([str(python), "-m", "upms.db.init"])

    def _activate(self, version: str, fallback: str | None) -> None:
        self._point_current(version)
        try:
            self._run(["systemctl", "daemon-reload"])
            self._run(["systemctl", "restart", SERVICES_TARGET])
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            if fallback is None:
                raise ReleaseError(f"restart failed on {version}: {error}") from error
            self._point_current(fallback)
            self._run(["systemctl", "restart", SERVICES_TARGET])
            raise ReleaseError(f"restart failed on {version}, back on {fallback}") from error

    def _point_current(self, version: str) -> None:
        link = self.root / "current.new"
        link.unlink(missing_ok=True)
        link.symlink_to(Path("releases") / version)
        os.replace(link, self.current)

    def _prune(self) -> None:
        current = self.current_version()
        keep = {current}
        if current:
            previous_file = self.releases / current / PREVIOUS_FILE
            if previous_file.exists():
                keep.add(previous_file.read_text().strip())
        installed = sorted(
            (path for path in self.releases.iterdir() if path.is_dir() and path.name != ".staging"),
            key=lambda path: path.stat().st_mtime,
        )
        removable = [path for path in installed if path.name not in keep]
        for path in removable[: max(0, len(installed) - KEEP_RELEASES)]:
            shutil.rmtree(path)


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="upms-release")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--offline", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    install = commands.add_parser("install")
    install.add_argument("artifact", type=Path)
    rollback = commands.add_parser("rollback")
    rollback.add_argument("version", nargs="?")
    commands.add_parser("status")
    args = parser.parse_args(argv)

    releases = Releases(args.root, offline=args.offline)
    if args.command == "install":
        print(f"installed {releases.install(args.artifact)}")
    elif args.command == "rollback":
        print(f"active {releases.rollback(args.version)}")
    else:
        current = releases.current_version()
        for version in releases.versions():
            print(("* " if version == current else "  ") + version)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ReleaseError, subprocess.CalledProcessError) as error:
        sys.exit(f"upms-release: {error}")
