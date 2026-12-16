import tarfile

import pytest

from tools.build_release import normalized


@pytest.mark.parametrize(
    ("name", "kind", "mode"),
    [
        ("deploy/mariadb/50-upms.cnf", tarfile.REGTYPE, 0o644),
        ("deploy/systemd/upms.target", tarfile.REGTYPE, 0o644),
        ("deploy/upms-update.sh", tarfile.REGTYPE, 0o755),
        ("site-packages/bin/alembic", tarfile.REGTYPE, 0o755),
        ("deploy/systemd", tarfile.DIRTYPE, 0o755),
    ],
)
def test_release_members_are_root_owned_and_not_world_writable(
    name: str, kind: bytes, mode: int
) -> None:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.mode = 0o777
    info.uid = info.gid = 1000

    result = normalized(info)

    assert (result.mode, result.uid, result.gid) == (mode, 0, 0)
