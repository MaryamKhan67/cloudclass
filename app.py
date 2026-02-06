from flask import Flask, render_template, request, redirect, session, url_for, flash
import uuid
import datetime
import os

# Optional: uncomment when AWS credentials are available
# import boto3
# from boto3.dynamodb.conditions import Key

app = Flask(__name__)
app.secret_key = "your_secret_key_here"

# ----------------------------
# Simulated local database (temporary)
# ----------------------------
users_db = {}      # {email: {name, password, role}}
courses_db = {}    # {course_name: {faculty_email, description, created_at}}
activities_db = [] # list of dicts {email, course_name, type, info, timestamp}

# ----------------------------
# AWS DynamoDB setup (when credentials are available)
# ----------------------------
"""
dynamodb = boto3.resource('dynamodb', region_name='ap-south-1')
users_table = dynamodb.Table('Faculty-Student-Users')
courses_table = dynamodb.Table('Courses')
activities_table = dynamodb.Table('Activities')
"""

# ----------------------------
# Routes
# ----------------------------
@app.route('/')
def index():
    return render_template('index.html')

# --------- Register ----------
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form['email']
        name = request.form['name']
        password = request.form['password']
        role = request.form['role']

        if email in users_db:
            flash("User already exists!", "danger")
            return redirect(url_for('register'))

        users_db[email] = {
            "name": name,
            "password": password,
            "role": role
        }

        # AWS: users_table.put_item(Item={...})

        flash("Registration successful! Please login.", "success")
        return redirect(url_for('login'))
    return render_template('register.html')

# --------- Login ----------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        user = users_db.get(email)
        # AWS: user = users_table.get_item(Key={"Email": email}).get('Item')

        if user and user['password'] == password:
            session['user'] = email
            session['role'] = user['role']
            flash(f"Welcome, {user['name']}!", "success")
            if user['role'] == "student":
                return redirect(url_for('student_dashboard'))
            else:
                return redirect(url_for('faculty_dashboard'))
        else:
            flash("Invalid email or password", "danger")
            return redirect(url_for('login'))
    return render_template('login.html')

# --------- Logout ----------
@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out successfully!", "success")
    return redirect(url_for('index'))

# --------- Student Dashboard ----------
@app.route('/student/dashboard')
def student_dashboard():
    if 'user' not in session or session['role'] != 'student':
        return redirect(url_for('login'))

    email = session['user']
    enrolled_courses = [a['course_name'] for a in activities_db if a['type']=="enrollment" and a['email']==email]
    all_courses = list(courses_db.keys())
    return render_template('student_dashboard.html', enrolled=enrolled_courses, all_courses=all_courses)

# --------- Faculty Dashboard ----------
@app.route('/faculty/dashboard')
def faculty_dashboard():
    if 'user' not in session or session['role'] != 'faculty':
        return redirect(url_for('login'))

    email = session['user']
    faculty_courses = [cname for cname,cdata in courses_db.items() if cdata['faculty_email']==email]
    return render_template('faculty_dashboard.html', courses=faculty_courses)

# --------- Upload Content ----------
@app.route('/upload_content', methods=['GET','POST'])
def upload_content():
    if 'user' not in session or session['role'] != 'faculty':
        return redirect(url_for('login'))
    if request.method=='POST':
        course_name = request.form['course_name']
        description = request.form['description']
        courses_db[course_name] = {
            "faculty_email": session['user'],
            "description": description,
            "created_at": str(datetime.datetime.now())
        }
        flash(f"Course '{course_name}' uploaded successfully!", "success")
        return redirect(url_for('faculty_dashboard'))
    return render_template('upload_content.html')

# --------- Enroll Course ----------
@app.route('/enroll/<course_name>')
def enroll(course_name):
    if 'user' not in session or session['role'] != 'student':
        return redirect(url_for('login'))

    activities_db.append({
        "email": session['user'],
        "course_name": course_name,
        "type": "enrollment",
        "timestamp": str(datetime.datetime.now())
    })
    flash(f"Enrolled in {course_name} successfully!", "success")
    return redirect(url_for('student_dashboard'))

# --------- Course Detail ----------
@app.route('/course/<course_name>')
def course_detail(course_name):
    course = courses_db.get(course_name)
    if not course:
        flash("Course not found!", "danger")
        return redirect(url_for('index'))
    return render_template('course_detail.html', course=course, course_name=course_name)

# --------- Submit Project ----------
@app.route('/submit_project/<course_name>', methods=['GET','POST'])
def submit_project(course_name):
    if 'user' not in session or session['role'] != 'student':
        return redirect(url_for('login'))

    if request.method=='POST':
        project_name = request.form['project_name']
        activities_db.append({
            "email": session['user'],
            "course_name": course_name,
            "type": "project_submission",
            "project_name": project_name,
            "timestamp": str(datetime.datetime.now())
        })
        flash(f"Project '{project_name}' submitted!", "success")
        return redirect(url_for('student_dashboard'))
    return render_template('submit_project.html', course_name=course_name)

# --------- Quiz ----------
@app.route('/quiz/<course_name>', methods=['GET','POST'])
def quiz(course_name):
    if 'user' not in session or session['role'] != 'student':
        return redirect(url_for('login'))

    if request.method=='POST':
        score = int(request.form['score'])
        activities_db.append({
            "email": session['user'],
            "course_name": course_name,
            "type": "quiz_attempt",
            "score": score,
            "timestamp": str(datetime.datetime.now())
        })
        flash(f"Quiz submitted! Score: {score}", "success")
        return redirect(url_for('student_dashboard'))
    return render_template('quiz.html', course_name=course_name)

# --------- Evaluate Projects ----------
@app.route('/evaluate', methods=['GET','POST'])
def evaluate():
    if 'user' not in session or session['role'] != 'faculty':
        return redirect(url_for('login'))

    if request.method=='POST':
        student_email = request.form['student_email']
        course_name = request.form['course_name']
        grade = request.form['grade']
        activities_db.append({
            "email": student_email,
            "course_name": course_name,
            "type": "grade",
            "grade": grade,
            "timestamp": str(datetime.datetime.now())
        })
        flash(f"Graded {student_email} with {grade}", "success")
        return redirect(url_for('faculty_dashboard'))

    submissions = [a for a in activities_db if a['type']=="project_submission"]
    return render_template('evaluate.html', submissions=submissions)

# --------- Notifications ----------
@app.route('/notifications')
def notifications():
    if 'user' not in session:
        return redirect(url_for('login'))
    user_email = session['user']
    user_activities = [a for a in activities_db if a['email']==user_email]
    return render_template('notifications.html', activities=user_activities)

# ----------------------------
# Run Flask
# ----------------------------
if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
