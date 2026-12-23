from datetime import datetime, timedelta, timezone

from flask import current_app, jsonify, request, session

from src import db
from src.model.FingerprintDeviceCommands import FingerprintDeviceCommands
from src.model.FingerprintDevices import FingerprintDevices
from src.model.FingerprintEnrollments import FingerprintEnrollments
from src.model.TeachersLogin import TeachersLogin
from src.mqtt.topics import device_commands


def _publish_device_command(device, payload):
    mqtt_service = current_app.extensions.get("mqtt")
    if not mqtt_service:
        raise RuntimeError("MQTT service is unavailable")

    topic = device_commands(str(device.school_id), str(device.id))
    print(f"Publishing to MQTT topic: {topic} with payload: {payload}")
    return mqtt_service.publish(topic, payload)


def handle_delete_staff_fingerprint():
    enrollment_id = request.form.get("fingerprint_id", type=int)
    if not enrollment_id:
        return jsonify({"error": "fingerprint_id is required."}), 400

    school_id = session["school_id"]
    enrollment = db.session.query(FingerprintEnrollments).join(
        TeachersLogin, FingerprintEnrollments.teacher_id == TeachersLogin.id
    ).filter(
        FingerprintEnrollments.id == enrollment_id,
        TeachersLogin.school_id == school_id,
        FingerprintEnrollments.status == "active",
    ).first()
    if not enrollment:
        return jsonify({"error": "Fingerprint enrollment not found."}), 404

    device = db.session.get(FingerprintDevices, enrollment.device_id)
    if not device:
        return jsonify({"error": "Fingerprint device not found."}), 404

    command = FingerprintDeviceCommands(
        device_id=device.id,
        command_type="DELETE",
        payload={
            "teacher_id": enrollment.teacher_id,
            "sensor_finger_id": enrollment.sensor_finger_id,
        },
        status="PENDING",
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=30),
    )
    db.session.add(command)
    db.session.commit()

    payload = {
        "command_id": str(command.id),
        "command": "DELETE",
        "teacher_id": str(enrollment.teacher_id),
        "sensor_finger_id": str(enrollment.sensor_finger_id),
    }
    try:
        message_id = _publish_device_command(device, payload)
    except Exception:
        current_app.logger.exception("Failed to publish fingerprint delete command")
        return jsonify({
            "error": "Failed to publish fingerprint delete command.",
            "command_id": command.id,
        }), 503

    print(f"Delete command published | Command ID: {command.id} | MQTT MID: {message_id}")
    return jsonify({
        "message": "Fingerprint delete command sent, command in progress",
        "command_id": command.id,
        "mqtt_message_id": message_id,
        "status": "PENDING",
        "expires_in": 30,
    }), 202