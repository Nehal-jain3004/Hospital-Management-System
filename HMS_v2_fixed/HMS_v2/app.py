"""Hospital Management System - DBMS Mini Project (v2: role-based portal)
Team: Nehal Jain, Nandini Patidar
Stack: Python (Flask) + MySQL/MariaDB (PyMySQL, parameterized queries)

Portals
  Patient : register / login, book a 10-minute slot (one visit per day), cancel, view own records
  Doctor  : approve / reject requests, withdraw approved visits, mark completed, working hours, own patients
  Staff   : register patients, book on behalf of a patient, admissions & discharge, billing, reports, staff mgmt
"""
import os, re, datetime as dt, functools, secrets
import pymysql
from flask import (Flask, render_template, request, redirect, url_for,
                   flash, session, abort)
from markupsafe import Markup
from werkzeug.security import generate_password_hash, check_password_hash

# ------------------------------------------------------------------ configuration
DB_HOST = "localhost"
DB_PORT = 3306
DB_USER = "root"
DB_PASSWORD = "root"   # <-- write your MySQL password here, e.g. DB_PASSWORD = "1234"
DB_NAME = "hms"

SLOT_MINUTES = 10            # length of one appointment slot
BOOK_AHEAD_DAYS = 14         # how far in advance a slot can be booked
ACTIVE = "('PENDING','APPROVED','COMPLETED')"   # statuses that occupy a slot / the patient's day
SHOW_DEMO_HINTS = True       # shows demo usernames on the login pages (set False for a real deployment)

app = Flask(__name__)
app.secret_key = os.environ.get("HMS_SECRET", "hms-dev-secret-change-me")
app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True,
                  PERMANENT_SESSION_LIFETIME=dt.timedelta(hours=3))


# ------------------------------------------------------------------ database helpers
def db():
    return pymysql.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD,
                           database=DB_NAME, charset="utf8mb4",
                           cursorclass=pymysql.cursors.DictCursor, autocommit=False)


def q(sql, args=None, one=False):
    """Run a SELECT (or any statement) and return rows. Always parameterized."""
    con = db()
    try:
        with con.cursor() as c:
            c.execute(sql, args)
            r = c.fetchall()
        con.commit()
        return (r[0] if r else None) if one else r
    finally:
        con.close()


def run(sql, args=None):
    """Run INSERT/UPDATE/DELETE. Returns (rows_affected, last_insert_id)."""
    con = db()
    try:
        with con.cursor() as c:
            c.execute(sql, args)
            out = (c.rowcount, c.lastrowid)
        con.commit()
        return out
    finally:
        con.close()


def tx(work):
    """Run work(cursor) inside ONE transaction: commit if it succeeds, roll back on any error."""
    con = db()
    try:
        with con.cursor() as c:
            c.execute("START TRANSACTION")
            result = work(c)
        con.commit()
        return result
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def db_msg(e):
    """Turn a database error into a friendly sentence."""
    code, msg = e.args[0], str(e.args[1])
    if code == 1062:
        if "uq_doctor_slot" in msg:
            return "That slot has just been taken by someone else. Please pick another slot."
        if "uq_patient_day" in msg:
            return "Only one appointment per patient per day is allowed."
        if "uq_patient_one_active" in msg:
            return "This patient is already admitted. Discharge the current admission first."
        if "username" in msg:
            return "That username is already taken."
        if "email" in msg:
            return "That e-mail address is already registered."
        return "Duplicate entry rejected by the database."
    if code in (3819, 4025):
        if "chk_slot_10min" in msg:
            return "Appointments must start on a 10-minute mark (:00, :10, :20 ...)."
        if "chk_shift" in msg:
            return "Working hours must end after they start and use 10-minute marks."
        return "Rejected by a database CHECK rule."
    return f"Rejected by database: {msg}"


# ------------------------------------------------------------------ formatting helpers
def fmt(v):
    if v is None:
        return "-"
    if isinstance(v, dt.timedelta):
        s = int(v.total_seconds())
        return f"{s // 3600:02d}:{s % 3600 // 60:02d}"
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, dt.date):
        return v.isoformat()
    return v


def fmtrows(rows):
    return [{k: fmt(v) for k, v in r.items()} for r in rows]


def td_to_time(td):
    return (dt.datetime.min + td).time()


def parse_date(s):
    try:
        return dt.date.fromisoformat(s)
    except (ValueError, TypeError):
        return None


def make_initials(name):
    parts = [p for p in (name or "U").replace("Dr.", "").strip().split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[-1][0]).upper()
    return (parts[0][:2] if parts else "U").upper()


# ------------------------------------------------------------------ security: sessions, roles, CSRF
ROLE_HOME = {"PATIENT": "patient_home", "DOCTOR": "doctor_home", "STAFF": "staff_home"}
ROLES = {"patient": "PATIENT", "doctor": "DOCTOR", "staff": "STAFF"}


def me():
    return session.get("user")


def login_required(role=None):
    def deco(f):
        @functools.wraps(f)
        def wrapper(*a, **k):
            u = me()
            if not u:
                flash("Please log in to continue.", "err")
                return redirect(url_for("index"))
            if role and u["role"] != role:
                abort(403)
            return f(*a, **k)
        return wrapper
    return deco


def csrf():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return Markup(f'<input type=hidden name=_csrf value="{session["_csrf"]}">')


app.jinja_env.globals["csrf"] = csrf


@app.before_request
def csrf_protect():
    if request.method == "POST":
        tok = session.get("_csrf")
        if not tok or not secrets.compare_digest(tok, request.form.get("_csrf", "")):
            abort(400)


# ------------------------------------------------------------------ navigation & shell context
NAV_SECTIONS = {
    "PATIENT": [
        ("Patient Portal", [
            ("Dashboard", "patient_home", "layout-dashboard"),
            ("Book Appointment", "patient_book", "calendar-plus"),
            ("My Appointments", "patient_appts", "calendar-clock"),
            ("Medical Records & Bills", "patient_records", "file-text"),
            ("My Profile", "patient_profile", "user"),
        ]),
    ],
    "DOCTOR": [
        ("Clinical Workspace", [
            ("Dashboard", "doctor_home", "layout-dashboard"),
            ("Appointment Requests", "doctor_requests", "inbox"),
            ("Consultation Schedule", "doctor_schedule", "calendar"),
            ("My Patients", "doctor_patients", "users"),
            ("Profile & Working Hours", "doctor_hours", "clock"),
        ]),
    ],
    "STAFF": [
        ("Overview", [
            ("Dashboard", "staff_home", "layout-dashboard"),
        ]),
        ("Clinical Operations", [
            ("Patients", "staff_patients", "users"),
            ("Doctors", "staff_doctors", "stethoscope"),
            ("Appointments", "staff_appts", "calendar"),
            ("Book Appointment", "staff_book", "calendar-plus"),
        ]),
        ("Inpatient & Wards", [
            ("Admissions", "staff_admissions", "bed-double"),
            ("Rooms and Beds", "staff_rooms", "door-open"),
        ]),
        ("Finance & Analytics", [
            ("Billing", "staff_bills", "receipt"),
            ("Payments", "staff_payments", "credit-card"),
            ("Reports", "staff_reports", "bar-chart-3"),
        ]),
        ("Administration", [
            ("Staff Management", "staff_management", "shield-check"),
        ]),
    ],
}


@app.context_processor
def inject_shell_context():
    u = me()
    counts = {}
    notifications = []
    user_ctx = None
    if u:
        user_ctx = {**u, "initials": make_initials(u.get("name"))}
        try:
            if u["role"] == "DOCTOR":
                did = u["doctor_id"]
                pending_n = q("SELECT COUNT(*) n FROM appointment WHERE doctor_id=%s AND status='PENDING'", (did,), one=True)["n"]
                counts["doctor_requests"] = pending_n
                if pending_n:
                    notifications.append({
                        "icon": "inbox",
                        "title": f"{pending_n} pending appointment request{'s' if pending_n != 1 else ''}",
                        "sub": "Awaiting your approval or rejection",
                        "url": url_for("doctor_requests"),
                    })
                today_n = q("SELECT COUNT(*) n FROM appointment WHERE doctor_id=%s AND appt_date=CURRENT_DATE AND status='APPROVED'", (did,), one=True)["n"]
                if today_n:
                    notifications.append({
                        "icon": "calendar-check",
                        "title": f"{today_n} confirmed visit{'s' if today_n != 1 else ''} today",
                        "sub": "View today's consultation schedule",
                        "url": url_for("doctor_schedule", when="today"),
                    })
            elif u["role"] == "STAFF":
                pending_n = q("SELECT COUNT(*) n FROM appointment WHERE status='PENDING'", one=True)["n"]
                unpaid_n = q("SELECT COUNT(*) n FROM bill WHERE NOT paid", one=True)["n"]
                admitted_n = q("SELECT COUNT(*) n FROM admission WHERE discharge_date IS NULL", one=True)["n"]
                counts["staff_appts"] = pending_n
                counts["staff_bills"] = unpaid_n
                if pending_n:
                    notifications.append({
                        "icon": "clock",
                        "title": f"{pending_n} appointment requests awaiting doctors",
                        "sub": "Review outpatient queue",
                        "url": url_for("staff_appts", status="PENDING"),
                    })
                if unpaid_n:
                    notifications.append({
                        "icon": "receipt",
                        "title": f"{unpaid_n} unpaid hospital invoice{'s' if unpaid_n != 1 else ''}",
                        "sub": "Pending payment collection",
                        "url": url_for("staff_bills"),
                    })
                if admitted_n:
                    notifications.append({
                        "icon": "bed-double",
                        "title": f"{admitted_n} active inpatient admission{'s' if admitted_n != 1 else ''}",
                        "sub": "Monitor room occupancy",
                        "url": url_for("staff_rooms"),
                    })
            elif u["role"] == "PATIENT":
                pid = u["patient_id"]
                pending_n = q("SELECT COUNT(*) n FROM appointment WHERE patient_id=%s AND status='PENDING'", (pid,), one=True)["n"]
                unpaid_n = q("SELECT COUNT(*) n FROM bill b JOIN admission a ON a.admission_id=b.admission_id WHERE a.patient_id=%s AND NOT b.paid", (pid,), one=True)["n"]
                counts["patient_appts"] = pending_n
                if pending_n:
                    notifications.append({
                        "icon": "clock",
                        "title": f"{pending_n} appointment awaiting doctor approval",
                        "sub": "Check appointment status",
                        "url": url_for("patient_appts"),
                    })
                if unpaid_n:
                    notifications.append({
                        "icon": "receipt",
                        "title": f"{unpaid_n} unpaid hospital bill{'s' if unpaid_n != 1 else ''}",
                        "sub": "View billing statement",
                        "url": url_for("patient_records"),
                    })
        except pymysql.MySQLError:
            pass
    return {
        "user": user_ctx,
        "nav_sections": NAV_SECTIONS.get(u["role"], []) if u else [],
        "counts": counts,
        "notifications": notifications,
        "today_label": dt.date.today().strftime("%a, %d %b %Y"),
    }


def page(tpl, title="", **ctx):
    return render_template(tpl, title=title, **ctx)


# ------------------------------------------------------------------ domain functions
FUTURE = "(ap.appt_date > CURRENT_DATE OR (ap.appt_date = CURRENT_DATE AND ap.appt_time > CURRENT_TIME))"
FUTURE_ROW = "(appt_date > CURRENT_DATE OR (appt_date = CURRENT_DATE AND appt_time > CURRENT_TIME))"


def appts(where="1=1", args=None, order="ap.appt_date, ap.appt_time", limit=None):
    sql = f"""SELECT ap.appointment_id, ap.appt_date, ap.appt_time,
                     p.patient_id, p.name AS patient,
                     d.doctor_id, d.name AS doctor, dep.dept_name,
                     ap.reason, ap.status, ap.decision_note AS note,
                     {FUTURE} AS upcoming, (ap.appt_date <= CURRENT_DATE) AS can_complete
              FROM appointment ap
              JOIN patient p ON p.patient_id = ap.patient_id
              JOIN doctor d ON d.doctor_id = ap.doctor_id
              JOIN department dep ON dep.dept_id = d.dept_id
              WHERE {where} ORDER BY {order}"""
    if limit:
        sql += f" LIMIT {int(limit)}"
    return fmtrows(q(sql, args))


def slot_state(doctor_id, day):
    """All 10-minute slots of a doctor on a day, each marked free / taken / past."""
    sch = q("SELECT shift_start, shift_end FROM doctor_schedule WHERE doctor_id=%s", (doctor_id,), one=True)
    start = td_to_time(sch["shift_start"]) if sch else dt.time(9, 0)
    end = td_to_time(sch["shift_end"]) if sch else dt.time(17, 0)
    taken = {fmt(r["appt_time"]) for r in q(
        f"SELECT appt_time FROM appointment WHERE doctor_id=%s AND appt_date=%s AND status IN {ACTIVE}",
        (doctor_id, day))}
    now = dt.datetime.now()
    cur, stop = dt.datetime.combine(day, start), dt.datetime.combine(day, end)
    out = []
    while cur < stop:
        key = cur.strftime("%H:%M")
        state = "taken" if key in taken else ("past" if cur <= now else "free")
        out.append({"t": key, "state": state})
        cur += dt.timedelta(minutes=SLOT_MINUTES)
    return out


def book_appointment(patient_id, doctor_id, day, slot, reason, subject="You"):
    """Validate and create a PENDING appointment request. Returns (ok, message)."""
    today = dt.date.today()
    doc = q("SELECT is_active FROM doctor WHERE doctor_id=%s", (doctor_id,), one=True)
    if not doc or not doc["is_active"]:
        return False, "This doctor is not available."
    if day is None or day < today or day > today + dt.timedelta(days=BOOK_AHEAD_DAYS):
        return False, f"Choose a date between today and {today + dt.timedelta(days=BOOK_AHEAD_DAYS)}."
    state = {s["t"]: s["state"] for s in slot_state(doctor_id, day)}.get(slot)
    if state is None:
        return False, "That time is outside the doctor's working hours or is not a valid 10-minute slot."
    if state == "past":
        return False, "That time has already passed."
    if state == "taken":
        return False, "That slot is already taken. Please choose another one."
    own = q(f"SELECT appt_time FROM appointment WHERE patient_id=%s AND appt_date=%s AND status IN {ACTIVE}",
            (patient_id, day), one=True)
    if own:
        return False, f"{subject} already {'have' if subject == 'You' else 'has'} an appointment on this day. Only one visit per day is allowed."
    try:
        run("INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time,reason) VALUES (%s,%s,%s,%s,%s)",
            (patient_id, doctor_id, day, slot, reason or None))
    except pymysql.MySQLError as e:       # second line of defence: UNIQUE keys catch simultaneous bookings
        return False, db_msg(e)
    return True, f"Appointment requested for {day} at {slot}. It is confirmed once the doctor approves it."


def validate_account(f):
    u, p = f.get("username", "").strip().lower(), f.get("password", "")
    if not re.fullmatch(r"[a-z0-9_.]{3,30}", u):
        return None, "Username must be 3-30 characters: letters, digits, dot or underscore."
    if len(p) < 6:
        return None, "Password must be at least 6 characters."
    if p != f.get("confirm", p):
        return None, "Passwords do not match."
    return (u, generate_password_hash(p, method="pbkdf2:sha256")), None


def create_patient(f, account):
    """Register a patient (and optionally a login) in ONE transaction."""
    def work(c):
        c.execute("INSERT INTO patient(name,gender,dob,phone,email,address) VALUES (%s,%s,%s,%s,%s,%s)",
                  (f["name"].strip(), f["gender"], f["dob"], f.get("phone", "").strip() or None,
                   f.get("email", "").strip() or None, f.get("address", "").strip() or None))
        pid = c.lastrowid
        if account:
            c.execute("INSERT INTO users(username,password_hash,role,patient_id) VALUES (%s,%s,'PATIENT',%s)",
                      (account[0], account[1], pid))
        return pid
    return tx(work)


def admitPatient(patient_id, room_id, doctor_id, diagnosis):
    """Transaction: lock the room, then admit only if the doctor is active, the room is free
    and the patient is not already admitted. Returns (ok, message)."""
    con = db()
    try:
        with con.cursor() as c:
            c.execute("START TRANSACTION")
            c.execute("SELECT room_id FROM room WHERE room_id=%s FOR UPDATE", (room_id,))
            c.execute("SELECT 1 AS x FROM admission WHERE patient_id=%s AND discharge_date IS NULL", (patient_id,))
            if c.fetchone():
                con.rollback()
                return False, "Admission REJECTED: this patient is already admitted. Discharge the current admission first."
            c.execute("SELECT 1 AS x FROM admission WHERE room_id=%s AND discharge_date IS NULL", (room_id,))
            if c.fetchone():
                con.rollback()
                return False, "Admission REJECTED: that room is already occupied. Choose an available room."
            c.execute("SELECT 1 AS x FROM doctor WHERE doctor_id=%s AND is_active=TRUE", (doctor_id,))
            if not c.fetchone():
                con.rollback()
                return False, "Admission REJECTED: the selected doctor is not active."
            c.execute("""INSERT INTO admission(patient_id,room_id,doctor_id,admit_date,diagnosis)
                         VALUES (%s,%s,%s,CURRENT_DATE,%s)""", (patient_id, room_id, doctor_id, diagnosis))
        con.commit()
        return True, "Patient admitted. Room marked occupied."
    except pymysql.MySQLError as e:       # UNIQUE keys are the last line of defence against races
        con.rollback()
        return False, "Admission REJECTED: " + db_msg(e)
    finally:
        con.close()


def dischargePatient(admission_id, doctor_fee, medicine):
    con = db()
    try:
        with con.cursor() as c:
            c.execute("START TRANSACTION")
            c.execute("UPDATE admission SET discharge_date=CURRENT_DATE WHERE admission_id=%s AND discharge_date IS NULL",
                      (admission_id,))
            if c.rowcount != 1:
                con.rollback()
                return False
            c.execute("""INSERT INTO bill(admission_id,room_charges,doctor_fee,medicine_charges,total_amount,bill_date)
                         SELECT a.admission_id, GREATEST(DATEDIFF(a.discharge_date,a.admit_date),1)*r.daily_charge, %s, %s,
                                GREATEST(DATEDIFF(a.discharge_date,a.admit_date),1)*r.daily_charge+%s+%s, a.discharge_date
                         FROM admission a JOIN room r ON r.room_id=a.room_id WHERE a.admission_id=%s""",
                      (doctor_fee, medicine, doctor_fee, medicine, admission_id))
        con.commit()
        return True
    finally:
        con.close()


def getAvailableRooms():
    return q("""SELECT r.room_id, r.room_no, r.room_type, r.daily_charge,
                CASE WHEN a.admission_id IS NULL THEN 'Available' ELSE 'Occupied' END AS status
                FROM room r LEFT JOIN admission a ON a.room_id=r.room_id AND a.discharge_date IS NULL
                ORDER BY r.room_no""")


def getActiveAdmissions():
    return q("""SELECT a.admission_id, p.name AS patient, r.room_no, d.name AS doctor, a.admit_date,
                DATEDIFF(CURRENT_DATE,a.admit_date) AS days_admitted, a.diagnosis
                FROM admission a JOIN patient p ON p.patient_id=a.patient_id
                JOIN room r ON r.room_id=a.room_id JOIN doctor d ON d.doctor_id=a.doctor_id
                WHERE a.discharge_date IS NULL ORDER BY a.admit_date""")


def getDoctorWorkload():
    return q("""SELECT d.name, dep.dept_name, COUNT(DISTINCT ap.appointment_id) AS appointments,
                COUNT(DISTINCT ad.admission_id) AS admissions
                FROM doctor d JOIN department dep ON dep.dept_id=d.dept_id
                LEFT JOIN appointment ap ON ap.doctor_id=d.doctor_id
                LEFT JOIN admission ad ON ad.doctor_id=d.doctor_id
                GROUP BY d.doctor_id,d.name,dep.dept_name ORDER BY d.name""")


def getPatientHistory(pid):
    return q("""SELECT 'Appointment' AS type, ap.appt_date AS on_date, d.name AS doctor,
                CONCAT(COALESCE(ap.reason, 'Consultation'), ' [', ap.status, ']') AS detail
                FROM appointment ap JOIN doctor d ON d.doctor_id=ap.doctor_id WHERE ap.patient_id=%s
                UNION ALL
                SELECT 'Admission', a.admit_date, d.name, COALESCE(a.diagnosis, 'Inpatient admission') FROM admission a
                JOIN doctor d ON d.doctor_id=a.doctor_id WHERE a.patient_id=%s ORDER BY on_date DESC""", (pid, pid))


def getBills(where="1=1", args=None):
    return q(f"""SELECT b.bill_id, p.name AS patient, b.room_charges, b.doctor_fee, b.medicine_charges,
                b.total_amount, IF(b.paid,'Paid','Unpaid') AS status, b.bill_date
                FROM bill b JOIN admission a ON a.admission_id=b.admission_id
                JOIN patient p ON p.patient_id=a.patient_id WHERE {where} ORDER BY b.bill_id DESC""", args)


def getBillInvoice(bill_id):
    row = q("""SELECT b.bill_id, b.room_charges, b.doctor_fee, b.medicine_charges, b.total_amount,
                      IF(b.paid,'Paid','Unpaid') AS status, b.bill_date,
                      a.admission_id, a.admit_date, a.discharge_date, a.diagnosis,
                      p.patient_id, p.name AS patient_name, p.phone, p.address,
                      r.room_no, r.room_type, r.daily_charge, d.name AS doctor_name
               FROM bill b
               JOIN admission a ON a.admission_id = b.admission_id
               JOIN patient p ON p.patient_id = a.patient_id
               JOIN room r ON r.room_id = a.room_id
               JOIN doctor d ON d.doctor_id = a.doctor_id
               WHERE b.bill_id = %s""", (bill_id,), one=True)
    return fmtrows([row])[0] if row else None


def getBillingSummary():
    s = q("""SELECT COUNT(*) AS count,
                    COALESCE(SUM(total_amount), 0) AS total_billed,
                    COALESCE(SUM(IF(paid, total_amount, 0)), 0) AS collected,
                    COALESCE(SUM(IF(NOT paid, total_amount, 0)), 0) AS pending
             FROM bill""", one=True)
    return {
        "count": s["count"],
        "total_billed": float(s["total_billed"]),
        "collected": float(s["collected"]),
        "pending": float(s["pending"]),
    }


# ------------------------------------------------------------------ public pages: landing, login, register, logout
@app.route("/")
def index():
    u = me()
    if u:
        return redirect(url_for(ROLE_HOME[u["role"]]))
    return page("auth/landing.html", title="Welcome")


DEMO = {"patient": ("asha", "patient123"), "doctor": ("rakesh", "doctor123"), "staff": ("sunita", "staff123")}


@app.route("/login/<role>", methods=["GET", "POST"])
def login(role):
    if role not in ROLES:
        abort(404)
    R = ROLES[role]
    if me():
        return redirect(url_for(ROLE_HOME[me()["role"]]))
    if request.method == "POST":
        uname = request.form.get("username", "").strip().lower()
        row = q("""SELECT u.*, COALESCE(p.name,d.name,s.name) AS name, d.is_active
                   FROM users u LEFT JOIN patient p ON p.patient_id=u.patient_id
                   LEFT JOIN doctor d ON d.doctor_id=u.doctor_id LEFT JOIN staff s ON s.staff_id=u.staff_id
                   WHERE u.username=%s AND u.role=%s""", (uname, R), one=True)
        if row and check_password_hash(row["password_hash"], request.form.get("password", "")) \
                and (R != "DOCTOR" or row["is_active"]):
            session.clear()
            session.permanent = True
            session["user"] = {"id": row["user_id"], "username": row["username"], "role": R, "name": row["name"],
                               "patient_id": row["patient_id"], "doctor_id": row["doctor_id"], "staff_id": row["staff_id"]}
            return redirect(url_for(ROLE_HOME[R]))
        flash("Invalid username or password for this portal.", "err")
    return page("auth/login.html", title=f"{role.capitalize()} Login", role=role, hints=SHOW_DEMO_HINTS, demo=DEMO[role])


@app.route("/register", methods=["GET", "POST"])
def register():
    if me():
        return redirect(url_for(ROLE_HOME[me()["role"]]))
    reg_role = request.args.get("role", "patient")
    if reg_role not in ("patient", "doctor", "staff"):
        reg_role = "patient"
    if request.method == "POST":
        f = request.form
        account, err = validate_account(f)
        dob = parse_date(f.get("dob"))
        if not err and (not dob or dob > dt.date.today()):
            err = "Enter a valid date of birth."
        if not err and f.get("gender") not in ("M", "F", "O"):
            err = "Select a gender."
        if err:
            flash(err, "err")
        else:
            try:
                create_patient(f, account)
                flash("Account created. You can now log in.", "ok")
                return redirect(url_for("login", role="patient"))
            except pymysql.MySQLError as e:
                flash(db_msg(e), "err")
    return page("auth/register.html", title="Register", f=request.form, reg_role=reg_role)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "ok")
    return redirect(url_for("index"))


@app.route("/settings")
@login_required()
def settings_page():
    u = me()
    meta = {}
    if u["role"] == "STAFF":
        s = q("SELECT designation, email, phone FROM staff WHERE staff_id=%s", (u["staff_id"],), one=True)
        if s:
            meta = {"Designation": s["designation"], "Email": s["email"], "Phone": s["phone"] or "-"}
    elif u["role"] == "DOCTOR":
        d = q("""SELECT d.specialization, dep.dept_name, d.email FROM doctor d
                 JOIN department dep ON dep.dept_id=d.dept_id WHERE d.doctor_id=%s""", (u["doctor_id"],), one=True)
        if d:
            meta = {"Department": d["dept_name"], "Specialization": d["specialization"], "Email": d["email"]}
    elif u["role"] == "PATIENT":
        p = q("SELECT patient_id, phone, email FROM patient WHERE patient_id=%s", (u["patient_id"],), one=True)
        if p:
            meta = {"Patient ID": f"#{p['patient_id']}", "Phone": p["phone"] or "-", "Email": p["email"] or "-"}
    return page("account/settings.html", title="Settings", profile_meta=meta)


@app.route("/account/password", methods=["GET", "POST"])
@login_required()
def account_password():
    if request.method == "POST":
        f = request.form
        row = q("SELECT password_hash FROM users WHERE user_id=%s", (me()["id"],), one=True)
        if not check_password_hash(row["password_hash"], f.get("current", "")):
            flash("Current password is wrong.", "err")
        elif len(f.get("new", "")) < 6 or f["new"] != f.get("confirm"):
            flash("New password must be at least 6 characters and match the confirmation.", "err")
        else:
            run("UPDATE users SET password_hash=%s WHERE user_id=%s",
                (generate_password_hash(f["new"], method="pbkdf2:sha256"), me()["id"]))
            flash("Password changed.", "ok")
            return redirect(url_for(ROLE_HOME[me()["role"]]))
    return redirect(url_for("settings_page"))


@app.errorhandler(400)
def e400(e):
    return page("errors/error.html", title="Request Rejected", heading="Request Rejected",
                message="The form session expired or the security token was invalid. Please refresh and try again."), 400


@app.errorhandler(403)
def e403(e):
    return page("errors/error.html", title="Access Denied", heading="Access Denied (403)",
                message="Your account role does not have permission to access this resource."), 403


@app.errorhandler(404)
def e404(e):
    return page("errors/error.html", title="Page Not Found", heading="Page Not Found (404)",
                message="The requested hospital portal page could not be located."), 404


# ------------------------------------------------------------------ shared booking screen (patient + staff)
def booking_screen(patients=None, action=None):
    today = dt.date.today()
    docs = q("""SELECT d.doctor_id, d.name, d.specialization, dep.dept_name FROM doctor d
                JOIN department dep ON dep.dept_id=d.dept_id WHERE d.is_active ORDER BY d.name""")
    departments = sorted({d["dept_name"] for d in docs})
    sel_doc = request.args.get("doctor_id", type=int)
    sel_pat = request.args.get("patient_id", type=int) if patients else (me()["patient_id"] if me()["role"] == "PATIENT" else None)
    day = parse_date(request.args.get("date"))
    slots, own_day, doc_name, free = None, None, "", 0
    if sel_doc and day and any(d["doctor_id"] == sel_doc for d in docs):
        if day < today or day > today + dt.timedelta(days=BOOK_AHEAD_DAYS):
            flash(f"Choose a date between {today} and {today + dt.timedelta(days=BOOK_AHEAD_DAYS)}.", "err")
        else:
            slots = slot_state(sel_doc, day)
            free = sum(1 for s in slots if s["state"] == "free")
            doc_name = next(d["name"] for d in docs if d["doctor_id"] == sel_doc)
            if sel_pat:
                own_day = q(f"SELECT appt_time FROM appointment WHERE patient_id=%s AND appt_date=%s AND status IN {ACTIVE}",
                            (sel_pat, day), one=True)
                if own_day:
                    own_day = {"appt_time": fmt(own_day["appt_time"])}
            if patients and not sel_pat:
                slots = None
    return page("patient/book.html", title="Book Appointment", patients=patients, doctors=docs, departments=departments,
                sel_doc=sel_doc, sel_pat=sel_pat,
                sel_date=day.isoformat() if day else today.isoformat(), min_date=today.isoformat(),
                max_date=(today + dt.timedelta(days=BOOK_AHEAD_DAYS)).isoformat(), slots=slots, own_day=own_day,
                doc_name=doc_name, free=free, mins=SLOT_MINUTES, ahead=BOOK_AHEAD_DAYS, action=action)


def booking_submit(patient_id, back, subject):
    f = request.form
    try:
        doctor_id = int(f["doctor_id"])
    except (KeyError, ValueError):
        abort(400)
    ok, msg = book_appointment(patient_id, doctor_id, parse_date(f.get("date")), f.get("slot", ""),
                               f.get("reason", "").strip(), subject)
    flash(msg, "ok" if ok else "err")
    return redirect(back if ok else url_for(request.endpoint, doctor_id=doctor_id, date=f.get("date"),
                                            **({"patient_id": patient_id} if subject != "You" else {})))


# ------------------------------------------------------------------ PATIENT portal
@app.route("/patient")
@login_required("PATIENT")
def patient_home():
    pid = me()["patient_id"]
    one = lambda s, a=(): q(s, a, one=True)["n"]
    upcoming = appts(f"ap.patient_id=%s AND ap.status IN ('PENDING','APPROVED') AND {FUTURE}", (pid,), limit=5)
    recent_history = appts("ap.patient_id=%s", (pid,), order="ap.appt_date DESC, ap.appt_time DESC", limit=5)
    adm = q("""SELECT r.room_no, r.room_type, d.name AS doctor, a.admit_date, a.diagnosis FROM admission a
               JOIN room r ON r.room_id=a.room_id JOIN doctor d ON d.doctor_id=a.doctor_id
               WHERE a.patient_id=%s AND a.discharge_date IS NULL""", (pid,), one=True)
    return page("patient/dashboard.html", title="Patient Dashboard", name=me()["name"], upcoming=upcoming,
                recent_history=recent_history, adm=fmtrows([adm])[0] if adm else None,
                pending=one("SELECT COUNT(*) n FROM appointment WHERE patient_id=%s AND status='PENDING'", (pid,)),
                approved=one("SELECT COUNT(*) n FROM appointment WHERE patient_id=%s AND status='APPROVED'", (pid,)),
                done=one("SELECT COUNT(*) n FROM appointment WHERE patient_id=%s AND status='COMPLETED'", (pid,)),
                unpaid=one("""SELECT COUNT(*) n FROM bill b JOIN admission a ON a.admission_id=b.admission_id
                              WHERE a.patient_id=%s AND NOT b.paid""", (pid,)))


@app.route("/patient/book", methods=["GET", "POST"])
@login_required("PATIENT")
def patient_book():
    if request.method == "POST":
        return booking_submit(me()["patient_id"], url_for("patient_appts"), "You")
    return booking_screen(patients=None, action=url_for("patient_book"))


@app.route("/patient/appointments")
@login_required("PATIENT")
def patient_appts():
    pid = me()["patient_id"]
    status_filter = request.args.get("status", "")
    where, args = "ap.patient_id=%s", [pid]
    if status_filter in ("PENDING", "APPROVED", "COMPLETED", "REJECTED", "WITHDRAWN", "CANCELLED"):
        where += " AND ap.status=%s"
        args.append(status_filter)
    rows = appts(where, tuple(args), order="ap.appt_date DESC, ap.appt_time DESC")
    cnts = q("SELECT status, COUNT(*) n FROM appointment WHERE patient_id=%s GROUP BY status", (pid,))
    cmap = {r["status"]: r["n"] for r in cnts}
    counts_map = {
        "all": sum(cmap.values()),
        "PENDING": cmap.get("PENDING", 0),
        "APPROVED": cmap.get("APPROVED", 0),
        "COMPLETED": cmap.get("COMPLETED", 0),
    }
    return page("patient/appointments.html", title="My Appointments", rows=rows,
                status_filter=status_filter, counts_map=counts_map)


@app.route("/patient/appointments/<int:appt_id>/cancel", methods=["POST"])
@login_required("PATIENT")
def patient_cancel(appt_id):
    n, _ = run(f"""UPDATE appointment SET status='CANCELLED', decision_note='Cancelled by patient', decided_at=NOW()
                   WHERE appointment_id=%s AND patient_id=%s AND status IN ('PENDING','APPROVED') AND {FUTURE_ROW}""",
               (appt_id, me()["patient_id"]))
    flash("Appointment cancelled. The slot is free again." if n else "This appointment can no longer be cancelled.",
          "ok" if n else "err")
    return redirect(url_for("patient_appts"))


@app.route("/patient/records")
@login_required("PATIENT")
def patient_records():
    pid = me()["patient_id"]
    adm = fmtrows(q("""SELECT a.admit_date, a.discharge_date, r.room_no, r.room_type, d.name AS doctor, a.diagnosis
                       FROM admission a JOIN room r ON r.room_id=a.room_id JOIN doctor d ON d.doctor_id=a.doctor_id
                       WHERE a.patient_id=%s ORDER BY a.admit_date DESC""", (pid,)))
    bills = fmtrows(getBills("a.patient_id=%s", (pid,)))
    visits = appts("ap.patient_id=%s AND ap.status='COMPLETED'", (pid,), order="ap.appt_date DESC")
    return page("patient/records.html", title="Medical Records & Billing", adm=adm, bills=bills, visits=visits)


@app.route("/patient/bills/<int:bill_id>/invoice")
@login_required("PATIENT")
def patient_invoice(bill_id):
    inv = getBillInvoice(bill_id)
    if not inv or inv["patient_id"] != me()["patient_id"]:
        abort(404 if not inv else 403)
    return page("staff/invoice.html", title=f"Invoice #{bill_id}", inv=inv, back_url=url_for("patient_records"))


@app.route("/patient/profile", methods=["GET", "POST"])
@login_required("PATIENT")
def patient_profile():
    pid = me()["patient_id"]
    if request.method == "POST":
        f = request.form
        try:
            run("UPDATE patient SET phone=%s, email=%s, address=%s WHERE patient_id=%s",
                (f.get("phone", "").strip() or None, f.get("email", "").strip() or None,
                 f.get("address", "").strip() or None, pid))
            flash("Profile updated.", "ok")
        except pymysql.MySQLError as e:
            flash(db_msg(e), "err")
        return redirect(url_for("patient_profile"))
    p = fmtrows([q("SELECT * FROM patient WHERE patient_id=%s", (pid,), one=True)])[0]
    return page("patient/profile.html", title="My Profile", p=p)


# ------------------------------------------------------------------ DOCTOR portal
@app.route("/doctor")
@login_required("DOCTOR")
def doctor_home():
    did = me()["doctor_id"]
    one = lambda s: q(s, (did,), one=True)["n"]
    doc_info = q("""SELECT d.specialization, dep.dept_name, dep.floor_no FROM doctor d
                    JOIN department dep ON dep.dept_id=d.dept_id WHERE d.doctor_id=%s""", (did,), one=True)
    today = appts("ap.doctor_id=%s AND ap.appt_date=CURRENT_DATE AND ap.status IN ('APPROVED','COMPLETED')", (did,))
    pending = appts("ap.doctor_id=%s AND ap.status='PENDING'", (did,), limit=5)
    upcoming = appts(f"ap.doctor_id=%s AND ap.status='APPROVED' AND {FUTURE}", (did,), limit=6)
    inpat = fmtrows(q("""SELECT p.name AS patient, r.room_no, a.admit_date, a.diagnosis FROM admission a
                         JOIN patient p ON p.patient_id=a.patient_id JOIN room r ON r.room_id=a.room_id
                         WHERE a.doctor_id=%s AND a.discharge_date IS NULL""", (did,)))
    return page("doctor/dashboard.html", title="Doctor Dashboard", name=me()["name"], doc_info=doc_info,
                today=today, pending=pending, upcoming=upcoming, inpat=inpat,
                n_total=one("SELECT COUNT(*) n FROM appointment WHERE doctor_id=%s"),
                n_pending=one("SELECT COUNT(*) n FROM appointment WHERE doctor_id=%s AND status='PENDING'"),
                n_today=one("SELECT COUNT(*) n FROM appointment WHERE doctor_id=%s AND appt_date=CURRENT_DATE AND status IN ('APPROVED','COMPLETED')"),
                n_completed=one("SELECT COUNT(*) n FROM appointment WHERE doctor_id=%s AND status='COMPLETED'"),
                n_inpat=len(inpat))


@app.route("/doctor/requests")
@login_required("DOCTOR")
def doctor_requests():
    rows = appts("ap.doctor_id=%s AND ap.status='PENDING'", (me()["doctor_id"],))
    return page("doctor/requests.html", title="Appointment Requests", rows=rows)


@app.route("/doctor/schedule")
@login_required("DOCTOR")
def doctor_schedule():
    did = me()["doctor_id"]
    when = request.args.get("when", "upcoming")
    cond = {"upcoming": f"AND {FUTURE}", "today": "AND ap.appt_date=CURRENT_DATE", "past": f"AND NOT {FUTURE}", "all": ""}.get(when, "")
    rows = appts(f"ap.doctor_id=%s AND ap.status<>'PENDING' {cond}", (did,),
                 order="ap.appt_date DESC, ap.appt_time DESC" if when in ("past", "all") else "ap.appt_date, ap.appt_time")
    all_events = appts("ap.doctor_id=%s", (did,), order="ap.appt_date, ap.appt_time")
    return page("doctor/schedule.html", title="Consultation Schedule", rows=rows, when=when, all_events=all_events)


ACTIONS = {  # action: (from status, to status, note required, extra SQL condition, default note, error text)
    "approve": ("PENDING", "APPROVED", False, f"AND {FUTURE_ROW}", "Approved", "This request is no longer pending or its time has passed."),
    "reject": ("PENDING", "REJECTED", True, "", None, "This request is no longer pending."),
    "withdraw": ("APPROVED", "WITHDRAWN", True, f"AND {FUTURE_ROW}", None, "Only an upcoming approved appointment can be withdrawn."),
    "complete": ("APPROVED", "COMPLETED", False, "AND appt_date <= CURRENT_DATE", "Visit completed", "Only an approved appointment can be completed on or after its day."),
}


@app.route("/doctor/appointments/<int:appt_id>/<action>", methods=["POST"])
@login_required("DOCTOR")
def doctor_action(appt_id, action):
    if action not in ACTIONS:
        abort(404)
    frm, to, need_note, extra, default, err = ACTIONS[action]
    note = request.form.get("note", "").strip()[:200] or default
    if need_note and not note:
        flash("A reason is required for this action.", "err")
        return redirect(request.referrer or url_for("doctor_home"))
    n, _ = run(f"""UPDATE appointment SET status=%s, decision_note=%s, decided_at=NOW()
                   WHERE appointment_id=%s AND doctor_id=%s AND status=%s {extra}""",
               (to, note, appt_id, me()["doctor_id"], frm))
    flash(f"Appointment #{appt_id} marked {to}." if n else err, "ok" if n else "err")
    return redirect(request.referrer or url_for("doctor_home"))


def doctor_knows(did, pid):
    return q("""SELECT 1 AS x FROM dual WHERE EXISTS (SELECT 1 FROM appointment WHERE doctor_id=%s AND patient_id=%s)
                OR EXISTS (SELECT 1 FROM admission WHERE doctor_id=%s AND patient_id=%s)""", (did, pid, did, pid), one=True)


@app.route("/doctor/patients")
@login_required("DOCTOR")
def doctor_patients():
    did = me()["doctor_id"]
    rows = fmtrows(q("""SELECT p.patient_id, p.name, p.gender, TIMESTAMPDIFF(YEAR,p.dob,CURRENT_DATE) AS age, p.phone,
        (SELECT COUNT(*) FROM appointment a WHERE a.patient_id=p.patient_id AND a.doctor_id=%s AND a.status='COMPLETED') AS visits,
        (SELECT MAX(a.appt_date) FROM appointment a WHERE a.patient_id=p.patient_id AND a.doctor_id=%s AND a.status='COMPLETED') AS last_visit
        FROM patient p WHERE EXISTS (SELECT 1 FROM appointment a WHERE a.patient_id=p.patient_id AND a.doctor_id=%s)
        OR EXISTS (SELECT 1 FROM admission ad WHERE ad.patient_id=p.patient_id AND ad.doctor_id=%s) ORDER BY p.name""",
                     (did, did, did, did)))
    return page("doctor/patients.html", title="My Patients", rows=rows)


@app.route("/doctor/patients/<int:pid>")
@login_required("DOCTOR")
def doctor_patient(pid):
    did = me()["doctor_id"]
    if not doctor_knows(did, pid):
        abort(403)
    p = fmtrows([q("SELECT *, TIMESTAMPDIFF(YEAR,dob,CURRENT_DATE) AS age FROM patient WHERE patient_id=%s", (pid,), one=True)])[0]
    visits = appts("ap.patient_id=%s AND ap.doctor_id=%s", (pid, did), order="ap.appt_date DESC")
    adm = fmtrows(q("""SELECT a.admit_date, a.discharge_date, r.room_no, a.diagnosis FROM admission a
                       JOIN room r ON r.room_id=a.room_id WHERE a.patient_id=%s AND a.doctor_id=%s ORDER BY a.admit_date DESC""", (pid, did)))
    return page("doctor/patient_detail.html", title=p["name"], p=p, visits=visits, adm=adm)


@app.route("/doctor/hours", methods=["GET", "POST"])
@login_required("DOCTOR")
def doctor_hours():
    did = me()["doctor_id"]
    if request.method == "POST":
        s, e = request.form.get("start", ""), request.form.get("end", "")
        try:
            ts, te = dt.time.fromisoformat(s), dt.time.fromisoformat(e)
        except ValueError:
            flash("Enter valid times.", "err")
            return redirect(url_for("doctor_hours"))
        if te <= ts or ts.minute % 10 or te.minute % 10:
            flash("End time must be after start time, and both must be on 10-minute marks.", "err")
        else:
            try:
                run("""INSERT INTO doctor_schedule(doctor_id,shift_start,shift_end) VALUES (%s,%s,%s)
                       ON DUPLICATE KEY UPDATE shift_start=VALUES(shift_start), shift_end=VALUES(shift_end)""", (did, s, e))
                flash("Working hours saved. New bookings use the new hours; existing appointments are not changed.", "ok")
            except pymysql.MySQLError as ex:
                flash(db_msg(ex), "err")
        return redirect(url_for("doctor_hours"))
    doc = q("""SELECT d.*, dep.dept_name, dep.floor_no FROM doctor d
               JOIN department dep ON dep.dept_id=d.dept_id WHERE d.doctor_id=%s""", (did,), one=True)
    sch = fmtrows([q("SELECT shift_start, shift_end FROM doctor_schedule WHERE doctor_id=%s", (did,), one=True)
                   or {"shift_start": dt.timedelta(hours=9), "shift_end": dt.timedelta(hours=17)}])[0]
    n = (int(sch["shift_end"][:2]) * 60 + int(sch["shift_end"][3:]) - int(sch["shift_start"][:2]) * 60 - int(sch["shift_start"][3:])) // SLOT_MINUTES
    return page("doctor/hours.html", title="Profile & Working Hours", doc=doc, s=sch, n=n, mins=SLOT_MINUTES)


# ------------------------------------------------------------------ STAFF portal
@app.route("/staff")
@login_required("STAFF")
def staff_home():
    one = lambda s: q(s, one=True)["n"]
    today = appts("ap.appt_date=CURRENT_DATE AND ap.status IN ('PENDING','APPROVED','COMPLETED')")
    if not today:
        today = appts("1=1", order="ap.appt_date DESC, ap.appt_time DESC", limit=8)
    rooms = fmtrows(getAvailableRooms())
    recent_patients = fmtrows(q("""SELECT patient_id, name, gender, TIMESTAMPDIFF(YEAR, dob, CURRENT_DATE) AS age, phone
                                   FROM patient ORDER BY patient_id DESC LIMIT 5"""))

    trend_rows = q("""SELECT DATE_FORMAT(appt_date, '%%b %%d') AS lbl, COUNT(*) AS cnt
                      FROM appointment GROUP BY appt_date ORDER BY appt_date DESC LIMIT 7""")
    trend_rows.reverse()
    chart_trends = {
        "labels": [r["lbl"] for r in trend_rows],
        "counts": [r["cnt"] for r in trend_rows],
    }

    dept_rows = q("""SELECT dep.dept_name, COUNT(DISTINCT ap.patient_id) + COUNT(DISTINCT ad.patient_id) AS cnt
                     FROM department dep
                     LEFT JOIN doctor d ON d.dept_id = dep.dept_id
                     LEFT JOIN appointment ap ON ap.doctor_id = d.doctor_id
                     LEFT JOIN admission ad ON ad.doctor_id = d.doctor_id
                     GROUP BY dep.dept_id, dep.dept_name ORDER BY dep.dept_name""")
    chart_depts = {
        "labels": [r["dept_name"] for r in dept_rows],
        "counts": [int(r["cnt"]) for r in dept_rows],
    }

    unpaid_amt = q("SELECT COALESCE(SUM(total_amount),0) AS amt FROM bill WHERE NOT paid", one=True)["amt"]
    stats = {
        "patients": one("SELECT COUNT(*) n FROM patient"),
        "doctors": one("SELECT COUNT(*) n FROM doctor WHERE is_active"),
        "total_doctors": one("SELECT COUNT(*) n FROM doctor"),
        "today_appts": one("SELECT COUNT(*) n FROM appointment WHERE appt_date=CURRENT_DATE AND status IN ('PENDING','APPROVED','COMPLETED')"),
        "pending_appts": one("SELECT COUNT(*) n FROM appointment WHERE status='PENDING'"),
        "admitted": one("SELECT COUNT(*) n FROM admission WHERE discharge_date IS NULL"),
        "avail_rooms": one("SELECT COUNT(*) n FROM room r WHERE NOT EXISTS (SELECT 1 FROM admission a WHERE a.room_id=r.room_id AND a.discharge_date IS NULL)"),
        "total_rooms": one("SELECT COUNT(*) n FROM room"),
        "unpaid_bills": one("SELECT COUNT(*) n FROM bill WHERE NOT paid"),
        "unpaid_amount": float(unpaid_amt),
    }
    return page("staff/dashboard.html", title="Hospital Dashboard", stats=stats, today=today, rooms=rooms,
                recent_patients=recent_patients, chart_trends=chart_trends, chart_depts=chart_depts)


@app.route("/staff/patients", methods=["GET", "POST"])
@login_required("STAFF")
def staff_patients():
    if request.method == "POST":
        f = request.form
        account, err = (None, None)
        if f.get("username", "").strip() or f.get("password", ""):
            account, err = validate_account({**f, "confirm": f.get("password", "")})
        dob = parse_date(f.get("dob"))
        if not err and (not dob or dob > dt.date.today()):
            err = "Enter a valid date of birth."
        if err:
            flash(err, "err")
            return redirect(url_for("staff_patients"))
        try:
            pid = create_patient(f, account)
            flash(f"Patient registered with ID {pid}" + (" and a portal login." if account else " (no portal login)."), "ok")
        except pymysql.MySQLError as e:
            flash(db_msg(e), "err")
        return redirect(url_for("staff_patients"))
    term = request.args.get("q", "").strip()
    gender = request.args.get("gender", "").strip()
    where = ["(p.name LIKE %s OR p.phone LIKE %s OR p.patient_id=%s)"]
    args = [f"%{term}%", f"%{term}%", term if term.isdigit() else 0]
    if gender in ("M", "F", "O"):
        where.append("p.gender=%s")
        args.append(gender)
    rows = fmtrows(q(f"""SELECT p.patient_id, p.name, p.gender, p.dob,
                                TIMESTAMPDIFF(YEAR, p.dob, CURRENT_DATE) AS age,
                                p.phone, p.email, p.address,
                                u.username, u.created_at AS registered_at
                         FROM patient p
                         LEFT JOIN users u ON u.patient_id = p.patient_id
                         WHERE {' AND '.join(where)} ORDER BY p.name""", tuple(args)))
    return page("staff/patients.html", title="Patient Directory", term=term, gender=gender, rows=rows)


@app.route("/staff/patients/<int:pid>")
@login_required("STAFF")
def staff_patient(pid):
    p = q("""SELECT p.*, TIMESTAMPDIFF(YEAR, p.dob, CURRENT_DATE) AS age,
                    u.username, u.created_at AS registered_at
             FROM patient p LEFT JOIN users u ON u.patient_id = p.patient_id
             WHERE p.patient_id=%s""", (pid,), one=True)
    if not p:
        abort(404)
    p = fmtrows([p])[0]
    return page("staff/patient_detail.html", title=p["name"], p=p,
                visits=appts("ap.patient_id=%s", (pid,), order="ap.appt_date DESC"),
                hist=fmtrows(getPatientHistory(pid)))


@app.route("/staff/appointments")
@login_required("STAFF")
def staff_appts():
    day, status, doc = request.args.get("date", ""), request.args.get("status", ""), request.args.get("doctor_id", type=int)
    where, args = ["1=1"], []
    if parse_date(day):
        where.append("ap.appt_date=%s"); args.append(day)
    if status in ("PENDING", "APPROVED", "REJECTED", "WITHDRAWN", "CANCELLED", "COMPLETED"):
        where.append("ap.status=%s"); args.append(status)
    if doc:
        where.append("ap.doctor_id=%s"); args.append(doc)
    rows = appts(" AND ".join(where), args, order="ap.appt_date DESC, ap.appt_time DESC", limit=200)
    docs = q("SELECT doctor_id, name FROM doctor ORDER BY name")
    return page("staff/appointments.html", title="Appointment Management", rows=rows, day=day, status=status, docs=docs, doc=doc)


@app.route("/staff/appointments/<int:appt_id>/cancel", methods=["POST"])
@login_required("STAFF")
def staff_cancel(appt_id):
    n, _ = run(f"""UPDATE appointment SET status='CANCELLED', decision_note='Cancelled by front desk', decided_at=NOW()
                   WHERE appointment_id=%s AND status IN ('PENDING','APPROVED') AND {FUTURE_ROW}""", (appt_id,))
    flash("Appointment cancelled." if n else "This appointment can no longer be cancelled.", "ok" if n else "err")
    return redirect(request.referrer or url_for("staff_appts"))


@app.route("/staff/book", methods=["GET", "POST"])
@login_required("STAFF")
def staff_book():
    if request.method == "POST":
        try:
            pid = int(request.form["patient_id"])
        except (KeyError, ValueError):
            abort(400)
        return booking_submit(pid, url_for("staff_appts"), "This patient")
    pats = q("SELECT patient_id, name FROM patient ORDER BY name")
    return booking_screen(patients=pats, action=url_for("staff_book"))


@app.route("/staff/doctors", methods=["GET", "POST"])
@login_required("STAFF")
def staff_doctors():
    if request.method == "POST":
        f = request.form
        account, err = validate_account({**f, "confirm": f.get("password", "")})
        try:
            ts, te = dt.time.fromisoformat(f.get("start", "09:00")), dt.time.fromisoformat(f.get("end", "17:00"))
            if not err and (te <= ts or ts.minute % 10 or te.minute % 10):
                err = "Working hours: end must be after start, on 10-minute marks."
        except ValueError:
            err = "Enter valid working hours."
        if err:
            flash(err, "err")
            return redirect(url_for("staff_doctors"))

        def work(c):
            c.execute("INSERT INTO doctor(dept_id,name,specialization,phone,email) VALUES (%s,%s,%s,%s,%s)",
                      (f["dept_id"], f["name"].strip(), f["specialization"].strip(), f.get("phone", "").strip() or None, f["email"].strip()))
            did = c.lastrowid
            c.execute("INSERT INTO doctor_schedule VALUES (%s,%s,%s)", (did, f["start"], f["end"]))
            c.execute("INSERT INTO users(username,password_hash,role,doctor_id) VALUES (%s,%s,'DOCTOR',%s)", (account[0], account[1], did))
            return did
        try:
            flash(f"Doctor added with ID {tx(work)} and a portal login.", "ok")
        except pymysql.MySQLError as e:
            flash(db_msg(e), "err")
        return redirect(url_for("staff_doctors"))
    rows = fmtrows(q("""SELECT d.doctor_id, d.name, dep.dept_name AS department, d.specialization, d.phone,
                        COALESCE(CONCAT(TIME_FORMAT(s.shift_start,'%%H:%%i'),' - ',TIME_FORMAT(s.shift_end,'%%H:%%i')),'-') AS working_hours,
                        d.is_active FROM doctor d JOIN department dep ON dep.dept_id=d.dept_id
                        LEFT JOIN doctor_schedule s ON s.doctor_id=d.doctor_id ORDER BY d.name""", ()))
    return page("staff/doctors.html", title="Doctors", rows=rows, depts=q("SELECT dept_id, dept_name FROM department ORDER BY dept_name"))


@app.route("/staff/doctors/<int:did>/toggle", methods=["POST"])
@login_required("STAFF")
def staff_doctor_toggle(did):
    run("UPDATE doctor SET is_active = NOT is_active WHERE doctor_id=%s", (did,))
    flash("Doctor status changed. Inactive doctors cannot log in or receive new bookings; existing appointments stay as they are.", "ok")
    return redirect(url_for("staff_doctors"))


@app.route("/staff/admissions", methods=["GET", "POST"])
@login_required("STAFF")
def staff_admissions():
    if request.method == "POST":
        f = request.form
        try:
            if f["action"] == "admit":
                ok, msg = admitPatient(f["patient_id"], f["room_id"], f["doctor_id"], f.get("diagnosis", ""))
                flash(msg, "ok" if ok else "err")
            else:
                ok = dischargePatient(f["admission_id"], f.get("doctor_fee", 0), f.get("medicine", 0))
                flash("Patient discharged and bill generated." if ok else "Discharge rejected: already discharged.", "ok" if ok else "err")
        except pymysql.MySQLError as e:
            flash(db_msg(e), "err")
        return redirect(url_for("staff_admissions"))
    cur = getActiveAdmissions()
    free_rooms = [r for r in getAvailableRooms() if r["status"] == "Available"]
    # only patients who are not currently admitted can be admitted
    free_pats = q("""SELECT p.patient_id, p.name FROM patient p
                     WHERE NOT EXISTS (SELECT 1 FROM admission a WHERE a.patient_id=p.patient_id AND a.discharge_date IS NULL)
                     ORDER BY p.name""")
    return page("staff/admissions.html", title="Inpatient Admissions", pats=free_pats,
                docs=q("SELECT doctor_id,name FROM doctor WHERE is_active"),
                rooms=free_rooms, sel_room=request.args.get("room_id", type=int), cur=cur, curf=fmtrows(cur))


@app.route("/staff/rooms")
@login_required("STAFF")
def staff_rooms():
    room_cards = fmtrows(q("""SELECT r.room_id, r.room_no, r.room_type, r.daily_charge,
                                     CASE WHEN a.admission_id IS NULL THEN 'Available' ELSE 'Occupied' END AS status,
                                     p.name AS patient, d.name AS doctor, a.admit_date,
                                     DATEDIFF(CURRENT_DATE, a.admit_date) AS days_admitted, a.diagnosis
                              FROM room r
                              LEFT JOIN admission a ON a.room_id = r.room_id AND a.discharge_date IS NULL
                              LEFT JOIN patient p ON p.patient_id = a.patient_id
                              LEFT JOIN doctor d ON d.doctor_id = a.doctor_id
                              ORDER BY r.room_no"""))
    total = len(room_cards)
    occupied = sum(1 for r in room_cards if r["status"] == "Occupied")
    bed_stats = {"total": total, "occupied": occupied, "available": total - occupied}
    return page("staff/rooms.html", title="Rooms & Bed Management", bed_stats=bed_stats, room_cards=room_cards)


@app.route("/staff/bills", methods=["GET"])
@login_required("STAFF")
def staff_bills():
    rows = fmtrows(getBills())
    return page("staff/bills.html", title="Billing & Invoices", rows=rows, summary=getBillingSummary())


@app.route("/staff/bills/<int:bill_id>/invoice")
@login_required("STAFF")
def staff_invoice(bill_id):
    inv = getBillInvoice(bill_id)
    if not inv:
        abort(404)
    return page("staff/invoice.html", title=f"Invoice #{bill_id}", inv=inv, back_url=url_for("staff_bills"))


@app.route("/staff/payments")
@login_required("STAFF")
def staff_payments():
    filter_status = request.args.get("status", "")
    where, args = "1=1", None
    if filter_status == "Paid":
        where = "b.paid = TRUE"
    elif filter_status == "Unpaid":
        where = "b.paid = FALSE"
    rows = fmtrows(getBills(where, args))
    all_bills = getBills()
    paid_count = sum(1 for b in all_bills if b["status"] == "Paid")
    unpaid_count = sum(1 for b in all_bills if b["status"] == "Unpaid")
    return page("staff/payments.html", title="Payments & Revenue", rows=rows, summary=getBillingSummary(),
                paid_count=paid_count, unpaid_count=unpaid_count, filter_status=filter_status)


@app.route("/staff/bills/<int:bill_id>/pay", methods=["POST"])
@login_required("STAFF")
def staff_bill_pay(bill_id):
    n, _ = run("UPDATE bill SET paid=TRUE WHERE bill_id=%s AND NOT paid", (bill_id,))
    flash("Bill marked as paid." if n else "Bill is already paid.", "ok" if n else "err")
    return redirect(request.referrer or url_for("staff_bills"))


@app.route("/staff/staff", methods=["GET", "POST"])
@login_required("STAFF")
def staff_management():
    if request.method == "POST":
        f = request.form
        account, err = validate_account({**f, "confirm": f.get("password", "")})
        if not err and (not f.get("name", "").strip() or not f.get("designation", "").strip() or not f.get("email", "").strip()):
            err = "Name, designation, and email are required."
        if err:
            flash(err, "err")
            return redirect(url_for("staff_management"))

        def work(c):
            c.execute("INSERT INTO staff(name,designation,phone,email) VALUES (%s,%s,%s,%s)",
                      (f["name"].strip(), f["designation"].strip(), f.get("phone", "").strip() or None, f["email"].strip()))
            sid = c.lastrowid
            c.execute("INSERT INTO users(username,password_hash,role,staff_id) VALUES (%s,%s,'STAFF',%s)",
                      (account[0], account[1], sid))
            return sid
        try:
            flash(f"Staff member added with ID {tx(work)} and portal credentials.", "ok")
        except pymysql.MySQLError as e:
            flash(db_msg(e), "err")
        return redirect(url_for("staff_management"))

    rows = fmtrows(q("""SELECT s.staff_id, s.name, s.designation, s.phone, s.email, u.username, u.created_at
                        FROM staff s LEFT JOIN users u ON u.staff_id = s.staff_id
                        ORDER BY s.staff_id"""))
    return page("staff/staff.html", title="Staff Management", rows=rows)


@app.route("/staff/reports")
@login_required("STAFF")
def staff_reports():
    pid = request.args.get("patient_id", type=int) or 2
    status = fmtrows(q("SELECT status, COUNT(*) AS appointments FROM appointment GROUP BY status ORDER BY appointments DESC"))
    approval = fmtrows(q("""SELECT d.name AS doctor, SUM(ap.status='PENDING') AS pending,
                            SUM(ap.status IN ('APPROVED','COMPLETED')) AS approved, SUM(ap.status='REJECTED') AS rejected,
                            SUM(ap.status='WITHDRAWN') AS withdrawn FROM doctor d
                            LEFT JOIN appointment ap ON ap.doctor_id=d.doctor_id GROUP BY d.doctor_id, d.name ORDER BY d.name"""))
    billing = fmtrows(q("SELECT COUNT(*) AS bills, COALESCE(SUM(total_amount),0) AS total_billed, COALESCE(SUM(IF(paid,total_amount,0)),0) AS collected FROM bill"))

    trend_rows = q("""SELECT DATE_FORMAT(appt_date, '%%b %%d') AS lbl, COUNT(*) AS cnt
                      FROM appointment GROUP BY appt_date ORDER BY appt_date ASC LIMIT 12""")
    dept_rows = q("""SELECT dep.dept_name, COUNT(DISTINCT ap.appointment_id) AS appts,
                            COUNT(DISTINCT ad.admission_id) AS adms
                     FROM department dep
                     LEFT JOIN doctor d ON d.dept_id = dep.dept_id
                     LEFT JOIN appointment ap ON ap.doctor_id = d.doctor_id
                     LEFT JOIN admission ad ON ad.doctor_id = d.doctor_id
                     GROUP BY dep.dept_id, dep.dept_name ORDER BY dep.dept_name""")
    rev = getBillingSummary()
    analytics = {
        "trends": {"labels": [r["lbl"] for r in trend_rows], "counts": [r["cnt"] for r in trend_rows]},
        "depts": {"labels": [r["dept_name"] for r in dept_rows],
                  "appts": [int(r["appts"]) for r in dept_rows],
                  "adms": [int(r["adms"]) for r in dept_rows]},
        "statuses": {"labels": [r["status"] for r in status], "counts": [int(r["appointments"]) for r in status]},
        "revenue": {"total": rev["total_billed"], "collected": rev["collected"], "pending": rev["pending"]},
    }
    return page("staff/reports.html", title="Reports & Analytics",
                a=fmtrows(getAvailableRooms()), b=fmtrows(getActiveAdmissions()), c=fmtrows(getDoctorWorkload()),
                d=status, e=approval, f=billing, g=fmtrows(getPatientHistory(pid)), pid=pid,
                pats=q("SELECT patient_id,name FROM patient ORDER BY name"), analytics=analytics)


if __name__ == "__main__":
    app.run(port=5055)
