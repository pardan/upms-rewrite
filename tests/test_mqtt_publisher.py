import os
import threading
from collections.abc import Iterator
from typing import Any

import paho.mqtt.client as mqtt
import pytest
from paho.mqtt.enums import CallbackAPIVersion

from upms.config import MqttConfig, Secret
from upms.mqtt import MqttPublisher, MqttSubscriber, PublishError

BROKER = os.environ.get("UPMS_TEST_MQTT")

pytestmark = pytest.mark.skipif(BROKER is None, reason="UPMS_TEST_MQTT not set")


def broker_config(password: str = "test-mqtt", port: int | None = None) -> MqttConfig:
    assert BROKER is not None
    host, default_port = BROKER.split(":")
    return MqttConfig(
        host=host,
        port=port or int(default_port),
        username="upms",
        password=Secret(password),
        tls=False,
    )


@pytest.fixture
def received() -> Iterator[list[str]]:
    config = broker_config()
    messages: list[str] = []
    subscribed = threading.Event()
    client = mqtt.Client(CallbackAPIVersion.VERSION2)
    client.username_pw_set(config.username, config.password.value)

    def on_connect(c: mqtt.Client, *_: Any) -> None:
        c.subscribe("upms/test/#", qos=1)

    client.on_connect = on_connect
    client.on_subscribe = lambda *_: subscribed.set()
    client.on_message = lambda _c, _u, message: messages.append(message.payload.decode())
    client.connect(config.host, config.port)
    client.loop_start()
    assert subscribed.wait(5)
    yield messages
    client.disconnect()
    client.loop_stop()


def test_publish_reaches_subscriber(received: list[str]) -> None:
    publisher = MqttPublisher(broker_config(), timeout_s=5)
    try:
        publisher.ensure_connected()
        publisher.publish("upms/test/data", '{"ts": 1}')
        publisher.publish("upms/test/data", '{"ts": 2}')
    finally:
        publisher.close()

    threading.Event().wait(0.5)
    assert received == ['{"ts": 1}', '{"ts": 2}']


def test_wrong_password_is_rejected() -> None:
    publisher = MqttPublisher(broker_config(password="wrong"), timeout_s=5)
    try:
        with pytest.raises(PublishError, match="connect failed"):
            publisher.ensure_connected()
    finally:
        publisher.close()


def test_unreachable_broker() -> None:
    publisher = MqttPublisher(broker_config(port=1), timeout_s=2)
    with pytest.raises(PublishError, match="connect failed"):
        publisher.ensure_connected()
    publisher.close()


def test_reconnects_after_close() -> None:
    publisher = MqttPublisher(broker_config(), timeout_s=5)
    try:
        publisher.ensure_connected()
        publisher.close()
        publisher.ensure_connected()
        publisher.publish("upms/test/again", "x")
    finally:
        publisher.close()


def test_subscriber_queues_messages() -> None:
    subscriber = MqttSubscriber(broker_config(), "upms/test/site/19765")
    subscriber.start()
    publisher = MqttPublisher(broker_config(), timeout_s=5)
    try:
        messages: list[bytes] = []
        for _ in range(50):
            publisher.ensure_connected()
            publisher.publish("upms/test/site/19765", '{"set": ["reboot", 2]}')
            threading.Event().wait(0.1)
            messages += subscriber.drain()
            if messages:
                break
    finally:
        publisher.close()
        subscriber.close()

    assert messages[0] == b'{"set": ["reboot", 2]}'
