import importlib.util
import io
import subprocess
import sys
import tarfile
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="atomic symlink switch needs Linux")

SCRIPT = Path(__file__).parents[1] / "deploy" / "upms_release.py"


def load_release_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("upms_release", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = load_release_module()


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.fail_on: set[str] = set()

    def __call__(self, arguments: Sequence[str]) -> None:
        call = list(arguments)
        self.calls.append(call)
        if " ".join(call[-3:]) in self.fail_on or call[-1] in self.fail_on:
            raise subprocess.CalledProcessError(1, call)

    def restarts(self) -> int:
        return sum(1 for call in self.calls if call[:2] == ["systemctl", "restart"])


def artifact(tmp_path: Path, version: str, extra: dict[str, str] | None = None) -> Path:
    path = tmp_path / f"upms-{version}.tar.gz"
    files = {"VERSION": version + "\n", "site-packages/upms/__init__.py": "", **(extra or {})}
    with tarfile.open(path, "w:gz") as archive:
        for name, content in files.items():
            data = content.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return path


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture
def releases(tmp_path: Path, runner: FakeRunner) -> Any:
    return release.Releases(tmp_path / "opt", runner, python="python3")


def test_install_activates_and_records_previous(
    tmp_path: Path,
    releases: Any,
    runner: FakeRunner,
) -> None:
    releases.install(artifact(tmp_path, "0.1.0"))
    releases.install(artifact(tmp_path, "0.2.0"))

    assert releases.current_version() == "0.2.0"
    assert (releases.releases / "0.2.0" / "PREVIOUS").read_text() == "0.1.0\n"
    (pth,) = (releases.releases / "0.2.0" / "venv").rglob("upms-release.pth")
    assert pth.read_text().strip() == str(releases.releases / "0.2.0" / "site-packages")
    assert ["systemctl", "restart", "upms.target"] in runner.calls
    migrate = [call for call in runner.calls if "upms.db.init" in call]
    assert migrate


def test_rollback_to_previous(tmp_path: Path, releases: Any) -> None:
    releases.install(artifact(tmp_path, "0.1.0"))
    releases.install(artifact(tmp_path, "0.2.0"))

    assert releases.rollback() == "0.1.0"
    assert releases.current_version() == "0.1.0"


def test_failed_migration_keeps_current(
    tmp_path: Path,
    releases: Any,
    runner: FakeRunner,
) -> None:
    releases.install(artifact(tmp_path, "0.1.0"))
    runner.fail_on = {"upms.db.init"}

    with pytest.raises(release.ReleaseError, match="migration failed"):
        releases.install(artifact(tmp_path, "0.2.0"))

    assert releases.current_version() == "0.1.0"
    assert releases.versions() == ["0.1.0"]


def test_failed_restart_switches_back(
    tmp_path: Path,
    releases: Any,
    runner: FakeRunner,
) -> None:
    releases.install(artifact(tmp_path, "0.1.0"))
    calls_before = runner.restarts()

    def fail_first_restart(arguments: Sequence[str]) -> None:
        runner.calls.append(list(arguments))
        if (
            list(arguments)[:2] == ["systemctl", "restart"]
            and runner.restarts() == calls_before + 1
        ):
            raise subprocess.CalledProcessError(1, list(arguments))

    releases._run = fail_first_restart
    with pytest.raises(release.ReleaseError, match=r"back on 0\.1\.0"):
        releases.install(artifact(tmp_path, "0.2.0"))

    assert releases.current_version() == "0.1.0"


def test_same_version_twice_is_refused(tmp_path: Path, releases: Any) -> None:
    releases.install(artifact(tmp_path, "0.1.0"))

    with pytest.raises(release.ReleaseError, match="already installed"):
        releases.install(artifact(tmp_path, "0.1.0"))


@pytest.mark.parametrize(
    "files",
    [{"VERSION": "../evil\n"}, {"../escape": "x"}],
)
def test_rejects_bad_artifacts(
    tmp_path: Path,
    releases: Any,
    files: dict[str, str],
) -> None:
    path = tmp_path / "bad.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        for name, content in {"site-packages/x": "", **files}.items():
            data = content.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))

    with pytest.raises((release.ReleaseError, tarfile.TarError)):
        releases.install(path)
    assert releases.current_version() is None


def test_prune_keeps_three(tmp_path: Path, releases: Any) -> None:
    for minor in range(5):
        releases.install(artifact(tmp_path, f"0.{minor}.0"))

    assert releases.versions() == ["0.2.0", "0.3.0", "0.4.0"]


@pytest.mark.parametrize("name", ["../escape", "/etc/escape"])
def test_fallback_extraction_rejects_escaping_members(
    tmp_path: Path, releases: Any, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.delattr(tarfile, "data_filter", raising=False)

    with pytest.raises(release.ReleaseError, match="unsafe archive member"):
        releases.install(artifact(tmp_path, "0.1.0", {name: ""}))
    assert releases.current_version() is None


def test_fallback_extraction_installs_plain_artifact(
    tmp_path: Path, releases: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(tarfile, "data_filter", raising=False)

    releases.install(artifact(tmp_path, "0.1.0"))

    assert releases.current_version() == "0.1.0"


def test_offline_install_only_switches_symlink(tmp_path: Path, runner: FakeRunner) -> None:
    releases = release.Releases(tmp_path / "opt", runner, python="python3", offline=True)

    releases.install(artifact(tmp_path, "0.1.0"))
    releases.install(artifact(tmp_path, "0.2.0"))
    releases.rollback()

    assert releases.current_version() == "0.1.0"
    assert not [call for call in runner.calls if "upms.db.init" in call or call[0] == "systemctl"]
