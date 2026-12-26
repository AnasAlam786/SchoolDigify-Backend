from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from flask import Blueprint, jsonify, request, session

from src import db
from src.controller.auth.login_required import login_required
from src.controller.permissions.permission_required import permission_required
from src.controller.permissions.has_permission import has_permission
from src.model.AttendanceHolidays import AttendanceHolidays
from src.model.TeachersAttendanceRecord import TeachersAttendanceRecord
from src.model.TeachersLogin import TeachersLogin


get_teachers_attendance_bp = Blueprint(
    "get_teachers_attendance_bp", __name__
)

IST = ZoneInfo("Asia/Kolkata")
UTC = ZoneInfo("UTC")


def _request_value(name, default=None):
    if request.method == "POST" and request.is_json:
        data = request.get_json(silent=True) or {}
        if name in data:
            return data.get(name)
    if request.method == "POST" and name in request.form:
        return request.form.get(name, default)
    return request.args.get(name, default)


def _parse_date(value):
    if not isinstance(value, str):
        return None

    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None

    if parsed.isoformat() != value:
        return None
    return parsed


def _as_ist(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(IST)


def _serialize_datetime(value):
    value = _as_ist(value)
    if value is None:
        return None
    return value.isoformat()


def _serialize_record(record):
    return {
        "id": record.id,
        "teacher_id": record.teacher_id,
        "fingerprint_enrollment_id": record.fingerprint_enrollment_id,
        "event_type": record.event_type,
        "recorded_at": _serialize_datetime(record.recorded_at),
        "created_at": _serialize_datetime(record.created_at),
    }


@get_teachers_attendance_bp.route(
    "/api/get_teachers_attendance", methods=["GET", "POST"]
)
@login_required
@permission_required([
    "view_own_staff_attendance",
    "view_all_staff_attendance",
])
def get_teachers_attendance():
    start_date = _parse_date(_request_value("start_date"))
    end_date = _parse_date(_request_value("end_date"))

    if start_date is None or end_date is None:
        return jsonify({
            "error": "start_date and end_date are required and must use YYYY-MM-DD format."
        }), 400

    if start_date > end_date:
        return jsonify({"error": "start_date cannot be after end_date."}), 400

    school_id = session["school_id"]
    academic_session_id = session.get("session_id")

    if has_permission("view_all_staff_attendance"):
        teacher_ids = [
            teacher_id
            for (teacher_id,) in db.session.query(TeachersLogin.id)
            .filter(
                TeachersLogin.school_id == school_id,
                TeachersLogin.status == 'active'
            )
            .all()
        ]
    elif has_permission("view_own_staff_attendance"):
        try:
            authenticated_teacher_id = int(session["user_id"])
        except (KeyError, TypeError, ValueError):
            return jsonify({"error": "Authenticated teacher identity is unavailable."}), 403

        authenticated_teacher = (
            TeachersLogin.query
            .filter(
                TeachersLogin.id == authenticated_teacher_id,
                TeachersLogin.school_id == school_id,
                TeachersLogin.status == 'active'
            )
            .first()
        )
        if authenticated_teacher is None:
            return jsonify({"error": "Authenticated teacher is invalid."}), 403
        teacher_ids = [authenticated_teacher_id]
    else:
        return jsonify({
            "error": "You do not have permission to view staff attendance."
        }), 403

    range_start = datetime.combine(start_date, time.min, tzinfo=IST).astimezone(UTC)
    range_end = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=IST).astimezone(UTC)

    records = []
    if teacher_ids:
        records = (
            TeachersAttendanceRecord.query
            .filter(
                TeachersAttendanceRecord.teacher_id.in_(teacher_ids),
                TeachersAttendanceRecord.recorded_at >= range_start,
                TeachersAttendanceRecord.recorded_at < range_end,
            )
            .all()
        )

    holidays = (
        AttendanceHolidays.query
        .filter(
            AttendanceHolidays.school_id == school_id,
            AttendanceHolidays.session_id == academic_session_id,
            AttendanceHolidays.class_id.is_(None),
            AttendanceHolidays.date >= start_date,
            AttendanceHolidays.date <= end_date,
        )
        .all()
    )
    holidays_by_date = {holiday.date: holiday.name for holiday in holidays}

    grouped = {}
    for record in records:
        recorded_at_ist = _as_ist(record.recorded_at)
        date_key = recorded_at_ist.date()
        teacher_key = str(record.teacher_id)
        grouped.setdefault(date_key, {}).setdefault(teacher_key, []).append(record)

    response = {}
    current_date = start_date
    while current_date <= end_date:
        date_key = current_date.isoformat()
        response[date_key] = {}
        official_holiday_name = holidays_by_date.get(current_date)
        is_sunday = current_date.weekday() == 6

        if official_holiday_name:
            holiday_info = {"name": official_holiday_name, "type": "HOLIDAY"}
            day_type = "HOLIDAY"
        elif is_sunday:
            holiday_info = {"name": "Sunday", "type": "WEEKLY_OFF"}
            day_type = "HOLIDAY"
        else:
            holiday_info = None
            day_type = "WORKING_DAY"

        for teacher_id in sorted(teacher_ids):
            teacher_key = str(teacher_id)
            day_records = grouped.get(current_date, {}).get(teacher_key, [])

            earliest = None
            latest = None
            if day_records:
                earliest = min(
                    day_records,
                    key=lambda record: (_as_ist(record.recorded_at), record.id),
                )
                latest = max(
                    day_records,
                    key=lambda record: (_as_ist(record.recorded_at), record.id),
                )

            if earliest is not None and latest is not None:
                attendance_status = "PRESENT"
            elif day_type == "HOLIDAY":
                attendance_status = "NO_ATTENDANCE"
            else:
                attendance_status = "ABSENT"

            response[date_key][teacher_key] = {
                "IN": _serialize_record(earliest) if earliest is not None else None,
                "OUT": _serialize_record(latest) if latest is not None else None,
                "day_type": day_type,
                "holiday": holiday_info,
                "attendance_status": attendance_status,
            }

        current_date += timedelta(days=1)

    return jsonify(response)
