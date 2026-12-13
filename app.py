import os, requests
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-before-deployment")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

def db_request(method, table, **kwargs):
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("Supabase is not configured. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in Render.")
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation"
    }
    response = requests.request(method, f"{SUPABASE_URL}/rest/v1/{table}", headers=headers, timeout=20, **kwargs)
    if not response.ok:
        raise RuntimeError(f"Database request failed ({response.status_code}): {response.text[:500]}")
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
        if not all([reg_no, name, mobile, password]) or consent != "yes":
            flash("Complete all fields and confirm consent to biometric data processing.", "error")
            return redirect(url_for("register"))
        try:
            db_request("POST", "students", json=[{
                "reg_no": reg_no, "name": name, "mobile": mobile,
                "password_hash": generate_password_hash(password),
                "biometric_consent": True
            }])
            flash("Registration successful. You can now log in.", "success")
            return redirect(url_for("login"))
        except Exception as e:
            flash(str(e), "error")
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        reg_no = request.form.get("reg_no", "").strip()
        password = request.form.get("password", "")
        try:
            rows = db_request("GET", "students", params={"select":"reg_no,name,password_hash", "reg_no":f"eq.{reg_no}", "limit":"1"})
            if rows and check_password_hash(rows[0]["password_hash"], password):
                session.clear()
                session.update(role="student", reg_no=rows[0]["reg_no"], name=rows[0]["name"])
                return redirect(url_for("student_dashboard"))
            flash("Invalid register number or password.", "error")
        except Exception as e:
            flash(str(e), "error")
    return render_template("login.html")

@app.route("/student")
@student_required
def student_dashboard():
    try:
        records = db_request("GET", "attendance", params={"select":"date,time,status,method", "reg_no":f"eq.{session['reg_no']}", "order":"date.desc"})
    except Exception as e:
        records = []
        flash(str(e), "error")
    return render_template("student.html", records=records)

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if ADMIN_PASSWORD and request.form.get("username") == ADMIN_USERNAME and request.form.get("password") == ADMIN_PASSWORD:
            session.clear()
            session["role"] = "admin"
            return redirect(url_for("admin_dashboard"))
        flash("Invalid admin credentials. Check Render environment variables.", "error")
    return render_template("admin_login.html")

@app.route("/admin")
@admin_required
def admin_dashboard():
    try:
        students = db_request("GET", "students", params={"select":"reg_no,name,mobile,created_at", "order":"created_at.desc"})
        attendance = db_request("GET", "attendance", params={"select":"id,reg_no,name,date,time,status,method", "order":"date.desc", "limit":"100"})
    except Exception as e:
        students, attendance = [], []
        flash(str(e), "error")
    return render_template("admin.html", students=students, attendance=attendance)

@app.route("/admin/attendance", methods=["POST"])
@admin_required
def mark_attendance():
    reg_no = request.form.get("reg_no", "").strip()
    if not reg_no:
        flash("Enter a register number.", "error")
        return redirect(url_for("admin_dashboard"))
    try:
        rows = db_request("GET", "students", params={"select":"reg_no,name", "reg_no":f"eq.{reg_no}", "limit":"1"})
        if not rows:
            flash("Student not found.", "error")
        else:
            from datetime import datetime
            now = datetime.now()
            db_request("POST", "attendance", json=[{
                "reg_no": reg_no, "name": rows[0]["name"],
                "date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M:%S"),
                "status": "Present", "method": "Admin"
            }])
            flash("Attendance recorded.", "success")
    except Exception as e:
        flash(f"Could not record attendance: {e}", "error")
    return redirect(url_for("admin_dashboard"))

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

@app.errorhandler(500)
def internal_error(_):
    return render_template("error.html"), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
