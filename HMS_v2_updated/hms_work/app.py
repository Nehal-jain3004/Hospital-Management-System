"""Hospital Management System - DBMS Mini Project (v2: role-based portal)
Team: Nehal Jain, Nandini Patidar
Stack: Python (Flask) + MySQL/MariaDB (PyMySQL, parameterized queries)

Portals
  Patient : register / login, book a 10-minute slot (one visit per day), cancel, view own records
  Doctor  : approve / reject requests, withdraw approved visits, mark completed, working hours, own patients
  Staff   : register patients, book on behalf of a patient, admissions & discharge, billing, reports
"""
import os, re, datetime as dt, functools, secrets
import pymysql
from flask import (Flask, render_template_string, request, redirect, url_for,
                   flash, session, abort)
from markupsafe import Markup
from werkzeug.security import generate_password_hash, check_password_hash

# ------------------------------------------------------------------ configuration
DB_HOST = "localhost"
DB_PORT = 3306
DB_USER = "root"
DB_PASSWORD = os.environ.get("HMS_PASS", "")   # <-- write your MySQL password here, e.g. DB_PASSWORD = "1234"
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


# ------------------------------------------------------------------ domain functions
FUTURE = "(ap.appt_date > CURRENT_DATE OR (ap.appt_date = CURRENT_DATE AND ap.appt_time > CURRENT_TIME))"
FUTURE_ROW = "(appt_date > CURRENT_DATE OR (appt_date = CURRENT_DATE AND appt_time > CURRENT_TIME))"


def appts(where="1=1", args=None, order="ap.appt_date, ap.appt_time", limit=None):
    sql = f"""SELECT ap.appointment_id, ap.appt_date, ap.appt_time, p.name AS patient, d.name AS doctor,
                     ap.reason, ap.status, ap.decision_note AS note,
                     {FUTURE} AS upcoming, (ap.appt_date <= CURRENT_DATE) AS can_complete
              FROM appointment ap JOIN patient p ON p.patient_id = ap.patient_id
              JOIN doctor d ON d.doctor_id = ap.doctor_id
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
    """Transaction: lock the room row, ensure doctor active and room free, then insert."""
    con = db()
    try:
        with con.cursor() as c:
            c.execute("START TRANSACTION")
            c.execute("SELECT room_id FROM room WHERE room_id=%s FOR UPDATE", (room_id,))
            c.execute("""INSERT INTO admission(patient_id,room_id,doctor_id,admit_date,diagnosis)
                         SELECT %s,%s,%s,CURRENT_DATE,%s
                         WHERE EXISTS (SELECT 1 FROM doctor WHERE doctor_id=%s AND is_active=TRUE)
                         AND NOT EXISTS (SELECT 1 FROM admission WHERE room_id=%s AND discharge_date IS NULL)""",
                      (patient_id, room_id, doctor_id, diagnosis, doctor_id, room_id))
            if c.rowcount != 1:
                con.rollback()
                return False
        con.commit()
        return True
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
    return q("""SELECT r.room_no, r.room_type, r.daily_charge,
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
                CONCAT(ap.reason, ' [', ap.status, ']') AS detail
                FROM appointment ap JOIN doctor d ON d.doctor_id=ap.doctor_id WHERE ap.patient_id=%s
                UNION ALL
                SELECT 'Admission', a.admit_date, d.name, a.diagnosis FROM admission a
                JOIN doctor d ON d.doctor_id=a.doctor_id WHERE a.patient_id=%s ORDER BY on_date DESC""", (pid, pid))


def getBills(where="1=1", args=None):
    return q(f"""SELECT b.bill_id, p.name AS patient, b.room_charges, b.doctor_fee, b.medicine_charges,
                b.total_amount, IF(b.paid,'Paid','Unpaid') AS status, b.bill_date
                FROM bill b JOIN admission a ON a.admission_id=b.admission_id
                JOIN patient p ON p.patient_id=a.patient_id WHERE {where} ORDER BY b.bill_id""", args)


# ------------------------------------------------------------------ page shell (HTML templates)
BASE = """<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
<title>{{title or 'Portal'}} - City Hospital HMS</title><style>
*{box-sizing:border-box}body{font-family:Calibri,Arial,sans-serif;margin:0;background:#f4f7fb;color:#1c2b3a}
nav{background:#0b5d7a;padding:10px 24px;display:flex;gap:6px 18px;align-items:center;flex-wrap:wrap}
nav b{color:#fff;font-size:18px;margin-right:14px}nav a{color:#d6eef7;text-decoration:none;font-weight:600;padding:4px 2px}
nav a.on{color:#fff;border-bottom:2px solid #fff}nav .sp{flex:1}nav .who{color:#fff;font-size:14px}
nav .who em{background:#ffffff33;border-radius:10px;padding:1px 8px;font-style:normal;font-size:11px;margin-left:4px}
nav .cnt{background:#e67e22;color:#fff;border-radius:10px;padding:0 7px;font-size:11px;margin-left:3px}
main{padding:22px 28px;max-width:1150px;margin:auto}h2{margin:0 0 12px;color:#0b5d7a}h3{color:#0b5d7a;margin:18px 0 8px}
table{border-collapse:collapse;width:100%;background:#fff;margin-bottom:18px;font-size:14px}
th{background:#0b5d7a;color:#fff;text-align:left;padding:8px}td{padding:7px 8px;border-bottom:1px solid #dde5ee;vertical-align:middle}
form.panel{background:#fff;padding:14px;border:1px solid #dde5ee;margin-bottom:18px;display:flex;gap:10px;flex-wrap:wrap;align-items:end}
form.stack{display:flex;flex-direction:column;gap:12px}form.inline{display:inline-flex;gap:4px;margin:0;background:none;padding:0;border:0}
label{font-size:12px;display:flex;flex-direction:column;gap:3px}input,select{padding:7px;border:1px solid #aab8c6;border-radius:3px;font-size:14px}
button{background:#0b5d7a;color:#fff;border:0;padding:8px 16px;border-radius:3px;font-weight:600;cursor:pointer}
button.ok{background:#2e9d4f}button.danger{background:#c0392b}button.warn{background:#d68910}button.small{padding:4px 10px;font-size:12px}
button.link{background:none;color:#d6eef7;padding:0;font-size:14px}
.ok-msg,.err,.info{padding:9px 12px;margin-bottom:14px;border-left:4px solid}
.ok-msg{background:#dff3e4;border-color:#2e9d4f}.err{background:#fde4e4;border-color:#c0392b}.info{background:#e6f2fa;border-color:#0b5d7a}
.muted{color:#5d6d7e;font-size:13px}.cards{display:flex;gap:14px;margin-bottom:20px;flex-wrap:wrap}
.card{background:#fff;border:1px solid #dde5ee;padding:14px 20px;flex:1;min-width:140px}.card h1{margin:0;color:#0b5d7a}
.badge{display:inline-block;padding:2px 9px;border-radius:10px;font-size:12px;font-weight:700;color:#fff;background:#7f8c8d}
.b-PENDING{background:#d68910}.b-APPROVED,.b-Paid,.b-Available,.b-Active{background:#2e9d4f}.b-COMPLETED{background:#0b5d7a}
.b-REJECTED,.b-Unpaid,.b-Occupied{background:#c0392b}.b-WITHDRAWN{background:#a04000}.b-CANCELLED,.b-Inactive{background:#7f8c8d}
.slots{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 16px}.slot{display:inline-block}.slot input{display:none}
.slot span,.slot.taken,.slot.past{display:inline-block;min-width:64px;text-align:center;padding:7px 10px;border-radius:4px;border:1px solid #aab8c6;background:#fff;font-weight:600}
.slot.free span{cursor:pointer;border-color:#2e9d4f;color:#1e7a3a}.slot.free input:checked+span{background:#2e9d4f;color:#fff}
.slot.taken{background:#f8d7da;color:#842029;text-decoration:line-through}.slot.past{background:#eceff1;color:#90a4ae}
.portals{display:flex;gap:18px;flex-wrap:wrap}.portal{background:#fff;border:1px solid #dde5ee;border-top:5px solid #0b5d7a;padding:22px;flex:1;min-width:230px;text-decoration:none;color:#1c2b3a}
.portal:hover{box-shadow:0 3px 10px #0002}.portal h3{margin-top:0}.login-box{max-width:380px;margin:30px auto;background:#fff;padding:24px;border:1px solid #dde5ee}
.hint{background:#fff8e1;border:1px dashed #d4ac0d;padding:8px;font-size:13px;margin-top:12px}
</style></head><body><nav><b>+ City Hospital HMS</b>
{% for label,ep in nav %}<a href="{{ url_for(ep) }}" class="{{ 'on' if request.endpoint==ep }}">{{label}}{% if counts.get(ep) %}<span class=cnt>{{counts[ep]}}</span>{% endif %}</a>{% endfor %}
{% if user %}<span class=sp></span><span class=who>{{user.name}}<em>{{user.role}}</em></span>
<a href="{{ url_for('account_password') }}">Password</a>
<form method=post action="{{ url_for('logout') }}" class=inline>{{ csrf() }}<button class=link>Logout</button></form>{% endif %}
</nav><main>{% for c,m in get_flashed_messages(with_categories=true) %}<div class="{{ 'ok-msg' if c=='ok' else c }}">{{m}}</div>{% endfor %}{{ body|safe }}</main></body></html>"""

MACROS = """
{% macro badge(s) %}<span class="badge b-{{s}}">{{s}}</span>{% endmacro %}
{% macro card(n, l) %}<div class=card><h1>{{n}}</h1>{{l}}</div>{% endmacro %}
{% macro grid(rows) %}{% if rows %}<table><tr>{% for k in rows[0] %}<th>{{ k.replace('_',' ')|capitalize }}</th>{% endfor %}</tr>
{% for r in rows %}<tr>{% for k,v in r.items() %}<td>{% if k=='status' %}{{ badge(v) }}{% else %}{{v}}{% endif %}</td>{% endfor %}</tr>{% endfor %}</table>
{% else %}<p class=muted>No records.</p>{% endif %}{% endmacro %}
{% macro appt_table(rows, mode) %}{% if not rows %}<p class=muted>No appointments to show.</p>{% else %}
<table><tr><th>#</th><th>Date</th><th>Time</th>{% if mode != 'patient' %}<th>Patient</th>{% endif %}{% if mode in ('patient','staff') %}<th>Doctor</th>{% endif %}
<th>Reason</th><th>Status</th><th>Note</th><th>Action</th></tr>
{% for r in rows %}<tr><td>{{r.appointment_id}}</td><td>{{r.appt_date}}</td><td>{{r.appt_time}}</td>
{% if mode != 'patient' %}<td>{{r.patient}}</td>{% endif %}{% if mode in ('patient','staff') %}<td>{{r.doctor}}</td>{% endif %}
<td>{{r.reason}}</td><td>{{ badge(r.status) }}</td><td>{{r.note}}</td><td>
{% if mode=='patient' and r.upcoming and r.status in ('PENDING','APPROVED') %}
 <form method=post class=inline action="{{ url_for('patient_cancel', appt_id=r.appointment_id) }}">{{ csrf() }}<button class="danger small" onclick="return confirm('Cancel this appointment?')">Cancel</button></form>
{% elif mode=='staff' and r.upcoming and r.status in ('PENDING','APPROVED') %}
 <form method=post class=inline action="{{ url_for('staff_cancel', appt_id=r.appointment_id) }}">{{ csrf() }}<button class="danger small" onclick="return confirm('Cancel this appointment?')">Cancel</button></form>
{% elif mode=='doctor_req' and r.status=='PENDING' %}
 <form method=post class=inline action="{{ url_for('doctor_action', appt_id=r.appointment_id, action='approve') }}">{{ csrf() }}<button class="ok small">Approve</button></form>
 <form method=post class=inline action="{{ url_for('doctor_action', appt_id=r.appointment_id, action='reject') }}">{{ csrf() }}<input name=note placeholder="Reason (required)" required maxlength=200 size=18><button class="danger small">Reject</button></form>
{% elif mode=='doctor_sched' and r.status=='APPROVED' %}
 {% if r.can_complete %}<form method=post class=inline action="{{ url_for('doctor_action', appt_id=r.appointment_id, action='complete') }}">{{ csrf() }}<button class="small">Mark completed</button></form>{% endif %}
 {% if r.upcoming %}<form method=post class=inline action="{{ url_for('doctor_action', appt_id=r.appointment_id, action='withdraw') }}">{{ csrf() }}<input name=note placeholder="Reason (required)" required maxlength=200 size=18><button class="warn small" onclick="return confirm('Withdraw this approved appointment?')">Withdraw</button></form>{% endif %}
{% endif %}</td></tr>{% endfor %}</table>{% endif %}{% endmacro %}
"""


def page(tpl, title="", **ctx):
    body = render_template_string(MACROS + tpl, **ctx)
    u = me()
    counts = {}
    if u and u["role"] == "DOCTOR":
        counts["doctor_requests"] = q("SELECT COUNT(*) n FROM appointment WHERE doctor_id=%s AND status='PENDING'",
                                      (u["doctor_id"],), one=True)["n"]
    return render_template_string(BASE, body=body, title=title, user=u, counts=counts,
                                  nav=NAV.get(u["role"], []) if u else [])


NAV = {
    "PATIENT": [("Dashboard", "patient_home"), ("Book appointment", "patient_book"),
                ("My appointments", "patient_appts"), ("My records", "patient_records"), ("Profile", "patient_profile")],
    "DOCTOR": [("Dashboard", "doctor_home"), ("Requests", "doctor_requests"), ("Schedule", "doctor_schedule"),
               ("My patients", "doctor_patients"), ("Working hours", "doctor_hours")],
    "STAFF": [("Dashboard", "staff_home"), ("Patients", "staff_patients"), ("Appointments", "staff_appts"),
              ("Book for patient", "staff_book"), ("Doctors", "staff_doctors"), ("Staff accounts", "staff_team"), ("Admissions", "staff_admissions"),
              ("Billing", "staff_bills"), ("Reports", "staff_reports")],
}


# ------------------------------------------------------------------ public pages: landing, login, register, logout
@app.route("/")
def index():
    u = me()
    if u:
        return redirect(url_for(ROLE_HOME[u["role"]]))
    return page("""<h2>Welcome to City Hospital</h2><p class=muted>Choose your portal to continue.</p>
    <div class=portals>
    <a class=portal href="{{ url_for('login', role='patient') }}"><h3>Patient portal</h3>Book 10-minute appointments, track approval, view your records and bills.</a>
    <a class=portal href="{{ url_for('login', role='doctor') }}"><h3>Doctor portal</h3>Approve or reject requests, withdraw visits, manage your schedule and patients.</a>
    <a class=portal href="{{ url_for('login', role='staff') }}"><h3>Staff portal</h3>Register patients, admissions and discharge, billing and reports.</a></div>
    <p>New patient? <a href="{{ url_for('register') }}">Create your account</a></p>""", title="Welcome")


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
    return page("""<div class=login-box><h2>{{ role|capitalize }} login</h2>
    <form method=post class=stack>{{ csrf() }}<label>Username<input name=username required autofocus></label>
    <label>Password<input type=password name=password required></label><button>Log in</button></form>
    {% if role=='patient' %}<p>New patient? <a href="{{ url_for('register') }}">Create an account</a></p>{% elif role=='doctor' %}<p class=muted>Doctor accounts are created by hospital staff. Please contact the staff desk.</p>{% elif role=='staff' %}<p class=muted>Staff accounts are created by an existing staff member.</p>{% endif %}
    <p class=muted>Other portals:
    {% for r in ['patient','doctor','staff'] if r != role %}<a href="{{ url_for('login', role=r) }}">{{ r|capitalize }}</a> {% endfor %}</p>
    {% if hints %}<div class=hint>Demo account: <b>{{ demo[0] }}</b> / <b>{{ demo[1] }}</b></div>{% endif %}</div>""",
        title=f"{role.capitalize()} login", role=role, hints=SHOW_DEMO_HINTS, demo=DEMO[role])


@app.route("/register", methods=["GET", "POST"])
def register():
    if me():
        return redirect(url_for(ROLE_HOME[me()["role"]]))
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
    return page(PATIENT_FORM, title="Register", staff=False, f=request.form)


PATIENT_FORM = """<h2>{{ 'Register a patient' if staff else 'Create patient account' }}</h2>
<form method=post class=panel>{{ csrf() }}
<label>Full name<input name=name required maxlength=100 value="{{ f.get('name','') }}"></label>
<label>Gender<select name=gender><option value=F>Female<option value=M>Male<option value=O>Other</select></label>
<label>Date of birth<input type=date name=dob required value="{{ f.get('dob','') }}"></label>
<label>Phone<input name=phone maxlength=15 value="{{ f.get('phone','') }}"></label>
<label>E-mail<input type=email name=email value="{{ f.get('email','') }}"></label>
<label>Address<input name=address maxlength=200 value="{{ f.get('address','') }}"></label>
<label>Username{% if staff %} (optional - leave blank for a walk-in without portal login){% endif %}<input name=username {{ '' if staff else 'required' }} value="{{ f.get('username','') }}"></label>
<label>Password<input type=password name=password {{ '' if staff else 'required' }}></label>
{% if not staff %}<label>Confirm password<input type=password name=confirm required></label>{% endif %}
<button>{{ 'Register patient' if staff else 'Create account' }}</button></form>"""


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "ok")
    return redirect(url_for("index"))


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
    return page("""<h2>Change password</h2><form method=post class=panel>{{ csrf() }}
    <label>Current password<input type=password name=current required></label>
    <label>New password<input type=password name=new required></label>
    <label>Confirm new password<input type=password name=confirm required></label><button>Change password</button></form>""",
                title="Password")


@app.errorhandler(400)
def e400(e):
    return page("<h2>Request rejected</h2><p>The form expired or was invalid. Go back, refresh the page and try again.</p>", title="Error"), 400


@app.errorhandler(403)
def e403(e):
    return page("<h2>Access denied</h2><p>Your account does not have permission to open this page.</p>", title="Error"), 403


@app.errorhandler(404)
def e404(e):
    return page("<h2>Page not found</h2>", title="Error"), 404


# ------------------------------------------------------------------ shared booking screen (patient + staff)
BOOK_TPL = """<h2>{{ 'Book an appointment' if not patients else 'Book an appointment for a patient' }}</h2>
<div class=info>Each visit is a <b>{{ mins }}-minute slot</b>. A patient can have <b>one appointment per day</b>.
The doctor must <b>approve</b> the request before it is confirmed. You can book up to {{ ahead }} days ahead.</div>
<form method=get class=panel>
{% if patients %}<label>Patient<select name=patient_id required>{% for p in patients %}<option value={{p.patient_id}} {{ 'selected' if p.patient_id==sel_pat }}>{{p.name}} (#{{p.patient_id}})</option>{% endfor %}</select></label>{% endif %}
<label>Doctor<select name=doctor_id required>{% for d in doctors %}<option value={{d.doctor_id}} {{ 'selected' if d.doctor_id==sel_doc }}>{{d.name}} - {{d.specialization}} ({{d.dept_name}})</option>{% endfor %}</select></label>
<label>Date<input type=date name=date value="{{ sel_date }}" min="{{ min_date }}" max="{{ max_date }}" required></label>
<button>Show slots</button></form>
{% if slots is not none %}
 <h3>{{ doc_name }} - {{ sel_date }}</h3>
 {% if own_day %}<div class=err>{{ 'This patient already has' if patients else 'You already have' }} an appointment on this day ({{ own_day.appt_time }}). Choose another date.</div>{% endif %}
 {% if not slots %}<p class=muted>No slots on this day.</p>{% else %}
 <p class=muted>{{ free }} of {{ slots|length }} slots free. <span class="badge" style="background:#2e9d4f">free</span> <span class="badge" style="background:#c0392b">taken</span> <span class="badge">passed</span></p>
 <form method=post action="{{ action }}">{{ csrf() }}<input type=hidden name=doctor_id value="{{ sel_doc }}"><input type=hidden name=date value="{{ sel_date }}">
 {% if patients %}<input type=hidden name=patient_id value="{{ sel_pat }}">{% endif %}
 <div class=slots>{% for s in slots %}{% if s.state=='free' and not own_day %}<label class="slot free"><input type=radio name=slot value="{{s.t}}" required><span>{{s.t}}</span></label>{% else %}<span class="slot {{ s.state }}">{{s.t}}</span>{% endif %}{% endfor %}</div>
 {% if not own_day and free %}<label>Reason for visit<input name=reason required maxlength=200 style="width:380px"></label><br><br><button>Request appointment</button>{% endif %}
 </form>{% endif %}
{% endif %}"""


def booking_screen(patients=None, action=None):
    today = dt.date.today()
    docs = q("""SELECT d.doctor_id, d.name, d.specialization, dep.dept_name FROM doctor d
                JOIN department dep ON dep.dept_id=d.dept_id WHERE d.is_active ORDER BY d.name""")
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
    return page(BOOK_TPL, title="Book appointment", patients=patients, doctors=docs, sel_doc=sel_doc, sel_pat=sel_pat,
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
    adm = q("""SELECT r.room_no, r.room_type, d.name AS doctor, a.admit_date, a.diagnosis FROM admission a
               JOIN room r ON r.room_id=a.room_id JOIN doctor d ON d.doctor_id=a.doctor_id
               WHERE a.patient_id=%s AND a.discharge_date IS NULL""", (pid,), one=True)
    return page("""<h2>Welcome, {{ name }}</h2>
    <div class=cards>{{ card(pending,'Awaiting doctor approval') }}{{ card(approved,'Confirmed visits') }}
    {{ card(done,'Completed visits') }}{{ card(unpaid,'Unpaid bills') }}</div>
    {% if adm %}<div class=info>You are currently admitted: room <b>{{adm.room_no}}</b> ({{adm.room_type}}) under <b>{{adm.doctor}}</b> since {{adm.admit_date}}.</div>{% endif %}
    <p><a href="{{ url_for('patient_book') }}"><button>Book an appointment</button></a></p>
    <h3>Upcoming appointments</h3>{{ appt_table(upcoming,'patient') }}""", title="Dashboard", name=me()["name"], upcoming=upcoming,
                adm=fmtrows([adm])[0] if adm else None,
                pending=one(f"SELECT COUNT(*) n FROM appointment WHERE patient_id=%s AND status='PENDING'", (pid,)),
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
    rows = appts("ap.patient_id=%s", (me()["patient_id"],), order="ap.appt_date DESC, ap.appt_time DESC")
    return page("""<h2>My appointments</h2>{{ appt_table(rows,'patient') }}
    <p class=muted>PENDING = waiting for the doctor · APPROVED = confirmed · REJECTED / WITHDRAWN = declined by the doctor (the reason is shown in Note) · CANCELLED = cancelled by you or the front desk.</p>""",
                title="My appointments", rows=rows)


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
    return page("""<h2>My records</h2><h3>Hospital stays</h3>{{ grid(adm) }}<h3>Bills</h3>{{ grid(bills) }}
    <h3>Completed visits</h3>{{ appt_table(visits,'patient') }}""", title="My records", adm=adm, bills=bills, visits=visits)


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
    return page("""<h2>My profile</h2><p><b>{{p.name}}</b> · {{p.gender}} · born {{p.dob}} · patient #{{p.patient_id}}</p>
    <form method=post class=panel>{{ csrf() }}<label>Phone<input name=phone value="{{ '' if p.phone=='-' else p.phone }}" maxlength=15></label>
    <label>E-mail<input type=email name=email value="{{ '' if p.email=='-' else p.email }}"></label>
    <label>Address<input name=address value="{{ '' if p.address=='-' else p.address }}" maxlength=200></label><button>Save</button></form>""",
                title="Profile", p=p)


# ------------------------------------------------------------------ DOCTOR portal
@app.route("/doctor")
@login_required("DOCTOR")
def doctor_home():
    did = me()["doctor_id"]
    one = lambda s: q(s, (did,), one=True)["n"]
    today = appts("ap.doctor_id=%s AND ap.appt_date=CURRENT_DATE AND ap.status IN ('APPROVED','COMPLETED')", (did,))
    pending = appts("ap.doctor_id=%s AND ap.status='PENDING'", (did,), limit=5)
    inpat = fmtrows(q("""SELECT p.name AS patient, r.room_no, a.admit_date, a.diagnosis FROM admission a
                         JOIN patient p ON p.patient_id=a.patient_id JOIN room r ON r.room_id=a.room_id
                         WHERE a.doctor_id=%s AND a.discharge_date IS NULL""", (did,)))
    return page("""<h2>Good day, {{ name }}</h2><div class=cards>
    {{ card(n_pending,'Requests waiting for you') }}{{ card(n_today,'Visits today') }}{{ card(n_upcoming,'Approved upcoming') }}{{ card(n_inpat,'Admitted patients') }}</div>
    <h3>Today's schedule</h3>{{ appt_table(today,'doctor_sched') }}
    <h3>Newest requests</h3>{{ appt_table(pending,'doctor_req') }}
    {% if pending %}<p><a href="{{ url_for('doctor_requests') }}">See all requests</a></p>{% endif %}
    <h3>My admitted patients</h3>{{ grid(inpat) }}""", title="Dashboard", name=me()["name"], today=today, pending=pending, inpat=inpat,
                n_pending=one("SELECT COUNT(*) n FROM appointment WHERE doctor_id=%s AND status='PENDING'"),
                n_today=one("SELECT COUNT(*) n FROM appointment WHERE doctor_id=%s AND appt_date=CURRENT_DATE AND status IN ('APPROVED','COMPLETED')"),
                n_upcoming=one(f"SELECT COUNT(*) n FROM appointment ap WHERE ap.doctor_id=%s AND ap.status='APPROVED' AND {FUTURE}"),
                n_inpat=len(inpat))


@app.route("/doctor/requests")
@login_required("DOCTOR")
def doctor_requests():
    rows = appts("ap.doctor_id=%s AND ap.status='PENDING'", (me()["doctor_id"],))
    return page("""<h2>Appointment requests</h2><p class=muted>Approve to confirm the slot for the patient, or reject with a reason (the patient sees it and the slot becomes free again).</p>
    {{ appt_table(rows,'doctor_req') }}""", title="Requests", rows=rows)


@app.route("/doctor/schedule")
@login_required("DOCTOR")
def doctor_schedule():
    when = request.args.get("when", "upcoming")
    cond = {"upcoming": f"AND {FUTURE}", "today": "AND ap.appt_date=CURRENT_DATE", "past": f"AND NOT {FUTURE}", "all": ""}.get(when, "")
    rows = appts(f"ap.doctor_id=%s AND ap.status<>'PENDING' {cond}", (me()["doctor_id"],),
                 order="ap.appt_date DESC, ap.appt_time DESC" if when in ("past", "all") else "ap.appt_date, ap.appt_time")
    return page("""<h2>My schedule</h2><form method=get class=panel><label>Show<select name=when>
    {% for k,l in [('upcoming','Upcoming'),('today','Today'),('past','Past'),('all','Everything')] %}<option value={{k}} {{ 'selected' if k==when }}>{{l}}</option>{% endfor %}</select></label><button>Filter</button></form>
    {{ appt_table(rows,'doctor_sched') }}
    <p class=muted>You can <b>withdraw</b> an approved visit before it happens (the patient is told why) and mark it <b>completed</b> on or after the visit day.</p>""",
                title="Schedule", rows=rows, when=when)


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
    return page("""<h2>My patients</h2>{% if rows %}<table><tr><th>ID</th><th>Name</th><th>Gender</th><th>Age</th><th>Phone</th><th>Completed visits</th><th>Last visit</th><th></th></tr>
    {% for r in rows %}<tr><td>{{r.patient_id}}</td><td>{{r.name}}</td><td>{{r.gender}}</td><td>{{r.age}}</td><td>{{r.phone}}</td><td>{{r.visits}}</td><td>{{r.last_visit}}</td>
    <td><a href="{{ url_for('doctor_patient', pid=r.patient_id) }}">Open record</a></td></tr>{% endfor %}</table>{% else %}<p class=muted>No patients yet.</p>{% endif %}""",
                title="My patients", rows=rows)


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
    return page("""<h2>{{p.name}}</h2><p>{{p.gender}} · {{p.age}} years · phone {{p.phone}} · {{p.address}}</p>
    <h3>Appointments with me</h3>{{ appt_table(visits,'doctor_sched') }}<h3>Hospital stays under my care</h3>{{ grid(adm) }}
    <p><a href="{{ url_for('doctor_patients') }}">Back to my patients</a></p>""", title=p["name"], p=p, visits=visits, adm=adm)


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
    sch = fmtrows([q("SELECT shift_start, shift_end FROM doctor_schedule WHERE doctor_id=%s", (did,), one=True)
                   or {"shift_start": dt.timedelta(hours=9), "shift_end": dt.timedelta(hours=17)}])[0]
    n = (int(sch["shift_end"][:2]) * 60 + int(sch["shift_end"][3:]) - int(sch["shift_start"][:2]) * 60 - int(sch["shift_start"][3:])) // SLOT_MINUTES
    return page("""<h2>My working hours</h2><div class=info>Patients can book {{ mins }}-minute slots between these times. Currently <b>{{ n }}</b> slots per day.</div>
    <form method=post class=panel>{{ csrf() }}<label>Start<input type=time name=start step=600 value="{{ s.shift_start }}" required></label>
    <label>End<input type=time name=end step=600 value="{{ s.shift_end }}" required></label><button>Save hours</button></form>""",
                title="Working hours", s=sch, n=n, mins=SLOT_MINUTES)


# ------------------------------------------------------------------ STAFF portal
@app.route("/staff")
@login_required("STAFF")
def staff_home():
    one = lambda s: q(s, one=True)["n"]
    today = appts("ap.appt_date=CURRENT_DATE AND ap.status IN ('PENDING','APPROVED','COMPLETED')")
    return page("""<h2>Front desk dashboard</h2><div class=cards>
    {{ card(a,'Patients') }}{{ card(b,'Active doctors') }}{{ card(c,'Requests awaiting doctors') }}{{ card(d,'Current admissions') }}{{ card(e,'Rooms available') }}{{ card(f,'Unpaid bills') }}</div>
    <h3>Today's appointments</h3>{{ appt_table(today,'staff') }}<h3>Room status</h3>{{ grid(rooms) }}""", title="Dashboard", today=today,
                rooms=fmtrows(getAvailableRooms()),
                a=one("SELECT COUNT(*) n FROM patient"), b=one("SELECT COUNT(*) n FROM doctor WHERE is_active"),
                c=one("SELECT COUNT(*) n FROM appointment WHERE status='PENDING'"),
                d=one("SELECT COUNT(*) n FROM admission WHERE discharge_date IS NULL"),
                e=one("SELECT COUNT(*) n FROM room r WHERE NOT EXISTS (SELECT 1 FROM admission a WHERE a.room_id=r.room_id AND a.discharge_date IS NULL)"),
                f=one("SELECT COUNT(*) n FROM bill WHERE NOT paid"))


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
    rows = fmtrows(q("""SELECT patient_id, name, gender, dob, phone, address FROM patient
                        WHERE name LIKE %s OR phone LIKE %s OR patient_id=%s ORDER BY name""",
                     (f"%{term}%", f"%{term}%", term if term.isdigit() else 0)))
    return page(PATIENT_FORM + """<form method=get class=panel><label>Search by name / phone / ID<input name=q value="{{ term }}"></label><button>Search</button></form>
    {% if rows %}<table><tr><th>ID</th><th>Name</th><th>Gender</th><th>DOB</th><th>Phone</th><th>Address</th><th></th></tr>
    {% for r in rows %}<tr><td>{{r.patient_id}}</td><td>{{r.name}}</td><td>{{r.gender}}</td><td>{{r.dob}}</td><td>{{r.phone}}</td><td>{{r.address}}</td>
    <td><a href="{{ url_for('staff_patient', pid=r.patient_id) }}">History</a> · <a href="{{ url_for('staff_book', patient_id=r.patient_id) }}">Book</a></td></tr>{% endfor %}</table>
    {% else %}<p class=muted>No patients found.</p>{% endif %}""", title="Patients", staff=True, f={}, term=term, rows=rows)


@app.route("/staff/patients/<int:pid>")
@login_required("STAFF")
def staff_patient(pid):
    p = q("SELECT * FROM patient WHERE patient_id=%s", (pid,), one=True)
    if not p:
        abort(404)
    p = fmtrows([p])[0]
    return page("""<h2>{{p.name}} <span class=muted>#{{p.patient_id}}</span></h2><p>{{p.gender}} · born {{p.dob}} · {{p.phone}} · {{p.address}}</p>
    <p><a href="{{ url_for('staff_book', patient_id=p.patient_id) }}"><button>Book appointment</button></a></p>
    <h3>Appointments</h3>{{ appt_table(visits,'staff') }}<h3>Full history</h3>{{ grid(hist) }}""", title=p["name"], p=p,
                visits=appts("ap.patient_id=%s", (pid,), order="ap.appt_date DESC"), hist=fmtrows(getPatientHistory(pid)))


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
    return page("""<h2>All appointments</h2><form method=get class=panel>
    <label>Date<input type=date name=date value="{{ day }}"></label>
    <label>Status<select name=status><option value="">Any{% for s in ['PENDING','APPROVED','COMPLETED','REJECTED','WITHDRAWN','CANCELLED'] %}<option {{ 'selected' if s==status }}>{{s}}{% endfor %}</select></label>
    <label>Doctor<select name=doctor_id><option value="">Any{% for d in docs %}<option value={{d.doctor_id}} {{ 'selected' if d.doctor_id==doc }}>{{d.name}}{% endfor %}</select></label>
    <button>Filter</button></form>{{ appt_table(rows,'staff') }}
    <p class=muted>Only the doctor can approve, reject or withdraw an appointment. The front desk can book on behalf of a patient and cancel upcoming visits.</p>""",
                title="Appointments", rows=rows, day=day, status=status, docs=docs, doc=doc)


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
    return page("""<h2>Doctors</h2><table><tr><th>ID</th><th>Name</th><th>Department</th><th>Specialization</th><th>Phone</th><th>Hours</th><th>Status</th><th></th></tr>
    {% for r in rows %}<tr><td>{{r.doctor_id}}</td><td>{{r.name}}</td><td>{{r.department}}</td><td>{{r.specialization}}</td><td>{{r.phone}}</td><td>{{r.working_hours}}</td>
    <td>{{ badge('Active' if r.is_active else 'Inactive') }}</td>
    <td><form method=post class=inline action="{{ url_for('staff_doctor_toggle', did=r.doctor_id) }}">{{ csrf() }}<button class="small {{ 'danger' if r.is_active else 'ok' }}">{{ 'Deactivate' if r.is_active else 'Activate' }}</button></form></td></tr>{% endfor %}</table>
    <h3>Add a doctor</h3><form method=post class=panel>{{ csrf() }}
    <label>Name<input name=name required maxlength=100></label><label>Department<select name=dept_id>{% for d in depts %}<option value={{d.dept_id}}>{{d.dept_name}}{% endfor %}</select></label>
    <label>Specialization<input name=specialization required maxlength=80></label><label>Phone<input name=phone maxlength=15></label><label>E-mail<input type=email name=email required></label>
    <label>Start<input type=time name=start step=600 value="09:00" required></label><label>End<input type=time name=end step=600 value="17:00" required></label>
    <label>Login username<input name=username required></label><label>Login password<input type=password name=password required></label><button>Add doctor</button></form>""",
                title="Doctors", rows=rows, depts=q("SELECT dept_id, dept_name FROM department ORDER BY dept_name"))


@app.route("/staff/team", methods=["GET", "POST"])
@login_required("STAFF")
def staff_team():
    if request.method == "POST":
        f = request.form
        account, err = validate_account({**f, "confirm": f.get("password", "")})
        if not f.get("name", "").strip() or not f.get("designation", "").strip() or not f.get("email", "").strip():
            err = err or "Enter the staff member's name, designation and e-mail."
        if err:
            flash(err, "err")
        else:
            def work(c):
                c.execute("INSERT INTO staff(name,designation,phone,email) VALUES (%s,%s,%s,%s)",
                          (f["name"].strip(), f["designation"].strip(), f.get("phone", "").strip() or None, f["email"].strip()))
                sid = c.lastrowid
                c.execute("INSERT INTO users(username,password_hash,role,staff_id) VALUES (%s,%s,'STAFF',%s)",
                          (account[0], account[1], sid))
                return sid
            try:
                flash(f"Staff account created successfully (ID: {tx(work)}).", "ok")
            except pymysql.MySQLError as e:
                flash(db_msg(e), "err")
        return redirect(url_for("staff_team"))
    rows = q("SELECT staff_id,name,designation,phone,email FROM staff ORDER BY name")
    return page("""<h2>Staff accounts</h2><table><tr><th>ID</th><th>Name</th><th>Designation</th><th>Phone</th><th>E-mail</th></tr>
    {% for r in rows %}<tr><td>{{r.staff_id}}</td><td>{{r.name}}</td><td>{{r.designation}}</td><td>{{r.phone or '-'}}</td><td>{{r.email}}</td></tr>{% endfor %}</table>
    <h3>Create staff account</h3><form method=post class=panel>{{ csrf() }}
    <label>Full name<input name=name required maxlength=100></label><label>Designation<input name=designation required maxlength=60></label>
    <label>Phone<input name=phone maxlength=15></label><label>E-mail<input name=email type=email required maxlength=120></label>
    <label>Login username<input name=username required></label><label>Login password<input name=password type=password required minlength=6></label>
    <button>Create staff account</button></form>""", title="Staff accounts", rows=rows)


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
                ok = admitPatient(f["patient_id"], f["room_id"], f["doctor_id"], f.get("diagnosis", ""))
                flash("Patient admitted. Room marked occupied." if ok else
                      "Admission REJECTED: room already occupied or doctor inactive. Transaction rolled back.", "ok" if ok else "err")
            else:
                ok = dischargePatient(f["admission_id"], f.get("doctor_fee", 0), f.get("medicine", 0))
                flash("Patient discharged and bill generated." if ok else "Discharge rejected: already discharged.", "ok" if ok else "err")
        except pymysql.MySQLError as e:
            flash(db_msg(e), "err")
        return redirect(url_for("staff_admissions"))
    cur = getActiveAdmissions()
    return page("""<h2>Admit patient</h2><form method=post class=panel>{{ csrf() }}<input type=hidden name=action value=admit>
    <label>Patient<select name=patient_id>{% for p in pats %}<option value={{p.patient_id}}>{{p.name}}{% endfor %}</select></label>
    <label>Room<select name=room_id>{% for r in rooms %}<option value={{r.room_id}}>{{r.room_no}} ({{r.room_type}}){% endfor %}</select></label>
    <label>Doctor<select name=doctor_id>{% for d in docs %}<option value={{d.doctor_id}}>{{d.name}}{% endfor %}</select></label>
    <label>Diagnosis<input name=diagnosis maxlength=200></label><button>Admit</button></form>
    <h2>Discharge &amp; bill</h2><form method=post class=panel>{{ csrf() }}<input type=hidden name=action value=discharge>
    <label>Admission<select name=admission_id required>{% for a in cur %}<option value={{a.admission_id}}>#{{a.admission_id}} {{a.patient}} (room {{a.room_no}}){% endfor %}</select></label>
    <label>Doctor fee<input name=doctor_fee type=number min=0 value=2000></label><label>Medicines<input name=medicine type=number min=0 value=1000></label>
    <button>Discharge &amp; bill</button></form>
    <h3>Current admissions</h3>{{ grid(curf) }}<h3>Room status</h3>{{ grid(roomstat) }}""", title="Admissions",
                pats=q("SELECT patient_id,name FROM patient ORDER BY name"), docs=q("SELECT doctor_id,name FROM doctor WHERE is_active"),
                rooms=q("SELECT room_id,room_no,room_type FROM room"), cur=cur, curf=fmtrows(cur), roomstat=fmtrows(getAvailableRooms()))


@app.route("/staff/bills", methods=["GET"])
@login_required("STAFF")
def staff_bills():
    rows = fmtrows(getBills())
    return page("""<h2>Billing</h2>{% if rows %}<table><tr><th>Bill</th><th>Patient</th><th>Room</th><th>Doctor fee</th><th>Medicines</th><th>Total</th><th>Status</th><th>Date</th><th></th></tr>
    {% for r in rows %}<tr><td>{{r.bill_id}}</td><td>{{r.patient}}</td><td>{{r.room_charges}}</td><td>{{r.doctor_fee}}</td><td>{{r.medicine_charges}}</td><td><b>{{r.total_amount}}</b></td>
    <td>{{ badge(r.status) }}</td><td>{{r.bill_date}}</td><td>{% if r.status=='Unpaid' %}<form method=post class=inline action="{{ url_for('staff_bill_pay', bill_id=r.bill_id) }}">{{ csrf() }}<button class="ok small">Mark paid</button></form>{% endif %}</td></tr>{% endfor %}</table>
    {% else %}<p class=muted>No bills yet. Bills are generated when a patient is discharged.</p>{% endif %}""", title="Billing", rows=rows)


@app.route("/staff/bills/<int:bill_id>/pay", methods=["POST"])
@login_required("STAFF")
def staff_bill_pay(bill_id):
    n, _ = run("UPDATE bill SET paid=TRUE WHERE bill_id=%s AND NOT paid", (bill_id,))
    flash("Bill marked as paid." if n else "Bill is already paid.", "ok" if n else "err")
    return redirect(url_for("staff_bills"))


@app.route("/staff/reports")
@login_required("STAFF")
def staff_reports():
    pid = request.args.get("patient_id", type=int) or 2
    status = fmtrows(q("SELECT status, COUNT(*) AS appointments FROM appointment GROUP BY status ORDER BY appointments DESC"))
    approval = fmtrows(q("""SELECT d.name AS doctor, SUM(ap.status='PENDING') AS pending,
                            SUM(ap.status IN ('APPROVED','COMPLETED')) AS approved, SUM(ap.status='REJECTED') AS rejected,
                            SUM(ap.status='WITHDRAWN') AS withdrawn FROM doctor d
                            LEFT JOIN appointment ap ON ap.doctor_id=d.doctor_id GROUP BY d.doctor_id, d.name ORDER BY d.name"""))
    billing = fmtrows(q("SELECT COUNT(*) AS bills, SUM(total_amount) AS total_billed, SUM(IF(paid,total_amount,0)) AS collected FROM bill"))
    return page("""<h2>Reports</h2><h3>A - Room availability</h3>{{ grid(a) }}<h3>B - Currently admitted patients</h3>{{ grid(b) }}
    <h3>C - Doctor workload</h3>{{ grid(c) }}<h3>D - Appointment status summary</h3>{{ grid(d) }}
    <h3>E - Doctor approval statistics</h3>{{ grid(e) }}<h3>F - Billing summary</h3>{{ grid(f) }}
    <h3>G - Patient history</h3><form method=get class=panel><label>Patient<select name=patient_id>{% for p in pats %}<option value={{p.patient_id}} {{ 'selected' if p.patient_id==pid }}>{{p.name}}{% endfor %}</select></label><button>Show</button></form>{{ grid(g) }}""",
                title="Reports", a=fmtrows(getAvailableRooms()), b=fmtrows(getActiveAdmissions()), c=fmtrows(getDoctorWorkload()), d=status,
                e=approval, f=billing, g=fmtrows(getPatientHistory(pid)), pid=pid, pats=q("SELECT patient_id,name FROM patient ORDER BY name"))


if __name__ == "__main__":
    app.run(port=5055)
