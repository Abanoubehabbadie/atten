import os
import json
import secrets
import qrcode
import qrcode.image.svg
from datetime import date
from io import BytesIO
from functools import wraps

from dotenv import load_dotenv
from flask import (
    Flask, render_template, request, redirect, session, jsonify
)
from werkzeug.security import check_password_hash

from models import get_db, init_db

load_dotenv()
init_db()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'fallback-dev-key')
app.permanent_session_lifetime = 86400


def require_auth(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            return redirect('/login')
        return f(*args, **kwargs)
    return wrapper


def get_instructor_sections():
    db = get_db()
    rows = db.execute("""
        SELECT s.*, sub.name AS subject_name
        FROM sections s
        JOIN subjects sub ON sub.id = s.subject_id
        WHERE sub.instructor_id = ?
        ORDER BY sub.name, s.name
    """, (session['user_id'],)).fetchall()
    db.close()
    return rows


def get_instructor_subjects():
    db = get_db()
    rows = db.execute(
        "SELECT * FROM subjects WHERE instructor_id = ?",
        (session['user_id'],)
    ).fetchall()
    db.close()
    return rows


# ─── Auth ───────────────────────────────────────────────────────────────────

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        return render_template('login.html', error=None)

    email = request.form.get('email', '').strip()
    password = request.form.get('password', '')
    if not email or not password:
        return render_template('login.html', error='Email and password are required')

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    db.close()

    if not user or not check_password_hash(user['password'], password):
        return render_template('login.html', error='Invalid email or password')

    session.permanent = True
    session['user_id'] = user['id']
    session['user_name'] = user['name']
    session['user_role'] = user['role']
    return redirect('/dashboard')


@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')


# ─── Dashboard ──────────────────────────────────────────────────────────────

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect('/dashboard')
    return redirect('/login')


@app.route('/dashboard')
@require_auth
def dashboard():
    uid = session['user_id']
    db = get_db()
    subjects = db.execute("SELECT * FROM subjects WHERE instructor_id = ?", (uid,)).fetchall()
    sections = db.execute("""
        SELECT s.*, sub.name AS subject_name
        FROM sections s
        JOIN subjects sub ON sub.id = s.subject_id
        WHERE sub.instructor_id = ?
    """, (uid,)).fetchall()
    total = db.execute("""
        SELECT COUNT(*) AS c FROM students st
        JOIN sections s ON s.id = st.section_id
        JOIN subjects sub ON sub.id = s.subject_id
        WHERE sub.instructor_id = ?
    """, (uid,)).fetchone()['c']
    today_str = date.today().isoformat()
    today_att = db.execute("""
        SELECT COUNT(*) AS c FROM attendance a
        JOIN sections s ON s.id = a.section_id
        JOIN subjects sub ON sub.id = s.subject_id
        WHERE sub.instructor_id = ? AND a.date = ?
    """, (uid, today_str)).fetchone()['c']
    db.close()
    return render_template('dashboard.html',
                           user=session['user_name'],
                           subjects=subjects,
                           sections=sections,
                           total_students=total,
                           today_attendance=today_att)


# ─── Subjects ───────────────────────────────────────────────────────────────

@app.route('/subjects', methods=['GET', 'POST'])
@require_auth
def subjects():
    if request.method == 'GET':
        return render_template('subjects.html', subjects=get_instructor_subjects(), error=None)

    name = request.form.get('name', '').strip()
    code = request.form.get('code', '').strip()
    schedule = request.form.get('schedule', '').strip()
    db = get_db()
    try:
        db.execute(
            "INSERT INTO subjects (name, code, instructor_id, schedule) VALUES (?, ?, ?, ?)",
            (name, code, session['user_id'], schedule)
        )
        db.commit()
        db.close()
        return redirect('/subjects')
    except Exception as e:
        db.close()
        return render_template('subjects.html',
                               subjects=get_instructor_subjects(),
                               error=str(e))


@app.route('/subjects/delete/<int:id>', methods=['POST'])
@require_auth
def delete_subject(id):
    db = get_db()
    db.execute("DELETE FROM subjects WHERE id = ? AND instructor_id = ?", (id, session['user_id']))
    db.commit()
    db.close()
    return redirect('/subjects')


# ─── Sections ───────────────────────────────────────────────────────────────

@app.route('/sections', methods=['GET', 'POST'])
@require_auth
def sections():
    if request.method == 'GET':
        return render_template('sections.html',
                               sections=get_instructor_sections(),
                               subjects=get_instructor_subjects())

    name = request.form.get('name', '').strip()
    subject_id = request.form.get('subject_id')
    schedule = request.form.get('schedule', '').strip()
    db = get_db()
    sub = db.execute(
        "SELECT * FROM subjects WHERE id = ? AND instructor_id = ?",
        (subject_id, session['user_id'])
    ).fetchone()
    if not sub:
        db.close()
        return redirect('/sections')
    db.execute("INSERT INTO sections (name, subject_id, schedule) VALUES (?, ?, ?)",
               (name, subject_id, schedule))
    db.commit()
    db.close()
    return redirect('/sections')


@app.route('/sections/delete/<int:id>', methods=['POST'])
@require_auth
def delete_section(id):
    db = get_db()
    db.execute("""
        DELETE FROM sections WHERE id = ? AND subject_id IN (SELECT id FROM subjects WHERE instructor_id = ?)
    """, (id, session['user_id']))
    db.commit()
    db.close()
    return redirect('/sections')


# ─── Students ───────────────────────────────────────────────────────────────

@app.route('/students', methods=['GET', 'POST'])
@require_auth
def students():
    uid = session['user_id']
    if request.method == 'GET':
        db = get_db()
        rows = db.execute("""
            SELECT st.*, s.name AS section_name, sub.name AS subject_name
            FROM students st
            JOIN sections s ON s.id = st.section_id
            JOIN subjects sub ON sub.id = s.subject_id
            WHERE sub.instructor_id = ?
            ORDER BY st.name
        """, (uid,)).fetchall()
        sections = get_instructor_sections()
        db.close()
        return render_template('students.html', students=rows, sections=sections, error=None)

    student_id = request.form.get('student_id', '').strip()
    name = request.form.get('name', '').strip()
    email = request.form.get('email', '').strip()
    section_id = request.form.get('section_id')
    db = get_db()
    sub = db.execute("""
        SELECT * FROM subjects WHERE id = (SELECT subject_id FROM sections WHERE id = ?) AND instructor_id = ?
    """, (section_id, uid)).fetchone()
    if not sub:
        db.close()
        return redirect('/students')

    qr_token = secrets.token_hex(16)
    try:
        db.execute(
            "INSERT INTO students (student_id, name, email, section_id, qr_token) VALUES (?, ?, ?, ?, ?)",
            (student_id, name, email, section_id, qr_token)
        )
        db.commit()
        db.close()
        return redirect('/students')
    except Exception as e:
        db.close()
        rows = get_db().execute("""
            SELECT st.*, s.name AS section_name, sub.name AS subject_name
            FROM students st
            JOIN sections s ON s.id = st.section_id
            JOIN subjects sub ON sub.id = s.subject_id
            WHERE sub.instructor_id = ?
            ORDER BY st.name
        """, (uid,)).fetchall()
        sections = get_instructor_sections()
        return render_template('students.html', students=rows, sections=sections, error=str(e))


@app.route('/students/qr/<int:id>')
@require_auth
def student_qr(id):
    uid = session['user_id']
    db = get_db()
    student = db.execute("""
        SELECT st.*, s.name AS section_name
        FROM students st
        JOIN sections s ON s.id = st.section_id
        JOIN subjects sub ON sub.id = s.subject_id
        WHERE st.id = ? AND sub.instructor_id = ?
    """, (id, uid)).fetchone()
    db.close()
    if not student:
        return redirect('/students')

    qr_data = json.dumps({'token': student['qr_token'], 'sid': student['student_id']})
    factory = qrcode.image.svg.SvgImage
    img = qrcode.make(qr_data, image_factory=factory, box_size=4)
    buf = BytesIO()
    img.save(buf)
    qr_svg = buf.getvalue().decode('utf-8')

    return render_template('qr.html', student=student, qr_svg=qr_svg)


@app.route('/students/delete/<int:id>', methods=['POST'])
@require_auth
def delete_student(id):
    db = get_db()
    db.execute("""
        DELETE FROM students WHERE id = ? AND section_id IN (
            SELECT id FROM sections WHERE subject_id IN (SELECT id FROM subjects WHERE instructor_id = ?)
        )
    """, (id, session['user_id']))
    db.commit()
    db.close()
    return redirect('/students')


# ─── Attendance ─────────────────────────────────────────────────────────────

@app.route('/attendance')
@require_auth
def attendance():
    sections = get_instructor_sections()
    section_id = request.args.get('section_id')
    date_str = request.args.get('date', date.today().isoformat())

    records = []
    if section_id:
        db = get_db()
        records = db.execute("""
            SELECT a.*, st.name AS student_name, st.student_id
            FROM attendance a
            JOIN students st ON st.id = a.student_id
            WHERE a.section_id = ? AND a.date = ?
            ORDER BY st.name
        """, (section_id, date_str)).fetchall()
        db.close()

    return render_template('attendance.html',
                           sections=sections,
                           section_id=int(section_id) if section_id else None,
                           date=date_str,
                           records=records)


@app.route('/attendance/take/<int:section_id>', methods=['GET', 'POST'])
@require_auth
def take_attendance(section_id):
    uid = session['user_id']
    db = get_db()
    section = db.execute("""
        SELECT s.*, sub.name AS subject_name, sub.instructor_id
        FROM sections s
        JOIN subjects sub ON sub.id = s.subject_id
        WHERE s.id = ? AND sub.instructor_id = ?
    """, (section_id, uid)).fetchone()

    if not section:
        db.close()
        return redirect('/attendance')

    if request.method == 'GET':
        students_list = db.execute(
            "SELECT * FROM students WHERE section_id = ? ORDER BY name", (section_id,)
        ).fetchall()
        today_str = date.today().isoformat()
        existing = db.execute(
            "SELECT student_id, status FROM attendance WHERE section_id = ? AND date = ?",
            (section_id, today_str)
        ).fetchall()
        recorded = {r['student_id']: r['status'] for r in existing}
        db.close()
        return render_template('take_attendance.html',
                               section=section,
                               students=students_list,
                               today=today_str,
                               recorded=recorded)

    # POST
    today_str = date.today().isoformat()
    status_data = request.form.get('status', {})
    # status_data comes as a dict with student_id -> status
    if isinstance(status_data, str):
        status_data = request.form.to_dict(flat=False)
        # Extract status[ID] keys
        statuses = {}
        for key, values in status_data.items():
            if key.startswith('status['):
                sid = key[7:-1]
                statuses[sid] = values[0] if isinstance(values, list) else values
        status_data = statuses

    db.execute("DELETE FROM attendance WHERE section_id = ? AND date = ?", (section_id, today_str))
    for student_id, status in status_data.items():
        db.execute(
            "INSERT INTO attendance (student_id, section_id, date, status, taken_by) VALUES (?, ?, ?, ?, ?)",
            (student_id, section_id, today_str, status, uid)
        )
    db.commit()
    db.close()
    return redirect(f'/attendance?section_id={section_id}&date={today_str}')


@app.route('/attendance/scan', methods=['POST'])
@require_auth
def scan_attendance():
    data = request.get_json()
    qr_token = data.get('qr_token', '').strip()
    section_id = data.get('section_id')

    db = get_db()
    student = db.execute("SELECT * FROM students WHERE qr_token = ?", (qr_token,)).fetchone()
    if not student:
        db.close()
        return jsonify({'success': False, 'error': 'Student not found'})

    section = db.execute("""
        SELECT s.* FROM sections s
        JOIN subjects sub ON sub.id = s.subject_id
        WHERE s.id = ? AND sub.instructor_id = ?
    """, (section_id, session['user_id'])).fetchone()

    if not section:
        db.close()
        return jsonify({'success': False, 'error': 'Section not found or unauthorized'})

    if student['section_id'] != int(section_id):
        db.close()
        return jsonify({'success': False, 'error': 'Student is not in this section'})

    today_str = date.today().isoformat()
    try:
        db.execute("""
            INSERT OR REPLACE INTO attendance (student_id, section_id, date, status, taken_by)
            VALUES (?, ?, ?, 'present', ?)
        """, (student['id'], section_id, today_str, session['user_id']))
        db.commit()
        db.close()
        return jsonify({
            'success': True,
            'student': {'name': student['name'], 'student_id': student['student_id']}
        })
    except Exception as e:
        db.close()
        return jsonify({'success': False, 'error': str(e)})


@app.route('/attendance/scan-page/<int:section_id>')
@require_auth
def scan_page(section_id):
    uid = session['user_id']
    db = get_db()
    section = db.execute("""
        SELECT s.*, sub.name AS subject_name
        FROM sections s
        JOIN subjects sub ON sub.id = s.subject_id
        WHERE s.id = ? AND sub.instructor_id = ?
    """, (section_id, uid)).fetchone()
    db.close()
    if not section:
        return redirect('/attendance')
    return render_template('scan.html', section=section)


if __name__ == '__main__':
    port = int(os.getenv('PORT', 3000))
    app.run(debug=True, host='0.0.0.0', port=port)
