import configparser
import re
from pathlib import Path

DEPLOY = Path(__file__).parents[1] / "deploy"
IMAGE = DEPLOY / "image"


def test_setup_links_only_files_shipped_in_the_release() -> None:
    script = (IMAGE / "setup-os.sh").read_text()
    paths = set(re.findall(r'"\$DEPLOY/([^"$]+)"', script))

    assert paths
    assert [path for path in sorted(paths) if not (DEPLOY / path).exists()] == []


def test_lan_connection_matches_firewall_interface() -> None:
    connection = configparser.ConfigParser()
    connection.read(IMAGE / "seed/etc/NetworkManager/system-connections/lan.nmconnection")
    firewall = (DEPLOY / "nftables/upms.nft").read_text()

    assert f'define LAN_IF = "{connection["connection"]["interface-name"]}"' in firewall


def test_overlayroot_leaves_data_partition_writable() -> None:
    config = (IMAGE / "rootfs/etc/overlayroot.local.conf").read_text()

    assert 'overlayroot="tmpfs:recurse=0"' in config


def test_enabled_units_follow_the_current_release() -> None:
    script = (IMAGE / "setup-os.sh").read_text()

    assert '"$DEPLOY/${target#/opt/upms/releases/*/deploy/}"' in script
