
from multiprocessing.util import info
import os
import json
import ssl
from pathlib import Path
# from .mqtt_handler import handle_device_event
import paho.mqtt.client as mqtt

BASE_DIR = Path(__file__).resolve().parents[2]

MQTT_CA_CERT = Path(os.getenv(
    "MQTT_CA_CERT",
    str(BASE_DIR / "certs" / "emqxsl-ca.crt")
))

class MQTTService:

    def __init__(self, app):
        self.app = app

        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id="schooldigify-flask-backend"
        )

        self.client.username_pw_set(
            username=os.getenv("MQTT_USERNAME"),
            password=os.getenv("MQTT_PASSWORD")
        )


        if not MQTT_CA_CERT.is_file():
            raise FileNotFoundError(
                f"MQTT CA certificate not found: {MQTT_CA_CERT}"
            )

        self.client.tls_set(
            ca_certs=str(MQTT_CA_CERT),
            cert_reqs=ssl.CERT_REQUIRED
        )

        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message

        self.client.reconnect_delay_set(
            min_delay=1,
            max_delay=30
        )

    def on_connect(self, client, userdata, flags, reason_code, properties):

        print(f"MQTT connected with reason code: {reason_code}")
        if reason_code == 0:
            self.app.logger.info("Connected to EMQX successfully")

            client.subscribe("school/+/device/+/events", qos=1)
            
            self.app.logger.info(
                "Subscribed to device events topic"
            )
        else:
            self.app.logger.error(
                f"EMQX connection failed: {reason_code}"
            )

    def on_message(self, client, userdata, message):
        try:
            payload = json.loads(message.payload.decode("utf-8"))

            self.app.logger.info(
                "MQTT received | Topic: %s | Payload: %s",
                message.topic,
                payload
            )

            with self.app.app_context():
                from .mqtt_handler import handle_device_event

                handle_device_event(message.topic, payload)

        except Exception:
            self.app.logger.exception("Error processing MQTT message")
            

    def start(self):
        host = os.getenv("MQTT_HOST")
        port = int(os.getenv("MQTT_PORT", "8883"))

        if not host:
            raise ValueError("MQTT_HOST is missing from environment")

        self.client.connect_async(
            host,
            port,
            keepalive=60
        )

        self.client.loop_start()

        self.app.logger.info("MQTT connection process started")

    def publish(self, topic, data):
        if not self.client.is_connected():
            raise ConnectionError("MQTT is not connected")

        payload = json.dumps(data)

        info = self.client.publish(
            topic,
            payload,
            qos=1,
            retain=False
        )

        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError("MQTT publish failed")

        # Wait for EMQX acknowledgement (maximum 5 seconds)
        info.wait_for_publish(timeout=5)

        if not info.is_published():
            raise TimeoutError("EMQX did not acknowledge the message")

        self.app.logger.info(
            "MQTT message acknowledged | Topic: %s | MID: %s",
            topic,
            info.mid
        )
        

        return info.mid

    def stop(self):
        self.client.disconnect()
        self.client.loop_stop()
