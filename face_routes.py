"""
Face recognition add-on for NexAttend (Flask + Supabase).

In app.py add ONLY these two lines (after `app = Flask(...)`):
    from face_routes import face_bp
    app.register_blueprint(face_bp)

Needs env vars on Render: SUPABASE_URL, SUPABASE_KEY
Needs in requirements.txt: supabase
"""
import math
import os
from datetime import datetime

from flask import Blueprint, jsonify, render_template, request, session
from supabase import create_client

face_bp = Blueprint("face", __name__, url_prefix="/face")

sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])

MATCH_THRESHOLD = 0.5  # lower = stricter (0.4 strict, 0.6 loose)

# >>> Change these two if your login code uses different session names <<<
SESSION_ID_KEY = "student_id"
SESSION_NAME_KEY = "student_name"


def distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def valid_descriptor(d):
    return (
        isinstance(d, list)
        and len(d) == 128
        and all(isinstance(x, (int, float)) for x in d)
    )


@face_bp.route("/register")
def register_page():
    if SESSION_ID_KEY not in session:
        return "Please register or log in first.", 401
    return render_template("face_register.html")


@face_bp.route("/attendance")
def attendance_page():
    return render_template("face_attendance.html")


@face_bp.route("/api/register", methods=["POST"])
def api_register():
    student_id = session.get(SESSION_ID_KEY)
    if not student_id:
        return jsonify(ok=False, message="Not logged in."), 401

    descriptor = (request.get_json(silent=True) or {}).get("descriptor")
    if not valid_descriptor(descriptor):
        return jsonify(ok=False, message="Invalid face data."), 400

    sb.table("face_data").upsert(
        {
            "student_id": str(student_id),
            "name": session.get(SESSION_NAME_KEY, ""),
            "descriptor": descriptor,
        }
    ).execute()
    return jsonify(ok=True, message="Face registered successfully.")


@face_bp.route("/api/attendance", methods=["POST"])
def api_attendance():
    descriptor = (request.get_json(silent=True) or {}).get("descriptor")
    if not valid_descriptor(descriptor):
        return jsonify(ok=False, message="Invalid face data."), 400

    rows = sb.table("face_data").select("student_id,name,descriptor").execute().data

    best, best_dist = None, 999
    for row in rows:
        d = distance(descriptor, row["descriptor"])
        if d < best_dist:
            best, best_dist = row, d

    if best is None or best_dist > MATCH_THRESHOLD:
        return jsonify(ok=False, message="Face not recognised.")

    today = datetime.now().strftime("%Y-%m-%d")
    existing = (
        sb.table("face_attendance")
        .select("id")
        .eq("student_id", best["student_id"])
        .eq("date", today)
        .execute()
        .data
    )
    if existing:
        message, already = "Attendance already marked today.", True
    else:
        sb.table("face_attendance").insert(
            {
                "student_id": best["student_id"],
                "date": today,
                "time": datetime.now().strftime("%H:%M:%S"),
            }
        ).execute()
        message, already = "Attendance marked.", False

    return jsonify(
        ok=True,
        already=already,
        message=message,
        student_id=best["student_id"],
        name=best["name"],
    )
