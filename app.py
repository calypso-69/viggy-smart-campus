# ================= IMPORTS =================
from flask import Flask, render_template, request, redirect, session, jsonify, Response
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import os
import cv2
import time

# ================= APP CONFIG =================
app = Flask(__name__)
app.secret_key = "viggy_super_secret_key"

# ================= DATABASE =================
def get_db_connection():
    conn = sqlite3.connect("viggy.db")
    conn.row_factory = sqlite3.Row
    return conn

# ================= CREATE TABLES =================
def create_tables():
    conn = get_db_connection()

    conn.execute("""
    CREATE TABLE IF NOT EXISTS feedback(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        category TEXT,
        rating INTEGER,
        comment TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS permissions(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT,
        branch TEXT,
        section TEXT,
        student_id TEXT
    )
    """)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS students(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id TEXT,
        name TEXT,
        branch TEXT,
        section TEXT,
        photo TEXT
    )
    """)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS captures(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        image TEXT,
        matched_student TEXT,
        status TEXT DEFAULT 'Pending'
    )
    """)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT,
        password TEXT,
        role TEXT
    )
    """)

    conn.commit()
    conn.close()

# ================= DEFAULT USERS =================
def create_default_users():
    conn = get_db_connection()

    users = conn.execute("SELECT * FROM users").fetchall()

    if not users:
        conn.execute(
            "INSERT INTO users VALUES(NULL,?,?,?)",
            ("admin", generate_password_hash("admin123"), "admin")
        )

        conn.execute(
            "INSERT INTO users VALUES(NULL,?,?,?)",
            ("faculty", generate_password_hash("faculty123"), "faculty")
        )

        conn.commit()

    conn.close()

# ================= HOME =================
@app.route("/")
def home():
    return render_template("home.html")

# ================= LOGIN PAGE =================
@app.route("/login")
def login():
    return render_template("login.html")

# ================= FACULTY LOGIN =================
@app.route("/faculty_login", methods=["GET","POST"])
def faculty_login():

    error = None

    if request.method == "POST":

        conn = get_db_connection()

        user = conn.execute(
            "SELECT * FROM users WHERE username=? AND role='faculty'",
            (request.form.get("username"),)
        ).fetchone()

        conn.close()

        if user and check_password_hash(user["password"], request.form.get("password")):
            session["role"] = "faculty"
            return redirect("/faculty")

        error = "Invalid Faculty Credentials"

    return render_template("faculty_login.html", error=error)

# ================= ADMIN LOGIN =================
@app.route("/admin_login", methods=["GET","POST"])
def admin_login():

    error = None

    if request.method == "POST":

        conn = get_db_connection()

        user = conn.execute(
            "SELECT * FROM users WHERE username=? AND role='admin'",
            (request.form.get("username"),)
        ).fetchone()

        conn.close()

        if user and check_password_hash(user["password"], request.form.get("password")):
            session["role"] = "admin"
            return redirect("/admin")

        error = "Invalid Admin Credentials"

    return render_template("admin_login.html", error=error)

# ================= STUDENT DASHBOARD =================
@app.route("/student")
def student():
    return render_template("student_dashboard.html")

# ================= FEEDBACK =================
@app.route("/feedback", methods=["GET","POST"])
def feedback():

    if request.method == "POST":

        conn = get_db_connection()

        conn.execute(
            "INSERT INTO feedback(category,rating,comment) VALUES(?,?,?)",
            (
                request.form.get("category"),
                request.form.get("rating"),
                request.form.get("comment")
            )
        )

        conn.commit()
        conn.close()

        return redirect("/student")

    return render_template("feedback.html")

# ================= FACULTY DASHBOARD =================
@app.route("/faculty")
def faculty():

    if session.get("role") != "faculty":
        return redirect("/faculty_login")

    conn = get_db_connection()

    students = conn.execute("SELECT * FROM students").fetchall()

    captures = conn.execute(
        "SELECT * FROM captures WHERE matched_student IS NULL"
    ).fetchall()

    conn.close()

    status = "ON" if detection_running else "OFF"

    return render_template(
        "faculty_dashboard.html",
        students=students,
        captures=captures,
        status=status
    )

# ================= PERMISSIONS =================
@app.route("/permissions", methods=["POST"])
def permissions():

    student_ids = request.form.get("student_ids","")

    conn = get_db_connection()

    for sid in student_ids.split(","):
        conn.execute(
            "INSERT INTO permissions VALUES(NULL,?,?,?,?)",
            (
                request.form.get("date"),
                request.form.get("branch"),
                request.form.get("section"),
                sid.strip()
            )
        )

    conn.commit()
    conn.close()

    return redirect("/faculty")

# ================= ADD STUDENT =================
@app.route("/add_student", methods=["POST"])
def add_student():

    photo = request.files.get("photo")

    if not photo:
        return redirect("/faculty")

    os.makedirs("static/students", exist_ok=True)

    filename = f"{request.form.get('student_id')}.jpg"
    path = os.path.join("static/students", filename)

    photo.save(path)

    conn = get_db_connection()

    conn.execute(
        "INSERT INTO students VALUES(NULL,?,?,?,?,?)",
        (
            request.form.get("student_id"),
            request.form.get("name"),
            request.form.get("branch"),
            request.form.get("section"),
            f"students/{filename}"
        )
    )

    conn.commit()
    conn.close()

    return redirect("/faculty")

# ================= MATCH STUDENT =================
@app.route("/match_student", methods=["POST"])
def match_student():

    capture_id = request.form.get("capture_id")
    student_id = request.form.get("student_id")
    decision = request.form.get("decision")

    conn = get_db_connection()

    if decision == "Allowed":

        conn.execute(
            "DELETE FROM captures WHERE id=?",
            (capture_id,)
        )

    else:

        conn.execute(
            "UPDATE captures SET matched_student=?, status=? WHERE id=?",
            (student_id,"Not Allowed",capture_id)
        )

    conn.commit()
    conn.close()

    return redirect("/faculty")

# ================= CAMERA =================
camera = cv2.VideoCapture(0)

detection_running = False
last_capture_time = 0

def generate_frames():

    global last_capture_time

    while True:

        success, frame = camera.read()

        if not success:
            break

        if detection_running:

            current_time = time.time()

            if current_time - last_capture_time > 3:

                os.makedirs("static/captures", exist_ok=True)

                filename = f"capture_{int(current_time)}.jpg"

                cv2.imwrite(f"static/captures/{filename}", frame)

                conn = get_db_connection()

                conn.execute(
                    "INSERT INTO captures(image) VALUES(?)",
                    (f"captures/{filename}",)
                )

                conn.commit()
                conn.close()

                last_capture_time = current_time

        ret, buffer = cv2.imencode(".jpg", frame)
        frame = buffer.tobytes()

        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')

@app.route("/video_feed")
def video_feed():
    return Response(generate_frames(),
        mimetype='multipart/x-mixed-replace; boundary=frame')

# ================= START DETECTION =================
@app.route("/start_detection")
def start_detection():
    global detection_running
    detection_running = True
    return redirect("/faculty")

# ================= STOP DETECTION =================
@app.route("/stop_detection")
def stop_detection():
    global detection_running
    detection_running = False
    return redirect("/faculty")

# ================= ADMIN DASHBOARD =================
@app.route("/admin")
def admin():

    if session.get("role") != "admin":
        return redirect("/admin_login")

    conn = get_db_connection()

    captures = conn.execute("SELECT * FROM captures").fetchall()
    feedback = conn.execute("SELECT * FROM feedback").fetchall()
    permissions = conn.execute("SELECT * FROM permissions").fetchall()

    conn.close()

    averages = [3,4,5,2,4]

    return render_template(
        "admin.html",
        captures=captures,
        feedback=feedback,
        permissions=permissions,
        averages=averages
    )

# ================= MAP =================
@app.route("/map")
def map_page():
    return render_template("map.html")

# ================= CHATBOT =================
@app.route("/chat", methods=["GET", "POST"])
def chat():

    # When user opens chatbot page
    if request.method == "GET":
        return render_template("chatbot.html")

    # When chatbot receives a message
    msg = request.form.get("message", "").lower()

    knowledge = {

        "viit": "VIIT stands for Vignan's Institute of Information Technology.",

        "location": "VIIT is located in Duvvada, Gajuwaka, Visakhapatnam.",

        "autonomous": "Yes, VIIT became autonomous in 2017.",

        "affiliation": "VIIT is affiliated with JNTU-GV Vizianagaram.",

        "campus": "The campus area of VIIT is about 17 acres.",

        "placement": "The placement rate of VIIT is around 91 percent.",

        "highest package": "The highest package recorded is around 50 LPA.",

        "library": "The central library of VIIT is called Vignan Dhara.",

        "sports": "VIIT has sports complex, gym and multiple indoor and outdoor sports facilities.",

        "hostel": "Yes, VIIT provides separate hostels for boys and girls.",

        "transport": "College buses cover most areas in Visakhapatnam.",

        "fest": "The technical fest is Vista and the cultural fest is Yuvatarang."

    }

    reply = "Sorry, I don't know that yet."

    for key in knowledge:
        if key in msg:
            reply = knowledge[key]
            break

    return jsonify({"reply": reply})
# ================= LOGOUT =================
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

# ================= RUN =================
if __name__ == "__main__":

    create_tables()
    create_default_users()

    app.run(debug=True)
