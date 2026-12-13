
import os
import math
import requests

from datetime import datetime
from zoneinfo import ZoneInfo
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, jsonify
)

from werkzeug.security import generate_password_hash, check_password_hash


# =====================================================
# APPLICATION SETTINGS
# =====================================================

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "change-this-secret-before-deployment"
)

app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

FACE_THRESHOLD = 0.48


# =====================================================
# SUPABASE DATABASE CONNECTION
# =====================================================

def db_request(method, table, **kwargs):

    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError(
            "Supabase URL or service role key is missing."
        )

    base_url = SUPABASE_URL.rstrip("/")

    # Remove accidental REST suffix
    if base_url.endswith("/rest/v1"):
        base_url = base_url[:-8].rstrip("/")

    api_url = f"{base_url}/rest/v1/{table}"

    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation"
    }

    try:
        response = requests.request(
            method=method,
            url=api_url,
            headers=headers,
            timeout=25,
            **kwargs
        )

        if not response.ok:
            raise RuntimeError(
                f"Supabase error ({response.status_code}): "
                f"{response.text[:700]}"
            )

        return response.json() if response.text else []

    except requests.exceptions.RequestException as error:
        raise RuntimeError(
            f"Could not connect to Supabase: {error}"
        )


# =====================================================
# TIME SETTINGS
# =====================================================

def current_time():
    return datetime.now(ZoneInfo("Asia/Kolkata"))


# =====================================================
# LOGIN PROTECTION
# =====================================================

def student_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if session.get("role") != "student":
            return redirect(url_for("login"))

        return function(*args, **kwargs)

    return wrapper


def admin_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if session.get("role") != "admin":
            return redirect(url_for("admin_login"))

        return function(*args, **kwargs)

    return wrapper


# =====================================================
# HOME PAGE
# =====================================================

@app.route("/")
def index():
    return render_template("index.html")


# =====================================================
# STUDENT REGISTRATION
# =====================================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        reg_no = request.form.get("reg_no", "").strip()
        name = request.form.get("name", "").strip()
        mobile = request.form.get("mobile", "").strip()
        password = request.form.get("password", "")
        consent = request.form.get("biometric_consent")

        if not all([reg_no, name, mobile, password]):
            flash("Please complete all registration fields.", "error")
            return redirect(url_for("register"))

        if len(password) < 6:
            flash("Password must contain at least 6 characters.", "error")
            return redirect(url_for("register"))

        if consent != "yes":
            flash("Please provide consent for face recognition.", "error")
            return redirect(url_for("register"))

        try:

            existing = db_request(
                "GET",
                "students",
                params={
                    "select": "reg_no",
                    "reg_no": f"eq.{reg_no}",
                    "limit": "1"
                }
            )

            if existing:
                flash("This register number is already registered.", "error")
                return redirect(url_for("register"))

            db_request(
                "POST",
                "students",
                json=[{
                    "reg_no": reg_no,
                    "name": name,
                    "mobile": mobile,
                    "password_hash": generate_password_hash(password),
                    "biometric_consent": True
                }]
            )

            flash(
                "Registration successful! Please log in and enroll your face.",
                "success"
            )

            return redirect(url_for("login"))

        except Exception as error:
            flash(str(error), "error")

    return render_template("register.html")


# =====================================================
# STUDENT LOGIN
# =====================================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        reg_no = request.form.get("reg_no", "").strip()
        password = request.form.get("password", "")

        try:

            students = db_request(
                "GET",
                "students",
                params={
                    "select": "reg_no,name,password_hash",
                    "reg_no": f"eq.{reg_no}",
                    "limit": "1"
                }
            )

            if (
                students
                and check_password_hash(
                    students[0]["password_hash"],
                    password
                )
            ):

                session.clear()

                session.update({
                    "role": "student",
                    "reg_no": students[0]["reg_no"],
                    "name": students[0]["name"]
                })

                return redirect(url_for("student_dashboard"))

            flash("Invalid register number or password.", "error")

        except Exception as error:
            flash(str(error), "error")

    return render_template("login.html")


# =====================================================
# STUDENT DASHBOARD
# =====================================================

@app.route("/student")
@student_required
def student_dashboard():

    try:

        records = db_request(
            "GET",
            "attendance",
            params={
                "select": "date,time,status,method",
                "reg_no": f"eq.{session['reg_no']}",
                "order": "date.desc"
            }
        )

    except Exception as error:

        records = []
        flash(str(error), "error")

    return render_template(
        "student.html",
        records=records
    )


# =====================================================
# STUDENT FACE ENROLLMENT PAGE
# =====================================================

@app.route("/enroll-face")
@student_required
def enroll_face():

    return render_template(
        "face_camera.html",
        mode="enroll"
    )


# =====================================================
# STUDENT FACE SCANNER PAGE
# =====================================================

@app.route("/scan")
@student_required
def student_scan():

    return render_template(
        "face_camera.html",
        mode="scan"
    )


# =====================================================
# ADMIN LOGIN
# =====================================================

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():

    if request.method == "POST":

        username = request.form.get("username", "")
        password = request.form.get("password", "")

        if (
            ADMIN_PASSWORD
            and username == ADMIN_USERNAME
            and password == ADMIN_PASSWORD
        ):

            session.clear()
            session["role"] = "admin"

            return redirect(url_for("admin_dashboard"))

        flash("Invalid admin username or password.", "error")

    return render_template("admin_login.html")


# =====================================================
# ADMIN DASHBOARD
# =====================================================

@app.route("/admin")
@admin_required
def admin_dashboard():

    try:

        students = db_request(
            "GET",
            "students",
            params={
                "select": "reg_no,name,mobile,created_at",
                "order": "created_at.desc"
            }
        )

        attendance = db_request(
            "GET",
            "attendance",
            params={
                "select": "id,reg_no,name,date,time,status,method",
                "order": "date.desc",
                "limit": "100"
            }
        )

    except Exception as error:

        students = []
        attendance = []

        flash(str(error), "error")

    return render_template(
        "admin.html",
        students=students,
        attendance=attendance
    )


# =====================================================
# ADMIN FACE SCANNER PAGE
# =====================================================

@app.route("/admin/scan")
@admin_required
def admin_scan():

    return render_template(
        "face_camera.html",
        mode="scan"
    )


# =====================================================
# MANUAL ATTENDANCE
# =====================================================

@app.route("/admin/attendance", methods=["POST"])
@admin_required
def mark_attendance():

    reg_no = request.form.get("reg_no", "").strip()

    if not reg_no:
        flash("Enter a register number.", "error")
        return redirect(url_for("admin_dashboard"))

    try:

        students = db_request(
            "GET",
            "students",
            params={
                "select": "reg_no,name",
                "reg_no": f"eq.{reg_no}",
                "limit": "1"
            }
        )

        if not students:

            flash("Student not found.", "error")

        else:

            now = current_time()

            existing = db_request(
                "GET",
                "attendance",
                params={
                    "select": "id",
                    "reg_no": f"eq.{reg_no}",
                    "date": f"eq.{now.strftime('%Y-%m-%d')}",
                    "limit": "1"
                }
            )

            if existing:

                flash("Attendance already recorded today.", "error")

            else:

                db_request(
                    "POST",
                    "attendance",
                    json=[{
                        "reg_no": reg_no,
                        "name": students[0]["name"],
                        "date": now.strftime("%Y-%m-%d"),
                        "time": now.strftime("%H:%M:%S"),
                        "status": "Present",
                        "method": "Admin"
                    }]
                )

                flash("Attendance recorded successfully.", "success")

    except Exception as error:
        flash(str(error), "error")

    return redirect(url_for("admin_dashboard"))


# =====================================================
# FACE DESCRIPTOR VALIDATION
# =====================================================

def validate_descriptor(descriptor):

    if not isinstance(descriptor, list) or len(descriptor) != 128:
        return None

    try:

        values = [float(value) for value in descriptor]

        if not all(math.isfinite(value) for value in values):
            return None

        return values

    except (ValueError, TypeError):
        return None


def face_distance(first, second):

    return math.sqrt(
        sum(
            (a - b) ** 2
            for a, b in zip(first, second)
        )
    )


# =====================================================
# SAVE STUDENT FACE
# =====================================================

@app.route("/api/face/enroll", methods=["POST"])
@student_required
def api_face_enroll():

    data = request.get_json(silent=True) or {}

    descriptor = validate_descriptor(
        data.get("descriptor")
    )

    if descriptor is None:
        return jsonify({
            "success": False,
            "message": "Invalid face descriptor."
        }), 400

    try:

        students = db_request(
            "GET",
            "students",
            params={
                "select": "reg_no,biometric_consent",
                "reg_no": f"eq.{session['reg_no']}",
                "limit": "1"
            }
        )

        if not students:
            return jsonify({
                "success": False,
                "message": "Student account not found."
            }), 404

        if not students[0].get("biometric_consent"):
            return jsonify({
                "success": False,
                "message": "Face recognition consent is required."
            }), 403

        db_request(
            "PATCH",
            "students",
            params={
                "reg_no": f"eq.{session['reg_no']}"
            },
            json={
                "face_descriptor": descriptor
            }
        )

        return jsonify({
            "success": True,
            "message": "Face enrollment saved successfully."
        })

    except Exception as error:

        return jsonify({
            "success": False,
            "message": str(error)
        }), 500


# =====================================================
# FACE RECOGNITION AND ATTENDANCE
# =====================================================

@app.route("/api/face/recognize", methods=["POST"])
def api_face_recognize():

    role = session.get("role")

    if role not in ["student", "admin"]:
        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401

    data = request.get_json(silent=True) or {}

    descriptor = validate_descriptor(
        data.get("descriptor")
    )

    if descriptor is None:
        return jsonify({
            "success": False,
            "message": "Invalid face data."
        }), 400

    try:

        if role == "student":

            students = db_request(
                "GET",
                "students",
                params={
                    "select": "reg_no,name,face_descriptor",
                    "reg_no": f"eq.{session['reg_no']}",
                    "limit": "1"
                }
            )

        else:

            students = db_request(
                "GET",
                "students",
                params={
                    "select": "reg_no,name,face_descriptor",
                    "face_descriptor": "not.is.null",
                    "limit": "500"
                }
            )

        best_student = None
        best_distance = float("inf")

        for student in students:

            saved_descriptor = validate_descriptor(
                student.get("face_descriptor")
            )

            if saved_descriptor is None:
                continue

            distance = face_distance(
                descriptor,
                saved_descriptor
            )

            if distance < best_distance:

                best_distance = distance
                best_student = student

        if best_student is None or best_distance > FACE_THRESHOLD:

            return jsonify({
                "success": False,
                "message": "Face not recognized. Please try again."
            }), 404

        reg_no = best_student["reg_no"]
        now = current_time()
        today = now.strftime("%Y-%m-%d")

        existing = db_request(
            "GET",
            "attendance",
            params={
                "select": "id",
                "reg_no": f"eq.{reg_no}",
                "date": f"eq.{today}",
                "limit": "1"
            }
        )

        if existing:

            return jsonify({
                "success": False,
                "message": "Attendance already marked today.",
                "name": best_student["name"]
            }), 409

        db_request(
            "POST",
            "attendance",
            json=[{
                "reg_no": reg_no,
                "name": best_student["name"],
                "date": today,
                "time": now.strftime("%H:%M:%S"),
                "status": "Present",
                "method": "Face Recognition"
            }]
        )

        return jsonify({
            "success": True,
            "message": "Attendance recorded successfully!",
            "name": best_student["name"],
            "reg_no": reg_no,
            "time": now.strftime("%H:%M:%S")
        })

    except Exception as error:

        return jsonify({
            "success": False,
            "message": str(error)
        }), 500


# =====================================================
# LOGOUT
# =====================================================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("index"))


# =====================================================
# ERROR HANDLING
# =====================================================

@app.errorhandler(404)
def page_not_found(error):

    return render_template("error.html"), 404


@app.errorhandler(413)
def file_too_large(error):

    return "Request too large.", 413


# =====================================================
# START APPLICATION
# =====================================================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000))
    )
