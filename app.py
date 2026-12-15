import os
import math
import requests
from datetime import datetime
from zoneinfo import ZoneInfo
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-before-deployment")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
FACE_MATCH_THRESHOLD = float(os.environ.get("FACE_MATCH_THRESHOLD", "0.48"))
WHATSAPP_TOKEN = os.environ.get("WHATSAPP_ACCESS_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_API_VERSION = os.environ.get("WHATSAPP_API_VERSION", "v27.0")
WHATSAPP_TEMPLATE_NAME = os.environ.get("WHATSAPP_TEMPLATE_NAME", "nexattend_absence_notice")
WHATSAPP_TEMPLATE_LANGUAGE = os.environ.get("WHATSAPP_TEMPLATE_LANGUAGE", "en_US")


def db_request(method, table, **kwargs):
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("Supabase is not configured. Check SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in Render.")
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation"
    }
    response = requests.request(method, url, headers=headers, timeout=25, **kwargs)
    if not response.ok:
        raise RuntimeError(f"Supabase {response.status_code}: {response.text[:700]}")
    return response.json() if response.text else []


def student_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if session.get("role") != "student":
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper


def valid_descriptor(value):
    if not isinstance(value, list) or len(value) != 128:
        return False
    try:
        return all(math.isfinite(float(x)) for x in value)
    except (TypeError, ValueError):
        return False


def face_distance(first, second):
    return math.sqrt(sum((float(a) - float(b)) ** 2 for a, b in zip(first, second)))


def india_now():
    return datetime.now(ZoneInfo("Asia/Kolkata"))


def normalize_whatsapp_number(raw_number):
    """Return an international-format number without +, spaces or punctuation."""
    digits = "".join(ch for ch in str(raw_number or "") if ch.isdigit())
    if len(digits) == 10:  # Indian mobile number entered without country code
        digits = "91" + digits
    if not (8 <= len(digits) <= 15):
        raise ValueError("Mobile number must include a valid country code, for example +919876543210.")
    return digits


def send_absence_whatsapp(student, date_text):
    if not WHATSAPP_TOKEN or not WHATSAPP_PHONE_NUMBER_ID:
        raise RuntimeError("WhatsApp is not configured. Add WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID in Render.")
    to_number = normalize_whatsapp_number(student.get("mobile"))
    url = f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/{WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {"Authorization": f"Bearer {WHATSAPP_TOKEN}", "Content-Type": "application/json"}
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_number,
        "type": "template",
        "template": {
            "name": WHATSAPP_TEMPLATE_NAME,
            "language": {"code": WHATSAPP_TEMPLATE_LANGUAGE},
            "components": [{"type": "body", "parameters": [
                {"type": "text", "text": str(student.get("name", "Student"))},
                {"type": "text", "text": date_text}
            ]}]
        }
    }
    response = requests.post(url, headers=headers, json=payload, timeout=30)
    if not response.ok:
        try:
            detail = response.json().get("error", {}).get("message", response.text)
        except ValueError:
            detail = response.text
        raise RuntimeError(f"WhatsApp API {response.status_code}: {str(detail)[:350]}")
    data = response.json()
    messages = data.get("messages", [])
    return messages[0].get("id", "") if messages else ""


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        reg_no = request.form.get("reg_no", "").strip()
        name = request.form.get("name", "").strip()
        mobile = request.form.get("mobile", "").strip()
        password = request.form.get("password", "")
        consent = request.form.get("biometric_consent")
        descriptor_text = request.form.get("face_descriptor", "")
        try:
            import json
            descriptor = json.loads(descriptor_text) if descriptor_text else None
        except (TypeError, ValueError):
            descriptor = None

        if not all([reg_no, name, mobile, password]) or consent != "yes":
            flash("Complete all fields and agree to face-data processing to continue.", "error")
            return redirect(url_for("register"))
        if not valid_descriptor(descriptor):
            flash("Your face was not captured. Allow the camera, keep your face clearly visible, and wait for Face captured successfully before registering.", "error")
            return redirect(url_for("register"))
        try:
            db_request("POST", "students", json=[{
                "reg_no": reg_no, "name": name, "mobile": mobile,
                "password_hash": generate_password_hash(password),
                "biometric_consent": True,
                "face_descriptor": descriptor,
                "whatsapp_opt_in": request.form.get("whatsapp_opt_in") == "yes"
            }])
            flash("Registration and face registration completed successfully. Please log in.", "success")
            return redirect(url_for("login"))
        except Exception as exc:
            if "23505" in str(exc) or "duplicate key" in str(exc).lower():
                flash("This register number is already registered. Please log in instead.", "error")
            else:
                flash(str(exc), "error")
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        reg_no = request.form.get("reg_no", "").strip()
        password = request.form.get("password", "")
        try:
            rows = db_request("GET", "students", params={
                "select": "reg_no,name,password_hash,biometric_consent",
                "reg_no": f"eq.{reg_no}", "limit": "1"
            })
            if rows and check_password_hash(rows[0]["password_hash"], password):
                session.clear()
                session.update(role="student", reg_no=rows[0]["reg_no"], name=rows[0]["name"])
                return redirect(url_for("student_dashboard"))
            flash("Invalid register number or password.", "error")
        except Exception as exc:
            flash(str(exc), "error")
    return render_template("login.html")


@app.route("/student")
@student_required
def student_dashboard():
    try:
        records = db_request("GET", "attendance", params={
            "select": "date,time,status,method", "reg_no": f"eq.{session['reg_no']}", "order": "date.desc,time.desc"
        })
        student = db_request("GET", "students", params={
            "select": "face_descriptor,whatsapp_opt_in", "reg_no": f"eq.{session['reg_no']}", "limit": "1"
        })
        face_registered = bool(student and student[0].get("face_descriptor"))
        whatsapp_opt_in = bool(student and student[0].get("whatsapp_opt_in"))
    except Exception as exc:
        records, face_registered, whatsapp_opt_in = [], False, False
        flash(str(exc), "error")
    return render_template("student.html", records=records, face_registered=face_registered,
                           whatsapp_opt_in=whatsapp_opt_in)


@app.route("/student/whatsapp-consent", methods=["GET", "POST"])
@student_required
def update_whatsapp_consent():
    if request.method == "GET":
        return redirect(url_for("student_dashboard"))
    opted_in = request.form.get("whatsapp_opt_in") == "yes"
    try:
        db_request("PATCH", "students", params={"reg_no": f"eq.{session['reg_no']}"},
                   json={"whatsapp_opt_in": opted_in})
        flash("WhatsApp attendance notifications enabled." if opted_in else
              "WhatsApp attendance notifications disabled.", "success")
    except Exception as exc:
        flash(f"Could not update WhatsApp preference: {exc}", "error")
    return redirect(url_for("student_dashboard"))


# ---------------------------------------------------------------
# Student marks their OWN attendance with their face
# ---------------------------------------------------------------
@app.route("/student/scan")
@student_required
def student_scan():
    face_registered = False
    try:
        rows = db_request("GET", "students", params={
            "select": "face_descriptor", "reg_no": f"eq.{session['reg_no']}", "limit": "1"
        })
        face_registered = bool(rows and valid_descriptor(rows[0].get("face_descriptor")))
    except Exception as exc:
        flash(str(exc), "error")
    return render_template("student_scan.html", face_registered=face_registered, name=session.get("name", ""))


@app.route("/api/face/self-attendance", methods=["GET", "POST"])
@student_required
def api_face_self_attendance():
    """A logged-in student marks their OWN attendance. The scanned face is compared
    only against that student's saved face, so nobody can mark someone else present."""
    if request.method == "GET":
        return redirect(url_for("student_scan"))
    payload = request.get_json(silent=True) or {}
    descriptor = payload.get("descriptor")
    if not valid_descriptor(descriptor):
        return jsonify(ok=False, recognized=False, message="No clear face detected. Look at the camera."), 400
    try:
        reg_no, name = session["reg_no"], session.get("name", "")
        rows = db_request("GET", "students", params={
            "select": "face_descriptor,biometric_consent", "reg_no": f"eq.{reg_no}", "limit": "1"
        })
        saved = rows[0].get("face_descriptor") if rows else None
        if not rows or not rows[0].get("biometric_consent") or not valid_descriptor(saved):
            return jsonify(ok=True, recognized=False, message="No face registered for your account.")

        if face_distance(descriptor, saved) > FACE_MATCH_THRESHOLD:
            return jsonify(ok=True, recognized=False, message="Face does not match your account. Try again.")

        now = india_now()
        date_text = now.strftime("%Y-%m-%d")
        existing = db_request("GET", "attendance", params={
            "select": "id", "reg_no": f"eq.{reg_no}", "date": f"eq.{date_text}", "limit": "1"
        })
        if existing:
            return jsonify(ok=True, recognized=True, already_present=True, name=name,
                           message="You are already marked Present today.")
        try:
            db_request("POST", "attendance", json=[{
                "reg_no": reg_no, "name": name, "date": date_text,
                "time": now.strftime("%H:%M:%S"), "status": "Present", "method": "Face Recognition"
            }])
        except Exception as exc:
            if "23505" in str(exc) or "duplicate key" in str(exc).lower():
                return jsonify(ok=True, recognized=True, already_present=True, name=name,
                               message="You are already marked Present today.")
            raise
        return jsonify(ok=True, recognized=True, already_present=False, name=name,
                       message=f"Attendance marked PRESENT for {name}.")
    except Exception as exc:
        return jsonify(ok=False, recognized=False, message=str(exc)), 500


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if ADMIN_PASSWORD and request.form.get("username") == ADMIN_USERNAME and request.form.get("password") == ADMIN_PASSWORD:
            session.clear()
            session["role"] = "admin"
            return redirect(url_for("admin_dashboard"))
        flash("Invalid admin credentials. Check ADMIN_USERNAME and ADMIN_PASSWORD in Render.", "error")
    return render_template("admin_login.html")


@app.route("/admin")
@admin_required
def admin_dashboard():
    today = india_now().strftime("%Y-%m-%d")
    students, attendance, absent_students, present_students = [], [], [], []
    try:
        students = db_request("GET", "students", params={
            "select": "reg_no,name,mobile,created_at,face_descriptor,whatsapp_opt_in", "order": "created_at.desc", "limit": "2000"
        })
        attendance = db_request("GET", "attendance", params={
            "select": "id,reg_no,name,date,time,status,method", "order": "date.desc,time.desc", "limit": "2000"
        })
        for student in students:
            student["face_registered"] = bool(student.pop("face_descriptor", None))
        present_rows = db_request("GET", "attendance", params={
            "select": "reg_no", "date": f"eq.{today}", "status": "eq.Present", "limit": "2000"
        })
        present_reg_nos = {row["reg_no"] for row in present_rows}
        present_students = [st for st in students if st["reg_no"] in present_reg_nos]
        absent_students = [st for st in students if st["reg_no"] not in present_reg_nos]
        sent_rows = db_request("GET", "whatsapp_notifications", params={
            "select": "reg_no,status", "date": f"eq.{today}", "status": "eq.sent", "limit": "2000"
        })
        already_notified = {row["reg_no"] for row in sent_rows}
        for st in absent_students:
            st["notification_sent"] = st["reg_no"] in already_notified
    except Exception as exc:
        flash(str(exc), "error")
    return render_template("admin.html", students=students, attendance=attendance,
                           absent_students=absent_students, present_students=present_students,
                           today=today, present_count=len(present_students), absent_count=len(absent_students))

# ---------------------------------------------------------------
# Admin can mark a student Present manually, and delete a student
# ---------------------------------------------------------------
@app.route("/admin/mark-present", methods=["GET", "POST"])
@admin_required
def admin_mark_present():
    if request.method == "GET":
        return redirect(url_for("admin_dashboard"))
    reg_no = request.form.get("reg_no", "").strip()
    if not reg_no:
        flash("No student selected.", "error")
        return redirect(url_for("admin_dashboard"))
    try:
        rows = db_request("GET", "students", params={
            "select": "reg_no,name", "reg_no": f"eq.{reg_no}", "limit": "1"
        })
        if not rows:
            flash("Student not found.", "error")
            return redirect(url_for("admin_dashboard"))
        student = rows[0]
        now = india_now()
        date_text = now.strftime("%Y-%m-%d")
        existing = db_request("GET", "attendance", params={
            "select": "id", "reg_no": f"eq.{reg_no}", "date": f"eq.{date_text}", "limit": "1"
        })
        if existing:
            flash(f"{student['name']} is already marked Present today.", "success")
        else:
            db_request("POST", "attendance", json=[{
                "reg_no": reg_no, "name": student["name"], "date": date_text,
                "time": now.strftime("%H:%M:%S"), "status": "Present", "method": "Manual (Admin)"
            }])
            flash(f"{student['name']} marked Present.", "success")
    except Exception as exc:
        flash(f"Could not mark attendance: {exc}", "error")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/delete-student", methods=["GET", "POST"])
@admin_required
def admin_delete_student():
    if request.method == "GET":
        return redirect(url_for("admin_dashboard"))
    reg_no = request.form.get("reg_no", "").strip()
    if not reg_no:
        flash("No student selected.", "error")
        return redirect(url_for("admin_dashboard"))
    try:
        # remove the student's related records first, then the student
        db_request("DELETE", "attendance", params={"reg_no": f"eq.{reg_no}"})
        try:
            db_request("DELETE", "whatsapp_notifications", params={"reg_no": f"eq.{reg_no}"})
        except Exception:
            pass
        db_request("DELETE", "students", params={"reg_no": f"eq.{reg_no}"})
        flash(f"Student {reg_no} and their attendance records were deleted.", "success")
    except Exception as exc:
        flash(f"Could not delete student: {exc}", "error")
    return redirect(url_for("admin_dashboard"))


# ---------------------------------------------------------------
# Compatibility route: the older admin page sends "Mark Present" to /admin/attendance
# ---------------------------------------------------------------
@app.route("/admin/attendance", methods=["GET", "POST"])
@admin_required
def admin_attendance():
    values = request.values
    reg_no = (values.get("reg_no") or values.get("student_id") or values.get("regno")
              or values.get("id") or "").strip()
    status = (values.get("status") or "Present").strip().capitalize()
    if status not in ("Present", "Absent"):
        status = "Present"
    if not reg_no:
        return redirect(url_for("admin_dashboard"))
    try:
        rows = db_request("GET", "students", params={
            "select": "reg_no,name", "reg_no": f"eq.{reg_no}", "limit": "1"
        })
        if not rows:
            flash("Student not found.", "error")
            return redirect(url_for("admin_dashboard"))
        student = rows[0]
        now = india_now()
        date_text = now.strftime("%Y-%m-%d")
        existing = db_request("GET", "attendance", params={
            "select": "id", "reg_no": f"eq.{reg_no}", "date": f"eq.{date_text}", "limit": "1"
        })
        if existing:
            db_request("PATCH", "attendance", params={"id": f"eq.{existing[0]['id']}"},
                       json={"status": status, "method": "Manual (Admin)"})
        else:
            db_request("POST", "attendance", json=[{
                "reg_no": reg_no, "name": student["name"], "date": date_text,
                "time": now.strftime("%H:%M:%S"), "status": status, "method": "Manual (Admin)"
            }])
        flash(f"{student['name']} marked {status}.", "success")
    except Exception as exc:
        flash(f"Could not mark attendance: {exc}", "error")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/scan")
@admin_required
def admin_scan():
    return render_template("face_camera.html", mode="recognize", student_name=None)


@app.route("/api/face/recognize", methods=["GET", "POST"])
@admin_required
def api_face_recognize():
    if request.method == "GET":
        return redirect(url_for("admin_scan"))
    payload = request.get_json(silent=True) or {}
    descriptor = payload.get("descriptor")
    if not valid_descriptor(descriptor):
        return jsonify(ok=False, recognized=False, message="No clear face detected. Look at the camera."), 400
    try:
        students = db_request("GET", "students", params={
            "select": "reg_no,name,face_descriptor,biometric_consent", "biometric_consent": "eq.true", "limit": "2000"
        })
        best_student, best_distance = None, float("inf")
        for student in students:
            saved = student.get("face_descriptor")
            if valid_descriptor(saved):
                distance = face_distance(descriptor, saved)
                if distance < best_distance:
                    best_student, best_distance = student, distance
        if best_student is None or best_distance > FACE_MATCH_THRESHOLD:
            return jsonify(ok=True, recognized=False, message="Face not recognized. Student must register their face first.")

        now = india_now()
        date_text = now.strftime("%Y-%m-%d")
        existing = db_request("GET", "attendance", params={
            "select": "id,reg_no,name,date,time,status,method",
            "reg_no": f"eq.{best_student['reg_no']}", "date": f"eq.{date_text}", "limit": "1"
        })
        if existing:
            return jsonify(ok=True, recognized=True, already_present=True,
                           name=best_student["name"], reg_no=best_student["reg_no"],
                           status="Present", message=f"{best_student['name']} is already marked Present today.")
        try:
            saved = db_request("POST", "attendance", json=[{
                "reg_no": best_student["reg_no"], "name": best_student["name"],
                "date": date_text, "time": now.strftime("%H:%M:%S"),
                "status": "Present", "method": "Face Recognition"
            }])
        except Exception as exc:
            if "23505" in str(exc) or "duplicate key" in str(exc).lower():
                return jsonify(ok=True, recognized=True, already_present=True,
                               name=best_student["name"], reg_no=best_student["reg_no"],
                               status="Present", message=f"{best_student['name']} is already marked Present today.")
            raise
        return jsonify(ok=True, recognized=True, already_present=False,
                       name=best_student["name"], reg_no=best_student["reg_no"],
                       status="Present", date=date_text, time=now.strftime("%H:%M:%S"),
                       message=f"Attendance marked PRESENT for {best_student['name']}.")
    except Exception as exc:
        return jsonify(ok=False, recognized=False, message=str(exc)), 500


@app.route("/admin/notify-absent", methods=["GET", "POST"])
@admin_required
def notify_absent_students():
    if request.method == "GET":
        return redirect(url_for("admin_dashboard"))
    date_text = india_now().strftime("%Y-%m-%d")
    try:
        students = db_request("GET", "students", params={
            "select": "reg_no,name,mobile,whatsapp_opt_in", "order": "reg_no.asc", "limit": "2000"
        })
        present_rows = db_request("GET", "attendance", params={
            "select": "reg_no", "date": f"eq.{date_text}", "status": "eq.Present", "limit": "2000"
        })
        present = {r["reg_no"] for r in present_rows}
        sent_rows = db_request("GET", "whatsapp_notifications", params={
            "select": "reg_no", "date": f"eq.{date_text}", "status": "eq.sent", "limit": "2000"
        })
        already_sent = {r["reg_no"] for r in sent_rows}
        absent = [st for st in students if st["reg_no"] not in present]
        sent_count = skipped_count = failed_count = 0
        for student in absent:
            reg_no = student["reg_no"]
            if reg_no in already_sent:
                skipped_count += 1
                continue
            if not student.get("whatsapp_opt_in"):
                skipped_count += 1
                continue
            try:
                wamid = send_absence_whatsapp(student, date_text)
                db_request("POST", "whatsapp_notifications", json=[{
                    "reg_no": reg_no, "date": date_text, "status": "sent", "message_id": wamid,
                    "detail": "Accepted by WhatsApp Cloud API"
                }])
                sent_count += 1
            except Exception as send_error:
                failed_count += 1
                # Keep a record of the failure so the admin can see it in the flash message/log.
                try:
                    db_request("POST", "whatsapp_notifications", json=[{
                        "reg_no": reg_no, "date": date_text, "status": "failed", "message_id": None,
                        "detail": str(send_error)[:500]
                    }])
                except Exception:
                    pass
        flash(f"WhatsApp run complete: {sent_count} accepted, {skipped_count} skipped (not opted in or already sent), {failed_count} failed. Check WhatsApp configuration and notification logs if needed.",
              "success" if failed_count == 0 else "error")
    except Exception as exc:
        flash(f"Could not prepare absent notifications: {exc}", "error")
    return redirect(url_for("admin_dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.errorhandler(500)
def internal_error(_error):
    return render_template("error.html"), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
