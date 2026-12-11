# Hospital Management System - DBMS Mini Project (v2: role-based portal)
Team: Nehal Jain, Nandini Patidar

## Run (Windows)
1. Start MySQL 8.0 and install the packages: `pip install flask pymysql`
2. Create the database (run these two files in this order; they replace the old `hms` database):
   - MySQL Workbench: File > Open SQL Script > `schema.sql` > lightning bolt, then the same for `data.sql`
   - or terminal: `cmd /c "mysql -u root -p < schema.sql"` then `cmd /c "mysql -u root -p < data.sql"`
3. Open `app.py` and set your MySQL password near the top:  `DB_PASSWORD = "your_password"`
4. `python app.py`  and open http://127.0.0.1:5055

## Demo logins (created by data.sql)
| Portal  | Username | Password   |
|---------|----------|------------|
| Patient | asha / rohit / priya / karan / meena | patient123 |
| Doctor  | rakesh / sneha / amit / neha         | doctor123  |
| Staff   | sunita / manoj                       | staff123   |
New patients can also register themselves on the Patient portal.

## What each role can do
- **Patient**: register/login, book a 10-minute slot (one visit per day), see approval status, cancel upcoming visits, view own admissions/bills, edit profile.
- **Doctor**: see requests for own patients, approve or reject (reason required), withdraw an approved visit (reason required, patient is told), mark visits completed, set working hours, view own patients' records, see admitted patients.
- **Staff / front desk**: register patients (with or without a portal login), book on behalf of a patient, cancel visits, add/deactivate doctors, admit and discharge, billing (mark paid), reports.

## Rules enforced by the DATABASE (not only by the web page)
- `uq_doctor_slot` - a doctor cannot have two active appointments at the same date and time
- `uq_patient_day` - a patient cannot have two active appointments on the same day
- `chk_slot_10min` - appointment times must be on a 10-minute mark
- `chk_user_one_owner` - every login belongs to exactly one patient, doctor or staff record
- Rejected / withdrawn / cancelled appointments free their slot automatically (generated columns `slot_key`, `day_key`)
- Triggers write every status change to `appointment_log` (audit trail)

## Security
Passwords are stored as PBKDF2-SHA256 hashes, all SQL is parameterized, every form carries a CSRF token, and each page checks the role of the logged-in user.

## Files
schema.sql, data.sql, tests.sql, tests2..tests10.sql (integrity / transaction / new-rule tests), reports.sql, app.py

## Admission rules (added)
- A patient can have only ONE current admission (`uq_patient_one_active`); after discharge they can be admitted again.
- A room can hold only one current patient; the admit transaction locks the room row first.
- The Admit form lists only available rooms and patients who are not already admitted. If every room is full, a red notice is shown and the Admit button is disabled.
- Existing database? Run `fix_double_admission.sql` once instead of re-running schema.sql. Test: `tests11.sql` (must fail).
