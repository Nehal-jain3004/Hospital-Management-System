-- Hospital Management System (DBMS Mini Project) - MySQL 8 / MariaDB
-- Version 2: role-based portal (patient / doctor / staff), approval workflow,
--            10-minute slots, one visit per patient per day.
DROP DATABASE IF EXISTS hms;
CREATE DATABASE hms;
USE hms;

CREATE TABLE department (
  dept_id INT PRIMARY KEY,
  dept_name VARCHAR(80) NOT NULL UNIQUE,
  floor_no INT NOT NULL
);
CREATE TABLE doctor (
  doctor_id INT PRIMARY KEY AUTO_INCREMENT,
  dept_id INT NOT NULL,
  name VARCHAR(100) NOT NULL,
  specialization VARCHAR(80) NOT NULL,
  phone VARCHAR(15),
  email VARCHAR(120) NOT NULL UNIQUE,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  FOREIGN KEY (dept_id) REFERENCES department(dept_id)
);
-- working hours of each doctor; slots are generated from these (10 minutes each)
CREATE TABLE doctor_schedule (
  doctor_id INT PRIMARY KEY,
  shift_start TIME NOT NULL DEFAULT '09:00:00',
  shift_end   TIME NOT NULL DEFAULT '17:00:00',
  FOREIGN KEY (doctor_id) REFERENCES doctor(doctor_id) ON DELETE CASCADE,
  CONSTRAINT chk_shift_order CHECK (shift_end > shift_start),
  CONSTRAINT chk_shift_10min CHECK (MINUTE(shift_start) % 10 = 0 AND MINUTE(shift_end) % 10 = 0)
);
CREATE TABLE patient (
  patient_id INT PRIMARY KEY AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  gender CHAR(1) NOT NULL,
  dob DATE NOT NULL,
  phone VARCHAR(15),
  email VARCHAR(120) UNIQUE,
  address VARCHAR(200),
  CHECK (gender IN ('M','F','O'))
);
CREATE TABLE staff (
  staff_id INT PRIMARY KEY AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  designation VARCHAR(60) NOT NULL,
  phone VARCHAR(15),
  email VARCHAR(120) NOT NULL UNIQUE
);
-- one login account per person; exactly one of patient_id / doctor_id / staff_id is set
CREATE TABLE users (
  user_id INT PRIMARY KEY AUTO_INCREMENT,
  username VARCHAR(40) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role VARCHAR(10) NOT NULL,
  patient_id INT NULL UNIQUE,
  doctor_id INT NULL UNIQUE,
  staff_id INT NULL UNIQUE,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (patient_id) REFERENCES patient(patient_id),
  FOREIGN KEY (doctor_id) REFERENCES doctor(doctor_id),
  FOREIGN KEY (staff_id) REFERENCES staff(staff_id),
  CONSTRAINT chk_user_role CHECK (role IN ('PATIENT','DOCTOR','STAFF')),
  CONSTRAINT chk_user_one_owner CHECK ((role='PATIENT' AND patient_id IS NOT NULL AND doctor_id IS NULL AND staff_id IS NULL)
      OR (role='DOCTOR'  AND doctor_id  IS NOT NULL AND patient_id IS NULL AND staff_id IS NULL)
      OR (role='STAFF'   AND staff_id   IS NOT NULL AND patient_id IS NULL AND doctor_id IS NULL))
);
CREATE TABLE room (
  room_id INT PRIMARY KEY,
  room_no VARCHAR(10) NOT NULL UNIQUE,
  room_type VARCHAR(30) NOT NULL,
  daily_charge DECIMAL(8,2) NOT NULL,
  CHECK (daily_charge > 0)
);
-- Appointment life cycle:
--   PENDING --doctor approves--> APPROVED --> COMPLETED
--   PENDING --doctor rejects --> REJECTED
--   APPROVED --doctor withdraws--> WITHDRAWN
--   PENDING/APPROVED --patient or front desk cancels--> CANCELLED
-- slot_key / day_key are NULL once an appointment is no longer active, so a freed slot
-- (rejected / withdrawn / cancelled) can be booked again, while the UNIQUE keys still
-- block double booking of a doctor slot and a second visit by the same patient on one day.
CREATE TABLE appointment (
  appointment_id INT PRIMARY KEY AUTO_INCREMENT,
  patient_id INT NOT NULL,
  doctor_id INT NOT NULL,
  appt_date DATE NOT NULL,
  appt_time TIME NOT NULL,
  status VARCHAR(12) NOT NULL DEFAULT 'PENDING',
  reason VARCHAR(200),
  decision_note VARCHAR(200),
  decided_at DATETIME NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  slot_key TIME GENERATED ALWAYS AS (IF(status IN ('PENDING','APPROVED','COMPLETED'), appt_time, NULL)) STORED,
  day_key  DATE GENERATED ALWAYS AS (IF(status IN ('PENDING','APPROVED','COMPLETED'), appt_date, NULL)) STORED,
  FOREIGN KEY (patient_id) REFERENCES patient(patient_id),
  FOREIGN KEY (doctor_id) REFERENCES doctor(doctor_id),
  CONSTRAINT uq_doctor_slot UNIQUE (doctor_id, appt_date, slot_key),
  CONSTRAINT uq_patient_day UNIQUE (patient_id, day_key),
  CONSTRAINT chk_appt_status CHECK (status IN ('PENDING','APPROVED','REJECTED','WITHDRAWN','CANCELLED','COMPLETED')),
  CONSTRAINT chk_slot_10min CHECK (MINUTE(appt_time) % 10 = 0 AND SECOND(appt_time) = 0)
);
CREATE TABLE appointment_log (
  log_id INT PRIMARY KEY AUTO_INCREMENT,
  appointment_id INT NOT NULL,
  old_status VARCHAR(12) NULL,
  new_status VARCHAR(12) NOT NULL,
  note VARCHAR(200),
  logged_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (appointment_id) REFERENCES appointment(appointment_id)
);
CREATE TABLE admission (
  admission_id INT PRIMARY KEY AUTO_INCREMENT,
  patient_id INT NOT NULL,
  room_id INT NOT NULL,
  doctor_id INT NOT NULL,
  admit_date DATE NOT NULL,
  discharge_date DATE NULL,
  diagnosis VARCHAR(200),
  -- active_key is 1 while the patient is still admitted and NULL after discharge, so the UNIQUE key below
  -- allows only ONE current admission per patient (a patient cannot occupy two rooms at once).
  active_key TINYINT GENERATED ALWAYS AS (IF(discharge_date IS NULL, 1, NULL)) STORED,
  FOREIGN KEY (patient_id) REFERENCES patient(patient_id),
  FOREIGN KEY (room_id) REFERENCES room(room_id),
  FOREIGN KEY (doctor_id) REFERENCES doctor(doctor_id),
  CONSTRAINT uq_patient_one_active UNIQUE (patient_id, active_key),
  CHECK (discharge_date IS NULL OR discharge_date >= admit_date)
);
CREATE TABLE bill (
  bill_id INT PRIMARY KEY AUTO_INCREMENT,
  admission_id INT NOT NULL UNIQUE,
  room_charges DECIMAL(10,2) NOT NULL DEFAULT 0,
  doctor_fee DECIMAL(10,2) NOT NULL DEFAULT 0,
  medicine_charges DECIMAL(10,2) NOT NULL DEFAULT 0,
  total_amount DECIMAL(10,2) NOT NULL,
  paid BOOLEAN NOT NULL DEFAULT FALSE,
  bill_date DATE NOT NULL,
  FOREIGN KEY (admission_id) REFERENCES admission(admission_id),
  CHECK (total_amount >= 0)
);
CREATE INDEX idx_adm_room_dis ON admission(room_id, discharge_date);
CREATE INDEX idx_adm_patient ON admission(patient_id);
CREATE INDEX idx_appt_doctor ON appointment(doctor_id, appt_date);
CREATE INDEX idx_appt_patient ON appointment(patient_id, appt_date);

-- Triggers: every status change of an appointment is written to appointment_log
DELIMITER //
CREATE TRIGGER trg_appt_after_insert AFTER INSERT ON appointment
FOR EACH ROW
BEGIN
  INSERT INTO appointment_log(appointment_id, old_status, new_status, note)
  VALUES (NEW.appointment_id, NULL, NEW.status, 'Appointment requested');
END//
CREATE TRIGGER trg_appt_after_update AFTER UPDATE ON appointment
FOR EACH ROW
BEGIN
  IF OLD.status <> NEW.status THEN
    INSERT INTO appointment_log(appointment_id, old_status, new_status, note)
    VALUES (NEW.appointment_id, OLD.status, NEW.status, NEW.decision_note);
  END IF;
END//
DELIMITER ;
