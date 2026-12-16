from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tarfile
from collections.abc import Sequence
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
TARGET_PLATFORM = "aarch64-manylinux2014"
TARGET_PYTHON = "3.11"


def run(arguments: Sequence[str]) -> None:
    subprocess.run(list(arguments), check=True, cwd=PROJECT)


def normalized(info: tarfile.TarInfo) -> tarfile.TarInfo:
    executable = (
        info.isdir() or info.name.endswith(".sh") or info.name.startswith("site-packages/bin/")
    )
    info.mode = 0o755 if executable else 0o644
    info.uid = info.gid = 0
    info.uname = info.gname = "root"
    return info


def git_version() -> str:
    result = subprocess.run(
        ["git", "describe", "--tags", "--always", "--dirty"],
        check=True,
        capture_output=True,
        text=True,
        cwd=PROJECT,
    )
    return result.stdout.strip()


def build(version: str, out_dir: Path, platform: str, python: str) -> Path:
    work = out_dir / f"upms-{version}"
    shutil.rmtree(work, ignore_errors=True)
    dist = out_dir / "dist"
    shutil.rmtree(dist, ignore_errors=True)
    requirements = out_dir / "requirements.txt"

    run(
        [
            "uv",
            "export",
            "--frozen",
            "--no-dev",
            "--no-hashes",
            "--no-emit-project",
            "-o",
            str(requirements),
        ]
    )
    run(["uv", "build", "--wheel", "-o", str(dist)])
    wheels = sorted(dist.glob("upms-*.whl"))
    run(
        [
            "uv",
            "pip",
            "install",
            "--target",
            str(work / "site-packages"),
            "--python-platform",
            platform,
            "--python-version",
            python,
            "-r",
            str(requirements),
            str(wheels[-1]),
        ]
    )

    shutil.copytree(
        PROJECT / "deploy", work / "deploy", ignore=shutil.ignore_patterns("dev", "__pycache__")
    )
    (work / "VERSION").write_text(version + "\n")

    artifact = out_dir / f"upms-{version}.tar.gz"
    with tarfile.open(artifact, "w:gz") as archive:
        for path in sorted(work.rglob("*")):
            arcname = path.relative_to(work).as_posix()
            archive.add(path, arcname=arcname, recursive=False, filter=normalized)
    shutil.rmtree(work)
    return artifact


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="build_release")
    parser.add_argument("--version")
    parser.add_argument("--out-dir", type=Path, default=PROJECT / "dist")
    parser.add_argument("--platform", default=TARGET_PLATFORM)
    parser.add_argument("--python", default=TARGET_PYTHON)
    args = parser.parse_args(argv)
    version = args.version or git_version()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    print(build(version, args.out_dir, args.platform, args.python))


if __name__ == "__main__":
    main(sys.argv[1:])
