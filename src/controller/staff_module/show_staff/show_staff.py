from datetime import datetime, timedelta, timezone
from collections import Counter

from flask import Blueprint, current_app, jsonify, request, session
from sqlalchemy import distinct, func
from datetime import datetime, timedelta, timezone


from src import db
from src.controller.auth.login_required import login_required
from src.controller.permissions.permission_required import permission_required
from src.model.ClassAccess import ClassAccess
from src.model.ClassData import ClassData
from src.model.FingerprintDeviceCommands import FingerprintDeviceCommands
from src.model.FingerprintDevices import FingerprintDevices
from src.model.FingerprintEnrollments import FingerprintEnrollments
from src.model.Roles import Roles
from src.model.TeachersLogin import TeachersLogin
from src.mqtt.topics import device_commands
from src.controller.staff_module.show_staff.handle_enroll_fingerprint import handle_enroll_staff_fingerprint
from src.controller.staff_module.show_staff.handle_fingerprint_delete import handle_delete_staff_fingerprint

show_staff_bp = Blueprint("show_staff_bp", __name__)

@show_staff_bp.route("/api/get_all_staff", methods=["GET"])
@login_required
@permission_required("show_staff")
def get_staff():

    school_id = session["school_id"]

    teachers = (
        db.session.query(
            TeachersLogin,
            Roles.role_name.label("role_name"),
            func.array_remove(
                func.array_agg(distinct(ClassData.CLASS)), None
            ).label("accessible_classes"),
            func.count(distinct(ClassData.id)).label("total_accessible_classes"),
        )
        .join(Roles, TeachersLogin.role_id == Roles.id)
        .outerjoin(ClassAccess, TeachersLogin.id == ClassAccess.staff_id)
        .outerjoin(ClassData, ClassAccess.class_id == ClassData.id)
        .filter(TeachersLogin.school_id == school_id)
        .group_by(TeachersLogin.id, Roles.role_name)
        .order_by(TeachersLogin.role_id)
        .all()
    )

    total_classes = (
        db.session.query(func.count(ClassData.id))
        .filter(ClassData.school_id == school_id)
        .scalar()
    )

    role_names = [role for (_, role, _, _) in teachers]
    counts = Counter(role_names)

    admin_roles = {"Manager", "Principal", "Vice Principal", "Admin"}

    teachers_count = counts.get("Teacher", 0)
    administrator_count = sum(counts.get(r, 0) for r in admin_roles)
    helper_staff_count = len(teachers) - teachers_count - administrator_count

    staff = []

    for teacher, role_name, accessible_classes, total_accessible_classes in teachers:

        image = (
            f"https://lh3.googleusercontent.com/d/{teacher.image}=s100"
            if teacher.image
            else None
        )

        staff.append(
            {
                "id": teacher.id,
                "name": teacher.Name,
                "email": teacher.email,
                "status": teacher.status,
                "gender": teacher.gender,
                "qualification": teacher.qualification,
                "role_name": role_name,
                "image": image,
                "accessible_classes": accessible_classes or [],
                "total_accessible_classes": total_accessible_classes,
            }
        )

    return jsonify(
        {
            "summary": {
                "total_staff": len(staff),
                "teachers": teachers_count,
                "administrators": administrator_count,
                "support_staff": helper_staff_count,
                "total_classes": total_classes,
            },
            "staff": staff,
        }
    )


def _get_staff_teacher(teacher_id, school_id):
    return db.session.query(TeachersLogin).filter(
        TeachersLogin.id == teacher_id,
        TeachersLogin.school_id == school_id,
    ).first()

@show_staff_bp.route("/api/get_staff_fingerprints", methods=["GET"])
@login_required
@permission_required("show_staff")
def get_staff_fingerprints():
    teacher_id = request.args.get("staff_id", type=int)
    if not teacher_id:
        return jsonify({"error": "staff_id is required."}), 400

    school_id = session["school_id"]
    if not _get_staff_teacher(teacher_id, school_id):
        return jsonify({"error": "Staff member not found."}), 404

    status = request.args.get("status", "active").lower()
    if status not in {"active", "deleted"}:
        return jsonify({"error": "Invalid fingerprint status."}), 400

    enrollments = db.session.query(FingerprintEnrollments).filter(
        FingerprintEnrollments.teacher_id == teacher_id,
        FingerprintEnrollments.status == status,
    ).order_by(FingerprintEnrollments.enrolled_at.desc()).all()

    return jsonify({"fingerprints": [
        {
            "id": enrollment.id,
            "finger_name": enrollment.finger_name,
            "sensor_finger_id": enrollment.sensor_finger_id,
            "enrolled_at": enrollment.enrolled_at.isoformat() if enrollment.enrolled_at else None,
        }
        for enrollment in enrollments
    ]})


@show_staff_bp.route("/api/enroll_staff_fingerprint", methods=["POST"])
@login_required
@permission_required("show_staff")
def enroll_staff_fingerprint():
    return handle_enroll_staff_fingerprint()


@show_staff_bp.route("/api/delete_staff_fingerprint", methods=["POST"])
@login_required
@permission_required("show_staff")
def delete_staff_fingerprint():
    return handle_delete_staff_fingerprint()


@show_staff_bp.route(
    "/api/fingerprint-command/<int:command_id>/status",
    methods=["GET"]
)
@login_required
@permission_required("show_staff")
def fingerprint_command_status(command_id):

    school_id = session["school_id"]

    command = db.session.get(
        FingerprintDeviceCommands, command_id
    )

    if not command:
        return jsonify({"error": "Command not found"}), 404

    # Verify that this command belongs to the current school.
    # Adjust school_id below if your device model uses a different field.
    if command.device.school_id != school_id:
        return jsonify({"error": "Unauthorized"}), 403

    # Automatically expire unfinished commands.
    if (
        command.status in ("PENDING", "CLAIMED")
        and command.expires_at
        and datetime.now(timezone.utc) >= command.expires_at
    ):
        command.status = "EXPIRED"
        command.completed_at = datetime.now(timezone.utc)
        db.session.commit()

    return jsonify({
        "command_id": command.id,
        "status": command.status,
        "result": command.result
    }), 200