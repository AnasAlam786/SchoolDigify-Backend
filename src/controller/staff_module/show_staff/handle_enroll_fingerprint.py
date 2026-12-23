from datetime import datetime, timedelta, timezone

from flask import current_app, jsonify, request, session

from src import db
from src.model.FingerprintDeviceCommands import FingerprintDeviceCommands
from src.model.FingerprintDevices import FingerprintDevices
from src.model.TeachersLogin import TeachersLogin
from src.mqtt.topics import device_commands


def _get_staff_teacher(teacher_id, school_id):
    return db.session.query(TeachersLogin).filter(
        TeachersLogin.id == teacher_id,
        TeachersLogin.school_id == school_id,
    ).first()


def _get_active_device(school_id):
    return db.session.query(FingerprintDevices).filter(
        FingerprintDevices.school_id == school_id,
        FingerprintDevices.status == "active",
    ).order_by(FingerprintDevices.id.asc()).first()


def _publish_device_command(device, payload):
    mqtt_service = current_app.extensions.get("mqtt")
    if not mqtt_service:
        raise RuntimeError("MQTT service is unavailable")

    topic = device_commands(str(device.school_id), str(device.id))
    print(f"Publishing to MQTT topic: {topic} with payload: {payload}")
    return mqtt_service.publish(topic, payload)


def handle_enroll_staff_fingerprint():
    teacher_id = request.form.get("staff_id", type=int)
    finger_name = (request.form.get("finger_name") or "").strip()
    if not teacher_id:
        return jsonify({"error": "staff_id is required."}), 400
    if not finger_name:
        return jsonify({"error": "finger_name is required."}), 400

    school_id = session["school_id"]
    teacher = _get_staff_teacher(teacher_id, school_id)
    if not teacher:
        return jsonify({"error": "Staff member not found."}), 404

    device = _get_active_device(school_id)
    if not device:
        return jsonify({"error": "No active fingerprint device is available."}), 404

    command = FingerprintDeviceCommands(
        device_id=device.id,
        command_type="ENROLL",
        payload={"teacher_id": teacher_id, "finger_name": finger_name},
        status="PENDING",
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=30),
    )
    db.session.add(command)
    db.session.commit()

    payload = {
        "command_id": str(command.id),
        "command_type": "ENROLL",
        "teacher_id": str(teacher_id),
        "teacher_name": teacher.Name,
        "finger_name": finger_name,
    }
    try:
        message_id = _publish_device_command(device, payload)
    except Exception:
        current_app.logger.exception("Failed to publish fingerprint enrollment command")
        return jsonify({
            "message": "Failed to publish enrollment command.",
            "command_id": command.id,
        }), 503

    print(f"Enrollment command published | Command ID: {command.id} | MQTT MID: {message_id}")
    return jsonify({
        "message": "Enrollment command published successfully.",
        "command_id": command.id,
        "status": "PENDING",
        "expires_in": 30,
    }), 202