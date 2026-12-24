
import os
import json
import ssl
import threading
import time
import uuid
import paho.mqtt.client as mqtt


MQTT_CA_CERT_CONTENT = os.getenv("MQTT_CA_CERT_CONTENT")


def build_tls_context():
    if not MQTT_CA_CERT_CONTENT:
        raise ValueError("MQTT_CA_CERT_CONTENT is missing")

    ca_content = MQTT_CA_CERT_CONTENT.strip().replace("\\n", "\n")
    if "-----BEGIN CERTIFICATE-----" not in ca_content:
        raise ValueError("MQTT_CA_CERT_CONTENT does not contain PEM certificate data")

    context = ssl.create_default_context()
    context.load_verify_locations(cadata=ca_content)
    return context


class MQTTService:

    def __init__(self, app):
        self.app = app
        self._started = False
        self._has_connected = False
        self._connected_event = threading.Event()
        self._last_disconnect_log = 0
        self._mqtt_log_messages = set()
        self._start_lock = threading.Lock()

        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"schooldigify-flask-backend-{uuid.uuid4().hex[:12]}"
        )

        self.client.username_pw_set(
            username=os.getenv("MQTT_USERNAME"),
            password=os.getenv("MQTT_PASSWORD")
        )

        try:
            tls_context = build_tls_context()
        except (ssl.SSLError, ValueError) as exc:
            raise ValueError(f"Invalid MQTT_CA_CERT_CONTENT: {exc}") from exc

        self.client.tls_set_context(tls_context)

        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_log = self.on_log
        self.client.on_message = self.on_message
        self.client.enable_logger()

        self.client.reconnect_delay_set(
            min_delay=1,
            max_delay=30
        )

    def _log_identity(self, message):
        print(
            message,
            "PID:", os.getpid(),
            "SERVICE ID:", id(self),
            "CLIENT ID:", self.client._client_id.decode(),
            flush=True
        )

    def on_connect(self, client, userdata, flags, reason_code, properties):
        self._log_identity(f"MQTT CONNECT CALLBACK: {reason_code}")

        is_failure = getattr(reason_code, "is_failure", None)

        if is_failure is None:
            is_success = reason_code == 0
        else:
            is_success = not is_failure

        if is_success:
            self._connected_event.set()

            if not self._has_connected:
                print("MQTT connected successfully", flush=True)
                self.app.logger.info("Connected to EMQX successfully")
                self._has_connected = True

            result, _ = client.subscribe(
                "school/+/device/+/events",
                qos=1
            )

            if result == mqtt.MQTT_ERR_SUCCESS:
                self.app.logger.info("Subscribed to device events topic")
            else:
                self.app.logger.error(
                    "Failed to subscribe to device events topic: %s",
                    result
                )

        else:
            self._connected_event.clear()

            print(
                f"MQTT connection failed: {reason_code}",
                flush=True
            )

            self.app.logger.error(
                "EMQX connection failed: %s",
                reason_code
            )

    def on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        self._connected_event.clear()

        self._log_identity(f"MQTT DISCONNECTED: {reason_code}")

        now = time.monotonic()

        if now - self._last_disconnect_log >= 30:
            self.app.logger.warning(
                "Disconnected from EMQX: %s",
                reason_code
            )

            self._last_disconnect_log = now

    def on_log(self, client, userdata, level, message):
        if message not in self._mqtt_log_messages:
            print(f"MQTT {level}: {message}", flush=True)

            if level in (mqtt.MQTT_LOG_ERR, mqtt.MQTT_LOG_WARNING):
                self.app.logger.error("Paho MQTT: %s", message)

            self._mqtt_log_messages.add(message)

    def on_message(self, client, userdata, message):
        try:
            payload = json.loads(message.payload.decode("utf-8"))

            self._log_identity(
                f"MQTT MESSAGE RECEIVED | "
                f"MID={message.mid} | "
                f"QOS={message.qos} | "
                f"DUP={message.dup} | "
                f"TOPIC={message.topic} | "
                f"PAYLOAD={payload}"
            )

            with self.app.app_context():
                from .mqtt_handler import handle_device_event

                handle_device_event(message.topic, payload)

        except Exception:
            self.app.logger.exception("Error processing MQTT message")

    def start(self):
        with self._start_lock:
            if self._started:
                return

            host = os.getenv("MQTT_HOST")
            port = int(os.getenv("MQTT_PORT", "8883"))

            if not host:
                raise ValueError("MQTT_HOST is missing from environment")

            self.client.connect_async(
                host,
                port,
                keepalive=60,
                clean_start=True
            )

            self.client.loop_start()
            self._started = True

            self._log_identity("MQTT SERVICE STARTED")

            self.app.logger.info(
                "MQTT connection process started | host=%s | port=%s",
                host,
                port
            )

    def publish(self, topic, data):
        self._log_identity(
            f"MQTT PUBLISH REQUEST | CONNECTED EVENT: {self._connected_event.is_set()} | CLIENT CONNECTED: {self.client.is_connected()}"
        )

        if not self._connected_event.is_set():
            if not self._connected_event.wait(timeout=15):
                raise ConnectionError(
                    "MQTT is not connected (broker connection timeout)"
                )

        if not self.client.is_connected():
            self._connected_event.clear()

            raise ConnectionError(
                "MQTT is not connected"
            )

        payload = json.dumps(data)

        message_info = self.client.publish(
            topic,
            payload,
            qos=1,
            retain=False
        )

        if message_info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(
                f"MQTT publish failed with result {message_info.rc}"
            )

        try:
            message_info.wait_for_publish(timeout=10)

        except RuntimeError as exc:
            raise TimeoutError(
                "EMQX did not acknowledge the MQTT publish within 10 seconds"
            ) from exc

        if not message_info.is_published():
            raise TimeoutError(
                "EMQX did not acknowledge the MQTT publish"
            )

        self.app.logger.info(
            "MQTT message acknowledged | Topic: %s | MID: %s",
            topic,
            message_info.mid
        )

        return message_info.mid

    def stop(self):
        with self._start_lock:
            if not self._started:
                return

            self.client.disconnect()
            self.client.loop_stop()

            self._started = False
            self._connected_event.clear()

            self._log_identity("MQTT SERVICE STOPPED")
