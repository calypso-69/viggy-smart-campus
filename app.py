from flask import Flask, render_template, request, redirect, session
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import os
import qrcode
import cv2
import time

app = Flask(__name__)
app.secret_key = "viggy_super_secret_key"

# ================= DATABASE =================

def get_db_connection():
    conn = sqlite3.connect("viggy.db")
    conn.row_factory = sqlite3.Row
    return conn


def create_tables():
    conn = get_db_connection()

    # Feedback table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bathroom INTEGER,
            cleanliness INTEGER,
            teachers INTEGER,
            subjects INTEGER,
            infrastructure INTEGER,
            security INTEGER,
            overall INTEGER,
            comment TEXT
        )
    """)

    # Permissions table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS permissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT,
            branch TEXT,
            section TEXT,
            student_id TEXT
        )
    """)

    # Students table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT,
            name TEXT,
            branch TEXT,
            section TEXT,
            photo TEXT
        )
    """)

    # Captured images table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS captures (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            image TEXT,
            matched_student TEXT
        )
    """)

    # Users table (security phase 2)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT,
            password TEXT,
            role TEXT
        )
    """)

    conn.commit()
    conn.close()


def create_default_users():
    conn = get_db_connection()

    users = conn.execute("SELECT * FROM users").fetchall()
    if not users:
        admin_pass = generate_password_hash("admin123")
        faculty_pass = generate_password_hash("faculty123")

        conn.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            ("admin", admin_pass, "admin")
        )
        conn.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            ("faculty", faculty_pass, "faculty")
        )
        conn.commit()

    conn.close()
# ================= HOME & LOGIN =================

@app.route("/")
def home():
    return render_template("home.html")


@app.route("/login")
def login():
    return render_template("login.html")


@app.route("/faculty_login", methods=["GET", "POST"])
def faculty_login():
    error = None
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        conn = get_db_connection()
        user = conn.execute(
            "SELECT * FROM users WHERE username=? AND role='faculty'",
            (username,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session["role"] = "faculty"
            return redirect("/faculty")
        else:
            error = "Invalid Faculty Credentials"

    return render_template("faculty_login.html", error=error)

@app.route("/admin_login", methods=["GET", "POST"])
def admin_login():
    error = None
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        conn = get_db_connection()
        user = conn.execute(
            "SELECT * FROM users WHERE username=? AND role='admin'",
            (username,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session["role"] = "admin"
            return redirect("/admin")
        else:
            error = "Invalid Admin Credentials"

    return render_template("admin_login.html", error=error)

# ================= STUDENT =================

@app.route("/student")
def student():
    return render_template("student.html")

# ================= FEEDBACK =================

@app.route("/feedback", methods=["GET", "POST"])
def feedback():
    if request.method == "POST":
        bathroom = request.form.get("bathroom")
        cleanliness = request.form.get("cleanliness")
        teachers = request.form.get("teachers")
        subjects = request.form.get("subjects")
        infrastructure = request.form.get("infrastructure")
        security = request.form.get("security")
        overall = request.form.get("overall")
        comment = request.form.get("comment")

        conn = get_db_connection()
        conn.execute("""
            INSERT INTO feedback
            (bathroom, cleanliness, teachers, subjects, infrastructure, security, overall, comment)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (bathroom, cleanliness, teachers, subjects, infrastructure, security, overall, comment))
        conn.commit()
        conn.close()

        return render_template("feedback_success.html")

    return render_template("feedback.html")

# ================= FACULTY =================

@app.route("/faculty")
def faculty():
    if session.get("role") != "faculty":
        return redirect("/faculty_login")

    conn = get_db_connection()
    students = conn.execute(
        "SELECT * FROM students ORDER BY branch, section"
    ).fetchall()
    captures = conn.execute(
        "SELECT * FROM captures WHERE matched_student IS NULL"
    ).fetchall()
    conn.close()

    return render_template("faculty.html", students=students, captures=captures)

@app.route("/permissions", methods=["POST"])
def permissions():
    date = request.form.get("date")
    branch = request.form.get("branch")
    section = request.form.get("section")
    student_ids = request.form.get("student_ids").split(",")

    conn = get_db_connection()
    for sid in student_ids:
        conn.execute("""
            INSERT INTO permissions (date, branch, section, student_id)
            VALUES (?, ?, ?, ?)
        """, (date, branch, section, sid.strip()))
    conn.commit()
    conn.close()

    return "<h3 style='text-align:center;'>✅ Permissions Uploaded</h3><div style='text-align:center;'><a href='/faculty'>⬅ Back</a></div>"


@app.route("/add_student", methods=["POST"])
def add_student():
    student_id = request.form.get("student_id")
    name = request.form.get("name")
    branch = request.form.get("branch")
    section = request.form.get("section")
    photo = request.files.get("photo")

    photo_folder = "static/students"
    os.makedirs(photo_folder, exist_ok=True)

    photo_path = f"students/{student_id}.jpg"
    photo.save(os.path.join("static", photo_path))

    conn = get_db_connection()
    conn.execute("""
        INSERT INTO students (student_id, name, branch, section, photo)
        VALUES (?, ?, ?, ?, ?)
    """, (student_id, name, branch, section, photo_path))
    conn.commit()
    conn.close()

    return "<h3 style='text-align:center;'>✅ Student Added</h3><div style='text-align:center;'><a href='/faculty'>⬅ Back</a></div>"

# ================= CAMERA =================

@app.route("/camera_capture")
def camera_capture():
    cam = cv2.VideoCapture(0)

    if not cam.isOpened():
        return "❌ Camera not accessible"

    cv2.namedWindow("VIGGY Camera - Press S to Capture")

    while True:
        ret, frame = cam.read()
        if not ret:
            break

        cv2.imshow("VIGGY Camera - Press S to Capture", frame)
        key = cv2.waitKey(1)

        if key == ord('s'):
            timestamp = int(time.time())
            image_name = f"capture_{timestamp}.jpg"
            image_path = f"static/captures/{image_name}"

            os.makedirs("static/captures", exist_ok=True)
            cv2.imwrite(image_path, frame)

            conn = get_db_connection()
            conn.execute(
                "INSERT INTO captures (image, matched_student) VALUES (?, ?)",
                (f"captures/{image_name}", None)
            )
            conn.commit()
            conn.close()
            break

        if key == ord('q'):
            break

    cam.release()
    cv2.destroyAllWindows()

    return "<h3>📷 Capture Saved</h3><a href='/faculty'>Go to Faculty</a>"


@app.route("/match_capture", methods=["POST"])
def match_capture():
    capture_id = request.form.get("capture_id")
    student_id = request.form.get("student_id")

    conn = get_db_connection()
    conn.execute(
        "UPDATE captures SET matched_student = ? WHERE id = ?",
        (student_id, capture_id)
    )
    conn.commit()
    conn.close()

    return redirect("/faculty")

# ================= ADMIN =================

@app.route("/admin")
def admin():
    if session.get("role") != "admin":
        return redirect("/admin_login")

    conn = get_db_connection()

    averages = conn.execute("""
        SELECT
            AVG(bathroom) AS bathroom,
            AVG(cleanliness) AS cleanliness,
            AVG(teachers) AS teachers,
            AVG(subjects) AS subjects,
            AVG(infrastructure) AS infrastructure,
            AVG(security) AS security,
            AVG(overall) AS overall
        FROM feedback
    """).fetchone()

    permissions = conn.execute(
        "SELECT * FROM permissions ORDER BY date DESC"
    ).fetchall()

    captures = conn.execute(
        "SELECT * FROM captures ORDER BY id DESC"
    ).fetchall()

    conn.close()

    return render_template(
        "admin.html",
        averages=averages,
        permissions=permissions,
        captures=captures
    )

@app.route("/delete_permission/<int:pid>")
def delete_permission(pid):
    conn = get_db_connection()
    conn.execute("DELETE FROM permissions WHERE id = ?", (pid,))
    conn.commit()
    conn.close()
    return redirect("/admin")

# ================= MAP =================

@app.route("/map")
def map_page():
    return render_template("map.html")


@app.route("/map/<place>")
def show_map(place):
    map_image = f"maps/{place}.png"
    qr_folder = "static/qr"
    qr_path = f"{qr_folder}/{place}.png"

    os.makedirs(qr_folder, exist_ok=True)

    if not os.path.exists(qr_path):
        qr = qrcode.make(f"http://127.0.0.1:5000/map/{place}")
        qr.save(qr_path)

    return render_template(
        "show_map.html",
        place=place,
        map_image=map_image,
        qr_image=f"qr/{place}.png"
    )

# ================= CHATBOT =================

@app.route("/chat", methods=["GET", "POST"])
def chat():
    reply = ""
    if request.method == "POST":
        msg = request.form.get("message").lower()

        if "college" in msg or "name" in msg:
            reply = "VIGNAN INSTITUTE OF INFORMATION TECHNOLOGY."

        elif "library" in msg:
            reply = "The library is located in the main academic block."

        elif "feedback" in msg:
            reply = "You can give anonymous feedback using the Feedback option."

        elif "admin" in msg:
            reply = "Admin monitors permissions, analytics, and verification."

        elif "faculty" in msg:
            reply = "Faculty uploads permissions and verifies captured students."

        elif "map" in msg:
            reply = "Use the Campus Map to navigate inside the college."

        elif "viggy" in msg:
            reply = "VIGGY is a smart campus management system."

        else:
            reply = "Sorry, I can answer questions about college, map, feedback, admin, faculty, or VIGGY."

    return render_template("chat.html", reply=reply)

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/qr")
def qr_page():
    import qrcode
    import os

    # 🔴 CHANGE THIS URL AFTER DEPLOYMENT
    app_url = "https://viggy-smart-campus.onrender.com"

    qr_folder = "static/qr"
    qr_path = f"{qr_folder}/viggy_entry.png"

    # create qr folder if not exists
    if not os.path.exists(qr_folder):
        os.makedirs(qr_folder)

    # generate qr code
    qr = qrcode.make(app_url)
    qr.save(qr_path)

    return f"""
        <h2 style='text-align:center;'>📱 Scan to Open VIGGY</h2>
        <div style='text-align:center;'>
            <img src='/static/qr/viggy_entry.png' width='250'><br><br>
            <p>Scan this QR to open VIGGY on your phone</p>
            <p><b>{app_url}</b></p>
        </div>
    """

# ================= RUN =================

if __name__ == "__main__":
    create_tables()
    create_default_users()
    app.run(host="0.0.0.0", port=10000)
