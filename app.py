import os, secrets, string
from datetime import datetime, date
from functools import wraps
from urllib.parse import urlparse

from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-before-production")
database_url = os.environ.get("DATABASE_URL", "sqlite:///leave_management.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True} if database_url.startswith("postgresql") else {}
db = SQLAlchemy(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(80), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    register_number = db.Column(db.String(50), unique=True, nullable=True)
    department = db.Column(db.String(80), nullable=False)
    year = db.Column(db.String(20), nullable=True)
    section = db.Column(db.String(10), nullable=True)
    role = db.Column(db.String(20), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    assigned_faculty_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    assigned_faculty = db.relationship("User", remote_side=[id], foreign_keys=[assigned_faculty_id])

class LeaveRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    request_code = db.Column(db.String(40), unique=True, nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    faculty_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    request_type = db.Column(db.String(20), nullable=False)
    from_date = db.Column(db.Date, nullable=False)
    to_date = db.Column(db.Date, nullable=False)
    from_time = db.Column(db.String(10), nullable=True)
    to_time = db.Column(db.String(10), nullable=True)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default="Pending", nullable=False)
    faculty_remark = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    student = db.relationship("User", foreign_keys=[student_id], backref="requests")
    faculty = db.relationship("User", foreign_keys=[faculty_id])

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User", backref="notifications")

def notify(user_id, title, message):
    if user_id:
        db.session.add(Notification(user_id=user_id, title=title, message=message))

def current_user():
    uid = session.get("user_id")
    return db.session.get(User, uid) if uid else None

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect(url_for("login"))
            if user.role not in roles:
                flash("You are not authorized to view that page.", "error")
                return redirect(url_for("dashboard"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator

def make_code(prefix, department, number):
    branch = "".join(ch for ch in (department or "GEN").upper() if ch.isalnum())[:8] or "GEN"
    return f"{prefix}-{branch}-{number}"

@app.context_processor
def inject_globals():
    user = current_user()
    unread = Notification.query.filter_by(user_id=user.id, is_read=False).count() if user else 0
    return {"current_user": user, "unread_count": unread, "today": date.today().isoformat()}

@app.route("/")
def index():
    return redirect(url_for("dashboard") if current_user() else url_for("login"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        role = request.form.get("role", "student")
        if role not in ("student", "faculty"):
            flash("Please choose Student or Faculty registration.", "error")
            return redirect(url_for("register"))
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        department = request.form.get("department", "").strip()
        year = request.form.get("year", "").strip() if role == "student" else request.form.get("year", "").strip()
        section = request.form.get("section", "").strip().upper()
        register_number = request.form.get("register_number", "").strip().upper() if role == "student" else None
        password = request.form.get("password", "")
        faculty_choice = request.form.get("faculty_id") if role == "student" else None

        if not all([name, email, phone, department, password]):
            flash("Please complete all required fields.", "error")
            return redirect(url_for("register"))
        if role == "student" and not all([register_number, year, section]):
            flash("Student register number, year and section are required.", "error")
            return redirect(url_for("register"))
        if role == "faculty" and not all([year, section]):
            flash("Faculty year and section are required so students can be assigned correctly.", "error")
            return redirect(url_for("register"))
        if User.query.filter_by(email=email).first():
            flash("This email is already registered.", "error")
            return redirect(url_for("register"))
        if register_number and User.query.filter_by(register_number=register_number).first():
            flash("This register number is already in use.", "error")
            return redirect(url_for("register"))

        branch = "".join(ch for ch in department.upper() if ch.isalnum())[:8] or "GEN"
        if role == "student":
            public_id = f"STU-{branch}-{register_number}"
            if User.query.filter_by(public_id=public_id).first():
                flash("A student account with this ID already exists.", "error")
                return redirect(url_for("register"))
            faculty = db.session.get(User, int(faculty_choice)) if faculty_choice else None
            if not faculty or faculty.role != "faculty" or faculty.department.lower() != department.lower() or faculty.year != year or faculty.section != section:
                flash("Choose a faculty member matching your department, year and section.", "error")
                return redirect(url_for("register"))
        else:
            sequence = User.query.filter_by(role="faculty", department=department).count() + 1
            public_id = make_code("FACU", department, str(sequence).zfill(3))
            while User.query.filter_by(public_id=public_id).first():
                sequence += 1
                public_id = make_code("FACU", department, str(sequence).zfill(3))
            faculty = None

        user = User(public_id=public_id, name=name, email=email, phone=phone,
                    register_number=register_number, department=department, year=year,
                    section=section, role=role, password_hash=generate_password_hash(password),
                    assigned_faculty=faculty)
        db.session.add(user)
        db.session.flush()
        if role == "student":
            notify(faculty.id, "New student assigned", f"{name} ({public_id}) registered under your faculty account.")
        db.session.commit()
        flash(f"Registration successful. Your ID is {public_id}. Please log in.", "success")
        return redirect(url_for("login"))

    faculty = User.query.filter_by(role="faculty").order_by(User.department, User.year, User.section, User.name).all()
    return render_template("register.html", faculty_members=faculty)

@app.route("/api/faculty")
def faculty_options():
    dept = request.args.get("department", "")
    year = request.args.get("year", "")
    section = request.args.get("section", "").upper()
    faculty = User.query.filter_by(role="faculty", department=dept, year=year, section=section).order_by(User.name).all()
    return jsonify([{"id": f.id, "name": f.name, "public_id": f.public_id} for f in faculty])

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password_hash, password):
            session.clear()
            session["user_id"] = user.id
            flash(f"Welcome back, {user.name.split()[0]}!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid email or password.", "error")
    return render_template("login.html")

@app.route("/forgot-password", methods=["POST"])
def forgot_password():
    email = request.form.get("email", "").strip().lower()
    user = User.query.filter_by(email=email).first()
    if not user:
        return jsonify({"ok": False, "message": "No account found with this email."}), 404
    otp = "".join(secrets.choice(string.digits) for _ in range(6))
    session["reset_user_id"] = user.id
    session["reset_otp"] = otp
    session["reset_expires"] = int(datetime.utcnow().timestamp()) + 300
    # Demo mini-project: show OTP on screen. Replace with email/SMS delivery for real deployment.
    return jsonify({"ok": True, "otp": otp, "message": "Demo OTP generated. It is valid for 5 minutes."})

@app.route("/reset-password", methods=["POST"])
def reset_password():
    user_id = session.get("reset_user_id")
    otp = request.form.get("otp", "")
    password = request.form.get("new_password", "")
    if not user_id or not session.get("reset_otp") or int(datetime.utcnow().timestamp()) > session.get("reset_expires", 0):
        return jsonify({"ok": False, "message": "OTP expired. Please request a new one."}), 400
    if otp != session.get("reset_otp"):
        return jsonify({"ok": False, "message": "Incorrect OTP."}), 400
    if len(password) < 6:
        return jsonify({"ok": False, "message": "Password must contain at least 6 characters."}), 400
    user = db.session.get(User, user_id)
    user.password_hash = generate_password_hash(password)
    db.session.commit()
    for key in ("reset_user_id", "reset_otp", "reset_expires"):
        session.pop(key, None)
    return jsonify({"ok": True, "message": "Password updated. You can now log in."})

@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    if user.role == "student":
        return redirect(url_for("student_dashboard"))
    if user.role == "faculty":
        return redirect(url_for("faculty_dashboard"))
    return redirect(url_for("admin_dashboard"))

@app.route("/student")
@role_required("student")
def student_dashboard():
    user = current_user()
    requests_list = LeaveRequest.query.filter_by(student_id=user.id).order_by(LeaveRequest.created_at.desc()).all()
    return render_template("student_dashboard.html", requests_list=requests_list)

@app.route("/faculty")
@role_required("faculty")
def faculty_dashboard():
    user = current_user()
    requests_list = LeaveRequest.query.filter_by(faculty_id=user.id).order_by(LeaveRequest.created_at.desc()).all()
    students = User.query.filter_by(role="student", assigned_faculty_id=user.id).order_by(User.name).all()
    return render_template("faculty_dashboard.html", requests_list=requests_list, students=students)

@app.route("/admin")
@role_required("admin")
def admin_dashboard():
    users = User.query.filter(User.role.in_(["student", "faculty"])).order_by(User.role, User.name).all()
    requests_list = LeaveRequest.query.order_by(LeaveRequest.created_at.desc()).all()
    stats = {
        "students": User.query.filter_by(role="student").count(),
        "faculty": User.query.filter_by(role="faculty").count(),
        "requests": LeaveRequest.query.count(),
        "pending": LeaveRequest.query.filter_by(status="Pending").count()
    }
    return render_template("admin_dashboard.html", users=users, requests_list=requests_list, stats=stats)

@app.route("/apply/<kind>", methods=["GET", "POST"])
@role_required("student")
def apply_request(kind):
    if kind not in ("leave", "permission"):
        return redirect(url_for("student_dashboard"))
    user = current_user()
    if not user.assigned_faculty_id:
        flash("No faculty is assigned to your account. Please contact the admin.", "error")
        return redirect(url_for("student_dashboard"))
    if request.method == "POST":
        try:
            start = date.fromisoformat(request.form["from_date"])
            end = date.fromisoformat(request.form["to_date"])
        except (ValueError, KeyError):
            flash("Please enter valid dates.", "error")
            return redirect(request.url)
        reason = request.form.get("reason", "").strip()
        if end < start or start < date.today() or not reason:
            flash("Check the dates and enter a reason. Dates cannot be in the past.", "error")
            return redirect(request.url)
        if kind == "permission":
            from_time = request.form.get("from_time", "")
            to_time = request.form.get("to_time", "")
            if not from_time or not to_time:
                flash("Please enter both permission times.", "error")
                return redirect(request.url)
        else:
            from_time = to_time = None
        req = LeaveRequest(
            request_code=f"REQ-{datetime.utcnow().strftime('%y%m%d')}-{secrets.token_hex(3).upper()}",
            student_id=user.id, faculty_id=user.assigned_faculty_id,
            request_type=kind.title(), from_date=start, to_date=end,
            from_time=from_time, to_time=to_time, reason=reason
        )
        db.session.add(req)
        db.session.flush()
        notify(user.assigned_faculty_id, f"New {kind} request", f"{user.name} submitted {req.request_code}. Please review it.")
        db.session.commit()
        flash(f"{kind.title()} request submitted to {user.assigned_faculty.name}.", "success")
        return redirect(url_for("student_dashboard"))
    return render_template("apply.html", kind=kind.title())

@app.route("/review/<int:request_id>", methods=["POST"])
@role_required("faculty")
def review_request(request_id):
    req = db.session.get(LeaveRequest, request_id)
    user = current_user()
    if not req or req.faculty_id != user.id:
        flash("Request not found.", "error")
        return redirect(url_for("faculty_dashboard"))
    if req.status != "Pending":
        flash("This request has already been reviewed.", "error")
        return redirect(url_for("faculty_dashboard"))
    status = request.form.get("status")
    if status not in ("Approved", "Rejected"):
        flash("Invalid action.", "error")
        return redirect(url_for("faculty_dashboard"))
    req.status = status
    req.faculty_remark = request.form.get("remark", "").strip()
    req.reviewed_at = datetime.utcnow()
    notify(req.student_id, f"Request {status.lower()}", f"Your {req.request_type.lower()} request {req.request_code} was {status.lower()} by {user.name}.")
    db.session.commit()
    flash(f"Request {status.lower()} successfully.", "success")
    return redirect(url_for("faculty_dashboard"))

@app.route("/notifications")
@login_required
def notifications():
    user = current_user()
    items = Notification.query.filter_by(user_id=user.id).order_by(Notification.created_at.desc()).all()
    for item in items:
        item.is_read = True
    db.session.commit()
    return render_template("notifications.html", items=items)

@app.route("/profile")
@login_required
def profile():
    return render_template("profile.html", user=current_user())

@app.route("/admin/delete-user/<int:user_id>", methods=["POST"])
@role_required("admin")
def delete_user(user_id):
    user = db.session.get(User, user_id)
    if not user or user.role == "admin":
        flash("That account cannot be deleted.", "error")
        return redirect(url_for("admin_dashboard"))
    # Keep request history for admin audit; remove notifications and detach assigned students.
    if user.role == "faculty":
        for student in User.query.filter_by(assigned_faculty_id=user.id).all():
            student.assigned_faculty_id = None
        for req in LeaveRequest.query.filter_by(faculty_id=user.id).all():
            req.faculty_id = None
    db.session.query(Notification).filter_by(user_id=user.id).delete()
    if user.role == "student":
        db.session.query(LeaveRequest).filter_by(student_id=user.id).delete()
    db.session.delete(user)
    db.session.commit()
    flash("Account deleted.", "success")
    return redirect(url_for("admin_dashboard"))

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))

def initialize():
    with app.app_context():
        db.create_all()
        admin_email = os.environ.get("ADMIN_EMAIL", "admin@college.com").lower()
        admin_password = os.environ.get("ADMIN_PASSWORD", "Admin@123")
        admin = User.query.filter_by(email=admin_email).first()
        if not admin:
            db.session.add(User(
                public_id="ADMIN-001", name="System Administrator", email=admin_email,
                phone="0000000000", department="Administration", role="admin",
                password_hash=generate_password_hash(admin_password)
            ))
            db.session.commit()

initialize()

if __name__ == "__main__":
    app.run(debug=True)
