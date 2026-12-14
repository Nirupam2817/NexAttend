"""
NexAttend - Smart Attendance Management System
Flask + Supabase backend.

Environment variables (set these in Render > Environment):
    SUPABASE_URL        your Supabase project URL
    SUPABASE_KEY        your Supabase *service role* key (keep it secret, server only)
    SECRET_KEY          any long random string, used to sign login sessions
    ADMIN_USERNAME      admin login name
    ADMIN_PASSWORD      admin login password
"""
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import (Flask, jsonify, redirect, render_template, request,
                   session, url_for)
from supabase import create_client
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-in-render")
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 2 MB per request
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = bool(os.environ.get("RENDER"))  # HTTPS on Render

supabase = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])

# Two faces count as the same person when their distance is below this value.
# Lower = stricter. 0.45 to 0.55 is the usual range for face-api.js.
FACE_MATCH_THRESHOLD = 0.5

IST = timezone(timedelta(hours=5, minutes=30))


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def today_ist():
    return datetime.now(IST).date().isoformat()


def normalise_roll(value):
    return (value or "").strip().upper()


def normalise_mobile(value):
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return "+91" + digits if re.fullmatch(r"[6-9]\d{9}", digits) else None


def valid_descriptor(desc):
    return (
        isinstance(desc, list)
        and len(desc) == 128
        and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in desc)
    )


def euclidean(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def get_student(student_id):
    res = supabase.table("students").select("*").eq("id", student_id).limit(1).execute()
    return res.data[0] if res.data else None


def student_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("student_id"):
            if request.path.startswith("/api/"):
                return jsonify(message="Please log in first."), 401
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login"))
        return view(*args, **kwargs)
    return wrapper


# --------------------------------------------------------------------------
# Public pages
# --------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/healthz")
def healthz():
    return "ok", 200


@app.route("/register")
def register():
    return render_template("register.html")


# --------------------------------------------------------------------------
# Registration API (called by templates/register.html)
# --------------------------------------------------------------------------
@app.route("/api/register", methods=["POST"])
def api_register():
    d = request.get_json(silent=True) or {}

    name = (d.get("name") or "").strip()
    roll = normalise_roll(d.get("rollNo"))
    mobile = normalise_mobile(d.get("mobile"))
    password = d.get("password") or ""
    descriptor = d.get("faceDescriptor")
    photo = d.get("facePhoto")

    if len(name) < 2:
        return jsonify(message="Enter your full name."), 400
    if not re.fullmatch(r"[A-Z0-9\-/]{3,25}", roll):
        return jsonify(message="Enter a valid register number."), 400
    if not mobile:
        return jsonify(message="Enter a valid 10-digit mobile number."), 400
    if len(password) < 8:
        return jsonify(message="Password must be at least 8 characters."), 400
    if not valid_descriptor(descriptor):
        return jsonify(message="Face data is invalid. Please scan your face again."), 400
    if not d.get("consentFace"):
        return jsonify(message="Face data consent is required to register."), 400
    if not (isinstance(photo, str) and photo.startswith("data:image/jpeg;base64,") and len(photo) < 300_000):
        photo = None

    try:
        existing = supabase.table("students").select("id").eq("roll_no", roll).limit(1).execute()
        if existing.data:
            return jsonify(message="This register number is already registered."), 409

        supabase.table("students").insert({
            "name": name,
            "roll_no": roll,
            "mobile": mobile,
            "password_hash": generate_password_hash(password),
            "face_descriptor": descriptor,
            "face_photo": photo,
            "whatsapp_consent": bool(d.get("consentWhatsapp")),
        }).execute()
    except Exception:
        app.logger.exception("Registration failed")
        return jsonify(message="Could not save your registration. Please try again."), 500

    return jsonify(message="ok"), 200


# --------------------------------------------------------------------------
# Student login / dashboard
# --------------------------------------------------------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    # accepts either an HTML form or JSON; field names can be roll_no / rollNo / roll
    data = request.get_json(silent=True) or request.form
    roll = normalise_roll(data.get("roll_no") or data.get("rollNo") or data.get("roll"))
    password = data.get("password") or ""

    student = None
    try:
        res = supabase.table("students").select("*").eq("roll_no", roll).limit(1).execute()
        student = res.data[0] if res.data else None
    except Exception:
        app.logger.exception("Login lookup failed")

    if not student or not check_password_hash(student["password_hash"], password):
        message = "Register number or password is incorrect."
        if request.is_json:
            return jsonify(message=message), 401
        return render_template("login.html", error=message), 401

    session.clear()
    session["student_id"] = student["id"]
    if request.is_json:
        return jsonify(message="ok", redirect=url_for("student_dashboard"))
    return redirect(url_for("student_dashboard"))


@app.route("/student")
@student_required
def student_dashboard():
    student = get_student(session["student_id"])
    if not student:
        session.clear()
        return redirect(url_for("login"))

    records = []
    try:
        res = (supabase.table("attendance").select("attendance_date, marked_at")
               .eq("student_id", student["id"])
               .order("attendance_date", desc=True).limit(90).execute())
        records = res.data or []
    except Exception:
        app.logger.exception("Could not load attendance records")

    marked_today = any(r["attendance_date"] == today_ist() for r in records)
    # never send the password hash or face data to the template
    safe_student = {k: student.get(k) for k in ("id", "name", "roll_no", "mobile", "face_photo")}
    return render_template("student.html", student=safe_student,
                           records=records, marked_today=marked_today)


@app.route("/attendance")
@student_required
def attendance_page():
    """Camera page where a student scans their face to mark attendance."""
    student = get_student(session["student_id"])
    safe_student = {k: student.get(k) for k in ("id", "name", "roll_no")} if student else {}
    return render_template("face_camera.html", student=safe_student)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# --------------------------------------------------------------------------
# Attendance API: the browser sends a fresh face descriptor, the server
# compares it with the one saved at registration and marks the student present.
# --------------------------------------------------------------------------
@app.route("/api/attendance/mark", methods=["POST"])
@student_required
def api_mark_attendance():
    d = request.get_json(silent=True) or {}
    probe = d.get("faceDescriptor")
    if not valid_descriptor(probe):
        return jsonify(message="Face data is invalid. Please scan again."), 400

    student = get_student(session["student_id"])
    if not student:
        session.clear()
        return jsonify(message="Account not found."), 404

    stored = student.get("face_descriptor")
    if isinstance(stored, str):
        stored = json.loads(stored)
    if not valid_descriptor(stored):
        return jsonify(message="No face is registered for this account."), 400

    if euclidean(probe, stored) > FACE_MATCH_THRESHOLD:
        return jsonify(message="Face did not match. Look at the camera and try again."), 403

    today = today_ist()
    try:
        already = (supabase.table("attendance").select("id")
                   .eq("student_id", student["id"]).eq("attendance_date", today)
                   .limit(1).execute())
        if already.data:
            return jsonify(message="Your attendance is already marked for today.", alreadyMarked=True), 200

        supabase.table("attendance").insert({
            "student_id": student["id"],
            "attendance_date": today,
            "marked_at": datetime.now(timezone.utc).isoformat(),
        }).execute()
    except Exception:
        app.logger.exception("Could not mark attendance")
        return jsonify(message="Could not save attendance. Please try again."), 500

    return jsonify(message="Attendance marked. Thank you, %s." % student["name"]), 200


# --------------------------------------------------------------------------
# Admin
# --------------------------------------------------------------------------
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "GET":
        return render_template("admin_login.html")

    username = (request.form.get("username") or "").strip()
    password = request.form.get("password") or ""
    expected_user = os.environ.get("ADMIN_USERNAME")
    expected_pass = os.environ.get("ADMIN_PASSWORD")

    if expected_user and expected_pass and username == expected_user and password == expected_pass:
        session.clear()
        session["is_admin"] = True
        return redirect(url_for("admin_dashboard"))
    return render_template("admin_login.html", error="Incorrect username or password."), 401


@app.route("/admin")
@admin_required
def admin_dashboard():
    students, present_ids = [], set()
    try:
        students = (supabase.table("students")
                    .select("id, name, roll_no, mobile, created_at")
                    .order("roll_no").execute().data or [])
        today_rows = (supabase.table("attendance").select("student_id")
                      .eq("attendance_date", today_ist()).execute().data or [])
        present_ids = {r["student_id"] for r in today_rows}
    except Exception:
        app.logger.exception("Could not load admin data")

    for s in students:
        s["present_today"] = s["id"] in present_ids
    return render_template("admin.html", students=students, date=today_ist(),
                           present_count=len(present_ids), total=len(students))


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


# --------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------
@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="That page does not exist."), 404


@app.errorhandler(500)
def server_error(_):
    return render_template("error.html", code=500, message="Something went wrong on our side."), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
