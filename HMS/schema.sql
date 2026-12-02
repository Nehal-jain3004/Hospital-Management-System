-- Hospital Management System (DBMS Mini Project) - MySQL / MariaDB
DROP DATABASE IF EXISTS hms;
CREATE DATABASE hms;
USE hms;

CREATE TABLE department (
  dept_id INT PRIMARY KEY,
  dept_name VARCHAR(80) NOT NULL UNIQUE,
  floor_no INT NOT NULL
);
CREATE TABLE doctor (
  doctor_id INT PRIMARY KEY,
  dept_id INT NOT NULL,
  name VARCHAR(100) NOT NULL,
  specialization VARCHAR(80) NOT NULL,
  phone VARCHAR(15),
  email VARCHAR(120) NOT NULL UNIQUE,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  FOREIGN KEY (dept_id) REFERENCES department(dept_id)
);
CREATE TABLE patient (
  patient_id INT PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  gender CHAR(1) NOT NULL,
  dob DATE NOT NULL,
  phone VARCHAR(15),
  email VARCHAR(120) UNIQUE,
  address VARCHAR(200),
  CHECK (gender IN ('M','F','O'))
);
CREATE TABLE room (
  room_id INT PRIMARY KEY,
  room_no VARCHAR(10) NOT NULL UNIQUE,
  room_type VARCHAR(30) NOT NULL,
  daily_charge DECIMAL(8,2) NOT NULL,
  CHECK (daily_charge > 0)
);
CREATE TABLE appointment (
  appointment_id INT PRIMARY KEY AUTO_INCREMENT,
  patient_id INT NOT NULL,
  doctor_id INT NOT NULL,
  appt_date DATE NOT NULL,
  appt_time TIME NOT NULL,
  status VARCHAR(12) NOT NULL DEFAULT 'BOOKED',
  reason VARCHAR(200),
  FOREIGN KEY (patient_id) REFERENCES patient(patient_id),
  FOREIGN KEY (doctor_id) REFERENCES doctor(doctor_id),
  UNIQUE (doctor_id, appt_date, appt_time),
  CHECK (status IN ('BOOKED','COMPLETED','CANCELLED'))
);
CREATE TABLE admission (
  admission_id INT PRIMARY KEY AUTO_INCREMENT,
  patient_id INT NOT NULL,
  room_id INT NOT NULL,
  doctor_id INT NOT NULL,
  admit_date DATE NOT NULL,
  discharge_date DATE NULL,
  diagnosis VARCHAR(200),
  FOREIGN KEY (patient_id) REFERENCES patient(patient_id),
  FOREIGN KEY (room_id) REFERENCES room(room_id),
  FOREIGN KEY (doctor_id) REFERENCES doctor(doctor_id),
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
