# src/controller/show_marks_api.py


from pprint import pprint

from flask import json, session, request, jsonify, Blueprint, render_template
from sqlalchemy import exists 

from src.controller.auth.login_required import login_required
from src.controller.permissions.permission_required import permission_required
from src.model.ClassAccess import ClassAccess
from src import db

from src.controller.marks.utils.fetch_marks import result_data
from src.controller.marks.utils.format_marks import prepare_marks_format
from src.controller.marks.utils.get_attendance_for_marksheet import get_attendance_for_marksheet
from src.model.ClassData import ClassData
from src.model.TeachersLogin import TeachersLogin
from src.model.Roles import Roles
from src.model.StudentsDB import StudentsDB
from src.model.StudentSessions import StudentSessions
from src.model.SchoolSession import SchoolSession
from src.model.Schools import Schools
from src.controller.utils.encrypt_decrypt import encrypt_student_id, decrypt_student_id


show_marks_bp = Blueprint('show_marks_bp',   __name__)


@show_marks_bp.route('/api/public/marksheet/<token>', methods=['GET'])
def public_marksheet(token):
    student_session_id = decrypt_student_id(token)

    if student_session_id is None:
        return jsonify({'error': 'Invalid marksheet link'}), 404

    student_record = db.session.query(
        StudentSessions,
        StudentsDB,
        ClassData,
        Schools,
    ).join(
        StudentsDB, StudentsDB.id == StudentSessions.student_id
    ).join(
        ClassData, ClassData.id == StudentSessions.class_id
    ).join(
        Schools, Schools.id == StudentsDB.school_id
    ).filter(
        StudentSessions.id == student_session_id,
    ).first()

    if not student_record:
        return jsonify({'error': 'Marksheet not found'}), 404

    student_session, student, class_data, school = student_record

    extra_fields = {
        'StudentsDB': [
            'STUDENTS_NAME', 'DOB', 'FATHERS_NAME', 'MOTHERS_NAME',
            'IMAGE', 'PEN', 'PHONE', 'GENDER', 'ADDRESS',
        ],
        'ClassData': ['CLASS'],
        'StudentSessions': ['ROLL', 'class_id', 'Attendance'],
    }

    try:
        result = result_data(
            school.id,
            student_session.session_id,
            student_session.class_id,
            student_session_ids=[student_session.id],
            extra_fields=extra_fields,
        )
        formatted_result = [prepare_marks_format(item) for item in result]

        attendance_result = formatted_result or [{
            'student': {
                'session_id': student_session.id,
                'class_id': student_session.class_id,
                'Attendance': None,
            }
        }]
        attendance_result = get_attendance_for_marksheet(
            attendance_result,
            student_session.session_id,
            school.id,
        )

        formatted_result = formatted_result or []
        if formatted_result:
            formatted_result[0]['student'].update(attendance_result[0]['student'])

        attendance_data = attendance_result[0]['student']
        present_count = attendance_data.get('Attendance') or 0
        working_days = attendance_data.get('working_days')
        attendance_percentage = None
        if working_days:
            attendance_percentage = round((present_count / working_days) * 100, 2)

        teacher_detail = (
            db.session.query(TeachersLogin.Name, TeachersLogin.Sign)
            .join(ClassAccess, ClassAccess.staff_id == TeachersLogin.id)
            .join(Roles, Roles.id == TeachersLogin.role_id)
            .filter(
                ClassAccess.class_id == student_session.class_id,
                TeachersLogin.status == 'active',
                Roles.role_name.ilike('teacher'),
            )
            .order_by(ClassAccess.granted_at.asc(), ClassAccess.id.asc())
            .first()
        )

        principal_detail = (
            db.session.query(TeachersLogin.Name, TeachersLogin.Sign)
            .join(Roles, Roles.id == TeachersLogin.role_id)
            .filter(
                TeachersLogin.school_id == school.id,
                Roles.role_name.ilike('principal'),
            )
            .first()
        )

        teacher_name, teacher_sign = teacher_detail or ('', '')
        principal_name, principal_sign = principal_detail or ('', '')

        session_year = (
            f'{student_session.session_id}-{str(student_session.session_id + 1)[-2:]}'
        )

        return jsonify({
            'student': {
                'name': student.STUDENTS_NAME,
                'father_name': student.FATHERS_NAME,
                'mother_name': student.MOTHERS_NAME,
                'dob': student.dob_indian,
                'gender': student.GENDER.value if hasattr(student.GENDER, 'value') else student.GENDER,
                'phone': student.PHONE,
                'address': student.ADDRESS,
                'image': student.IMAGE,
                'roll': student_session.ROLL,
                'class': class_data.CLASS,
                'section': class_data.Section,
                'session_year': session_year,
                'student_session_id': student_session.id,
            },
            'attendance': {
                'present': present_count,
                'working_days': working_days,
                'percentage': attendance_percentage,
            },
            'marksheet': formatted_result,
            'school': {
                'name': school.School_Name,
                'address': school.Address,
                'phone': school.Phone,
                'udise': school.UDISE,
                'logo': school.Logo,
                'school_heading_image': school.school_heading_image,
            },
            'session': {
                'session_id': student_session.session_id,
                'logo': school.Logo,
                'school_name': school.School_Name,
            },
            'teacher': {'name': teacher_name or '', 'sign': teacher_sign or ''},
            'principal': {'name': principal_name or '', 'sign': principal_sign or ''},
        })
    except Exception as error:
        return jsonify({'error': f'Unable to load marksheet: {error}'}), 500


@show_marks_bp.route('/show_marks', methods=["GET"])
@login_required
@permission_required('show_marks')
def show_marks():
    user_id = session["user_id"]

    classes = (
        db.session.query(ClassData.id, ClassData.CLASS)
        .join(ClassAccess, ClassAccess.class_id == ClassData.id)
        .join(TeachersLogin, TeachersLogin.id == ClassAccess.staff_id)
        .filter(TeachersLogin.id == user_id)
        .order_by(ClassData.id.asc())
        .all()
    )
    return render_template('marks_management/show_marks.html', Data=None, classes = classes)


@show_marks_bp.route('/api/show_marks', methods=["GET"])
@login_required
@permission_required('show_marks')  # Assuming same permission as single download
def show_marks_api():
    school_id = session["school_id"]
    current_session_id = session["session_id"]
    user_id = session["user_id"]

    try:
        class_id = int(request.args.get("class_id"))
    except (TypeError, ValueError):
        return jsonify({"message": "Invalid class selected."}), 400

    has_access = db.session.query(
        exists().where(ClassAccess.staff_id == user_id)
    ).scalar()

    if not has_access:
        return jsonify({"message": "You are not authorized to access this class."}), 403
    
    extra_fields = {
        "StudentsDB": [
            "STUDENTS_NAME", "DOB", "FATHERS_NAME", "MOTHERS_NAME",
            "IMAGE", "PEN", "PHONE", "GENDER", "ADDRESS",
        ],
        "ClassData": ["CLASS"],
        "StudentSessions": ["ROLL", "class_id", "Attendance"],
    }

    try:
        student_marks_data = result_data(
            school_id,
            current_session_id,
            class_id,
            extra_fields=extra_fields
        )

        student_marks_data = [
            prepare_marks_format(result)
            for result in student_marks_data
        ]

        for student_data in student_marks_data:
            student_session_id = student_data.get("student", {}).get("session_id")
            encrypted_student_id = f"https://schooldigify.com/marksheet/{encrypt_student_id(student_session_id)}"
            student_data.setdefault("student", {})["encrypted_student_id"] = encrypted_student_id


        student_marks_data = get_attendance_for_marksheet(student_marks_data, current_session_id, school_id)

    except Exception as e:
        return jsonify({"message": f"Error fetching marks data: {str(e)}"}), 500

    if not student_marks_data:
        print("No student marks data found for the given class.")
        # html = render_template('marks_management/marks_table.html', student_marks=[], class_empty=True)
        return jsonify({'error': 'No student marks data found for the given class.'}), 403

    teacher_detail = (
        db.session.query(TeachersLogin.Name, TeachersLogin.Sign)
        .join(ClassAccess, ClassAccess.staff_id == TeachersLogin.id)
        .join(Roles, TeachersLogin.role_id == Roles.id)
        .filter(
            ClassAccess.class_id == class_id,
            TeachersLogin.status == 'active',
            Roles.role_name.ilike("teacher"),
        )
        .order_by(ClassAccess.granted_at.asc(), ClassAccess.id.asc())
        .first()
    )

    principal_detail = (
        db.session.query(TeachersLogin.Name, TeachersLogin.Sign)
        .join(Roles, Roles.id == TeachersLogin.role_id)
        .filter(
            TeachersLogin.school_id == school_id,
            Roles.role_name.ilike("principal"),
        )
        .first()
    )

    teacher_name, teacher_sign = teacher_detail or ("", "")
    principal_name, principal_sign = principal_detail or ("", "")

    return jsonify({
        "student_marks": student_marks_data,
        "teacher_name": teacher_name or "",
        "teacher_sign": teacher_sign or "",
        "principal_name": principal_name or "",
        "principal_sign": principal_sign or "",
    })
    