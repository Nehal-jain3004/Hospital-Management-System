"""Hospital Management System - DBMS Mini Project
Team: Nehal Jain, Nandini Patidar
Stack: Python (Flask) + MySQL/MariaDB (PyMySQL, parameterized queries)
"""
import os, datetime
import pymysql
from flask import Flask, render_template_string, request, redirect, url_for, flash

app = Flask(__name__)
app.secret_key = "hms-demo"

def db():
    return pymysql.connect(unix_socket=os.environ.get("HMS_SOCK", "/run/mysqld/mysqld.sock"),
                           user="root", database="hms",
                           cursorclass=pymysql.cursors.DictCursor, autocommit=False)

def q(sql, args=(), one=False):
    con = db()
    try:
        with con.cursor() as c:
            c.execute(sql, args)
            r = c.fetchall()
        con.commit()
        return (r[0] if r else None) if one else r
    finally:
        con.close()

# ---------- functions required by the project ----------
def addPatient(name, gender, dob, phone, email, address):
    con = db()
    try:
        with con.cursor() as c:
            c.execute("SELECT COALESCE(MAX(patient_id),0)+1 AS n FROM patient")
            pid = c.fetchone()["n"]
            c.execute("INSERT INTO patient VALUES (%s,%s,%s,%s,%s,%s,%s)",
                      (pid, name, gender, dob, phone, email or None, address))
        con.commit()
        return pid
    finally:
        con.close()

def searchPatients(term):
    return q("SELECT patient_id,name,gender,dob,phone,address FROM patient "
             "WHERE name LIKE %s OR phone LIKE %s ORDER BY name", (f"%{term}%", f"%{term}%"))

def bookAppointment(patient_id, doctor_id, d, t, reason):
    q("INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time,reason) VALUES (%s,%s,%s,%s,%s)",
      (patient_id, doctor_id, d, t, reason))

def admitPatient(patient_id, room_id, doctor_id, diagnosis):
    """Transaction: lock room, ensure doctor active and room free, then insert."""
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
    return q("""SELECT 'Appointment' AS type, ap.appt_date AS on_date, d.name AS doctor, ap.reason AS detail
                FROM appointment ap JOIN doctor d ON d.doctor_id=ap.doctor_id WHERE ap.patient_id=%s
                UNION ALL
                SELECT 'Admission', a.admit_date, d.name, a.diagnosis FROM admission a
                JOIN doctor d ON d.doctor_id=a.doctor_id WHERE a.patient_id=%s ORDER BY on_date DESC""", (pid, pid))

def getBills():
    return q("""SELECT b.bill_id, p.name AS patient, b.room_charges, b.doctor_fee, b.medicine_charges,
                b.total_amount, IF(b.paid,'Paid','Unpaid') AS status, b.bill_date
                FROM bill b JOIN admission a ON a.admission_id=b.admission_id
                JOIN patient p ON p.patient_id=a.patient_id ORDER BY b.bill_id""")

# ---------- UI ----------
BASE = """<!doctype html><html><head><meta charset=utf-8><title>HMS</title><style>
body{font-family:Calibri,Arial,sans-serif;margin:0;background:#f4f7fb;color:#1c2b3a}
nav{background:#0b5d7a;padding:12px 24px;display:flex;gap:20px;align-items:center}
nav b{color:#fff;font-size:18px;margin-right:20px}nav a{color:#d6eef7;text-decoration:none;font-weight:600}
main{padding:22px 28px;max-width:1050px}h2{margin-top:0;color:#0b5d7a}
table{border-collapse:collapse;width:100%;background:#fff;margin-bottom:18px}
th{background:#0b5d7a;color:#fff;text-align:left;padding:8px}td{padding:7px 8px;border-bottom:1px solid #dde5ee}
form{background:#fff;padding:14px;border:1px solid #dde5ee;margin-bottom:18px;display:flex;gap:10px;flex-wrap:wrap;align-items:end}
label{font-size:12px;display:flex;flex-direction:column;gap:3px}input,select{padding:6px;border:1px solid #aab8c6;border-radius:3px}
button{background:#0b5d7a;color:#fff;border:0;padding:8px 16px;border-radius:3px;font-weight:600;cursor:pointer}
.ok{background:#dff3e4;border-left:4px solid #2e9d4f;padding:9px;margin-bottom:14px}.err{background:#fde4e4;border-left:4px solid #c0392b;padding:9px;margin-bottom:14px}
.cards{display:flex;gap:14px;margin-bottom:20px}.card{background:#fff;border:1px solid #dde5ee;padding:14px 20px;flex:1}.card h1{margin:0;color:#0b5d7a}
</style></head><body><nav><b>+ City Hospital HMS</b><a href=/>Dashboard</a><a href=/patients>Patients</a><a href=/doctors>Doctors</a>
<a href=/appointments>Appointments</a><a href=/admissions>Admission / Discharge</a><a href=/reports>Reports</a></nav><main>
{% for c,m in get_flashed_messages(with_categories=true) %}<div class="{{c}}">{{m}}</div>{% endfor %}{{ body|safe }}</main></body></html>"""

def page(body_tpl, **ctx):
    body = render_template_string(body_tpl, **ctx)
    return render_template_string(BASE, body=body)

def table(rows):
    return render_template_string("""{% if rows %}<table><tr>{% for k in rows[0] %}<th>{{k}}</th>{% endfor %}</tr>
    {% for r in rows %}<tr>{% for v in r.values() %}<td>{{v}}</td>{% endfor %}</tr>{% endfor %}</table>{% else %}<p>No records.</p>{% endif %}""", rows=rows)

@app.route("/")
def dashboard():
    c = lambda s: q(s, one=True)["n"]
    return page("""<h2>Dashboard</h2><div class=cards>
    <div class=card><h1>{{a}}</h1>Patients</div><div class=card><h1>{{b}}</h1>Doctors</div>
    <div class=card><h1>{{c}}</h1>Current admissions</div><div class=card><h1>{{d}}</h1>Rooms available</div></div>
    <h2>Room status</h2>{{t|safe}}""",
        a=c("SELECT COUNT(*) n FROM patient"), b=c("SELECT COUNT(*) n FROM doctor WHERE is_active"),
        c=c("SELECT COUNT(*) n FROM admission WHERE discharge_date IS NULL"),
        d=c("SELECT COUNT(*) n FROM room r WHERE NOT EXISTS (SELECT 1 FROM admission a WHERE a.room_id=r.room_id AND a.discharge_date IS NULL)"),
        t=table(getAvailableRooms()))

@app.route("/patients", methods=["GET", "POST"])
def patients():
    if request.method == "POST":
        f = request.form
        try:
            pid = addPatient(f["name"], f["gender"], f["dob"], f["phone"], f["email"], f["address"])
            flash(f"Patient registered successfully with ID {pid}.", "ok")
        except pymysql.MySQLError as e:
            flash(f"Rejected by database: {e.args[1]}", "err")
        return redirect(url_for("patients"))
    term = request.args.get("q", "")
    rows = searchPatients(term)
    return page("""<h2>Patients</h2>
    <form method=post><label>Name<input name=name required></label><label>Gender<select name=gender><option>M<option>F<option>O</select></label>
    <label>DOB<input type=date name=dob required></label><label>Phone<input name=phone></label><label>Email<input name=email></label>
    <label>Address<input name=address></label><button>Add patient</button></form>
    <form method=get><label>Search by name / phone<input name=q value="{{term}}"></label><button>Search</button></form>{{t|safe}}""",
        term=term, t=table(rows))

@app.route("/doctors")
def doctors():
    rows = q("""SELECT d.doctor_id, d.name, dep.dept_name AS department, d.specialization, d.phone,
                IF(d.is_active,'Active','Inactive') AS status FROM doctor d JOIN department dep ON dep.dept_id=d.dept_id""")
    return page("<h2>Doctors</h2>{{t|safe}}", t=table(rows))

@app.route("/appointments", methods=["GET", "POST"])
def appointments():
    if request.method == "POST":
        f = request.form
        try:
            bookAppointment(f["patient_id"], f["doctor_id"], f["date"], f["time"], f["reason"])
            flash("Appointment booked successfully.", "ok")
        except pymysql.MySQLError as e:
            flash("Booking rejected: this doctor already has an appointment at that date and time." if e.args[0] == 1062
                  else f"Rejected by database: {e.args[1]}", "err")
        return redirect(url_for("appointments"))
    rows = q("""SELECT ap.appointment_id AS id, p.name AS patient, d.name AS doctor, ap.appt_date AS date,
                ap.appt_time AS time, ap.status, ap.reason FROM appointment ap
                JOIN patient p ON p.patient_id=ap.patient_id JOIN doctor d ON d.doctor_id=ap.doctor_id
                ORDER BY ap.appt_date, ap.appt_time""")
    pats = q("SELECT patient_id,name FROM patient"); docs = q("SELECT doctor_id,name FROM doctor WHERE is_active")
    return page("""<h2>Appointments</h2><form method=post>
    <label>Patient<select name=patient_id>{% for p in pats %}<option value={{p.patient_id}}>{{p.name}}{% endfor %}</select></label>
    <label>Doctor<select name=doctor_id>{% for d in docs %}<option value={{d.doctor_id}}>{{d.name}}{% endfor %}</select></label>
    <label>Date<input type=date name=date required></label><label>Time<input type=time name=time required></label>
    <label>Reason<input name=reason></label><button>Book</button></form>{{t|safe}}""", pats=pats, docs=docs, t=table(rows))

@app.route("/admissions", methods=["GET", "POST"])
def admissions():
    if request.method == "POST":
        f = request.form
        if f["action"] == "admit":
            ok = admitPatient(f["patient_id"], f["room_id"], f["doctor_id"], f["diagnosis"])
            flash("Patient admitted. Room marked occupied." if ok else
                  "Admission REJECTED: room already occupied or doctor inactive. Transaction rolled back.",
                  "ok" if ok else "err")
        else:
            ok = dischargePatient(f["admission_id"], f["doctor_fee"], f["medicine"])
            flash("Patient discharged and bill generated." if ok else "Discharge rejected: already discharged.",
                  "ok" if ok else "err")
        return redirect(url_for("admissions"))
    pats = q("SELECT patient_id,name FROM patient"); docs = q("SELECT doctor_id,name FROM doctor WHERE is_active")
    rooms = q("SELECT room_id,room_no,room_type FROM room")
    return page("""<h2>Admit patient</h2><form method=post><input type=hidden name=action value=admit>
    <label>Patient<select name=patient_id>{% for p in pats %}<option value={{p.patient_id}}>{{p.name}}{% endfor %}</select></label>
    <label>Room<select name=room_id>{% for r in rooms %}<option value={{r.room_id}}>{{r.room_no}} ({{r.room_type}}){% endfor %}</select></label>
    <label>Doctor<select name=doctor_id>{% for d in docs %}<option value={{d.doctor_id}}>{{d.name}}{% endfor %}</select></label>
    <label>Diagnosis<input name=diagnosis></label><button>Admit</button></form>
    <h2>Discharge patient</h2><form method=post><input type=hidden name=action value=discharge>
    <label>Admission ID<input name=admission_id type=number required></label><label>Doctor fee<input name=doctor_fee type=number value=2000></label>
    <label>Medicines<input name=medicine type=number value=1000></label><button>Discharge &amp; bill</button></form>
    <h2>Current admissions</h2>{{t|safe}}""", pats=pats, docs=docs, rooms=rooms, t=table(getActiveAdmissions()))

@app.route("/reports")
def reports():
    return page("""<h2>Report A - Room availability</h2>{{a|safe}}<h2>Report B - Currently admitted patients</h2>{{b|safe}}
    <h2>Report C - Doctor workload</h2>{{c|safe}}<h2>Report D - Bills</h2>{{d|safe}}
    <h2>Report E - Patient history (Patient ID 2)</h2>{{e|safe}}""",
        a=table(getAvailableRooms()), b=table(getActiveAdmissions()), c=table(getDoctorWorkload()),
        d=table(getBills()), e=table(getPatientHistory(2)))

if __name__ == "__main__":
    app.run(port=5055)
