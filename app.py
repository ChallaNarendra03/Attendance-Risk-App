"""
GIST — Intelligent Attendance Tracking & Academic Risk Prediction System
Geethanjali Institute of Science and Technology

Flask backend. See README.md for setup, Twilio configuration, and deployment.
"""
import os
import re
import datetime
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import check_password_hash, generate_password_hash
from dotenv import load_dotenv

from database import get_connection, init_db, DB_PATH

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-this-in-production")

ATTENDANCE_DETENTION_THRESHOLD = 75.0  # below this -> on detention list
ATTENDANCE_WARNING_THRESHOLD = 80.0    # below this -> flagged as "at risk" but not yet detained

TWILIO_SID = os.environ.get("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN")
TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER")
SMS_PROVIDER_CONFIGURED = bool(TWILIO_SID and TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER)

PHONE_RE = re.compile(r"^\+?[0-9]{10,15}$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,32}$")


# ---------------------------------------------------------------------------
# Startup: ensure DB exists
# ---------------------------------------------------------------------------
if not os.path.exists(DB_PATH):
    init_db(reset=True)


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------
def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "role" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def staff_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "role" not in session:
            return redirect(url_for("login"))
        if session.get("role") != "staff":
            flash("That area is only available to staff accounts.", "error")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return wrapper


def record_login_history(role, username, full_name, status):
    conn = get_connection()
    conn.execute(
        """INSERT INTO login_history (role, username, full_name, status, ip_address, user_agent, occurred_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            role,
            username,
            full_name,
            status,
            request.remote_addr,
            (request.user_agent.string or "")[:255],
            datetime.datetime.now().isoformat(timespec="seconds"),
        ),
    )
    conn.commit()
    conn.close()


def compute_profile(student_row, subjects_rows):
    total = student_row["total_classes"] or 1
    attended = student_row["attended_classes"]
    attendance_pct = round((attended / total) * 100, 1)

    total_subjects = len(subjects_rows)
    passed = sum(1 for s in subjects_rows if s["status"] == "Pass")
    failed = total_subjects - passed

    on_detention = attendance_pct < ATTENDANCE_DETENTION_THRESHOLD
    at_risk_attendance = attendance_pct < ATTENDANCE_WARNING_THRESHOLD

    # Simple weighted risk score (0-100, higher = more risk)
    attendance_risk = max(0, (ATTENDANCE_WARNING_THRESHOLD - attendance_pct)) * 2.2
    cgpa = student_row["cgpa"] or 0
    cgpa_risk = max(0, (7.5 - cgpa)) * 10
    fail_risk = failed * 12
    risk_score = min(100, round(attendance_risk + cgpa_risk + fail_risk))

    if risk_score >= 55 or on_detention:
        risk_level = "High"
    elif risk_score >= 28 or at_risk_attendance:
        risk_level = "Medium"
    else:
        risk_level = "Low"

    return {
        "attendance_pct": attendance_pct,
        "total_subjects": total_subjects,
        "passed": passed,
        "failed": failed,
        "on_detention": on_detention,
        "at_risk_attendance": at_risk_attendance,
        "risk_score": risk_score,
        "risk_level": risk_level,
    }


def send_sms_notification(student_row, profile):
    """
    Sends a real SMS via Twilio if credentials are configured in the environment.
    Falls back to a logged/simulated send (and tells the caller) if not configured,
    so the app still runs end-to-end without a paid SMS account. Always sends to
    students.contact_number — the single, current number on file — so updating
    that number (staff-only) is what controls where alerts land.
    """
    message = (
        f"GIST ALERT - {student_row['name']} ({student_row['roll_no']})\n"
        f"Year: {student_row['year']} | Sem: {student_row['semester']}\n"
        f"Attendance: {profile['attendance_pct']}%\n"
        f"Subjects Passed: {profile['passed']} | Failed: {profile['failed']}\n"
        f"Detention List: {'YES' if profile['on_detention'] else 'No'}\n"
        f"Risk Level: {profile['risk_level']}\n"
        f"- Geethanjali Institute of Science and Technology"
    )

    if not student_row["notify_enabled"]:
        return {
            "ok": False,
            "simulated": True,
            "message": message,
            "detail": "Notifications are turned off for this student's current contact number.",
        }

    if not SMS_PROVIDER_CONFIGURED:
        return {
            "ok": False,
            "simulated": True,
            "message": message,
            "detail": "Twilio is not configured yet, so this message was not actually sent. "
                       "Add TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER to your "
                       "environment (see README.md) to send this to a real phone.",
        }

    try:
        from twilio.rest import Client
        client = Client(TWILIO_SID, TWILIO_AUTH_TOKEN)
        msg = client.messages.create(
            body=message,
            from_=TWILIO_FROM_NUMBER,
            to=student_row["contact_number"],
        )
        return {"ok": True, "simulated": False, "message": message, "sid": msg.sid}
    except Exception as e:
        return {"ok": False, "simulated": False, "message": message, "detail": str(e)}


# ---------------------------------------------------------------------------
# Home / registration / login / logout
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return redirect(url_for("dashboard") if "role" in session else url_for("register_choice"))


@app.route("/register")
def register_choice():
    if "role" in session:
        return redirect(url_for("dashboard"))
    return render_template("register_choice.html")


@app.route("/register/student", methods=["GET", "POST"])
def register_student():
    if "role" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        roll_no = request.form.get("roll_no", "").strip().upper()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        conn = get_connection()
        student = conn.execute("SELECT * FROM students WHERE roll_no = ?", (roll_no,)).fetchone()

        error = None
        if not student:
            error = "No student record matches that roll number. Ask staff to add it first."
        elif not USERNAME_RE.match(username):
            error = "Username must be 3-32 characters (letters, numbers, . _ - only)."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif password != confirm:
            error = "Passwords do not match."
        else:
            existing_account = conn.execute(
                "SELECT id FROM student_accounts WHERE student_id = ?", (student["id"],)
            ).fetchone()
            taken_username = conn.execute(
                "SELECT id FROM student_accounts WHERE username = ? UNION SELECT id FROM staff WHERE username = ?",
                (username, username),
            ).fetchone()
            if existing_account:
                error = "This roll number is already registered. Please sign in instead."
            elif taken_username:
                error = "That username is already taken."

        if error:
            conn.close()
            flash(error, "error")
            return render_template("register_student.html", roll_no=roll_no, username=username)

        conn.execute(
            "INSERT INTO student_accounts (student_id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (student["id"], username, generate_password_hash(password), datetime.datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
        conn.close()
        flash("Registration successful — you can now sign in as a student.", "success")
        return redirect(url_for("login", role="student"))

    return render_template("register_student.html")


@app.route("/register/staff", methods=["GET", "POST"])
def register_staff():
    if "role" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        username = request.form.get("username", "").strip()
        contact_number = request.form.get("contact_number", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        conn = get_connection()
        error = None
        if not full_name:
            error = "Full name is required."
        elif not USERNAME_RE.match(username):
            error = "Username must be 3-32 characters (letters, numbers, . _ - only)."
        elif not PHONE_RE.match(contact_number):
            error = "Enter a valid contact number (10-15 digits, optional leading +)."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif password != confirm:
            error = "Passwords do not match."
        else:
            taken_username = conn.execute(
                "SELECT id FROM staff WHERE username = ? UNION SELECT id FROM student_accounts WHERE username = ?",
                (username, username),
            ).fetchone()
            if taken_username:
                error = "That username is already taken."

        if error:
            conn.close()
            flash(error, "error")
            return render_template("register_staff.html", full_name=full_name, username=username, contact_number=contact_number)

        conn.execute(
            "INSERT INTO staff (username, password_hash, full_name, contact_number, notify_enabled, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            (username, generate_password_hash(password), full_name, contact_number, datetime.datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
        conn.close()
        flash("Staff account created — you can now sign in.", "success")
        return redirect(url_for("login", role="staff"))

    return render_template("register_staff.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if "role" in session:
        return redirect(url_for("dashboard"))

    active_tab = request.args.get("role") if request.method == "GET" else request.form.get("role", "student")
    if active_tab not in ("student", "staff"):
        active_tab = "student"

    if request.method == "POST":
        role = request.form.get("role", "student")
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        conn = get_connection()

        if role == "staff":
            account = conn.execute("SELECT * FROM staff WHERE username = ?", (username,)).fetchone()
        else:
            account = conn.execute(
                """SELECT student_accounts.*, students.name AS student_name
                   FROM student_accounts JOIN students ON students.id = student_accounts.student_id
                   WHERE student_accounts.username = ?""",
                (username,),
            ).fetchone()
        conn.close()

        if account and check_password_hash(account["password_hash"], password):
            if role == "staff":
                session["role"] = "staff"
                session["user_id"] = account["id"]
                session["username"] = account["username"]
                session["full_name"] = account["full_name"]
                record_login_history("staff", username, account["full_name"], "success")
            else:
                session["role"] = "student"
                session["user_id"] = account["id"]
                session["student_id"] = account["student_id"]
                session["username"] = account["username"]
                session["full_name"] = account["student_name"]
                record_login_history("student", username, account["student_name"], "success")
            return redirect(url_for("dashboard"))

        record_login_history(role, username, None, "failed")
        flash("Invalid username or password.", "error")
        active_tab = role

    return render_template("login.html", active_tab=active_tab)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Dashboard & student detail (view — both roles; edit — staff only)
# ---------------------------------------------------------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    conn = get_connection()
    students = conn.execute("SELECT * FROM students ORDER BY name").fetchall()

    enriched = []
    for s in students:
        subjects = conn.execute("SELECT * FROM subjects WHERE student_id = ?", (s["id"],)).fetchall()
        profile = compute_profile(s, subjects)
        enriched.append({"student": s, "profile": profile})
    conn.close()

    enriched.sort(key=lambda x: x["profile"]["risk_score"], reverse=True)
    at_risk = [e for e in enriched if e["profile"]["on_detention"] or e["profile"]["risk_level"] == "High"]

    return render_template(
        "dashboard.html",
        students=enriched,
        at_risk=at_risk,
        sms_configured=SMS_PROVIDER_CONFIGURED,
    )


@app.route("/student/<int:student_id>")
@login_required
def student_detail(student_id):
    conn = get_connection()
    student = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
    subjects = conn.execute("SELECT * FROM subjects WHERE student_id = ?", (student_id,)).fetchall()
    notifications = conn.execute(
        "SELECT * FROM notifications WHERE student_id = ? ORDER BY sent_at DESC", (student_id,)
    ).fetchall()
    conn.close()

    if not student:
        flash("Student not found.", "error")
        return redirect(url_for("dashboard"))

    profile = compute_profile(student, subjects)
    return render_template(
        "student_detail.html",
        student=student,
        subjects=subjects,
        profile=profile,
        notifications=notifications,
        sms_configured=SMS_PROVIDER_CONFIGURED,
    )


@app.route("/student/<int:student_id>/notify", methods=["POST"])
@staff_required
def notify_student(student_id):
    conn = get_connection()
    student = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
    subjects = conn.execute("SELECT * FROM subjects WHERE student_id = ?", (student_id,)).fetchall()

    if not student:
        conn.close()
        return jsonify({"ok": False, "detail": "Student not found."}), 404

    profile = compute_profile(student, subjects)
    result = send_sms_notification(student, profile)

    conn.execute(
        "INSERT INTO notifications (student_id, sent_at, message, status) VALUES (?, ?, ?, ?)",
        (
            student_id,
            datetime.datetime.now().isoformat(timespec="seconds"),
            result["message"],
            "Sent" if result["ok"] else ("Simulated" if result.get("simulated") else "Failed"),
        ),
    )
    conn.commit()
    conn.close()

    return jsonify(result)


# ---------------------------------------------------------------------------
# Staff-only: add / edit / delete student records
# ---------------------------------------------------------------------------
@app.route("/student/add", methods=["GET", "POST"])
@staff_required
def student_add():
    if request.method == "POST":
        form = request.form
        roll_no = form.get("roll_no", "").strip().upper()
        name = form.get("name", "").strip()
        year = form.get("year", "").strip()
        branch = form.get("branch", "").strip()
        semester = form.get("semester", "").strip()
        contact_number = form.get("contact_number", "").strip()
        guardian_name = form.get("guardian_name", "").strip()
        attended = form.get("attended_classes", "0").strip()
        total = form.get("total_classes", "0").strip()
        cgpa = form.get("cgpa", "").strip()

        error = None
        if not (roll_no and name and year and branch and semester):
            error = "Roll number, name, year, branch and semester are all required."
        elif not PHONE_RE.match(contact_number):
            error = "Enter a valid, real contact number (10-15 digits, optional leading +) — this is where alerts will be sent."
        elif not attended.isdigit() or not total.isdigit() or int(total) <= 0 or int(attended) > int(total):
            error = "Attended/total classes must be whole numbers, with attended not exceeding total."

        conn = get_connection()
        if not error:
            exists = conn.execute("SELECT id FROM students WHERE roll_no = ?", (roll_no,)).fetchone()
            if exists:
                error = "A student with that roll number already exists."

        if error:
            conn.close()
            flash(error, "error")
            return render_template("student_form.html", mode="add", form=form)

        conn.execute(
            """INSERT INTO students
               (roll_no, name, year, branch, semester, contact_number, guardian_name, attended_classes, total_classes, cgpa, notify_enabled)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
            (roll_no, name, year, branch, semester, contact_number, guardian_name or None,
             int(attended), int(total), float(cgpa) if cgpa else None),
        )
        conn.commit()
        conn.close()
        flash(f"{name} was added. Notifications will be sent to {contact_number}.", "success")
        return redirect(url_for("dashboard"))

    return render_template("student_form.html", mode="add", form={})


@app.route("/student/<int:student_id>/edit", methods=["GET", "POST"])
@staff_required
def student_edit(student_id):
    conn = get_connection()
    student = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
    if not student:
        conn.close()
        flash("Student not found.", "error")
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        form = request.form
        name = form.get("name", "").strip()
        year = form.get("year", "").strip()
        branch = form.get("branch", "").strip()
        semester = form.get("semester", "").strip()
        contact_number = form.get("contact_number", "").strip()
        guardian_name = form.get("guardian_name", "").strip()
        attended = form.get("attended_classes", "0").strip()
        total = form.get("total_classes", "0").strip()
        cgpa = form.get("cgpa", "").strip()
        notify_enabled = 1 if form.get("notify_enabled") == "on" else 0

        error = None
        if not (name and year and branch and semester):
            error = "Name, year, branch and semester are all required."
        elif not PHONE_RE.match(contact_number):
            error = "Enter a valid, real contact number (10-15 digits, optional leading +) — alerts go only to this number."
        elif not attended.isdigit() or not total.isdigit() or int(total) <= 0 or int(attended) > int(total):
            error = "Attended/total classes must be whole numbers, with attended not exceeding total."

        if error:
            conn.close()
            flash(error, "error")
            return render_template("student_form.html", mode="edit", form=form, student=student)

        number_changed = contact_number != student["contact_number"]
        # Whenever staff sets a (real, validated) contact number, notifications
        # are turned on for it so alerts always reach the current number only.
        if number_changed:
            notify_enabled = 1

        conn.execute(
            """UPDATE students SET name=?, year=?, branch=?, semester=?, contact_number=?, guardian_name=?,
               attended_classes=?, total_classes=?, cgpa=?, notify_enabled=? WHERE id=?""",
            (name, year, branch, semester, contact_number, guardian_name or None,
             int(attended), int(total), float(cgpa) if cgpa else None, notify_enabled, student_id),
        )
        conn.commit()
        conn.close()

        if number_changed:
            flash(f"Contact number updated to {contact_number}. Future notifications go only to this number.", "success")
        else:
            flash("Student record updated.", "success")
        return redirect(url_for("student_detail", student_id=student_id))

    conn.close()
    return render_template("student_form.html", mode="edit", form=dict(student), student=student)


@app.route("/student/<int:student_id>/delete", methods=["POST"])
@staff_required
def student_delete(student_id):
    conn = get_connection()
    student = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
    if student:
        conn.execute("DELETE FROM notifications WHERE student_id = ?", (student_id,))
        conn.execute("DELETE FROM subjects WHERE student_id = ?", (student_id,))
        conn.execute("DELETE FROM student_accounts WHERE student_id = ?", (student_id,))
        conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
        conn.commit()
        flash(f"{student['name']} and their records were deleted.", "success")
    conn.close()
    return redirect(url_for("dashboard"))


# ---------------------------------------------------------------------------
# Staff-only: login history
# ---------------------------------------------------------------------------
@app.route("/login-history")
@staff_required
def login_history():
    conn = get_connection()
    history = conn.execute("SELECT * FROM login_history ORDER BY occurred_at DESC").fetchall()
    conn.close()
    return render_template("login_history.html", history=history)


@app.route("/login-history/<int:entry_id>/delete", methods=["POST"])
@staff_required
def login_history_delete(entry_id):
    conn = get_connection()
    conn.execute("DELETE FROM login_history WHERE id = ?", (entry_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("login_history"))


@app.route("/login-history/clear", methods=["POST"])
@staff_required
def login_history_clear():
    conn = get_connection()
    conn.execute("DELETE FROM login_history")
    conn.commit()
    conn.close()
    flash("Login history cleared.", "success")
    return redirect(url_for("login_history"))


# ---------------------------------------------------------------------------
# Both roles: change password
# ---------------------------------------------------------------------------
@app.route("/account/password", methods=["GET", "POST"])
@login_required
def account_password():
    table = "staff" if session["role"] == "staff" else "student_accounts"

    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        conn = get_connection()
        account = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (session["user_id"],)).fetchone()

        error = None
        if not account or not check_password_hash(account["password_hash"], current_password):
            error = "Current password is incorrect."
        elif len(new_password) < 6:
            error = "New password must be at least 6 characters."
        elif new_password != confirm_password:
            error = "New passwords do not match."

        if error:
            conn.close()
            flash(error, "error")
            return render_template("account_password.html")

        conn.execute(f"UPDATE {table} SET password_hash = ? WHERE id = ?",
                      (generate_password_hash(new_password), session["user_id"]))
        conn.commit()
        conn.close()
        flash("Password updated.", "success")
        return redirect(url_for("account_password"))

    return render_template("account_password.html")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG", "0") == "1")
