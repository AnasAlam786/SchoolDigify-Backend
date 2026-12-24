from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, timezone

from src import db
from sqlalchemy.exc import IntegrityError
from src.model.TeachersLogin import TeachersLogin
from src.model.FingerprintDeviceCommands import FingerprintDeviceCommands
from src.model.FingerprintDevices import FingerprintDevices
from src.model.FingerprintEnrollments import FingerprintEnrollments
from src.model.TeachersAttendanceRecord import TeachersAttendanceRecord


def get(topic):
    print(f"Parsing topic: {topic}")
    parts = topic.split("/")
    if len(parts) != 5 or parts[0] != "school" or parts[2] != "device" or parts[4] != "events":
        return None

    try:
        return int(parts[3])
    except (TypeError, ValueError):
        return None


def _as_utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)



def handle_enrollment(topic, payload):
    command_id = payload.get("command_id")
    event = payload.get("event")

    if command_id is None or str(command_id).strip() == "":
        print("Enrollment event missing command_id")
        return

    topic_device_id = get(topic)
    if not topic_device_id:
        print(f"Invalid topic: {topic}")
        return

    print(
        f"""Handling enrollment event | 
        command_id={command_id} | 
        device_id={topic_device_id} | 
        event={event}"""
    )

    try:
        command_id = int(command_id)
        DB_command = (
            db.session.query(FingerprintDeviceCommands)
            .filter(FingerprintDeviceCommands.id == command_id)
            .with_for_update()
            .first()
        )

        if not DB_command:
            print(f"Command not found: {command_id}")
            return
        if DB_command.device_id != topic_device_id:
            print(f"Device ID mismatch {DB_command.device_id} != {topic_device_id}")
            return
        if DB_command.command_type != "ENROLL":
            print("Command type mismatch: Expected ENROLL")
            return
        if DB_command.status not in ("PENDING", "CLAIMED"):
            print("Command already completed")
            return

        now = datetime.now(timezone.utc)
        if DB_command.expires_at and now >= _as_utc(DB_command.expires_at):
            DB_command.status = "EXPIRED"
            DB_command.completed_at = now
            db.session.commit()
            return

        if event == "enrollment_started":
            DB_command.status = "CLAIMED"
            DB_command.claimed_at = now

        elif event in ("enrolled", "enrollment_success"):
            sensor_finger_id = payload.get("sensor_finger_id", payload.get("finger_id"))
            enrollment_payload = DB_command.payload or {}

            if sensor_finger_id is None:
                DB_command.status = "FAILED"
                DB_command.result = payload
                DB_command.completed_at = now
            else:
                existing = FingerprintEnrollments.query.filter_by(
                    device_id=DB_command.device_id,
                    sensor_finger_id=int(sensor_finger_id),
                    status="active",
                ).first()

                if existing:
                    if existing.teacher_id != int(enrollment_payload.get("teacher_id")):
                        DB_command.status = "FAILED"
                        DB_command.result = {
                            "error": "Fingerprint slot already assigned to another teacher"
                        }
                        DB_command.completed_at = now
                    else:
                        DB_command.status = "COMPLETED"
                        DB_command.result = payload
                        DB_command.completed_at = now

                else:
                    db.session.add(FingerprintEnrollments(
                        teacher_id=int(enrollment_payload.get("teacher_id")),
                        device_id=DB_command.device_id,
                        finger_name=enrollment_payload.get("finger_name"),
                        status="active",
                        sensor_finger_id=int(sensor_finger_id),
                        enrolled_at=now,
                    ))

                    DB_command.status = "COMPLETED"
                    DB_command.result = payload
                    DB_command.completed_at = now

        elif event == "enrollment_failed":
            DB_command.status = "FAILED"
            DB_command.result = payload
            DB_command.completed_at = now

        else:
            print(f"Unknown enrollment event: {event}")
            return

        db.session.commit()
        print(f"Enrollment command {command_id} updated: {DB_command.status}")

    except Exception:
        db.session.rollback()
        raise

def handle_mark_attendance(topic, payload):

    topic_device_id = get(topic)
    if not topic_device_id:
        print(f"Invalid topic: {topic}")
        return

    try:
        teacher_id = int(payload["teacher_id"])
        sensor_finger_id = int(payload["finger_id"])
    except (KeyError, TypeError, ValueError):
        print("Attendance event missing valid teacher_id or finger_id")
        return

    try:
        device = db.session.get(FingerprintDevices, topic_device_id)
        if not device:
            print(f"Attendance device not found: {topic_device_id}")
            return

        enrollment = FingerprintEnrollments.query.filter_by(
            teacher_id=teacher_id,
            device_id=topic_device_id,
            sensor_finger_id=sensor_finger_id,
            status="active",
        ).with_for_update().first()

        if not enrollment:
            print("No active fingerprint enrollment matches attendance event")
            return

        # to prevent duplicate attendance records, check if a record exists within the last 5 seconds

        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        cooldown_time = now - timedelta(seconds=5)

        recent_attendance = TeachersAttendanceRecord.query.filter(
            TeachersAttendanceRecord.teacher_id == teacher_id,
            TeachersAttendanceRecord.fingerprint_enrollment_id == enrollment.id,
            TeachersAttendanceRecord.recorded_at >= cooldown_time
        ).first()

        if recent_attendance:
            print(
                f"Duplicate fingerprint scan ignored | teacher={teacher_id} "
                f"device={topic_device_id}"
            )
            db.session.rollback()
            return

        db.session.add(TeachersAttendanceRecord(
            teacher_id=teacher_id,
            fingerprint_enrollment_id=enrollment.id,
            event_type=None,
            recorded_at=now,
        ))
        db.session.commit()
        print(
            f"Attendance recorded | teacher={teacher_id} "
            f"device={topic_device_id}"
        )
    except Exception:
        db.session.rollback()
        raise


def handle_finger_delete(topic, payload):
    command_id = payload.get("command_id")
    event = payload.get("event")

    if command_id is None or str(command_id).strip() == "":
        print("Delete event missing command_id")
        return

    topic_device_id = get(topic)
    if not topic_device_id:
        print(f"Invalid topic: {topic}")
        return

    print(
        f"""Handling fingerprint deletion event | 
        command_id={command_id} | 
        device_id={topic_device_id} | 
        event={event}"""
    )

    try:
        command_id = int(command_id)
        DB_command = (
            db.session.query(FingerprintDeviceCommands)
            .filter(FingerprintDeviceCommands.id == command_id)
            .with_for_update()
            .first()
        )

        if not DB_command:
            print(f"Command not found: {command_id}")
            return
        if DB_command.device_id != topic_device_id:
            print(f"Device ID mismatch {DB_command.device_id} != {topic_device_id}")
            return
        if DB_command.command_type != "DELETE":
            print("Command type mismatch: Expected DELETE")
            return
        if DB_command.status not in ("PENDING", "CLAIMED"):
            print("Command already completed")
            return

        now = datetime.now(timezone.utc)
        if DB_command.expires_at and now >= _as_utc(DB_command.expires_at):
            DB_command.status = "EXPIRED"
            DB_command.completed_at = now
            db.session.commit()
            return

        if event == "delete_started":
            DB_command.status = "CLAIMED"
            DB_command.claimed_at = now

        elif event in (
            "delete_success",
            "deletion_success",
            "deletion_done",
            "already_absent",
        ):
            delete_payload = DB_command.payload or {}

            enrollment = FingerprintEnrollments.query.filter_by(
                teacher_id=int(delete_payload.get("teacher_id")),
                device_id=DB_command.device_id,
                sensor_finger_id=int(delete_payload.get("sensor_finger_id")),
                status="active",
            ).with_for_update().first()

            if enrollment:
                enrollment.status = "deleted"

            DB_command.status = "COMPLETED"
            DB_command.result = payload
            DB_command.completed_at = now

        elif event in ("delete_failed", "deletion_failed"):
            DB_command.status = "FAILED"
            DB_command.result = payload
            DB_command.completed_at = now

        else:
            print(f"Unknown deletion event: {event}")
            return

        db.session.commit()
        print(f"Delete command {command_id} updated: {DB_command.status}")

    except Exception:
        db.session.rollback()
        raise


def handle_device_event(topic, payload):
    event = payload.get("event")

    if event == "mark_attendance":
        handle_mark_attendance(topic, payload)
        return

    if event in (
        "enrolled",
        "enrollment_started",
        "enrollment_success",
        "enrollment_failed",
    ):
        handle_enrollment(topic, payload)
        return

    if event in (
        "delete_started",
        "delete_success",
        "delete_failed",
        "deletion_success",
        "deletion_failed",
        "deletion_done",
        "already_absent",
    ):
        handle_finger_delete(topic, payload)
        return

    print(f"Unknown event: {event}")