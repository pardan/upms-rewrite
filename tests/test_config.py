from pathlib import Path

import pytest

from upms.config import ConfigError, load_config

EXAMPLES = Path(__file__).parents[1] / "deploy" / "etc"


def test_example_files_load() -> None:
    config = load_config(EXAMPLES / "upms.example.toml", EXAMPLES / "secrets.example.toml")

    assert config.rs485.port == "/dev/ttyS5"
    assert config.rs485.timeout_s == 1.0
    assert config.nms.tls is True
    assert config.database.password.value == "secret-password"


def test_secrets_never_render() -> None:
    config = load_config(EXAMPLES / "upms.example.toml", EXAMPLES / "secrets.example.toml")

    rendered = repr(config) + str(config.nms.password)

    assert "secret-password" not in rendered


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="missing file"):
        load_config(tmp_path / "none.toml", EXAMPLES / "secrets.example.toml")


def test_wrong_type(tmp_path: Path) -> None:
    broken = tmp_path / "upms.toml"
    text = (EXAMPLES / "upms.example.toml").read_text()
    broken.write_text(text.replace("baudrate = 9600", 'baudrate = "9600"'))

    with pytest.raises(ConfigError, match="baudrate must be int"):
        load_config(broken, EXAMPLES / "secrets.example.toml")


def test_missing_secret(tmp_path: Path) -> None:
    secrets = tmp_path / "secrets.toml"
    secrets.write_text('[database]\npassword = "x"\n')

    with pytest.raises(ConfigError, match=r"missing section \[nms\]"):
        load_config(EXAMPLES / "upms.example.toml", secrets)


def test_service_account_overrides_default(tmp_path: Path) -> None:
    secrets = tmp_path / "secrets.toml"
    secrets.write_text(
        (EXAMPLES / "secrets.example.toml").read_text()
        + '\n[database.sender]\nuser = "upms_sender"\npassword = "sender-pass"\n'
    )

    sender = load_config(EXAMPLES / "upms.example.toml", secrets, service="sender")
    other = load_config(EXAMPLES / "upms.example.toml", secrets, service="led")

    assert (sender.database.user, sender.database.password.value) == ("upms_sender", "sender-pass")
    assert (other.database.user, other.database.password.value) == ("upms", "secret-password")
