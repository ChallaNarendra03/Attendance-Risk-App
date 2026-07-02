# GIST — Intelligent Attendance Tracking & Academic Risk Prediction System

**Geethanjali Institute of Science and Technology**

A role-based web portal that flags students at academic risk from attendance,
CGPA and subject pass/fail data — and can send a **real SMS** straight to a
student/guardian's phone with one click. Staff can register, manage student
records and review sign-in activity; students can register against their own
roll number and get a read-only view of their own risk profile.

- Frontend: HTML, CSS, JS (server-rendered with Flask/Jinja)
- Backend: Python, Flask
- Database: SQLite (zero setup — swap for MySQL later if you want, see below)
- Real-world notification: Twilio SMS API
- Auth: two account types (Student, Staff), each with self-chosen passwords
  (hashed with Werkzeug) and full login history tracking
- ML angle: the risk-scoring logic here is a transparent weighted rule (attendance +
  CGPA + backlog count). Swap in a trained `scikit-learn` `RandomForestClassifier`
  on real historical data later — the `compute_profile()` function in `app.py`
  is the one place to change.

---

## 1. Run it locally

```bash
# 1. Create a virtual environment
python3 -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy the env file and fill it in (see Twilio section below)
cp .env.example .env

# 4. Run
python app.py
```

Open `http://localhost:5000` — you'll land on the **Register** page. Choose
**Student** or **Staff**, or sign in with one of the seeded demo accounts:

- **Staff demo login:** username `admin`, password `gist@2026`
- **Student demo login:** username `21A91A0503`, password `student@123`

(These are seeded in `database.py` on first run. Delete `gist.db` and restart
to reseed with fresh values — or just change your password from **Change
Password** in the sidebar once signed in.)

The app ships with 6 sample students so you can see it working immediately.
Replace them with your real student data by editing `SEED_STUDENTS` /
`SEED_SUBJECTS` in `database.py`, or add them from the UI via **Add Student**
(staff only).

---

## 1a. Accounts, roles & permissions

There are two account types, created via **Register → Student / Staff**:

| | Student | Staff |
|---|---|---|
| Registers with | Existing roll number + own username/password | Full name, username, real contact number, own password |
| Dashboard & student profiles | View only (all students) | View + edit |
| Add / edit / delete student records | ❌ | ✅ |
| Change a student's contact number | ❌ | ✅ — new number becomes the only number future SMS alerts go to |
| Send SMS notification | ❌ | ✅ |
| Login History page | ❌ (hidden entirely) | ✅ — view every login attempt, delete individual entries or clear all |
| Change own password | ✅ | ✅ |

A student's registration is tied to a roll number that must already exist in
`students` (added by staff first, or via the seed data). This keeps one login
per real student record rather than letting anyone self-declare who they are.

**Login History** records every sign-in attempt — successful or failed — with
role, username, timestamp, IP address and browser/device string. It's staff-only
and lives at `/login-history`, useful both operationally and as a small
security-monitoring feature for a cybersecurity-flavoured project.

**Passwords** are never auto-generated or shared: each user picks their own at
registration (min. 6 characters, hashed with Werkzeug's `generate_password_hash`)
and can change it any time from **Change Password**, without staff involvement.

---

## 2. Making the SMS notification actually send to a real phone

This is the part that needs a real account — I can't create one on your
behalf, but it takes about 5 minutes and Twilio's trial is free:

1. Go to <https://www.twilio.com/try-twilio> and sign up.
2. In the Twilio Console dashboard, copy your **Account SID** and **Auth Token**.
3. Twilio gives you one free trial phone number — copy it (looks like `+1415XXXXXXX`).
4. Put all three into your `.env` file:
   ```
   TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   TWILIO_AUTH_TOKEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   TWILIO_FROM_NUMBER=+1415XXXXXXX
   ```
5. Restart the app.

**Trial account caveat:** Twilio trial accounts can only send SMS to phone
numbers you've **verified** in the Twilio Console (Console → Phone Numbers →
Verified Caller IDs). So to test with your own number, verify it there first.
To message *any* student's number without verifying each one, you'll need to
upgrade to a paid Twilio account (pay-as-you-go, a few cents per SMS) — normal
for a real production deployment.

If Twilio isn't configured yet, the app still works end-to-end: it builds the
real message, logs it to the notification history, and tells you in the UI
that it was simulated rather than pretending it sent.

**Alternative providers:** if you'd rather use an Indian SMS gateway (e.g.
Fast2SMS, MSG91, TextLocal) instead of Twilio for domestic delivery/pricing,
the only thing to change is the `send_sms_notification()` function in
`app.py` — swap the Twilio client call for that provider's HTTP API call.

---

## 3. Push to GitHub

```bash
cd gist-project
git init
git add .
git commit -m "Initial commit: GIST academic risk prediction system"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo-name>.git
git push -u origin main
```

`.env` and `gist.db` are already excluded via `.gitignore` so your Twilio
credentials and local data never get committed.

---

## 4. Deploy it live (free options)

### Option A — Render.com (recommended, free tier)
1. Push the repo to GitHub (above).
2. Go to <https://render.com> → New → Web Service → connect your GitHub repo.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app`
5. Under **Environment**, add `SECRET_KEY`, `TWILIO_ACCOUNT_SID`,
   `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` as environment variables (same
   values as your `.env`).
6. Deploy. Render gives you a live `https://your-app.onrender.com` URL.

### Option B — Railway.app
Same idea: connect the GitHub repo, it auto-detects the `Procfile`, add the
same environment variables in the Railway dashboard, deploy.

Both platforms' free tiers are enough for a college project demo. SQLite's
one limitation on these free tiers is that the filesystem can reset on
redeploy — fine for a demo/viva, but for a permanent production system move
to a managed Postgres/MySQL database (swap `database.py`'s `sqlite3` calls
for `pymysql`/`psycopg2`; the schema translates directly).

---

## 5. Project structure

```
gist-project/
├── app.py                  # Flask routes, auth, risk scoring, SMS sending
├── database.py             # SQLite schema + seed data
├── requirements.txt
├── Procfile                 # for Render/Railway
├── .env.example
├── templates/
│   ├── base.html
│   ├── register_choice.html
│   ├── register_student.html
│   ├── register_staff.html
│   ├── login.html
│   ├── dashboard.html
│   ├── student_detail.html
│   ├── student_form.html    # shared add/edit student form (staff only)
│   ├── login_history.html   # staff only
│   ├── account_password.html
│   └── _sidebar.html
└── static/
    ├── css/style.css
    ├── js/app.js
    └── images/gist_logo.png   # institute symbol/crest, used as a compact icon
```

## 6. How the risk logic works

`compute_profile()` in `app.py`:
- **Attendance %** = attended / total classes
- **On detention** if attendance < 75%
- **Risk score** (0–100) = weighted combination of attendance shortfall,
  CGPA shortfall, and number of failed/backlog subjects
- **Risk level**: High / Medium / Low from that score, with detention always
  forcing High

This is intentionally a transparent, explainable rule set rather than a black
box — easy to defend in a viva, and easy to later replace with a trained
`RandomForestClassifier` (scikit-learn) fed by real historical outcome data
if you want to demonstrate the ML angle from your notes.
