from __future__ import annotations

import contextlib
import queue
import threading
from typing import Any, Protocol

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from upms.config import MqttConfig

QOS_AT_LEAST_ONCE = 1


class PublishError(Exception):
    pass


class Publisher(Protocol):
    def ensure_connected(self) -> None: ...
    def publish(self, topic: str, payload: str) -> None: ...
    def close(self) -> None: ...


class MqttPublisher:
    def __init__(
        self,
        config: MqttConfig,
        client_id: str = "",
        timeout_s: float = 10.0,
        keepalive_s: int = 60,
    ) -> None:
        self._config = config
        self._timeout_s = timeout_s
        self._keepalive_s = keepalive_s
        self._connected = threading.Event()
        self._connect_error = ""
        self._loop_running = False
        self._client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=client_id)
        self._client.username_pw_set(config.username, config.password.value)
        if config.tls:
            self._client.tls_set()
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect

    def ensure_connected(self) -> None:
        if self._client.is_connected():
            return
        self._stop_loop()
        self._connected.clear()
        self._connect_error = ""
        try:
            self._client.connect(self._config.host, self._config.port, self._keepalive_s)
        except OSError as error:
            raise PublishError(f"connect failed: {error}") from error
        self._client.loop_start()
        self._loop_running = True
        if not self._connected.wait(self._timeout_s):
            reason = self._connect_error or "no CONNACK"
            self._stop_loop()
            raise PublishError(f"connect failed: {reason}")

    def publish(self, topic: str, payload: str) -> None:
        info = self._client.publish(topic, payload, qos=QOS_AT_LEAST_ONCE)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise PublishError(f"publish rejected: {mqtt.error_string(info.rc)}")
        try:
            info.wait_for_publish(self._timeout_s)
        except (RuntimeError, ValueError) as error:
            raise PublishError(f"publish failed: {error}") from error
        if not info.is_published():
            raise PublishError("no PUBACK before timeout")

    def close(self) -> None:
        self._stop_loop()

    def _stop_loop(self) -> None:
        self._client.disconnect()
        if self._loop_running:
            self._client.loop_stop()
            self._loop_running = False

    def _on_connect(
        self, _client: Any, _userdata: Any, _flags: Any, reason: Any, _props: Any
    ) -> None:
        if reason.is_failure:
            self._connect_error = str(reason)
        else:
            self._connected.set()

    def _on_disconnect(
        self, _client: Any, _userdata: Any, _flags: Any, reason: Any, _props: Any
    ) -> None:
        self._connected.clear()
        if reason.is_failure:
            self._connect_error = str(reason)


class MqttSubscriber:
    def __init__(
        self,
        config: MqttConfig,
        topic: str,
        client_id: str = "",
        keepalive_s: int = 60,
        max_queued: int = 100,
    ) -> None:
        self._config = config
        self._topic = topic
        self._keepalive_s = keepalive_s
        self._queue: queue.Queue[bytes] = queue.Queue(max_queued)
        self._client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=client_id)
        self._client.username_pw_set(config.username, config.password.value)
        if config.tls:
            self._client.tls_set()
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message

    def start(self) -> None:
        self._client.connect_async(self._config.host, self._config.port, self._keepalive_s)
        self._client.loop_start()

    def drain(self) -> list[bytes]:
        messages = []
        while True:
            try:
                messages.append(self._queue.get_nowait())
            except queue.Empty:
                return messages

    def publish(self, topic: str, payload: str) -> None:
        info = self._client.publish(topic, payload, qos=QOS_AT_LEAST_ONCE)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise PublishError(f"publish rejected: {mqtt.error_string(info.rc)}")

    def close(self) -> None:
        self._client.disconnect()
        self._client.loop_stop()

    def _on_connect(
        self, client: mqtt.Client, _userdata: Any, _flags: Any, reason: Any, _props: Any
    ) -> None:
        if not reason.is_failure:
            client.subscribe(self._topic, qos=QOS_AT_LEAST_ONCE)

    def _on_message(self, _client: Any, _userdata: Any, message: mqtt.MQTTMessage) -> None:
        with contextlib.suppress(queue.Full):
            self._queue.put_nowait(bytes(message.payload))
