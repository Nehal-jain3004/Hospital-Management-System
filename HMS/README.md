# Hospital Management System - DBMS Mini Project
Team: Nehal Jain, Nandini Patidar

## Run
1. Start MySQL 8.0 / MariaDB.
2. `mysql -u root -p < schema.sql` then `mysql -u root -p < data.sql`
3. `pip install flask pymysql`
4. Edit the `db()` function in app.py (user / password / host) for your MySQL setup.
5. `python app.py` and open http://127.0.0.1:5055

## Files
- schema.sql - tables, constraints, indexes
- data.sql - demonstration data
- tests.sql, tests2..6.sql - integrity / transaction test cases
- reports.sql - report queries
- app.py - Flask web application (parameterized queries)
- er.dot / er.png - ER diagram
