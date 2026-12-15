import tomllib

from tools.migrate_legacy import LegacyConfig, plan_migration

LEGACY = LegacyConfig(
    site={
        "sn": "UPMS6M3B3DBBU19765",
        "site_id": "CMH-001",
        "name": "CIMAHI-001",
        "address": "Jl. Gardenia ",
        "model": "BP-UPMS-01",
        "phone_number": "0987654321",
        "latitude": "-6.9",
        "longitude": "106.9",
    },
    network={
        "ip_server": "mqtt-nms.mitratel.co.id",
        "mqtt_port": 8883,
        "mqtt_user": "hariff",
        "mqtt_password": 'p"ss',
        "mqtt_data_topic": "zabbix/hariff",
        "host_id": "PST-TEST001",
        "data_interval": 2,
    },
    remote={"ip_server": "103.82.242.39", "port_server": 40000},
    rectifier={
        "brand": "HUAWEI",
        "ip": "192.168.0.10",
        "community": "public123",
        "community_wr": "private",
        "bms_state": "Disable",
        "state": "Enable",
        "http_port": 443,
    },
    bms=[
        {"brand": "ZTT", "addr": 1, "baudrate": 9600, "state": "Enable"},
        {"brand": "ZTT", "addr": 2, "baudrate": 9600, "state": "Disable"},
    ],
    environment=[
        {
            "parameter": "Temperature",
            "min": 20,
            "max": 50,
            "state": "Enable",
            "zero": 0,
            "addr": 30,
        },
        {"parameter": "Humidity", "min": 40, "max": 90, "state": "Enable", "zero": 0, "addr": 30},
    ],
    digital_inputs=[
        {
            "parameter": "Door Cabinet",
            "state": "Enable",
            "triger": "Open",
            "invert": "no",
            "source": "UPMS DI",
            "pin": "PC6",
        },
    ],
)


def test_settings() -> None:
    settings = plan_migration(LEGACY).settings

    assert settings["site.serial_number"] == "UPMS6M3B3DBBU19765"
    assert settings["site.address"] == "Jl. Gardenia"
    assert settings["nms.topic"] == "zabbix/hariff"
    assert settings["nms.interval_min"] == 2
    assert settings["env.temp_max"] == 50.0
    assert settings["env.hum_min"] == 40.0


def test_devices() -> None:
    devices = {(d["kind"], d["address"]): d for d in plan_migration(LEGACY).devices}

    assert devices[("rectifier", None)]["port"] == "192.168.0.10"
    assert devices[("rectifier", None)]["options"]["community"] == "public123"
    assert devices[("bms", 1)]["enabled"] is True
    assert devices[("bms", 2)]["enabled"] is False
    assert devices[("sensor", 30)]["port"] == "/dev/ttyS5"
    assert devices[("di", None)]["options"]["door"] == {
        "enabled": True,
        "alarm_when": "open",
        "invert": False,
        "source": "upms",
        "pin": "PC6",
    }


def test_config_fragments_are_valid_toml() -> None:
    plan = plan_migration(LEGACY)

    config = tomllib.loads(plan.config_toml)
    secrets = tomllib.loads(plan.secrets_toml)

    assert config["nms"] == {"host": "mqtt-nms.mitratel.co.id", "port": 8883, "tls": False}
    assert config["remote"] == {"server_host": "103.82.242.39", "server_port": 40000}
    assert secrets["nms"]["password"] == 'p"ss'
    assert secrets["dmt"]["username"] == "spms"
