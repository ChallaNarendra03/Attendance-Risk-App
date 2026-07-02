"""
Database setup for the GIST Academic Risk Prediction System.
Uses SQLite so the project runs anywhere with zero external DB setup —
swap the connection string for MySQL/Postgres later if needed for production.
"""
import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "gist.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    contact_number TEXT,
    notify_enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    roll_no TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    year TEXT NOT NULL,
    branch TEXT NOT NULL,
    semester TEXT NOT NULL,
    contact_number TEXT NOT NULL,
    guardian_name TEXT,
    attended_classes INTEGER NOT NULL,
    total_classes INTEGER NOT NULL,
    cgpa REAL,
    notify_enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS student_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER UNIQUE NOT NULL,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(id)
);

CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    subject_name TEXT NOT NULL,
    internal_marks INTEGER,
    status TEXT NOT NULL CHECK(status IN ('Pass', 'Fail')),
    FOREIGN KEY (student_id) REFERENCES students(id)
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    sent_at TEXT NOT NULL,
    message TEXT NOT NULL,
    status TEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(id)
);

CREATE TABLE IF NOT EXISTS login_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL,
    username TEXT NOT NULL,
    full_name TEXT,
    status TEXT NOT NULL,
    ip_address TEXT,
    user_agent TEXT,
    occurred_at TEXT NOT NULL
);
"""

SEED_STUDENTS = [
    # roll_no, name, year, branch, semester, contact_number, guardian_name, attended, total, cgpa
    ("21A91A0501", "K. Sai Teja", "3rd Year", "CSE (AI & DS)", "Semester 5", "+919999999991", "K. Ramesh", 58, 90, 7.8),
    ("21A91A0502", "M. Ammulu", "3rd Year", "CSE (AI & DS)", "Semester 5", "+919999999992", "M. Suresh", 88, 90, 8.6),
    ("21A91A0503", "P. Narendra", "3rd Year", "CSE (AI & DS)", "Semester 5", "+919999999993", "P. Krishna", 84, 90, 8.2),
    ("21A91A0504", "D. Lasya", "3rd Year", "CSE (AI & DS)", "Semester 5", "+919999999994", "D. Ravi", 61, 90, 6.9),
    ("21A91A0505", "V. Rohit", "3rd Year", "CSE (AI & DS)", "Semester 5", "+919999999995", "V. Anand", 90, 90, 9.1),
    ("21A91A0506", "S. Anitha", "3rd Year", "CSE (AI & DS)", "Semester 5", "+919999999996", "S. Bhaskar", 55, 90, 6.2),
]

SEED_SUBJECTS = {
    "21A91A0501": [("Machine Learning", 24, "Pass"), ("Cloud Computing", 18, "Fail"), ("Compiler Design", 26, "Pass"), ("Data Warehousing", 15, "Fail")],
    "21A91A0502": [("Machine Learning", 28, "Pass"), ("Cloud Computing", 27, "Pass"), ("Compiler Design", 25, "Pass"), ("Data Warehousing", 26, "Pass")],
    "21A91A0503": [("Machine Learning", 26, "Pass"), ("Cloud Computing", 24, "Pass"), ("Compiler Design", 22, "Pass"), ("Data Warehousing", 23, "Pass")],
    "21A91A0504": [("Machine Learning", 17, "Fail"), ("Cloud Computing", 22, "Pass"), ("Compiler Design", 16, "Fail"), ("Data Warehousing", 20, "Pass")],
    "21A91A0505": [("Machine Learning", 29, "Pass"), ("Cloud Computing", 28, "Pass"), ("Compiler Design", 27, "Pass"), ("Data Warehousing", 28, "Pass")],
    "21A91A0506": [("Machine Learning", 14, "Fail"), ("Cloud Computing", 16, "Fail"), ("Compiler Design", 19, "Fail"), ("Data Warehousing", 21, "Pass")],
}


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(reset=False):
    import datetime
    from werkzeug.security import generate_password_hash

    if reset and os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    fresh = not os.path.exists(DB_PATH)
    conn = get_connection()
    conn.executescript(SCHEMA)

    if fresh:
        now = datetime.datetime.now().isoformat(timespec="seconds")

        conn.execute(
            "INSERT INTO staff (username, password_hash, full_name, contact_number, notify_enabled, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("admin", generate_password_hash("gist@2026"), "Faculty Admin", "+919000000000", 1, now),
        )

        for row in SEED_STUDENTS:
            conn.execute(
                """INSERT INTO students
                   (roll_no, name, year, branch, semester, contact_number, guardian_name, attended_classes, total_classes, cgpa, notify_enabled)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
                row,
            )
        conn.commit()

        cur = conn.execute("SELECT id, roll_no FROM students")
        roll_to_id = {r["roll_no"]: r["id"] for r in cur.fetchall()}

        for roll_no, subjects in SEED_SUBJECTS.items():
            sid = roll_to_id[roll_no]
            for subject_name, marks, status in subjects:
                conn.execute(
                    "INSERT INTO subjects (student_id, subject_name, internal_marks, status) VALUES (?, ?, ?, ?)",
                    (sid, subject_name, marks, status),
                )

        # Demo student login so the portal can be tried without registering first.
        demo_sid = roll_to_id.get("21A91A0503")
        if demo_sid:
            conn.execute(
                "INSERT INTO student_accounts (student_id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (demo_sid, "21A91A0503", generate_password_hash("student@123"), now),
            )
        conn.commit()

    conn.close()


if __name__ == "__main__":
    init_db(reset=True)
    print("Database initialized at", DB_PATH)
