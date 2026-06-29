import os
import secrets
from werkzeug.security import generate_password_hash
from models import get_db, init_db

init_db()
conn = get_db()

conn.executescript("DELETE FROM attendance; DELETE FROM students; DELETE FROM sections; DELETE FROM subjects; DELETE FROM users;")

hashed_pw = generate_password_hash('password123')
conn.execute(
    "INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)",
    ('John Instructor', 'john@school.edu', hashed_pw, 'instructor')
)
print('Created instructor: john@school.edu / password123')

subjects = [
    ('Mathematics', 'MATH101', 1, 'Mon/Wed 9-10AM'),
    ('Physics', 'PHY101', 1, 'Tue/Thu 10-11AM'),
    ('Computer Science', 'CS101', 1, 'Mon/Wed 2-3PM'),
]
for s in subjects:
    conn.execute("INSERT INTO subjects (name, code, instructor_id, schedule) VALUES (?, ?, ?, ?)", s)
    print(f'Created subject: {s[0]}')

sections = [
    ('Section A', 1),
    ('Section B', 1),
    ('Section A', 2),
    ('Section A', 3),
    ('Section B', 3),
]
for sec in sections:
    conn.execute("INSERT INTO sections (name, subject_id) VALUES (?, ?)", sec)
    print(f'Created section: {sec[0]}')

students = [
    ('S1001', 'Alice Johnson', 1),
    ('S1002', 'Bob Smith', 2),
    ('S1003', 'Charlie Brown', 3),
    ('S1004', 'Diana Prince', 4),
    ('S1005', 'Eve Wilson', 0),
    ('S1006', 'Frank Miller', 1),
    ('S1007', 'Grace Lee', 2),
    ('S1008', 'Henry Davis', 3),
    ('S1009', 'Ivy Chen', 4),
    ('S1010', 'Jack Taylor', 0),
]
for sid, name, sec_idx in students:
    token = secrets.token_hex(16)
    email = name.lower().replace(' ', '.') + '@school.edu'
    conn.execute(
        "INSERT INTO students (student_id, name, email, section_id, qr_token) VALUES (?, ?, ?, ?, ?)",
        (sid, name, email, sec_idx + 1, token)
    )
    print(f'Created student: {name} ({sid})')

conn.commit()
conn.close()
print('\nSeed complete! Login: john@school.edu / password123')
