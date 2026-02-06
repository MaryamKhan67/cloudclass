from flask import Flask, render_template, request, redirect, session, url_for, flash
import datetime
import os
import uuid

# AWS imports (safe even if you don't have credentials right now)
import boto3
from botocore.exceptions import NoCredentialsError, PartialCredentialsError, ClientError


# ----------------------------
# Config (change only if needed)
# ----------------------------
AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")

USERS_TABLE_NAME = os.getenv("USERS_TABLE_NAME", "Faculty-Student-Users")
COURSES_TABLE_NAME = os.getenv("COURSES_TABLE_NAME", "Courses")
ACTIVITIES_TABLE_NAME = os.getenv("ACTIVITIES_TABLE_NAME", "Activities")

# If USE_AWS=1 and credentials exist -> DynamoDB is used
# else -> local in-memory storage is used
USE_AWS = os.getenv("USE_AWS", "0") == "1"


# ----------------------------
# Local fallback storage
# ----------------------------
local_users_db = {}      # {email: {name, password, role}}
local_courses_db = {}    # {course_name: {faculty_email, description, created_at}}
local_activities_db = [] # list of dicts


# ----------------------------
# Storage Layer (Local OR DynamoDB)
# ----------------------------
class Storage:
    def __init__(self, use_aws: bool):
        self.use_aws = use_aws
        self.dynamodb = None
        self.users_table = None
        self.courses_table = None
        self.activities_table = None

        if self.use_aws:
            try:
                self.dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION)
                self.users_table = self.dynamodb.Table(USERS_TABLE_NAME)
                self.courses_table = self.dynamodb.Table(COURSES_TABLE_NAME)
                self.activities_table = self.dynamodb.Table(ACTIVITIES_TABLE_NAME)

                # Light touch: attempt a describe to validate access quickly
                _ = self.users_table.table_status  # triggers a call internally
            except (NoCredentialsError, PartialCredentialsError, ClientError, Exception) as e:
                # If AWS isn't ready, fall back safely to local
                print("[CloudClass] AWS not ready, falling back to local storage. Reason:", str(e))
                self.use_aws = False

    # ---------- USERS ----------
    def user_exists(self, email: str) -> bool:
        if not self.use_aws:
            return email in local_users_db

        try:
            resp = self.users_table.get_item(Key={"Email": email})
            return "Item" in resp
        except Exception:
            return False

    def put_user(self, email: str, name: str, password: str, role: str):
        if not self.use_aws:
            local_users_db[email] = {"name": name, "password": password, "role": role}
            return

        item = {
            "Email": email,
            "Name": name,
            "Password": password,
            "Role": role,
            "CreatedAt": datetime.datetime.utcnow().isoformat()
        }
        self.users_table.put_item(Item=item)

    def get_user(self, email: str):
        if not self.use_aws:
            return local_users_db.get(email)

        resp = self.users_table.get_item(Key={"Email": email})
        item = resp.get("Item")
        if not item:
            return None
        return {
            "name": item.get("Name"),
            "password": item.get("Password"),
            "role": item.get("Role")
        }

    # ---------- COURSES ----------
    def put_course(self, course_name: str, faculty_email: str, description: str):
        created_at = datetime.datetime.utcnow().isoformat()

        if not self.use_aws:
            local_courses_db[course_name] = {
                "faculty_email": faculty_email,
                "description": description,
                "created_at": created_at
            }
            return

        # Assumption: Courses table primary key is CourseName (String)
        # If your table uses a different PK name, change "CourseName" here.
        item = {
            "CourseName": course_name,
            "FacultyEmail": faculty_email,
            "Description": description,
            "CreatedAt": created_at
        }
        self.courses_table.put_item(Item=item)

    def get_course(self, course_name: str):
        if not self.use_aws:
            return local_courses_db.get(course_name)

        # Assumption: PK is CourseName
        resp = self.courses_table.get_item(Key={"CourseName": course_name})
        item = resp.get("Item")
        if not item:
            return None

        return {
            "faculty_email": item.get("FacultyEmail"),
            "description": item.get("Description"),
            "created_at": item.get("CreatedAt")
        }

    def list_all_courses(self):
        if not self.use_aws:
            return list(local_courses_db.keys())

        # We use scan for simplicity (fine for student demo sized data)
        resp = self.courses_table.scan()
        items = resp.get("Items", [])
        return [i.get("CourseName") for i in items if i.get("CourseName")]

    def list_faculty_courses(self, faculty_email: str):
        if not self.use_aws:
            return [c for c, d in local_courses_db.items() if d.get("faculty_email") == faculty_email]

        # Scan filter (simple + works without needing GSI)
        resp = self.courses_table.scan()
        items = resp.get("Items", [])
        return [i.get("CourseName") for i in items if i.get("FacultyEmail") == faculty_email]

    # ---------- ACTIVITIES ----------
    def add_activity(self, email: str, course_name: str, activity_type: str, extra: dict | None = None):
        ts = datetime.datetime.utcnow().isoformat()
        activity = {
            "ActivityId": str(uuid.uuid4()),
            "Email": email,
            "CourseName": course_name,
            "Type": activity_type,
            "Timestamp": ts
        }
        if extra:
            activity.update(extra)

        if not self.use_aws:
            local_activities_db.append(activity)
            return

        # Assumption: Activities table primary key is ActivityId (String)
        # If your Activities table is different, update Key schema accordingly.
        self.activities_table.put_item(Item=activity)

    def list_user_activities(self, email: str):
        if not self.use_aws:
            return [a for a in local_activities_db if a.get("Email") == email]

        # Scan filter for demo simplicity
        resp = self.activities_table.scan()
        items = resp.get("Items", [])
        return [i for i in items if i.get("Email") == email]

    def list_enrolled_courses(self, email: str):
        acts = self.list_user_activities(email)
        enrolled = [a.get("CourseName") for a in acts if a.get("Type") == "enrollment"]
        # unique keep order
        seen, out = set(), []
        for c in enrolled:
            if c and c not in seen:
                seen.add(c)
                out.append(c)
        return out

    def list_submissions(self):
        if not self.use_aws:
            return [a for a in local_activities_db if a.get("Type") == "project_submission"]

        resp = self.activities_table.scan()
        items = resp.get("Items", [])
        return [i for i in items if i.get("Type") == "project_submission"]


storage = Storage(use_aws=USE_AWS)

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "your_secret_key_here")


# ----------------------------
# Routes (same UI as your local app)
# ----------------------------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form["email"].strip()
        name = request.form["name"].strip()
        password = request.form["password"]
        role = request.form["role"]

        if storage.user_exists(email):
            flash("User already exists!", "danger")
            return redirect(url_for("register"))

        storage.put_user(email, name, password, role)
        flash("Registration successful! Please login.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip()
        password = request.form["password"]

        user = storage.get_user(email)
        if user and user.get("password") == password:
            session["user"] = email
            session["role"] = user.get("role")
            flash(f"Welcome, {user.get('name')}!", "success")
            return redirect(url_for("student_dashboard") if user.get("role") == "student" else url_for("faculty_dashboard"))

        flash("Invalid email or password", "danger")
        return redirect(url_for("login"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully!", "success")
    return redirect(url_for("index"))


@app.route("/student/dashboard")
def student_dashboard():
    if "user" not in session or session.get("role") != "student":
        return redirect(url_for("login"))

    email = session["user"]
    enrolled = storage.list_enrolled_courses(email)
    all_courses = storage.list_all_courses()
    return render_template("student_dashboard.html", enrolled=enrolled, all_courses=all_courses)


@app.route("/faculty/dashboard")
def faculty_dashboard():
    if "user" not in session or session.get("role") != "faculty":
        return redirect(url_for("login"))

    email = session["user"]
    courses = storage.list_faculty_courses(email)
    return render_template("faculty_dashboard.html", courses=courses)


@app.route("/upload_content", methods=["GET", "POST"])
def upload_content():
    if "user" not in session or session.get("role") != "faculty":
        return redirect(url_for("login"))

    if request.method == "POST":
        course_name = request.form["course_name"].strip()
        description = request.form["description"].strip()

        storage.put_course(course_name, session["user"], description)
        flash(f"Course '{course_name}' uploaded successfully!", "success")
        return redirect(url_for("faculty_dashboard"))

    return render_template("upload_content.html")


@app.route("/enroll/<course_name>")
def enroll(course_name):
    if "user" not in session or session.get("role") != "student":
        return redirect(url_for("login"))

    storage.add_activity(
        email=session["user"],
        course_name=course_name,
        activity_type="enrollment"
    )
    flash(f"Enrolled in {course_name} successfully!", "success")
    return redirect(url_for("student_dashboard"))


@app.route("/course/<course_name>")
def course_detail(course_name):
    course = storage.get_course(course_name)
    if not course:
        flash("Course not found!", "danger")
        return redirect(url_for("index"))
    return render_template("course_detail.html", course=course, course_name=course_name)


@app.route("/submit_project/<course_name>", methods=["GET", "POST"])
def submit_project(course_name):
    if "user" not in session or session.get("role") != "student":
        return redirect(url_for("login"))

    if request.method == "POST":
        project_name = request.form["project_name"].strip()
        storage.add_activity(
            email=session["user"],
            course_name=course_name,
            activity_type="project_submission",
            extra={"ProjectName": project_name}
        )
        flash(f"Project '{project_name}' submitted!", "success")
        return redirect(url_for("student_dashboard"))

    return render_template("submit_project.html", course_name=course_name)


@app.route("/quiz/<course_name>", methods=["GET", "POST"])
def quiz(course_name):
    if "user" not in session or session.get("role") != "student":
        return redirect(url_for("login"))

    if request.method == "POST":
        score = int(request.form["score"])
        storage.add_activity(
            email=session["user"],
            course_name=course_name,
            activity_type="quiz_attempt",
            extra={"Score": score}
        )
        flash(f"Quiz submitted! Score: {score}", "success")
        return redirect(url_for("student_dashboard"))

    return render_template("quiz.html", course_name=course_name)


@app.route("/evaluate", methods=["GET", "POST"])
def evaluate():
    if "user" not in session or session.get("role") != "faculty":
        return redirect(url_for("login"))

    if request.method == "POST":
        student_email = request.form["student_email"].strip()
        course_name = request.form["course_name"].strip()
        grade = request.form["grade"].strip()

        storage.add_activity(
            email=student_email,
            course_name=course_name,
            activity_type="grade",
            extra={"Grade": grade}
        )
        flash(f"Graded {student_email} with {grade}", "success")
        return redirect(url_for("faculty_dashboard"))

    submissions = storage.list_submissions()
    # normalize keys for template compatibility
    normalized = []
    for s in submissions:
        normalized.append({
            "email": s.get("Email"),
            "course_name": s.get("CourseName"),
            "project_name": s.get("ProjectName"),
            "timestamp": s.get("Timestamp"),
            "type": s.get("Type")
        })
    return render_template("evaluate.html", submissions=normalized)


@app.route("/notifications")
def notifications():
    if "user" not in session:
        return redirect(url_for("login"))

    acts = storage.list_user_activities(session["user"])

    # normalize keys so your existing notifications.html works
    normalized = []
    for a in acts:
        normalized.append({
            "email": a.get("Email"),
            "course_name": a.get("CourseName"),
            "type": a.get("Type"),
            "project_name": a.get("ProjectName"),
            "score": a.get("Score"),
            "grade": a.get("Grade"),
            "timestamp": a.get("Timestamp"),
        })
    return render_template("notifications.html", activities=normalized)


if __name__ == "__main__":
    # Run locally:
    # python app_aws.py
    app.run(debug=True, host="0.0.0.0", port=5000)
