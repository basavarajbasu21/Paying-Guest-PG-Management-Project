from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    session,
    jsonify,
    send_file,
)
from flask_wtf import FlaskForm
from werkzeug.middleware.proxy_fix import ProxyFix

from flask_sqlalchemy import SQLAlchemy
from flask_mail import Mail, Message
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import LoginManager, login_required
from config import Config
from models import (
    db,
    PGList,
    PGRooms,
    Residents,
    Payments,
    Announcements,
    Complaints,
    MealMenu,
    OwnerFinancials,
    Beds,
    PastResidents,
    PastPayments,
    ExpenseCategory,
    Expenses,
    Notification,
    NotificationSettings,
    OwnerComplaint,
    OwnerComplaintMessage,
    OwnerComplaintAttachment,
    CEOLoginForm,
    StaffUser,
    CompanyTransaction,
    StaffActivityLog,
    StaffRequest,
    PlanningTask,
)
from forms import (
    PGForm,
    RoomForm,
    DeleteRoomForm,
    LoginForm,
    ResidentForm,
    ForgotPasswordForm,
    ResetPasswordForm,
    MenuForm,
)
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from io import BytesIO
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch
from reportlab.lib import colors
import os
import json
import logging
from datetime import datetime, date, timedelta
from dateutil import parser
from dateutil.relativedelta import relativedelta
from sqlalchemy.sql import func
from sqlalchemy import case, or_, literal_column
from flask import jsonify, make_response
from dateutil import parser
from calendar import month_name
from dateutil.parser import parse as date_parser
from dateutil.relativedelta import relativedelta
from itsdangerous import URLSafeTimedSerializer
from io import StringIO
import csv
import pandas as pd
from collections import defaultdict
from flask_wtf.csrf import CSRFProtect, generate_csrf
from dateutil import parser as dateutil_parser
from twilio.rest import Client
from helpdesk.routes import helpdesk_bp
from extensions import csrf
from flask_wtf import CSRFProtect

from flask_login import LoginManager
from company_side.ceo.routes import ceo_bp
from company_side.manager.routes import manager_bp
from company_side.employee.routes import employee_bp
from landingpage.routes import landingpage_bp

import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders

login_manager = LoginManager()

app = Flask(__name__)
app.config["SECRET_KEY"] = "supersecret123"

csrf = CSRFProtect(app)
csrf.exempt(employee_bp)
app.register_blueprint(helpdesk_bp)
app.register_blueprint(ceo_bp)
app.register_blueprint(manager_bp)
app.register_blueprint(employee_bp)
app.register_blueprint(landingpage_bp)

# safety defaults
app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")

app.config.from_object(Config)
db.init_app(app)
mail = Mail(app)
login_manager.init_app(app)

login_manager.login_view = "login"


@app.template_filter("nl2br")
def nl2br_filter(value):
    if not value:
        return ""
    return value.replace("\n", "<br>")


@login_manager.user_loader
def load_user(user_id):
    """
    This function is required by Flask-Login to load the user from the database.
    It takes the user_id from the session and returns the user object.
    """
    return PGList.query.get(int(user_id))


logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

if not hasattr(app, "_routes_initialized"):
    with app.app_context():
        try:
            db.create_all()
            logger.info("Database tables created successfully.")
        except Exception as e:
            logger.error(f"Failed to create database tables: {str(e)}")
    app._routes_initialized = True


@app.context_processor
def inject_csrf_token():
    return dict(csrf_token=generate_csrf)


def generate_reset_token(email):
    serializer = URLSafeTimedSerializer(app.config["SECRET_KEY"])
    return serializer.dumps(email, salt="password-reset-salt")


def verify_reset_token(token, expiration=3600):
    serializer = URLSafeTimedSerializer(app.config["SECRET_KEY"])
    try:
        data = serializer.loads(token, salt="password-reset-salt", max_age=expiration)
        return data  # now returns 'owner_mobile||manager_email'
    except Exception as e:
        print(f"Token verification failed: {e}")
        return None


def save_expense_file(file, pg_name):
    """Wrapper around save_file for expense receipts."""
    try:
        if file and hasattr(file, "filename") and file.filename:
            safe_pg = secure_filename(pg_name.replace(" ", "_"))
            folder = os.path.join(app.config["UPLOAD_FOLDER"], safe_pg, "expenses")
            os.makedirs(folder, exist_ok=True)

            filename = datetime.now().strftime("%Y%m%d_%H%M%S_") + secure_filename(
                file.filename
            )
            file_path = os.path.join(folder, filename)
            file.save(file_path)

            # Return relative path so it works with url_for('static', filename=...)
            return os.path.relpath(
                file_path, start=os.path.join(app.root_path, "static")
            ).replace("\\", "/")
        return None
    except Exception as e:
        logger.error(f"Error saving expense file: {str(e)}")
        return None


def save_pg_file(file, pg_name, owner_mobile, folder_type):
    try:
        if file and hasattr(file, "filename") and file.filename:
            base_folder = os.path.join(
                app.root_path,
                "static",
                "uploads",
                secure_filename(pg_name.replace(" ", "_")),
                folder_type,
            )
            os.makedirs(base_folder, exist_ok=True)

            filename = secure_filename(file.filename)
            file_path = os.path.join(base_folder, filename)
            file.save(file_path)

            return os.path.relpath(
                file_path, start=os.path.join(app.root_path, "static")
            ).replace("\\", "/")
        return None
    except Exception as e:
        app.logger.error(f"File save error: {str(e)}")
        return None


@app.route("/favicon.ico")
def favicon():
    try:
        return send_file(
            os.path.join(app.root_path, "static", "favicon.ico"),
            mimetype="image/x-icon",
        )
    except Exception as e:
        logger.error(f"Favicon error: {str(e)}")
        return "Not found", 404


# Add this to your Flask application
@app.template_filter("format_currency")
def format_currency(value):
    try:
        value = float(value)
        return "₹{:.2f}".format(value)
    except (ValueError, TypeError):
        return "₹0.00"


def get_monthly_status(resident):
    payments = (
        Payments.query.filter_by(resident_id=resident.resident_id, payment_type="Rent")
        .order_by(Payments.payment_for_month)
        .all()
    )
    join_date = (
        parser.parse(str(resident.date_of_join)).date()
        if resident.date_of_join
        else date.today()
    )
    current_date = date.today()
    months = []
    current = join_date.replace(day=1)
    while current <= current_date:
        months.append(current)
        current += relativedelta(months=1)
    monthly_status = {}
    for month in months:
        month_key = f"{month.year}-{month.month}"
        month_payments = [p for p in payments if p.payment_for_month == month]
        total_paid = sum(float(p.amount) for p in month_payments)
        status = "Paid" if month_payments else "Not Paid"
        payment_date = month_payments[0].payment_date if month_payments else None
        payment_method = month_payments[0].payment_method if month_payments else None
        monthly_status[month_key] = {
            "month_name": month_name[month.month],
            "year": month.year,
            "status": status,
            "total_paid": total_paid,
            "payments": month_payments,
            "payment_date": payment_date,
            "payment_method": payment_method,
        }
    return monthly_status


def get_full_invoice(resident):
    payments = (
        Payments.query.filter_by(resident_id=resident.resident_id, payment_type="Rent")
        .order_by(Payments.payment_date)
        .all()
    )
    total_paid = sum(float(p.amount) for p in payments) + (
        resident.security_paid or 0.0
    )
    join_date = (
        parser.parse(str(resident.date_of_join)).date()
        if resident.date_of_join
        else date.today()
    )
    full_invoice = {
        "join_date": join_date,
        "end_date": date.today(),
        "total_paid": total_paid,
        "security_paid": resident.security_paid or 0.0,
        "payments": payments,
    }
    return full_invoice


def generate_monthly_invoice_pdf(pg, resident, month_key, monthly_status):
    invoice = monthly_status[month_key]
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter
    c.setFillColor(colors.darkblue)
    c.setFont("Helvetica-Bold", 20)
    c.drawCentredString(width / 2, height - 0.8 * inch, f"{pg.pg_name} Invoice")
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 12)
    c.drawString(1 * inch, height - 1.1 * inch, f"PG Address: {pg.address}")
    c.drawString(1 * inch, height - 1.3 * inch, f"Manager: {pg.manager_name}")
    c.drawString(1 * inch, height - 1.5 * inch, f"Manager Contact: {pg.manager_mobile}")
    c.line(1 * inch, height - 1.7 * inch, width - 1 * inch, height - 1.7 * inch)
    y = height - 2.0 * inch
    c.setFont("Helvetica-Bold", 14)
    c.drawString(1 * inch, y, "Resident Details")
    c.setFont("Helvetica", 12)
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Name: {resident.name}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Contact Number: {resident.contact_no or '-'}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Email: {resident.email or '-'}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Gender: {resident.gender or '-'}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Date of Join: {resident.date_of_join or '-'}")
    bed = resident.bed
    room = bed.room if bed else None
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Room Number: {room.room_no if room else '-'}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Sharing Type: {room.sharing_type if room else '-'}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Bed Number: {bed.bed_number if bed else '-'}")
    y -= 0.2 * inch
    c.drawString(
        1 * inch, y, f"Accommodation Type: {resident.accommodation_type or '-'}"
    )
    y -= 0.3 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.3 * inch
    c.setFont("Helvetica-Bold", 14)
    c.drawString(
        1 * inch, y, f"Monthly Invoice: {invoice['month_name']} {invoice['year']}"
    )
    y -= 0.3 * inch
    c.setFont("Helvetica", 12)
    c.drawString(1 * inch, y, f"Payment Date: {invoice['payment_date']}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Payment Method: {invoice['payment_method']}")
    y -= 0.3 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.2 * inch
    c.drawString(1 * inch, y, "Description")
    c.drawString(3.5 * inch, y, "Amount (₹)")
    y -= 0.2 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Rent for {invoice['month_name']} {invoice['year']}")
    c.drawString(3.5 * inch, y, f"{float(invoice['total_paid']):.2f}")
    if resident.security_paid:
        y -= 0.2 * inch
        c.drawString(1 * inch, y, "Security Deposit")
        c.drawString(3.5 * inch, y, f"{float(resident.security_paid):.2f}")
    y -= 0.2 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.2 * inch
    total = float(invoice["total_paid"]) + (resident.security_paid or 0.0)
    c.drawString(1 * inch, y, "Total Paid")
    c.drawString(3.5 * inch, y, f"₹{total:.2f}")
    y -= 0.3 * inch
    c.setFont("Helvetica-Oblique", 10)
    c.drawString(
        1 * inch,
        y,
        f"Note: Only Advance Paid (₹{resident.advance_paid or 0:.2f}) is refundable upon leaving the PG.",
    )
    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer


def generate_full_invoice_pdf(pg, resident, full_invoice):
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter
    c.setFillColor(colors.darkblue)
    c.setFont("Helvetica-Bold", 20)
    c.drawCentredString(width / 2, height - 0.8 * inch, f"{pg.pg_name} Invoice")
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 12)
    c.drawString(1 * inch, height - 1.1 * inch, f"PG Address: {pg.address}")
    c.drawString(1 * inch, height - 1.3 * inch, f"Manager: {pg.manager_name}")
    c.drawString(1 * inch, height - 1.5 * inch, f"Manager Contact: {pg.manager_mobile}")
    c.line(1 * inch, height - 1.7 * inch, width - 1 * inch, height - 1.7 * inch)
    y = height - 2.0 * inch
    c.setFont("Helvetica-Bold", 14)
    c.drawString(1 * inch, y, "Resident Details")
    c.setFont("Helvetica", 12)
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Name: {resident.name}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Contact Number: {resident.contact_no or '-'}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Email: {resident.email or '-'}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Gender: {resident.gender or '-'}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Date of Join: {resident.date_of_join or '-'}")
    bed = resident.bed
    room = bed.room if bed else None
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Room Number: {room.room_no if room else '-'}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Sharing Type: {room.sharing_type if room else '-'}")
    y -= 0.2 * inch
    c.drawString(1 * inch, y, f"Bed Number: {bed.bed_number if bed else '-'}")
    y -= 0.2 * inch
    c.drawString(
        1 * inch, y, f"Accommodation Type: {resident.accommodation_type or '-'}"
    )
    y -= 0.3 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.3 * inch
    c.setFont("Helvetica-Bold", 14)
    c.drawString(
        1 * inch,
        y,
        f"Full Invoice: {full_invoice['join_date'].strftime('%Y-%m-%d')} to {full_invoice['end_date'].strftime('%Y-%m-%d')}",
    )
    y -= 0.3 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.2 * inch
    c.drawString(1 * inch, y, "Date")
    c.drawString(2.5 * inch, y, "Method")
    c.drawString(4.0 * inch, y, "Amount (₹)")
    y -= 0.2 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.2 * inch
    for payment in full_invoice["payments"]:
        payment_date = parser.parse(str(payment.payment_date)).date()
        c.drawString(1 * inch, y, payment_date.strftime("%Y-%m-%d"))
        c.drawString(2.5 * inch, y, payment.payment_method or payment.payment_type)
        c.drawString(4.0 * inch, y, f"{float(payment.amount):.2f}")
        y -= 0.2 * inch
        if y < 1 * inch:
            c.showPage()
            y = height - 1 * inch
            c.setFont("Helvetica", 12)
    if resident.security_paid:
        y -= 0.2 * inch
        c.drawString(1 * inch, y, "-")
        c.drawString(2.5 * inch, y, "Security Deposit")
        c.drawString(4.0 * inch, y, f"{float(resident.security_paid):.2f}")
    y -= 0.1 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.2 * inch
    c.drawString(1 * inch, y, "Total Paid")
    c.drawString(4.0 * inch, y, f"₹{full_invoice['total_paid']:.2f}")
    y -= 0.3 * inch
    c.setFont("Helvetica-Oblique", 10)
    c.drawString(
        1 * inch,
        y,
        f"Note: Only Advance Paid (₹{resident.advance_paid or 0:.2f}) is refundable upon leaving the PG.",
    )
    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer


def weekday_name_to_index(name):
    """Monday=0 ... Sunday=6"""
    mapping = {
        "Monday": 0,
        "Tuesday": 1,
        "Wednesday": 2,
        "Thursday": 3,
        "Friday": 4,
        "Saturday": 5,
        "Sunday": 6,
    }
    return mapping.get(name)


def expand_regular_menus_to_dates(regular_menus, start_date=None, days=30):
    """
    regular_menus: list of MealMenu objects that have .day set (weekday name)
    Returns list of dicts with date + merged menu fields for each matching date
    """
    start = start_date or date.today()
    end = start + timedelta(days=days - 1)
    # build a mapping of weekday (0-6) -> list of menu objects for that weekday
    wk_map = {}
    for m in regular_menus:
        if not m.day:
            continue
        idx = weekday_name_to_index(m.day)
        if idx is None:
            continue
        wk_map.setdefault(idx, []).append(m)

    results = []
    # loop each date in range and attach menus for that weekday
    current = start
    while current <= end:
        w = current.weekday()  # 0..6
        if w in wk_map:
            for m in wk_map[w]:
                results.append(
                    {
                        "date": current,
                        "menu_id": m.menu_id,
                        "meal_type": m.meal_type,
                        "breakfast_veg": m.breakfast_veg,
                        "breakfast_nonveg": m.breakfast_nonveg,
                        "lunch_veg": m.lunch_veg,
                        "lunch_nonveg": m.lunch_nonveg,
                        "dinner_veg": m.dinner_veg,
                        "dinner_nonveg": m.dinner_nonveg,
                        "sweets": m.sweets,
                        "source_type": "regular",
                        "source_day": m.day,
                    }
                )
        current += timedelta(days=1)
    return results


def get_upcoming_menus_for_pg(pg_id, days=30):
    """
    Combine special menus (specific_date) and expanded regular menus into a
    single list sorted by date for the next `days` days.
    """
    # fetch special menus in date range
    today = date.today()
    end = today + timedelta(days=days - 1)

    special = (
        MealMenu.query.filter(
            MealMenu.pg_id == pg_id,
            MealMenu.menu_type == "special",
            MealMenu.specific_date >= today,
            MealMenu.specific_date <= end,
        )
        .order_by(MealMenu.specific_date)
        .all()
    )

    # fetch all regular menus for this pg
    regular = MealMenu.query.filter(
        MealMenu.pg_id == pg_id, MealMenu.menu_type == "regular"
    ).all()

    expanded_regular = expand_regular_menus_to_dates(
        regular, start_date=today, days=days
    )

    # transform special into same dict shape
    special_list = []
    for s in special:
        special_list.append(
            {
                "date": s.specific_date,
                "menu_id": s.menu_id,
                "meal_type": s.meal_type,
                "breakfast_veg": s.breakfast_veg,
                "breakfast_nonveg": s.breakfast_nonveg,
                "lunch_veg": s.lunch_veg,
                "lunch_nonveg": s.lunch_nonveg,
                "dinner_veg": s.dinner_veg,
                "dinner_nonveg": s.dinner_nonveg,
                "sweets": s.sweets,
                "source_type": "special",
                "occasion": s.occasion,
            }
        )

    combined = expanded_regular + special_list
    combined.sort(key=lambda x: x["date"])
    return combined


# Add these custom filters to your app.py
@app.template_filter("month_equal")
def month_equal_filter(date_obj, month):
    return date_obj.month == month


@app.template_filter("year_equal")
def year_equal_filter(date_obj, year):
    return date_obj.year == year


@app.template_filter("date")
def date_filter(date_str):
    # Convert string to date object if needed
    if isinstance(date_str, str):
        return datetime.strptime(date_str, "%Y-%m-%d").date()
    return date_str


@app.route("/login", methods=["GET", "POST"])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        try:
            pg = PGList.query.filter_by(owner_mobile=form.owner_mobile.data).first()
            if pg and check_password_hash(pg.password, form.password.data):
                session["owner_mobile"] = pg.owner_mobile
                logger.info(f"User logged in: {pg.owner_mobile}")
                flash("Login successful!", "success")
                return redirect(url_for("index"))
            flash("Invalid mobile number or password.", "danger")
        except Exception as e:
            logger.error(f"Login error: {str(e)}")
            flash("An error occurred during login.", "danger")
    return render_template("login.html", form=form)


def send_pg_registration_email(pg):

    try:

        if not pg.manager_email:
            return

        # =====================================
        # PROFESSIONAL EMAIL BODY
        # =====================================

        email_body = f"""
Hi {pg.manager_name},

Congratulations!

Your PG has been successfully registered in the PG Management System.

===============================
PG REGISTRATION DETAILS
===============================

PG Name:
{pg.pg_name}

Owner Name:
{pg.owner_name}

Owner Mobile:
{pg.owner_mobile}

Manager Name:
{pg.manager_name}

Manager Mobile:
{pg.manager_mobile}

Manager Email:
{pg.manager_email}

===============================
LOCATION DETAILS
===============================

Address:
{pg.address}

Town / City:
{pg.town_city}

District:
{pg.district}

State:
{pg.state}

Pincode:
{pg.pincode}

Google Map Link:
{pg.google_map_link or "-"}

===============================
PG CONFIGURATION
===============================

PG Type:
{pg.pg_for}

Accommodation Type:
{pg.accommodation_type}

Total Floors:
{pg.no_of_floors}

Advance Amount:
₹{pg.advance_amount or 0}

Security Deposit:
₹{pg.security_amount or 0}

===============================
IMPORTANT
===============================

Your PG onboarding has been completed successfully.


Thank you for choosing our platform.

Regards,
PG Management Team
        """

        # =====================================
        # CREATE MESSAGE
        # =====================================

        msg = Message(
            subject=(f"{pg.pg_name} " f"- Registration Successful"),
            sender=app.config["MAIL_USERNAME"],
            recipients=[pg.manager_email],
        )

        msg.body = email_body

        # =====================================
        # ATTACH COMMON PG MANAGEMENT FILES
        # =====================================

        attachments_folder = os.path.join(
            app.root_path,
            "static",
            "PG_Registered_Mail_Attach",
        )

        logger.info(f"Loading common attachments from: " f"{attachments_folder}")

        if os.path.exists(attachments_folder):

            for file in os.listdir(attachments_folder):

                file_path = os.path.join(
                    attachments_folder,
                    file,
                )

                if os.path.isfile(file_path):

                    try:

                        with open(file_path, "rb") as f:

                            msg.attach(
                                filename=file,
                                content_type="application/octet-stream",
                                data=f.read(),
                            )

                        logger.info(f"Attached common file: {file}")

                    except Exception as file_error:

                        logger.error(
                            f"Attachment error for " f"{file}: " f"{str(file_error)}"
                        )

        else:

            logger.warning("Common attachment folder not found")

        # =====================================
        # SEND MAIL
        # =====================================

        mail.send(msg)

        logger.info(f"PG registration email sent to " f"{pg.manager_email}")

    except Exception as e:

        logger.error(
            f"PG registration email error: " f"{str(e)}",
            exc_info=True,
        )


@app.route("/register", methods=["GET", "POST"])
def register():
    """
    Single-page PG registration:
    - Step 1–4: PG details (front-end wizard)
    - Step 5: Add rooms + finalize
    Controlled by hidden input 'action':
        - 'save_pg'   → save PG details into session and show Step 5
        - 'add_room'  → add room into session['rooms'] and stay on Step 5
        - 'finalize'  → create PG, rooms, beds in DB and redirect to login
    """
    try:
        # --------- IF NO POST: handle GET ---------
        if request.method == "GET":
            pending_pg = session.get("pending_pg")
            rooms_session = session.get("rooms", [])

            if not pending_pg:
                # Fresh registration – show steps 1–4
                return render_template(
                    "register.html",
                    active_step=1,
                    form=None,
                    owner_mobile=None,
                    no_of_floors=None,
                    floors=[],
                    rooms_by_floor={},
                    resident_details={},
                )

            # If pending_pg exists → user is in Step 5 (rooms)
            owner_mobile = pending_pg["owner_mobile"]
            no_of_floors = pending_pg["no_of_floors"]

            form = RoomForm()
            # Floor choices
            form.floor_no.choices = [
                (i, f"Floor {i}") for i in range(1, no_of_floors + 1)
            ]

            # Dynamic sharing choices based on sharing_prices from session
            sharing_prices = json.loads(pending_pg["sharing_prices"])
            max_sharing = len(sharing_prices)
            form.sharing_type.choices = [
                (str(i), f"{i}-Sharing") for i in range(1, max_sharing + 1)
            ]

            # Organize rooms by floor (from session)
            floors = list(range(1, no_of_floors + 1))
            rooms_by_floor = {}
            resident_details = {}

            for room in rooms_session:
                floor = room["floor_no"]
                if floor not in rooms_by_floor:
                    rooms_by_floor[floor] = []
                rooms_by_floor[floor].append(room)
                resident_details[(floor, room["room_no"])] = []

            return render_template(
                "register.html",
                active_step=5,
                form=form,
                owner_mobile=owner_mobile,
                no_of_floors=no_of_floors,
                floors=floors,
                rooms_by_floor=rooms_by_floor,
                resident_details=resident_details,
            )

        # --------- POST: decide what action is requested ---------
        action = request.form.get("action")

        # ============ ACTION 1: SAVE PG (from Step 4) ============
        if action == "save_pg":
            owner_mobile = request.form.get("owner_mobile")

            # Prevent duplicate PG registration
            if PGList.query.filter_by(owner_mobile=owner_mobile).first():
                flash("Mobile number already registered.", "warning")
                return redirect(url_for("register"))

            # --------- SHARING PRICES ----------
            sharing_count = int(request.form.get("sharing_count", 0))
            sharing_prices = {}

            for i in range(1, sharing_count + 1):
                price = request.form.get(f"price_{i}_sharing")
                if not price:
                    flash(f"Price for {i}-sharing is missing.", "danger")
                    return redirect(url_for("register"))
                sharing_prices[str(i)] = float(price)

            # --------- FILE UPLOADS ----------
            # Logo
            pg_logo_path = None
            if "pg_logo" in request.files:
                pg_logo_file = request.files["pg_logo"]
                if pg_logo_file and pg_logo_file.filename:
                    pg_logo_path = save_pg_file(
                        pg_logo_file,
                        request.form.get("pg_name"),
                        owner_mobile,
                        "photos",
                    )

            # Banner
            pg_banner_path = None
            if "pg_banner" in request.files:
                pg_banner_file = request.files["pg_banner"]
                if pg_banner_file and pg_banner_file.filename:
                    pg_banner_path = save_pg_file(
                        pg_banner_file,
                        request.form.get("pg_name"),
                        owner_mobile,
                        "photos",
                    )

            # Gallery Images
            pg_images_folder = None
            if "pg_images" in request.files:
                pg_images = request.files.getlist("pg_images")
                if pg_images:
                    folder_path = os.path.join(
                        app.config["UPLOAD_FOLDER"],
                        secure_filename(request.form.get("pg_name").replace(" ", "_")),
                        "photos",
                    )
                    os.makedirs(folder_path, exist_ok=True)
                    for img in pg_images:
                        if img and img.filename:
                            save_pg_file(
                                img, request.form.get("pg_name"), owner_mobile, "photos"
                            )
                    pg_images_folder = folder_path

            # Documents
            owner_pan_path = None
            if "owner_pan" in request.files:
                pan_file = request.files["owner_pan"]
                if pan_file and pan_file.filename:
                    owner_pan_path = save_pg_file(
                        pan_file, request.form.get("pg_name"), owner_mobile, "documents"
                    )

            owner_aadhar_path = None
            if "owner_aadhar" in request.files:
                aadhaar_file = request.files["owner_aadhar"]
                if aadhaar_file and aadhaar_file.filename:
                    owner_aadhar_path = save_pg_file(
                        aadhaar_file,
                        request.form.get("pg_name"),
                        owner_mobile,
                        "documents",
                    )

            # --------- SAVE EVERYTHING IN SESSION ----------
            session["pending_pg"] = {
                "owner_mobile": owner_mobile,
                "owner_name": request.form.get("owner_name"),
                "pg_name": request.form.get("pg_name"),
                "address": request.form.get("address"),
                "town_city": request.form.get("town_city"),
                "pincode": request.form.get("pincode"),
                "district": request.form.get("district"),
                "state": request.form.get("state"),
                "google_map_link": request.form.get("google_map_link"),
                "manager_mobile": request.form.get("manager_mobile"),
                "manager_name": request.form.get("manager_name"),
                "manager_email": request.form.get("manager_email"),
                "pg_for": request.form.get("pg_for"),
                "accommodation_type": request.form.get("accommodation_type"),
                "sharing_prices": json.dumps(sharing_prices),
                "advance_amount": request.form.get("advance_amount"),
                "security_amount": request.form.get("security_amount"),
                "no_of_floors": int(request.form.get("no_of_floors")),
                "owner_pan_path": owner_pan_path,
                "owner_aadhar_path": owner_aadhar_path,
                "pg_logo_path": pg_logo_path,
                "pg_banner_path": pg_banner_path,
                "pg_images_folder": pg_images_folder,
                "is_active": bool(request.form.get("is_active")),
                "password": request.form.get("password"),
            }
            session.setdefault("rooms", [])
            session.modified = True

            # After saving PG, directly show Step 5 (Rooms) on same page
            pending_pg = session["pending_pg"]
            no_of_floors = pending_pg["no_of_floors"]

            form = RoomForm()
            form.floor_no.choices = [
                (i, f"Floor {i}") for i in range(1, no_of_floors + 1)
            ]
            sharing_prices = json.loads(pending_pg["sharing_prices"])
            max_sharing = len(sharing_prices)
            form.sharing_type.choices = [
                (str(i), f"{i}-Sharing") for i in range(1, max_sharing + 1)
            ]

            floors = list(range(1, no_of_floors + 1))
            rooms_by_floor = {}
            resident_details = {}
            for room in session["rooms"]:
                floor = room["floor_no"]
                if floor not in rooms_by_floor:
                    rooms_by_floor[floor] = []
                rooms_by_floor[floor].append(room)
                resident_details[(floor, room["room_no"])] = []

            flash("PG details saved. Please add rooms.", "success")

            return render_template(
                "register.html",
                active_step=5,
                form=form,
                owner_mobile=pending_pg["owner_mobile"],
                no_of_floors=no_of_floors,
                floors=floors,
                rooms_by_floor=rooms_by_floor,
                resident_details=resident_details,
            )

        # Need PG in session for remaining actions
        if "pending_pg" not in session:
            flash("Session expired. Please start registration again.", "warning")
            return redirect(url_for("register"))

        pg_data = session["pending_pg"]
        owner_mobile = pg_data["owner_mobile"]
        no_of_floors = pg_data["no_of_floors"]

        # ======== prepare RoomForm & common context for Step 5 ========
        form = RoomForm()
        form.floor_no.choices = [(i, f"Floor {i}") for i in range(1, no_of_floors + 1)]

        sharing_prices = json.loads(pg_data["sharing_prices"])
        max_sharing = len(sharing_prices)
        form.sharing_type.choices = [
            (str(i), f"{i}-Sharing") for i in range(1, max_sharing + 1)
        ]

        # ============ ACTION 2: ADD ROOM ============
        if action == "add_room":
            if not form.validate_on_submit():
                flash("Please correct the errors in the room form.", "danger")
            else:
                floor_no = form.floor_no.data
                room_no = form.room_no.data
                sharing_type = form.sharing_type.data
                total_beds = form.total_beds.data
                available_beds = form.available_beds.data

                expected_beds = int(sharing_type)
                if total_beds != expected_beds:
                    flash(
                        f"Total beds must be {expected_beds} for {sharing_type}-sharing.",
                        "danger",
                    )
                elif available_beds > total_beds:
                    flash("Available beds cannot exceed total beds.", "danger")
                else:
                    if "rooms" not in session:
                        session["rooms"] = []
                    session["rooms"].append(
                        {
                            "floor_no": floor_no,
                            "room_no": room_no,
                            "sharing_type": sharing_type,
                            "total_beds": total_beds,
                            "available_beds": available_beds,
                        }
                    )
                    session.modified = True
                    flash(f"Room {room_no} on floor {floor_no} added.", "success")
                    logger.info(f"Added room {room_no} for {owner_mobile}")

            # rebuild lists for template
            floors = list(range(1, no_of_floors + 1))
            rooms_by_floor = {}
            resident_details = {}
            for room in session.get("rooms", []):
                floor = room["floor_no"]
                if floor not in rooms_by_floor:
                    rooms_by_floor[floor] = []
                rooms_by_floor[floor].append(room)
                resident_details[(floor, room["room_no"])] = []

            return render_template(
                "register.html",
                active_step=5,
                form=form,
                owner_mobile=owner_mobile,
                no_of_floors=no_of_floors,
                floors=floors,
                rooms_by_floor=rooms_by_floor,
                resident_details=resident_details,
            )

        # ============ ACTION 3: FINALIZE REGISTRATION ============
        if action == "finalize":
            try:
                # Create PG record
                new_pg = PGList(
                    owner_mobile=pg_data["owner_mobile"],
                    owner_name=pg_data["owner_name"],
                    pg_name=pg_data["pg_name"],
                    address=pg_data["address"],
                    town_city=pg_data["town_city"],
                    pincode=pg_data["pincode"],
                    district=pg_data["district"],
                    state=pg_data["state"],
                    google_map_link=pg_data["google_map_link"],
                    manager_mobile=pg_data["manager_mobile"],
                    manager_name=pg_data["manager_name"],
                    manager_email=pg_data["manager_email"],
                    pg_for=pg_data["pg_for"],
                    accommodation_type=pg_data["accommodation_type"],
                    sharing_prices=pg_data["sharing_prices"],
                    advance_amount=float(pg_data["advance_amount"]),
                    security_amount=float(pg_data["security_amount"]),
                    no_of_floors=int(pg_data["no_of_floors"]),
                    # Documents
                    owner_pan_path=pg_data["owner_pan_path"],
                    owner_aadhar_path=pg_data["owner_aadhar_path"],
                    # No passport / other doc uploaded now
                    owner_passport_path=None,
                    owner_other_doc_path=None,
                    # Images
                    pg_logo_path=pg_data["pg_logo_path"],
                    pg_banner_path=pg_data["pg_banner_path"],
                    pg_images_folder=pg_data["pg_images_folder"],
                    is_active=pg_data["is_active"],
                    password=generate_password_hash(pg_data["password"]),
                )

                db.session.add(new_pg)
                db.session.flush()

                create_default_expense_categories(
                    pg_id=new_pg.pg_id, owner_mobile=new_pg.owner_mobile
                )

                rooms_data = session.get("rooms", [])
                if not rooms_data:
                    flash("No rooms added. Please add at least one room.", "warning")
                    # rebuild context for step 5
                    floors = list(range(1, no_of_floors + 1))
                    rooms_by_floor = {}
                    resident_details = {}
                    for room in rooms_data:
                        floor = room["floor_no"]
                        if floor not in rooms_by_floor:
                            rooms_by_floor[floor] = []
                        rooms_by_floor[floor].append(room)
                        resident_details[(floor, room["room_no"])] = []

                    return render_template(
                        "register.html",
                        active_step=5,
                        form=form,
                        owner_mobile=owner_mobile,
                        no_of_floors=no_of_floors,
                        floors=floors,
                        rooms_by_floor=rooms_by_floor,
                        resident_details=resident_details,
                    )

                # Create Rooms and Beds
                for room_data in rooms_data:
                    room = PGRooms(
                        pg_id=new_pg.pg_id,
                        floor_no=room_data["floor_no"],
                        room_no=room_data["room_no"],
                        sharing_type=room_data["sharing_type"],
                        total_beds=room_data["total_beds"],
                        available_beds=room_data["available_beds"],
                    )
                    db.session.add(room)
                    db.session.flush()

                    for i in range(1, room_data["total_beds"] + 1):
                        bed = Beds(room_id=room.room_id, bed_number=i)
                        db.session.add(bed)

                db.session.commit()
                logger.info(f"PG registered: {new_pg.owner_mobile}")
                send_pg_registration_email(new_pg)
                flash("PG and rooms registered successfully! Please login.", "success")

                # Clear session data
                session.pop("pending_pg", None)
                session.pop("rooms", None)

                return redirect(url_for("login"))

            except Exception as e:
                db.session.rollback()
                logger.error(f"Finalize error: {str(e)}")
                flash(f"Error finalizing registration: {str(e)}", "danger")

                floors = list(range(1, no_of_floors + 1))
                rooms_by_floor = {}
                resident_details = {}
                for room in session.get("rooms", []):
                    floor = room["floor_no"]
                    if floor not in rooms_by_floor:
                        rooms_by_floor[floor] = []
                    rooms_by_floor[floor].append(room)
                    resident_details[(floor, room["room_no"])] = []

                return render_template(
                    "register.html",
                    active_step=5,
                    form=form,
                    owner_mobile=owner_mobile,
                    no_of_floors=no_of_floors,
                    floors=floors,
                    rooms_by_floor=rooms_by_floor,
                    resident_details=resident_details,
                )

        # If action is unknown
        flash("Invalid action.", "danger")
        return redirect(url_for("register"))

    except Exception as e:
        logger.error(f"Registration error: {str(e)}")
        flash("Error occurred during registration.", "danger")
        return redirect(url_for("register"))


@app.route("/forgot_password", methods=["GET", "POST"])
def forgot_password():
    form = ForgotPasswordForm()
    if form.validate_on_submit():
        try:
            pg = PGList.query.filter_by(owner_mobile=form.owner_mobile.data).first()
            if pg:
                if pg.manager_email:
                    token = generate_reset_token(
                        f"{pg.owner_mobile}||{pg.manager_email}"
                    )
                    reset_link = url_for("reset_password", token=token, _external=True)
                    msg = Message(
                        "Password Reset Request",
                        sender=app.config["MAIL_USERNAME"],
                        recipients=[pg.manager_email],
                    )
                    msg.body = f"""Hi,

We received a request to reset the password for your PG Management account.

To create a new password, please click the secure link below:

{ reset_link }

This password reset link will expire shortly for security reasons.

If you did not request a password reset, please ignore this email. Your account will remain secure and no changes will be made.

For security purposes, do not share this link with anyone.

If you continue to experience issues accessing your account, please contact our support team.

Regards,
PG Management Team
[support@pgmanagement.com](mailto:support@pgmanagement.com)

"""
                    mail.send(msg)
                    flash("Password reset link sent to your email.", "success")
                else:
                    flash("No email is registered for this PG.", "warning")
            else:
                flash("Mobile number not found.", "danger")
            return redirect(url_for("login"))
        except Exception as e:
            logger.error(f"Forgot password error: {str(e)}")
            flash("Error sending recovery email.", "danger")
    return render_template("forgot_password.html", form=form)


@app.route("/reset_password/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        data = verify_reset_token(token)
        if not data or "||" not in data:
            flash("Invalid or expired reset link.", "danger")
            return redirect(url_for("forgot_password"))

        owner_mobile, email = data.split("||")
        pg = PGList.query.filter_by(
            owner_mobile=owner_mobile, manager_email=email
        ).first()
        if not pg:
            flash("PG not found for reset.", "danger")
            return redirect(url_for("forgot_password"))

        form = ResetPasswordForm()
        if form.validate_on_submit():
            hashed_password = generate_password_hash(form.new_password.data)
            pg.password = hashed_password
            db.session.commit()
            flash("Your password has been updated successfully.", "success")
            return redirect(url_for("login"))

        return render_template("reset_password.html", form=form)

    except Exception as e:
        flash(f"Reset failed: {str(e)}", "danger")
        return redirect(url_for("forgot_password"))


@app.route("/logout")
def logout():
    session.pop("owner_mobile", None)
    flash("Logged out successfully.", "success")
    return redirect(url_for("login"))


@app.route("/", methods=["GET"])
def index():
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    try:
        pgs = PGList.query.filter_by(owner_mobile=session["owner_mobile"]).all()
        if not pgs:
            return render_template("index.html", pgs=pgs)

        pg = pgs[0]

        # ---------------------------------------------------------
        # 1️⃣  PERIOD FILTERS (same as Business Report)
        # ---------------------------------------------------------
        period = request.args.get("period", "year")  # month / year / all
        year = request.args.get("year", datetime.now().year, type=int)
        month = request.args.get("month", datetime.now().month, type=int)

        today = datetime.now().date()
        start_date = None
        end_date = None

        if period == "month" and year and month:
            start_date = date(int(year), int(month), 1)
            end_date = (start_date + relativedelta(months=1)) - timedelta(days=1)

        elif period == "year" and year:
            start_date = date(int(year), 1, 1)
            end_date = date(int(year), 12, 31)
        # else: 'all' → NO DATE FILTER

        # ---------------------------------------------------------
        # 2️⃣  PAYMENT STATISTICS (same helper as report)
        # ---------------------------------------------------------
        stats = get_payment_statistics(pg.pg_id, period, year, month, for_export=True)

        total_rent_collected = float(stats.get("total_rent_collected", 0) or 0)
        total_security_deposit = float(stats.get("total_security_deposit", 0) or 0)
        total_advance_deposit = float(stats.get("total_advance_deposit", 0) or 0)

        # ---------------------------------------------------------
        # 3️⃣  EXPENSES (same logic as report)
        # ---------------------------------------------------------
        expenses_query = db.session.query(func.sum(Expenses.amount)).filter(
            Expenses.pg_id == pg.pg_id
        )

        if start_date and end_date:
            expenses_query = expenses_query.filter(
                Expenses.date.between(start_date, end_date)
            )

        total_expenses = float(expenses_query.scalar() or 0)

        # ---------------------------------------------------------
        # 4️⃣  PROFIT (same logic)
        # ---------------------------------------------------------
        profit = total_rent_collected - total_expenses

        financial_overview = {
            "revenue": total_rent_collected,
            "expenses": total_expenses,
            "profit": profit,
        }

        # ---------------------------------------------------------
        # 5️⃣  PG IMAGES
        # ---------------------------------------------------------
        pg_images = []
        if pg.pg_images_folder and os.path.exists(pg.pg_images_folder):
            for file_name in os.listdir(pg.pg_images_folder):
                if file_name.lower().endswith((".jpg", ".jpeg", ".png")):
                    rel_path = os.path.relpath(
                        os.path.join(pg.pg_images_folder, file_name),
                        start=os.path.join(app.root_path, "static"),
                    )
                    pg_images.append(rel_path.replace("\\", "/"))

        # ---------------------------------------------------------
        # 6️⃣  ROOM / BED DETAILS
        # ---------------------------------------------------------
        rooms = PGRooms.query.filter_by(pg_id=pg.pg_id).all()
        rooms_by_floor = {}
        resident_details = {}

        total_rooms = 0
        total_available_beds = 0
        total_occupied_beds = 0

        for room in rooms:
            floor = room.floor_no
            if floor not in rooms_by_floor:
                rooms_by_floor[floor] = []

            rooms_by_floor[floor].append(room)

            total_rooms += 1
            total_available_beds += room.available_beds
            total_occupied_beds += room.total_beds - room.available_beds

            # residents in room
            residents = Residents.query.filter(
                Residents.bed_id.in_(
                    db.session.query(Beds.bed_id).filter(Beds.room_id == room.room_id)
                )
            ).all()

            resident_details[(floor, room.room_no)] = residents

        # ---------------------------------------------------------
        # 7️⃣  MONTHLY PAYMENTS (not period-filtered – dashboard logic)
        # ---------------------------------------------------------
        payments = Payments.query.filter_by(pg_id=pg.pg_id).all()
        monthly_payments = {}

        for payment in payments:
            payment_date = parser.parse(str(payment.payment_date)).date()
            month_key = f"{payment_date.year}-{payment_date.month}"

            if month_key not in monthly_payments:
                monthly_payments[month_key] = {
                    "month_name": month_name[payment_date.month],
                    "year": payment_date.year,
                    "month": payment_date.month,
                    "total": 0.0,
                }

            monthly_payments[month_key]["total"] += float(payment.amount)

        # sort by date desc
        monthly_payments = {
            k: v
            for k, v in sorted(
                monthly_payments.items(),
                key=lambda x: (x[1]["year"], x[1]["month"]),
                reverse=True,
            )
        }

        # ---------------------------------------------------------
        # 8️⃣ PENDING PAYMENTS
        # ---------------------------------------------------------
        today = date.today()
        residents = Residents.query.filter_by(pg_id=pg.pg_id).all()

        pending_payments = {"total": 0.0, "residents": []}

        for resident in residents:
            if not resident.is_rent_paid_this_month:
                is_overdue = False

                if resident.next_rent_due_date:
                    try:
                        due_date = parser.parse(str(resident.next_rent_due_date)).date()
                        if due_date < today:
                            is_overdue = True
                    except ValueError:
                        logger.warning(
                            f"Invalid due date for resident {resident.resident_id}"
                        )

                room = (
                    PGRooms.query.filter_by(room_id=resident.bed.room_id).first()
                    if resident.bed
                    else None
                )

                pending_payments["residents"].append(
                    {
                        "name": resident.name,
                        "rent_amount": resident.rent_amount,
                        "room_no": room.room_no if room else "N/A",
                        "is_overdue": is_overdue,
                    }
                )

                pending_payments["total"] += float(resident.rent_amount)

        # ---------------------------------------------------------
        # 9️⃣ RENDER DASHBOARD
        # ---------------------------------------------------------
        return render_template(
            "index.html",
            pgs=pgs,
            financial_overview=financial_overview,
            rooms_by_floor=rooms_by_floor,
            resident_details=resident_details,
            monthly_payments=monthly_payments,
            pending_payments=pending_payments,
            pg_images=pg_images,
            total_rooms=total_rooms,
            total_available_beds=total_available_beds,
            total_occupied_beds=total_occupied_beds,
            period=period,
            year=year,
            month=month,
            today=today,
            month_name=month_name,
        )

    except Exception as e:
        logger.error(f"Dashboard error: {str(e)}", exc_info=True)
        flash("Error loading Dashboard.", "danger")
        return redirect(url_for("login"))


@app.route("/pg/<owner_mobile>", methods=["GET", "POST"])
def pg_details(owner_mobile):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for("index"))

    form = PGForm(obj=pg)

    try:
        rooms = pg.rooms.all() if hasattr(pg, "rooms") else []
    except Exception:
        rooms = []

    occupied_rooms = []
    for r in rooms:
        occ = getattr(r, "is_occupied", None)
        if occ in (True, 1, "1"):
            occupied_rooms.append(r)

    try:
        sharing_prices = (
            json.loads(pg.sharing_prices) if getattr(pg, "sharing_prices", None) else {}
        )
        form.sharing_count.data = (
            len(sharing_prices)
            if isinstance(sharing_prices, dict)
            else form.sharing_count.data
        )
    except Exception:
        sharing_prices = {}
        form.sharing_count.data = form.sharing_count.data

    if form.validate_on_submit():
        try:
            # ---- textual fields ----
            pg.owner_name = form.owner_name.data
            pg.pg_name = form.pg_name.data
            pg.address = form.address.data
            pg.town_city = form.town_city.data
            pg.pincode = form.pincode.data
            pg.district = form.district.data
            pg.state = form.state.data
            pg.google_map_link = form.google_map_link.data or pg.google_map_link

            pg.manager_mobile = form.manager_mobile.data
            pg.manager_name = form.manager_name.data
            pg.manager_email = form.manager_email.data

            pg.pg_for = form.pg_for.data
            pg.accommodation_type = form.accommodation_type.data
            pg.advance_amount = form.advance_amount.data
            pg.security_amount = form.security_amount.data
            pg.no_of_floors = form.no_of_floors.data
            pg.is_active = (
                form.is_active.data if form.is_active.data is not None else pg.is_active
            )

            # ---- sharing prices ----
            sharing_count = form.sharing_count.data or 0
            new_sharing_prices = {}
            for i in range(1, sharing_count + 1):
                raw = request.form.get(f"sharing_price_{i}", "")
                try:
                    new_sharing_prices[f"{i}-sharing"] = (
                        float(raw) if raw != "" else 0.0
                    )
                except ValueError:
                    new_sharing_prices[f"{i}-sharing"] = 0.0

            pg.sharing_prices = json.dumps(new_sharing_prices)

            # ---- Documents upload ----
            selected_doc_type = (
                (form.document_type.data or "").strip()
                if hasattr(form, "document_type")
                else None
            )

            if hasattr(form, "owner_aadhar") and form.owner_aadhar.data:
                path = save_pg_file(
                    form.owner_aadhar.data, pg.pg_name, owner_mobile, "documents/aadhar"
                )
                pg.owner_aadhar_path = path
                selected_doc_type = "aadhar"

            if hasattr(form, "owner_pan") and form.owner_pan.data:
                path = save_pg_file(
                    form.owner_pan.data, pg.pg_name, owner_mobile, "documents/pan"
                )
                pg.owner_pan_path = path
                selected_doc_type = "pan"

            if hasattr(form, "owner_passport") and form.owner_passport.data:
                path = save_pg_file(
                    form.owner_passport.data,
                    pg.pg_name,
                    owner_mobile,
                    "documents/passport",
                )
                pg.owner_passport_path = path
                selected_doc_type = "passport"

            if hasattr(form, "owner_other_doc") and form.owner_other_doc.data:
                path = save_pg_file(
                    form.owner_other_doc.data,
                    pg.pg_name,
                    owner_mobile,
                    "documents/other",
                )
                pg.owner_other_doc_path = path
                selected_doc_type = "other"

            # fallback legacy input
            if "document_file" in request.files:
                f = request.files.get("document_file")
                if f and getattr(f, "filename", ""):
                    dtype = selected_doc_type or "other"
                    folder = f"documents/{dtype}"
                    path = save_pg_file(f, pg.pg_name, owner_mobile, folder)

                    if dtype == "aadhar":
                        pg.owner_aadhar_path = path
                    elif dtype == "pan":
                        pg.owner_pan_path = path
                    elif dtype == "passport":
                        pg.owner_passport_path = path
                    else:
                        pg.owner_other_doc_path = path

                    selected_doc_type = dtype

            if selected_doc_type:
                pg.document_type = selected_doc_type

            # ---- Branding ----
            if hasattr(form, "pg_logo") and form.pg_logo.data:
                pg.pg_logo_path = save_pg_file(
                    form.pg_logo.data, pg.pg_name, owner_mobile, "logo"
                )

            if hasattr(form, "pg_banner") and form.pg_banner.data:
                pg.pg_banner_path = save_pg_file(
                    form.pg_banner.data, pg.pg_name, owner_mobile, "banner"
                )

            # ---- Gallery images ----
            if hasattr(form, "pg_images") and form.pg_images.data:
                photos_rel = os.path.join(
                    "uploads", secure_filename(pg.pg_name.replace(" ", "_")), "photos"
                ).replace("\\", "/")
                pg.pg_images_folder = photos_rel

                abs_photos_folder = os.path.join(app.root_path, "static", photos_rel)
                os.makedirs(abs_photos_folder, exist_ok=True)

                for uploaded in form.pg_images.data:
                    if uploaded and getattr(uploaded, "filename", ""):
                        save_pg_file(uploaded, pg.pg_name, owner_mobile, "photos")

            # ---- password ----
            if form.password.data:
                pg.password = generate_password_hash(form.password.data)

            # commit
            db.session.commit()
            flash("PG details updated successfully!", "success")
            return redirect(url_for("pg_details", owner_mobile=owner_mobile))

        except Exception as e:
            db.session.rollback()
            logger.error(f"Error updating PG details: {e}", exc_info=True)
            flash(f"Error updating PG details: {str(e)}", "danger")

    pg_images = []
    try:
        folder_rel = getattr(pg, "pg_images_folder", None)
        if folder_rel:
            abs_folder = os.path.join(app.root_path, "static", folder_rel)
            if os.path.exists(abs_folder):
                exclude = set()
                if pg.pg_logo_path:
                    exclude.add(os.path.basename(pg.pg_logo_path))
                if pg.pg_banner_path:
                    exclude.add(os.path.basename(pg.pg_banner_path))

                for fname in os.listdir(abs_folder):
                    if fname.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        if fname not in exclude:
                            pg_images.append(f"{folder_rel}/{fname}".replace("\\", "/"))
    except Exception:
        logger.exception("Failed to build gallery list")

    owner_document_path = None
    doc_type_val = getattr(pg, "document_type", None)
    if doc_type_val:
        doc_map = {
            "aadhar": pg.owner_aadhar_path,
            "pan": pg.owner_pan_path,
            "passport": pg.owner_passport_path,
            "other": pg.owner_other_doc_path,
        }
        owner_document_path = doc_map.get(doc_type_val)

    def to_rel(p):
        return p.replace("\\", "/") if p else None

    # ------- Quick Stats Calculations -------
    rooms = pg.rooms  # PGRooms list

    total_rooms = len(rooms)

    occupied_rooms = [r for r in rooms if r.available_beds < r.total_beds]
    occupied_rooms_count = len(occupied_rooms)

    if total_rooms > 0:
        occupancy_rate = (occupied_rooms_count / total_rooms) * 100
    else:
        occupancy_rate = 0

    return render_template(
        "pg_details.html",
        form=form,
        pg=pg,
        rooms=rooms,
        total_rooms=total_rooms,
        occupied_rooms_count=occupied_rooms_count,
        occupancy_rate=occupancy_rate,
        occupied_rooms=occupied_rooms,
        sharing_prices=sharing_prices,
        pg_images=pg_images,
        owner_document_path=to_rel(owner_document_path),
        pg_logo_path=to_rel(pg.pg_logo_path),
        pg_banner_path=to_rel(pg.pg_banner_path),
    )


@app.route("/pg/<owner_mobile>/edit", methods=["GET", "POST"])
def edit_pg(owner_mobile):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for("index"))

    form = PGForm(obj=pg)

    # Parse sharing_prices to set sharing_count
    try:
        sharing_prices = json.loads(pg.sharing_prices) if pg.sharing_prices else {}
        form.sharing_count.data = (
            len(sharing_prices) if isinstance(sharing_prices, dict) else 0
        )
    except json.JSONDecodeError:
        form.sharing_count.data = 0
        logger.error(f"Error decoding sharing_prices for PG {pg.pg_name}")

    if form.validate_on_submit():
        try:
            # Update PG details
            pg.owner_name = form.owner_name.data
            pg.pg_name = form.pg_name.data
            pg.address = form.address.data
            pg.town_city = form.town_city.data
            pg.pincode = form.pincode.data
            pg.district = form.district.data
            pg.state = form.state.data
            pg.google_map_link = form.google_map_link.data
            pg.manager_mobile = form.manager_mobile.data
            pg.manager_name = form.manager_name.data
            pg.manager_email = form.manager_email.data
            pg.pg_for = form.pg_for.data
            pg.accommodation_type = form.accommodation_type.data
            pg.advance_amount = form.advance_amount.data
            pg.security_amount = form.security_amount.data
            pg.no_of_floors = form.no_of_floors.data
            pg.is_active = form.is_active.data

            # Handle sharing_prices (assuming it's a JSON string)
            sharing_count = form.sharing_count.data
            # Example: Update sharing_prices based on form input (modify as needed)
            sharing_prices = {
                f"{i}-sharing": form.data.get(f"sharing_price_{i}", 0)
                for i in range(1, sharing_count + 1)
            }
            pg.sharing_prices = json.dumps(sharing_prices)

            # Handle file uploads
            if form.owner_pan.data:
                pg.owner_pan_path = save_pg_file(
                    form.owner_pan.data, pg.pg_name, owner_mobile, "owner_documents"
                )
            if form.owner_aadhar.data:
                pg.owner_aadhar_path = save_pg_file(
                    form.owner_aadhar.data, pg.pg_name, owner_mobile, "owner_documents"
                )
            if form.pg_logo.data:
                pg.pg_logo_path = save_pg_file(
                    form.pg_logo.data, pg.pg_name, owner_mobile, "pg_images"
                )
            if form.pg_banner.data:
                pg.pg_banner_path = save_pg_file(
                    form.pg_banner.data, pg.pg_name, owner_mobile, "pg_images"
                )
            if form.pg_images.data:
                pg_images_folder = os.path.join(
                    app.config["UPLOAD_FOLDER"],
                    secure_filename(pg.pg_name.replace(" ", "_")),
                    "pg_images",
                )
                pg.pg_images_folder = pg_images_folder
                for img in form.pg_images.data:
                    save_pg_file(img, pg.pg_name, owner_mobile, "pg_images")

            # Update password only if provided
            if form.password.data:
                pg.password = generate_password_hash(form.password.data)

            db.session.commit()
            flash("PG details updated successfully!", "success")
            return redirect(url_for("index"))
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error updating PG details: {str(e)}")
            flash("Error updating PG details.", "danger")

    return render_template(
        "pg_details.html", form=form, pg=pg, pg_images=pg.pg_images_folder
    )


@app.route("/pg/<owner_mobile>/rooms", methods=["GET", "POST"])
def manage_rooms(owner_mobile):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash("PG not found.", "danger")
            return jsonify({"success": False, "message": "PG not found"}), 404

        room_form = RoomForm()
        delete_form = DeleteRoomForm()
        room_form.floor_no.choices = [
            (i, f"Floor {i}") for i in range(1, pg.no_of_floors + 1)
        ]

        if (
            request.method == "POST"
            and room_form.validate_on_submit()
            and "save_room" in request.form
        ):
            floor_no = room_form.floor_no.data
            room_no = room_form.room_no.data
            sharing_type = room_form.sharing_type.data
            total_beds = room_form.total_beds.data
            available_beds = room_form.available_beds.data
            room_id = room_form.room_id.data

            logger.info(
                f"Processing room form: room_id={room_id}, floor_no={floor_no}, room_no={room_no}"
            )

            expected_beds = int(sharing_type)
            if total_beds != expected_beds:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": f"Total beds must be {expected_beds} for {sharing_type}-sharing.",
                        }
                    ),
                    400,
                )

            if available_beds > total_beds:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Available beds cannot exceed total beds.",
                        }
                    ),
                    400,
                )

            if room_id:
                room = db.session.get(PGRooms, room_id)
                if not room or room.pg_id != pg.pg_id:
                    return (
                        jsonify({"success": False, "message": "Invalid room ID."}),
                        400,
                    )

                residents_count = Residents.query.filter(
                    Residents.bed_id.in_(
                        db.session.query(Beds.bed_id).filter(Beds.room_id == room_id)
                    )
                ).count()
                if available_beds < residents_count:
                    return (
                        jsonify(
                            {
                                "success": False,
                                "message": f"Cannot set available beds to {available_beds}. {residents_count} beds are occupied.",
                            }
                        ),
                        400,
                    )

                existing_room = PGRooms.query.filter_by(
                    pg_id=pg.pg_id, floor_no=floor_no, room_no=room_no
                ).first()
                if existing_room and existing_room.room_id != room.room_id:
                    return (
                        jsonify(
                            {
                                "success": False,
                                "message": f"Room {room_no} already exists on floor {floor_no}.",
                            }
                        ),
                        400,
                    )

                current_beds = Beds.query.filter_by(room_id=room_id).count()
                if total_beds > current_beds:
                    for i in range(current_beds + 1, total_beds + 1):
                        bed = Beds(room_id=room_id, bed_number=i)
                        db.session.add(bed)
                elif total_beds < current_beds:
                    beds_to_delete = Beds.query.filter(
                        Beds.room_id == room_id,
                        Beds.bed_number > total_beds,
                        ~Beds.bed_id.in_(db.session.query(Residents.bed_id)),
                    ).all()
                    if (
                        Residents.query.filter(
                            Residents.bed_id.in_(
                                db.session.query(Beds.bed_id).filter(
                                    Beds.room_id == room_id,
                                    Beds.bed_number > total_beds,
                                )
                            )
                        ).count()
                        > 0
                    ):
                        return (
                            jsonify(
                                {
                                    "success": False,
                                    "message": "Cannot reduce beds. Some beds are occupied.",
                                }
                            ),
                            400,
                        )
                    for bed in beds_to_delete:
                        db.session.delete(bed)

                room.floor_no = floor_no
                room.room_no = room_no
                room.sharing_type = sharing_type
                room.total_beds = total_beds
                room.available_beds = available_beds
                message = f"Room {room_no} updated successfully."
            else:
                if PGRooms.query.filter_by(
                    pg_id=pg.pg_id, floor_no=floor_no, room_no=room_no
                ).first():
                    return (
                        jsonify(
                            {
                                "success": False,
                                "message": f"Room {room_no} already exists on floor {floor_no}.",
                            }
                        ),
                        400,
                    )

                room = PGRooms(
                    pg_id=pg.pg_id,
                    floor_no=floor_no,
                    room_no=room_no,
                    sharing_type=sharing_type,
                    total_beds=total_beds,
                    available_beds=available_beds,
                )
                db.session.add(room)
                db.session.flush()
                for i in range(1, total_beds + 1):
                    bed = Beds(room_id=room.room_id, bed_number=i)
                    db.session.add(bed)
                message = f"Room {room_no} added successfully."

            db.session.commit()
            logger.info(
                f"Room {'updated' if room_id else 'added'}: {room_no} for {owner_mobile}"
            )
            return jsonify({"success": True, "message": message})

        if request.method == "POST" and "delete_room" in request.form:
            if not delete_form.validate_on_submit():
                logger.warning(f"Delete form validation failed: {delete_form.errors}")
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Form validation failed: "
                            + str(delete_form.errors),
                        }
                    ),
                    400,
                )

            room_id = delete_form.room_id.data
            logger.info(f"Attempting to delete room_id: {room_id}")
            room = db.session.get(PGRooms, room_id)
            if not room or room.pg_id != pg.pg_id:
                logger.warning(f"Invalid room_id: {room_id} for pg_id: {pg.pg_id}")
                return jsonify({"success": False, "message": "Invalid room ID."}), 400

            residents_count = Residents.query.filter(
                Residents.bed_id.in_(
                    db.session.query(Beds.bed_id).filter(Beds.room_id == room_id)
                )
            ).count()
            if residents_count > 0:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": f"Cannot delete room {room.room_no} with {residents_count} assigned residents.",
                        }
                    ),
                    400,
                )

            Beds.query.filter_by(room_id=room_id).delete()
            db.session.delete(room)
            db.session.commit()
            logger.info(f"Room deleted: {room.room_no} for {owner_mobile}")
            return jsonify(
                {
                    "success": True,
                    "message": f"Room {room.room_no} deleted successfully.",
                }
            )

        rooms = PGRooms.query.filter_by(pg_id=pg.pg_id).all()
        rooms_by_floor = {}
        resident_details = {}
        for room in rooms:
            floor = room.floor_no
            if floor not in rooms_by_floor:
                rooms_by_floor[floor] = []
            rooms_by_floor[floor].append(room)
            residents = Residents.query.filter(
                Residents.bed_id.in_(
                    db.session.query(Beds.bed_id).filter(Beds.room_id == room.room_id)
                )
            ).all()
            resident_details[(floor, room.room_no)] = residents

        floors = list(range(1, pg.no_of_floors + 1))
        return render_template(
            "manage_rooms.html",
            pg=pg,
            room_form=room_form,
            delete_form=delete_form,
            floors=floors,
            rooms_by_floor=rooms_by_floor,
            resident_details=resident_details,
        )
    except Exception as e:
        import traceback

        logger.error(f"Error managing rooms: {e}")
        traceback.print_exc()
        return jsonify({"success": False, "message": f"Error managing rooms: {str(e)}"})


@app.route("/pg/<owner_mobile>/rooms_data", methods=["GET"])
def get_rooms_data(owner_mobile):
    try:
        if "owner_mobile" not in session or session["owner_mobile"] != owner_mobile:
            return jsonify({"success": False, "message": "Unauthorized"}), 401

        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"success": False, "message": "PG not found"}), 404

        # Get all rooms with their residents
        rooms = db.session.query(PGRooms).filter(PGRooms.pg_id == pg.pg_id).all()

        rooms_by_floor = defaultdict(list)

        for room in rooms:
            # Get residents for this room
            residents = (
                db.session.query(
                    Residents.name, Residents.contact_no, Residents.resident_id
                )
                .join(Beds, Residents.bed_id == Beds.bed_id)
                .filter(Beds.room_id == room.room_id)
                .all()
            )

            resident_list = [
                {
                    "name": r.name,
                    "contact_no": r.contact_no,
                    "resident_id": r.resident_id,
                }
                for r in residents
            ]

            rooms_by_floor[room.floor_no].append(
                {
                    "room_id": room.room_id,
                    "floor_no": room.floor_no,
                    "room_no": room.room_no,
                    "sharing_type": room.sharing_type,
                    "total_beds": room.total_beds,
                    "available_beds": room.available_beds,
                    "residents": resident_list,
                }
            )

        return jsonify(
            {
                "success": True,
                "rooms_by_floor": [
                    {"floor": k, "rooms": v} for k, v in sorted(rooms_by_floor.items())
                ],
            }
        )

    except Exception as e:
        logger.error(f"Rooms data error: {str(e)}", exc_info=True)
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Failed to load room data",
                    "error": str(e),
                }
            ),
            500,
        )


@app.route("/pg/<owner_mobile>/get_room/<int:room_id>", methods=["GET"])
def get_room(owner_mobile, room_id):
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"error": "PG not found"}), 404
        room = db.session.get(PGRooms, room_id)
        if not room or room.pg_id != pg.pg_id:
            return jsonify({"error": "Room not found"}), 404
        return jsonify(
            {
                "room_id": room.room_id,
                "floor_no": room.floor_no,
                "room_no": room.room_no,
                "sharing_type": room.sharing_type,
                "total_beds": room.total_beds,
                "available_beds": room.available_beds,
            }
        )
    except Exception as e:
        logger.error(f"Get room error: {str(e)}")
        return jsonify({"error": "Server error"}), 500


@app.route("/pg/<owner_mobile>/residents", methods=["GET", "POST"])
def manage_residents(owner_mobile):
    if "owner_mobile" not in session:
        flash("Please log in to access this page.", "danger")
        return redirect(url_for("login"))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash("PG not found.", "danger")
            logger.error(f"PG not found for owner_mobile: {owner_mobile}")
            return redirect(url_for("index"))

        form = ResidentForm()
        form.floor_no.choices = [(0, "Select Floor")] + [
            (i, f"Floor {i}") for i in range(1, pg.no_of_floors + 1)
        ]
        form.room_id.choices = [(0, "Select Room")]
        form.bed_id.choices = [(0, "Select Bed")]
        form.gender.choices = [
            ("", "Select Gender"),
            ("Male", "Male"),
            ("Female", "Female"),
            ("Other", "Other"),
        ]
        form.document_type.choices = [
            ("", "Select Document Type"),
            ("Aadhar Card", "Aadhar Card"),
            ("PAN Card", "PAN Card"),
            ("Passport", "Passport"),
            ("Other", "Other"),
        ]
        form.stay_type.choices = [
            ("", "Select Stay Type"),
            ("Short-term", "Short-term"),
            ("Long-term", "Long-term"),
        ]
        form.accommodation_type.choices = [
            ("", "Select Accommodation Type"),
            ("AC", "AC"),
            ("Non-AC", "Non-AC"),
        ]

        # Fetch resident details
        resident_details = []
        residents = Residents.query.filter_by(pg_id=pg.pg_id).all()

        for resident in residents:
            bed = resident.bed
            room = bed.room if bed else None
            payments = Payments.query.filter_by(
                resident_id=resident.resident_id, payment_type="Rent"
            ).all()
            total_paid = sum(payment.amount for payment in payments)
            is_overdue = False

            try:
                join_date = (
                    resident.date_of_join if resident.date_of_join else date.today()
                )
                current_date = date.today()
                current_month = current_date.replace(day=1)

                current_month_payment = any(
                    date_parser(str(p.payment_date)).date().replace(day=1)
                    == current_month
                    for p in payments
                )

                resident.is_rent_paid_this_month = current_month_payment

                due_date = None
                if not resident.next_rent_due_date:
                    resident.next_rent_due_date = join_date + relativedelta(months=1)
                else:
                    if isinstance(resident.next_rent_due_date, str):
                        try:
                            due_date = date_parser(resident.next_rent_due_date).date()
                            resident.next_rent_due_date = due_date
                        except ValueError:
                            logger.warning(
                                f"Invalid next_rent_due_date for resident {resident.resident_id}: {resident.next_rent_due_date}"
                            )
                            due_date = join_date + relativedelta(months=1)
                            resident.next_rent_due_date = due_date
                    else:
                        due_date = resident.next_rent_due_date

                    if current_month_payment and due_date <= current_date:
                        resident.next_rent_due_date = due_date + relativedelta(months=1)

                if (
                    resident.next_rent_due_date
                    and resident.next_rent_due_date < current_date
                    and not resident.is_rent_paid_this_month
                ):
                    is_overdue = True

                db.session.commit()
            except ValueError as ve:
                logger.warning(
                    f"Invalid date for resident {resident.resident_id}: {str(ve)}"
                )
                db.session.rollback()
                continue

            detail = {
                "resident": resident,
                "floor_no": room.floor_no if room else None,
                "room_no": room.room_no if room else None,
                "bed_number": bed.bed_number if bed else None,
                "sharing_type": room.sharing_type if room else None,
                "total_paid": total_paid,
                "is_overdue": is_overdue,
            }
            resident_details.append(detail)

        if not residents:
            logger.info(f"No residents found for pg_id: {pg.pg_id}")

        if request.method == "POST":
            resident_id = form.resident_id.data if form.resident_id.data else None
            logger.info(
                f"Processing resident form for owner_mobile: {owner_mobile}, resident_id: {resident_id or 'New Resident'}"
            )
            logger.info(f"Form data: {request.form}")

            if not (
                form.name.data
                and form.contact_no.data
                and form.rent_amount.data
                and form.next_rent_due_date.data
            ):
                flash(
                    "Please fill all required fields (Name, Contact Number, Rent Amount, Next Rent Due Date).",
                    "danger",
                )
                return render_template(
                    "residents.html",
                    owner_mobile=owner_mobile,
                    pg=pg,
                    form=form,
                    resident_details=resident_details,
                    past_resident_details=[],
                )

            room_id = form.room_id.data
            bed_id = form.bed_id.data

            if room_id == 0:
                flash("Please select a valid room.", "danger")
                return render_template(
                    "residents.html",
                    owner_mobile=owner_mobile,
                    pg=pg,
                    form=form,
                    resident_details=resident_details,
                    past_resident_details=[],
                )

            if bed_id == 0:
                flash("Please select a valid bed.", "danger")
                return render_template(
                    "residents.html",
                    owner_mobile=owner_mobile,
                    pg=pg,
                    form=form,
                    resident_details=resident_details,
                    past_resident_details=[],
                )

            room = PGRooms.query.filter_by(room_id=room_id, pg_id=pg.pg_id).first()
            if not room:
                flash(
                    "Selected room does not exist or is not part of this PG.", "danger"
                )
                return render_template(
                    "residents.html",
                    owner_mobile=owner_mobile,
                    pg=pg,
                    form=form,
                    resident_details=resident_details,
                    past_resident_details=[],
                )

            bed = Beds.query.filter_by(bed_id=bed_id, room_id=room_id).first()
            if not bed:
                flash(
                    "Selected bed does not exist or is not in the selected room.",
                    "danger",
                )
                return render_template(
                    "residents.html",
                    owner_mobile=owner_mobile,
                    pg=pg,
                    form=form,
                    resident_details=resident_details,
                    past_resident_details=[],
                )

            existing_resident = Residents.query.filter(
                Residents.bed_id == bed_id, Residents.resident_id != resident_id
            ).first()
            if existing_resident:
                flash("Selected bed is already occupied by another resident.", "danger")
                return render_template(
                    "residents.html",
                    owner_mobile=owner_mobile,
                    pg=pg,
                    form=form,
                    resident_details=resident_details,
                    past_resident_details=[],
                )

            try:
                photo_file = form.photo.data
                document_file = form.document.data
                photo_path = None
                document_path = None

                # Only save new photo if provided
                if (
                    photo_file
                    and hasattr(photo_file, "filename")
                    and photo_file.filename
                ):
                    photo_filename = f"{form.contact_no.data}_photo_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{photo_file.filename.split('.')[-1]}"
                    photo_path = os.path.join("Uploads", photo_filename).replace(
                        "\\", "/"
                    )
                    photo_file.save(
                        os.path.join(app.config["UPLOAD_FOLDER"], photo_filename)
                    )
                else:
                    # Retain existing photo_path if editing
                    if resident_id:
                        resident = Residents.query.get(resident_id)
                        photo_path = resident.photo_path

                # Only save new document if provided
                if (
                    document_file
                    and hasattr(document_file, "filename")
                    and document_file.filename
                ):
                    document_filename = f"{form.contact_no.data}_doc_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{document_file.filename.split('.')[-1]}"
                    document_path = os.path.join("Uploads", document_filename).replace(
                        "\\", "/"
                    )
                    document_file.save(
                        os.path.join(app.config["UPLOAD_FOLDER"], document_filename)
                    )
                    logger.info(f"Document saved: {document_path}")
                else:
                    # Retain existing document_path if editing
                    if resident_id:
                        resident = Residents.query.get(resident_id)
                        document_path = resident.document_path

                next_rent_due_date = form.next_rent_due_date.data
                if isinstance(next_rent_due_date, str):
                    next_rent_due_date = date_parser(next_rent_due_date).date()

                if resident_id:
                    resident = Residents.query.get(resident_id)
                    if not resident:
                        flash("Resident not found.", "danger")
                        logger.error(f"Resident not found: {resident_id}")
                        return redirect(
                            url_for("manage_residents", owner_mobile=owner_mobile)
                        )

                    old_bed_id = resident.bed_id
                    if old_bed_id and old_bed_id != bed_id:
                        old_bed = Beds.query.get(old_bed_id)
                        old_room = old_bed.room if old_bed else None
                        if old_room:
                            old_room.available_beds += 1

                    resident.bed_id = bed_id
                    resident.name = form.name.data
                    resident.contact_no = form.contact_no.data
                    resident.email = form.email.data
                    resident.dob = form.dob.data
                    resident.gender = form.gender.data
                    resident.photo_path = photo_path
                    resident.document_type = form.document_type.data
                    resident.document_path = document_path
                    resident.emergency_contact = form.emergency_contact.data
                    resident.date_of_join = form.date_of_join.data
                    resident.leaving_date = (
                        form.leaving_date.data if form.leaving_date.data else None
                    )
                    resident.stay_type = form.stay_type.data
                    resident.accommodation_type = form.accommodation_type.data
                    resident.rent_amount = form.rent_amount.data
                    resident.advance_paid = form.advance_paid.data
                    resident.security_paid = form.security_paid.data
                    resident.notice_period_days = form.notice_period_days.data
                    resident.next_rent_due_date = next_rent_due_date
                    resident.is_rent_paid_this_month = form.is_rent_paid_this_month.data
                    resident.permanent_address = form.permanent_address.data
                    resident.town_city = form.town_city.data
                    resident.pincode = form.pincode.data
                    resident.district = form.district.data
                    resident.state = form.state.data

                    if bed_id != old_bed_id:
                        room.available_beds -= 1

                    db.session.commit()

                    # Check if leaving_date is set and in the past
                    if resident.leaving_date and resident.leaving_date <= date.today():
                        total_paid = sum(
                            payment.amount
                            for payment in Payments.query.filter_by(
                                resident_id=resident.resident_id, payment_type="Rent"
                            ).all()
                        )
                        past_resident = PastResidents(
                            pg_id=pg.pg_id,
                            resident_id=resident.resident_id,
                            name=resident.name,
                            contact_no=resident.contact_no,
                            email=resident.email,
                            dob=resident.dob,
                            gender=resident.gender,
                            photo_path=resident.photo_path,
                            document_type=resident.document_type,
                            document_path=resident.document_path,
                            emergency_contact=resident.emergency_contact,
                            date_of_join=resident.date_of_join,
                            leaving_date=resident.leaving_date,
                            stay_type=resident.stay_type,
                            accommodation_type=resident.accommodation_type,
                            rent_amount=resident.rent_amount,
                            advance_paid=resident.advance_paid,
                            security_paid=resident.security_paid,
                            notice_period_days=resident.notice_period_days,
                            next_rent_due_date=resident.next_rent_due_date,
                            is_rent_paid_this_month=resident.is_rent_paid_this_month,
                            permanent_address=resident.permanent_address,
                            town_city=resident.town_city,
                            pincode=resident.pincode,
                            district=resident.district,
                            state=resident.state,
                            floor_no=room.floor_no if room else None,
                            room_no=room.room_no if room else None,
                            bed_number=bed.bed_number if bed else None,
                            sharing_type=room.sharing_type if room else None,
                            total_paid=total_paid,
                        )
                        db.session.add(past_resident)
                        room.available_beds += 1
                        db.session.delete(resident)
                        db.session.commit()
                        flash(
                            f"Resident {resident.name} checked out and moved to past residents.",
                            "success",
                        )
                        logger.info(
                            f"Resident checked out: {resident.name}, ID: {resident.resident_id}"
                        )
                        return redirect(
                            url_for("manage_residents", owner_mobile=owner_mobile)
                        )

                    flash(f"Resident {resident.name} updated successfully.", "success")
                    logger.info(f"Resident updated: {resident.name}, ID: {resident_id}")
                else:
                    resident = Residents(
                        pg_id=pg.pg_id,
                        bed_id=bed_id,
                        name=form.name.data,
                        contact_no=form.contact_no.data,
                        email=form.email.data,
                        dob=form.dob.data,
                        gender=form.gender.data,
                        photo_path=photo_path,
                        document_type=form.document_type.data,
                        document_path=document_path,
                        emergency_contact=form.emergency_contact.data,
                        date_of_join=form.date_of_join.data,
                        leaving_date=(
                            form.leaving_date.data if form.leaving_date.data else None
                        ),
                        stay_type=form.stay_type.data,
                        accommodation_type=form.accommodation_type.data,
                        rent_amount=form.rent_amount.data,
                        advance_paid=form.advance_paid.data,
                        security_paid=form.security_paid.data,
                        notice_period_days=form.notice_period_days.data,
                        next_rent_due_date=next_rent_due_date,
                        is_rent_paid_this_month=form.is_rent_paid_this_month.data,
                        permanent_address=form.permanent_address.data,
                        town_city=form.town_city.data,
                        pincode=form.pincode.data,
                        district=form.district.data,
                        state=form.state.data,
                    )
                    db.session.add(resident)
                    room.available_beds -= 1
                    db.session.commit()

                    # ================================
                    # SEND REGISTRATION CONFIRMATION EMAIL
                    # ================================

                    try:

                        if resident.email:

                            logger.info(
                                f"Sending registration email to " f"{resident.email}"
                            )

                            # Room / Bed Details
                            resident_bed = resident.bed
                            resident_room = resident_bed.room if resident_bed else None

                            # Email Body
                            email_body = f"""
                    Hi {resident.name},

                    Welcome to {pg.pg_name}!

                    Your registration has been successfully completed.

                    ===============================
                    RESIDENT REGISTRATION DETAILS
                    ===============================

                    Resident Name:
                    {resident.name}

                    Contact Number:
                    {resident.contact_no}

                    Email:
                    {resident.email or "-"}

                    Gender:
                    {resident.gender or "-"}

                    Date of Birth:
                    {resident.dob or "-"}

                    Emergency Contact:
                    {resident.emergency_contact or "-"}

                    ===============================
                    ACCOMMODATION DETAILS
                    ===============================

                    Floor Number:
                    {resident_room.floor_no if resident_room else "-"}

                    Room Number:
                    {resident_room.room_no if resident_room else "-"}

                    Bed Number:
                    {resident_bed.bed_number if resident_bed else "-"}

                    Sharing Type:
                    {resident_room.sharing_type if resident_room else "-"}

                    Accommodation Type:
                    {resident.accommodation_type or "-"}

                    Stay Type:
                    {resident.stay_type or "-"}

                    Date of Join:
                    {resident.date_of_join or "-"}

                    Next Rent Due Date:
                    {resident.next_rent_due_date or "-"}

                    ===============================
                    PAYMENT DETAILS
                    ===============================

                    Monthly Rent:
                    ₹{resident.rent_amount or 0.0}

                    Advance Paid:
                    ₹{resident.advance_paid or 0.0}

                    Security Deposit:
                    ₹{resident.security_paid or 0.0}

                    ===============================
                    PG DETAILS
                    ===============================

                    PG Name:
                    {pg.pg_name}

                    Manager Name:
                    {pg.manager_name}

                    Manager Contact:
                    {pg.manager_mobile}

                    PG Address:
                    {pg.address}

                    ===============================

                    Thank you for choosing {pg.pg_name}.

                    We wish you a comfortable stay.

                    Regards,
                    {pg.pg_name} Management
                            """

                            # Send Email
                            send_email_notification(
                                recipient_email=resident.email,
                                subject=(
                                    f"Welcome to "
                                    f"{pg.pg_name} - "
                                    f"Registration Successful"
                                ),
                                body=email_body,
                            )

                            logger.info(
                                f"Registration email sent to " f"{resident.email}"
                            )

                    except Exception as email_error:

                        logger.error(
                            f"Resident registration email error: "
                            f"{str(email_error)}",
                            exc_info=True,
                        )

                    if resident.leaving_date and resident.leaving_date <= date.today():
                        total_paid = sum(
                            payment.amount
                            for payment in Payments.query.filter_by(
                                resident_id=resident.resident_id, payment_type="Rent"
                            ).all()
                        )
                        past_resident = PastResidents(
                            pg_id=pg.pg_id,
                            resident_id=resident.resident_id,
                            name=resident.name,
                            contact_no=resident.contact_no,
                            email=resident.email,
                            dob=resident.dob,
                            gender=resident.gender,
                            photo_path=resident.photo_path,
                            document_type=resident.document_type,
                            document_path=resident.document_path,
                            emergency_contact=resident.emergency_contact,
                            date_of_join=resident.date_of_join,
                            leaving_date=resident.leaving_date,
                            stay_type=resident.stay_type,
                            accommodation_type=resident.accommodation_type,
                            rent_amount=resident.rent_amount,
                            advance_paid=resident.advance_paid,
                            security_paid=resident.security_paid,
                            notice_period_days=resident.notice_period_days,
                            next_rent_due_date=resident.next_rent_due_date,
                            is_rent_paid_this_month=resident.is_rent_paid_this_month,
                            permanent_address=resident.permanent_address,
                            town_city=resident.town_city,
                            pincode=resident.pincode,
                            district=resident.district,
                            state=resident.state,
                            floor_no=room.floor_no if room else None,
                            room_no=room.room_no if room else None,
                            bed_number=bed.bed_number if bed else None,
                            sharing_type=room.sharing_type if room else None,
                            total_paid=total_paid,
                        )
                        db.session.add(past_resident)
                        room.available_beds += 1
                        db.session.delete(resident)
                        db.session.commit()
                        flash(
                            f"Resident {resident.name} checked out and moved to past residents.",
                            "success",
                        )
                        logger.info(
                            f"Resident checked out: {resident.name}, ID: {resident.resident_id}"
                        )
                        return redirect(
                            url_for("manage_residents", owner_mobile=owner_mobile)
                        )

                    flash(f"Resident {resident.name} added successfully.", "success")
                    logger.info(
                        f"New resident added: {resident.name}, ID: {resident.resident_id}"
                    )

                return redirect(url_for("manage_residents", owner_mobile=owner_mobile))

            except Exception as e:
                db.session.rollback()
                flash(f"Error adding/updating resident: {str(e)}", "danger")
                logger.error(f"Error in resident form processing: {str(e)}")
                return render_template(
                    "residents.html",
                    owner_mobile=owner_mobile,
                    pg=pg,
                    form=form,
                    resident_details=resident_details,
                    past_resident_details=[],
                )

        past_residents = PastResidents.query.filter_by(pg_id=pg.pg_id).all()
        past_resident_details = []
        for pr in past_residents:
            detail = {
                "resident": pr,
                "floor_no": pr.floor_no,
                "room_no": pr.room_no,
                "bed_number": pr.bed_number,
                "sharing_type": pr.sharing_type,
                "total_paid": pr.total_paid,
                "is_overdue": False,
            }
            past_resident_details.append(detail)

        return render_template(
            "residents.html",
            owner_mobile=owner_mobile,
            pg=pg,
            form=form,
            resident_details=resident_details,
            past_resident_details=past_resident_details,
        )

    except Exception as e:
        logger.error(f"Manage residents error: {str(e)}")
        flash(f"Error loading residents page: {str(e)}", "danger")
        return redirect(url_for("index"))


@app.route("/past_residents/<owner_mobile>", methods=["GET"])
def past_residents(owner_mobile):
    if "owner_mobile" not in session or session["owner_mobile"] != owner_mobile:
        flash("Please log in to access past residents.", "danger")
        logger.warning(f"Unauthorized access attempt to past residents: {owner_mobile}")
        return redirect(url_for("login"))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash("PG not found.", "danger")
            logger.error(f"PG not found for owner_mobile: {owner_mobile}")
            return redirect(url_for("index"))

        query = PastResidents.query.filter_by(pg_id=pg.pg_id)
        search_name = request.args.get("search_name", "")
        filter_floor = request.args.get("filter_floor", type=int, default=None)
        filter_room = request.args.get("filter_room", "")

        if search_name:
            query = query.filter(PastResidents.name.ilike(f"%{search_name}%"))
        if filter_floor is not None:
            query = query.filter(PastResidents.floor_no == filter_floor)
        if filter_room:
            query = query.filter(PastResidents.room_no == filter_room)

        past_residents = query.all()
        past_resident_details = []
        for pr in past_residents:
            total_paid = pr.total_paid if pr.total_paid is not None else 0.0

            # ✅ Add security paid to the total
            total_paid += float(pr.security_paid or 0)
            detail = {
                "resident": pr,
                "floor_no": pr.floor_no if pr.floor_no is not None else "-",
                "room_no": pr.room_no if pr.room_no else "-",
                "bed_number": pr.bed_number if pr.bed_number is not None else "-",
                "sharing_type": pr.sharing_type if pr.sharing_type else "-",
                "total_paid": pr.total_paid if pr.total_paid is not None else 0.0,
            }
            past_resident_details.append(detail)

        unique_rooms = (
            db.session.query(PastResidents.room_no)
            .filter_by(pg_id=pg.pg_id)
            .distinct()
            .all()
        )
        unique_rooms = [room.room_no for room in unique_rooms if room.room_no]

        return render_template(
            "past_residents.html",
            pg=pg,
            owner_mobile=owner_mobile,
            past_resident_details=past_resident_details,
            unique_rooms=unique_rooms,
            filter_floor=filter_floor,  # Pass the converted filter_floor to the template
            filter_room=filter_room,
            search_name=search_name,
        )

    except Exception as e:
        logger.error(f"Error loading past residents: {str(e)}", exc_info=True)
        flash(f"Error loading past residents: {str(e)}", "danger")
        return redirect(
            url_for("manage_residents", owner_mobile=owner_mobile)
        )  # Fixed redirect to 'manage_residents'


@app.route("/pg/<owner_mobile>/export_past_residents", methods=["GET"])
def export_past_residents(owner_mobile):
    if "owner_mobile" not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            logger.error(f"PG not found for owner_mobile: {owner_mobile}")
            return jsonify({"success": False, "error": "PG not found"}), 404

        past_residents = PastResidents.query.filter_by(pg_id=pg.pg_id).all()
        past_data = []
        for resident in past_residents:
            past_data.append(
                {
                    "Past Resident ID": resident.past_resident_id or "-",
                    "Resident ID": resident.resident_id or "-",
                    "Name": resident.name or "-",
                    "Contact No": resident.contact_no or "-",
                    "Email": resident.email or "-",
                    "DOB": resident.dob.strftime("%Y-%m-%d") if resident.dob else "-",
                    "Gender": resident.gender or "-",
                    "Photo Path": resident.photo_path or "-",
                    "Document Type": resident.document_type or "-",
                    "Document Path": resident.document_path or "-",
                    "Emergency Contact": resident.emergency_contact or "-",
                    "Date of Join": (
                        resident.date_of_join.strftime("%Y-%m-%d")
                        if resident.date_of_join
                        else "-"
                    ),
                    "Leaving Date": (
                        resident.leaving_date.strftime("%Y-%m-%d")
                        if resident.leaving_date
                        else "-"
                    ),
                    "Stay Type": resident.stay_type or "-",
                    "Accommodation Type": resident.accommodation_type or "-",
                    "Rent Amount": (
                        f"{float(resident.rent_amount):.2f}"
                        if resident.rent_amount is not None
                        else "0.00"
                    ),
                    "Advance Paid": (
                        f"{float(resident.advance_paid):.2f}"
                        if resident.advance_paid is not None
                        else "0.00"
                    ),
                    "Security Paid": (
                        f"{float(resident.security_paid):.2f}"
                        if resident.security_paid is not None
                        else "0.00"
                    ),
                    "Notice Period Days": resident.notice_period_days or "-",
                    "Next Rent Due Date": (
                        resident.next_rent_due_date.strftime("%Y-%m-%d")
                        if resident.next_rent_due_date
                        else "-"
                    ),
                    "Rent Paid This Month": (
                        "Yes" if resident.is_rent_paid_this_month else "No"
                    ),
                    "Permanent Address": resident.permanent_address or "-",
                    "Town/City": resident.town_city or "-",
                    "Pincode": resident.pincode or "-",
                    "District": resident.district or "-",
                    "State": resident.state or "-",
                    "Floor No": (
                        resident.floor_no if resident.floor_no is not None else "-"
                    ),
                    "Room No": resident.room_no or "-",
                    "Bed Number": (
                        resident.bed_number if resident.bed_number is not None else "-"
                    ),
                    "Sharing Type": resident.sharing_type or "-",
                    "security_paid": resident.security_paid,
                    "Total Paid": f"{float((resident.total_paid or 0) + (resident.security_paid or 0)):.2f}",
                }
            )

        output = BytesIO()
        with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
            df_past = pd.DataFrame(past_data) if past_data else pd.DataFrame()
            df_past.to_excel(writer, sheet_name="Past Residents", index=False)

            workbook = writer.book
            worksheet = writer.sheets["Past Residents"]
            header_format = workbook.add_format(
                {
                    "bold": True,
                    "bg_color": "#D3E0EA",
                    "border": 1,
                    "align": "center",
                    "valign": "vcenter",
                }
            )
            cell_format = workbook.add_format(
                {"border": 1, "align": "left", "valign": "vcenter"}
            )
            for col_num, value in enumerate(df_past.columns.values):
                worksheet.write(0, col_num, value, header_format)
            for row_num in range(1, len(df_past) + 1):
                for col_num in range(len(df_past.columns)):
                    worksheet.write(
                        row_num,
                        col_num,
                        df_past.iloc[row_num - 1, col_num],
                        cell_format,
                    )

        output.seek(0)
        return send_file(
            output,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=f'PG_{owner_mobile}_Past_Residents_{date.today().strftime("%Y%m%d")}.xlsx',
        )

    except Exception as e:
        logger.error(f"Export past residents error: {str(e)}", exc_info=True)
        flash(f"Error exporting past residents: {str(e)}", "danger")
        return redirect(url_for("past_residents", owner_mobile=owner_mobile))


# Add export_residents route
@app.route("/pg/<owner_mobile>/export_residents", methods=["GET"])
def export_residents(owner_mobile):
    if "owner_mobile" not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"success": False, "error": "PG not found"}), 404

        # Fetch current residents
        current_residents = Residents.query.filter_by(pg_id=pg.pg_id).all()
        current_data = []
        for resident in current_residents:
            bed = resident.bed
            room = bed.room if bed else None
            current_data.append(
                {
                    "Resident ID": resident.resident_id,
                    "Name": resident.name,
                    "Contact No": resident.contact_no,
                    "Email": resident.email,
                    "DOB": resident.dob,
                    "Gender": resident.gender,
                    "Photo Path": resident.photo_path,
                    "Document Type": resident.document_type,
                    "Document Path": resident.document_path,
                    "Emergency Contact": resident.emergency_contact,
                    "Date of Join": resident.date_of_join,
                    "Leaving Date": (
                        resident.leaving_date.strftime("%Y-%m-%d")
                        if resident.leaving_date
                        else None
                    ),
                    "Stay Type": resident.stay_type,
                    "Accommodation Type": resident.accommodation_type,
                    "Rent Amount": resident.rent_amount,
                    "Advance Paid": resident.advance_paid,
                    "Security Paid": resident.security_paid,
                    "Notice Period Days": resident.notice_period_days,
                    "Next Rent Due Date": resident.next_rent_due_date,
                    "Rent Paid This Month": resident.is_rent_paid_this_month,
                    "Permanent Address": resident.permanent_address,
                    "Town/City": resident.town_city,
                    "Pincode": resident.pincode,
                    "District": resident.district,
                    "State": resident.state,
                    "Floor No": room.floor_no if room else None,
                    "Room No": room.room_no if room else None,
                    "Bed Number": bed.bed_number if bed else None,
                    "Sharing Type": room.sharing_type if room else None,
                }
            )

        # Fetch past residents
        past_residents = PastResidents.query.filter_by(pg_id=pg.pg_id).all()
        past_data = []
        for resident in past_residents:
            total_paid = (resident.total_rent_paid or 0) + (resident.security_paid or 0)
            past_data.append(
                {
                    "Past Resident ID": resident.past_resident_id,
                    "Resident ID": resident.resident_id,
                    "Name": resident.name,
                    "Contact No": resident.contact_no,
                    "Email": resident.email,
                    "DOB": resident.dob.strftime("%Y-%m-%d") if resident.dob else None,
                    "Gender": resident.gender,
                    "Photo Path": resident.photo_path,
                    "Document Type": resident.document_type,
                    "Document Path": resident.document_path,
                    "Emergency Contact": resident.emergency_contact,
                    "Date of Join": (
                        resident.date_of_join.strftime("%Y-%m-%d")
                        if resident.date_of_join
                        else None
                    ),
                    "Leaving Date": (
                        resident.leaving_date.strftime("%Y-%m-%d")
                        if resident.leaving_date
                        else None
                    ),
                    "Stay Type": resident.stay_type,
                    "Accommodation Type": resident.accommodation_type,
                    "Rent Amount": resident.rent_amount,
                    "Advance Paid": resident.advance_paid,
                    "Security Paid": resident.security_paid,
                    "Notice Period Days": resident.notice_period_days,
                    "Next Rent Due Date": (
                        resident.next_rent_due_date.strftime("%Y-%m-%d")
                        if resident.next_rent_due_date
                        else None
                    ),
                    "Rent Paid This Month": resident.is_rent_paid_this_month,
                    "Permanent Address": resident.permanent_address,
                    "Town/City": resident.town_city,
                    "Pincode": resident.pincode,
                    "District": resident.district,
                    "State": resident.state,
                    "Floor No": resident.floor_no,
                    "Room No": resident.room_no,
                    "Bed Number": resident.bed_number,
                    "Sharing Type": resident.sharing_type,
                    "Total Paid": resident.total_paid,
                }
            )

        # Create Excel file with two sheets
        output = BytesIO()
        with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
            # Current Residents sheet
            if current_data:
                df_current = pd.DataFrame(current_data)
                df_current.to_excel(writer, sheet_name="Current Residents", index=False)
            else:
                pd.DataFrame().to_excel(
                    writer, sheet_name="Current Residents", index=False
                )

            # Past Residents sheet
            if past_data:
                df_past = pd.DataFrame(past_data)
                df_past.to_excel(writer, sheet_name="Past Residents", index=False)
            else:
                pd.DataFrame().to_excel(
                    writer, sheet_name="Past Residents", index=False
                )

        output.seek(0)
        return send_file(
            output,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=f'PG_{owner_mobile}_Residents_{date.today().strftime("%Y%m%d")}.xlsx',
        )

    except Exception as e:
        logger.error(f"Export residents error: {str(e)}")
        flash("Error exporting residents.", "danger")
        return redirect(url_for("manage_residents", owner_mobile=owner_mobile))


@app.route("/pg/<owner_mobile>/get_rooms/<int:floor_no>", methods=["GET"])
def get_rooms(owner_mobile, floor_no):
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"error": "PG not found"}), 404

        rooms = PGRooms.query.filter_by(pg_id=pg.pg_id, floor_no=floor_no).all()

        rooms_data = [
            {
                "room_id": room.room_id,
                "room_no": room.room_no,
                "sharing_type": room.sharing_type,
                "total_beds": room.total_beds,
                "available_beds": room.available_beds,
            }
            for room in rooms
        ]

        return jsonify({"rooms": rooms_data})

    except Exception as e:
        logger.error(f"Error getting rooms: {str(e)}")
        return jsonify({"error": "Failed to load rooms"}), 500


@app.route("/pg/<owner_mobile>/get_beds/<int:room_id>", methods=["GET"])
def get_beds(owner_mobile, room_id):
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            logger.error(f"PG not found for owner_mobile: {owner_mobile}")
            return jsonify({"beds": []}), 404
        resident_id = request.args.get("resident_id", type=int)
        beds = (
            Beds.query.filter(Beds.room_id == room_id)
            .outerjoin(Residents, Beds.bed_id == Residents.bed_id)
            .filter(
                (Residents.resident_id == None) | (Residents.resident_id == resident_id)
            )
            .all()
        )
        logger.info(f"Retrieved {len(beds)} beds for room_id: {room_id}")
        return jsonify(
            {
                "beds": [
                    {"bed_id": bed.bed_id, "bed_number": bed.bed_number} for bed in beds
                ]
            }
        )
    except Exception as e:
        logger.error(f"Get beds error: {str(e)}")
        return jsonify({"beds": []}), 500


@app.route("/pg/<owner_mobile>/get_rent/<int:room_id>", methods=["GET"])
def get_rent(owner_mobile, room_id):
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"rent_amount": 0.0}), 404
        room = db.session.get(PGRooms, room_id)
        if not room:
            return jsonify({"rent_amount": 0.0}), 404
        sharing_prices = json.loads(pg.sharing_prices) if pg.sharing_prices else {}
        rent_amount = sharing_prices.get(str(room.sharing_type), 0.0)
        return jsonify({"rent_amount": rent_amount})
    except Exception as e:
        logger.error(f"Get rent error: {str(e)}")
        return jsonify({"rent_amount": 0.0}), 500


@app.route("/pg/<owner_mobile>/payments", methods=["GET"])
def payments(owner_mobile):
    """Main payments management page"""
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash("PG not found.", "danger")
            return redirect(url_for("index"))

        # Get filter parameters with defaults
        period = request.args.get("period", "all")
        year = request.args.get("year", datetime.now().year, type=int)
        month = request.args.get("month", datetime.now().month, type=int)

        # Debug logging
        logger.info(f"Payments filter - Period: {period}, Year: {year}, Month: {month}")

        # Calculate payment statistics
        stats = get_payment_statistics(pg.pg_id, period, year, month)

        # Get all payments data
        payments_data = get_all_payments_data(pg.pg_id, period, year, month)

        # Debug logging
        logger.info(
            f"Payments data counts - All: {len(payments_data['all_payments'])}, Pending: {len(payments_data['pending_payments'])}, Security: {len(payments_data['security_deposits'])}, Advance: {len(payments_data['advance_deposits'])}"
        )

        # Get available years for filter
        available_years = get_available_years(pg.pg_id)
        if not available_years:
            available_years = [datetime.now().year]

        return render_template(
            "payments.html",
            pg=pg,
            owner_mobile=owner_mobile,
            stats=stats,
            payments_data=payments_data,
            period=period,
            year=year,
            month=month,
            available_years=available_years,
            month_name=month_name,
            today=datetime.now().date(),
        )

    except Exception as e:
        logger.error(f"Payments page error: {str(e)}", exc_info=True)
        flash("Error loading payments page.", "danger")
        return redirect(url_for("index"))


@app.route("/pg/<owner_mobile>/payments/debug")
def payments_debug(owner_mobile):
    """Debug route to check payments data"""
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        return "PG not found"

    # Check current residents
    current_residents = Residents.query.filter_by(pg_id=pg.pg_id).all()
    resident_data = []

    for resident in current_residents:
        resident_data.append(
            {
                "id": resident.resident_id,
                "name": resident.name,
                "rent_amount": resident.rent_amount,
                "security_paid": resident.security_paid,
                "advance_paid": resident.advance_paid,
                "next_rent_due_date": resident.next_rent_due_date,
                "date_of_join": resident.date_of_join,
                "type": type(resident.next_rent_due_date).__name__,
            }
        )

    # Check payments
    payments = Payments.query.filter_by(pg_id=pg.pg_id, payment_type="Rent").all()
    payment_data = []

    for payment in payments:
        payment_data.append(
            {
                "id": payment.payment_id,
                "resident_id": payment.resident_id,
                "amount": payment.amount,
                "date": payment.payment_date,
                "method": payment.payment_method,
            }
        )

    return jsonify(
        {
            "current_residents": resident_data,
            "payments": payment_data,
            "total_residents": len(current_residents),
            "total_payments": len(payments),
        }
    )


def get_payment_statistics(pg_id, period="all", year=None, month=None):
    """Calculate payment statistics for the given period"""
    try:
        logger.info(
            f"Calculating stats for PG {pg_id}, period: {period}, year: {year}, month: {month}"
        )

        # Get all residents (current and past)
        current_residents = Residents.query.filter_by(pg_id=pg_id).all()
        past_residents = PastResidents.query.filter_by(pg_id=pg_id).all()

        logger.info(
            f"Found {len(current_residents)} current residents and {len(past_residents)} past residents"
        )

        # Calculate date range based on period
        today = datetime.now().date()
        start_date = None
        end_date = None

        if period == "month" and year and month:
            start_date = date(year, month, 1)
            end_date = (start_date + relativedelta(months=1)) - timedelta(days=1)
        elif period == "year" and year:
            start_date = date(year, 1, 1)
            end_date = date(year, 12, 31)

        logger.info(f"Date range: {start_date} to {end_date}")

        # Initialize totals
        total_rent = 0.0
        current_month_rent = 0.0
        pending_rent = 0.0
        total_security = 0.0
        total_advance = 0.0

        # Process current residents
        for resident in current_residents:
            logger.info(
                f"Processing current resident: {resident.name}, Rent: {resident.rent_amount}"
            )

            resident_rent = float(resident.rent_amount or 0)

            # Check rent payments for current resident
            payments_query = Payments.query.filter(
                Payments.resident_id == resident.resident_id,
                Payments.payment_type == "Rent",
            )

            if start_date and end_date:
                payments_query = payments_query.filter(
                    Payments.payment_date.between(start_date, end_date)
                )

            resident_payments = payments_query.all()
            resident_total_rent = sum(float(p.amount) for p in resident_payments)
            total_rent += resident_total_rent

            logger.info(
                f"Resident {resident.name} rent payments: {len(resident_payments)}, Total: {resident_total_rent}"
            )

            # Check if rent is paid for current month
            current_month_start = today.replace(day=1)
            current_month_paid = Payments.query.filter(
                Payments.resident_id == resident.resident_id,
                Payments.payment_type == "Rent",
                Payments.payment_date >= current_month_start,
                Payments.payment_date <= today,
            ).first()

            if current_month_paid:
                current_month_rent += resident_rent
            else:
                pending_rent += resident_rent

            # Add security and advance deposits
            total_security += float(resident.security_paid or 0)
            total_advance += float(resident.advance_paid or 0)

        # Process past residents
        for past_resident in past_residents:
            logger.info(f"Processing past resident: {past_resident.name}")

            # Add past resident's total paid (which includes rent)
            total_rent += float(past_resident.total_paid or 0)
            total_security += float(past_resident.security_paid or 0)
            total_advance += float(past_resident.advance_paid or 0)

        # Subtract refunded advances
        refund_query = Payments.query.filter(
            Payments.pg_id == pg_id, Payments.payment_type == "Advance Refund"
        )

        if start_date and end_date:
            refund_query = refund_query.filter(
                Payments.payment_date.between(start_date, end_date)
            )

        refunded_advances = (
            refund_query.with_entities(func.sum(Payments.amount)).scalar() or 0
        )
        total_advance -= float(refunded_advances)

        stats = {
            "total_rent_collected": total_rent,
            "current_month_rent": current_month_rent,
            "pending_rent": pending_rent,
            "total_security_deposit": total_security,
            "total_advance_deposit": total_advance,
            "period": period,
            "year": year,
            "month": month,
        }

        logger.info(f"Final stats: {stats}")
        return stats

    except Exception as e:
        logger.error(f"Payment statistics error: {str(e)}", exc_info=True)
        return {
            "total_rent_collected": 0.0,
            "current_month_rent": 0.0,
            "pending_rent": 0.0,
            "total_security_deposit": 0.0,
            "total_advance_deposit": 0.0,
            "period": period,
            "year": year,
            "month": month,
        }


@app.route("/pg/<owner_mobile>/payments/export", methods=["GET"])
def export_payments(owner_mobile):
    """Export payments data to Excel"""
    if "owner_mobile" not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"success": False, "error": "PG not found"}), 404

        period = request.args.get("period", "all")
        year = request.args.get("year", "")
        month = request.args.get("month", "")

        # Get all payments data
        payments_data = get_all_payments_data(
            pg.pg_id, period, year, month, export=True
        )

        # Create Excel workbook
        output = BytesIO()
        with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
            # All Payments sheet
            if payments_data["all_payments"]:
                df_all = pd.DataFrame(payments_data["all_payments"])
                df_all.to_excel(writer, sheet_name="All Payments", index=False)

            # Pending Payments sheet
            if payments_data["pending_payments"]:
                df_pending = pd.DataFrame(payments_data["pending_payments"])
                df_pending.to_excel(writer, sheet_name="Pending Payments", index=False)

            # Security Deposits sheet
            if payments_data["security_deposits"]:
                df_security = pd.DataFrame(payments_data["security_deposits"])
                df_security.to_excel(
                    writer, sheet_name="Security Deposits", index=False
                )

            # Advance Deposits sheet
            if payments_data["advance_deposits"]:
                df_advance = pd.DataFrame(payments_data["advance_deposits"])
                df_advance.to_excel(writer, sheet_name="Advance Deposits", index=False)

            # Payment Summary sheet
            summary_data = get_payment_statistics(
                pg.pg_id, period, year, month, for_export=True
            )
            df_summary = pd.DataFrame([summary_data])
            df_summary.to_excel(writer, sheet_name="Payment Summary", index=False)

        output.seek(0)
        filename = (
            f"PG_Payments_{pg.pg_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        )

        return send_file(
            output,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=filename,
        )

    except Exception as e:
        logger.error(f"Export payments error: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/pg/<owner_mobile>/payments/paginated", methods=["GET"])
def get_paginated_payments(owner_mobile):
    """Get paginated payments data"""
    if "owner_mobile" not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"success": False, "error": "PG not found"}), 404

        page = request.args.get("page", 1, type=int)
        per_page = request.args.get("per_page", 10, type=int)
        payment_type = request.args.get(
            "type", "all"
        )  # all, pending, security, advance
        search = request.args.get("search", "")

        # Build query based on payment type
        if payment_type == "all":
            payments_data = get_all_payments_paginated(pg.pg_id, page, per_page, search)
        elif payment_type == "pending":
            payments_data = get_pending_payments_paginated(
                pg.pg_id, page, per_page, search
            )
        elif payment_type == "security":
            payments_data = get_security_deposits_paginated(
                pg.pg_id, page, per_page, search
            )
        elif payment_type == "advance":
            payments_data = get_advance_deposits_paginated(
                pg.pg_id, page, per_page, search
            )
        else:
            return jsonify({"success": False, "error": "Invalid payment type"}), 400

        return jsonify(
            {
                "success": True,
                "data": payments_data["data"],
                "pagination": payments_data["pagination"],
            }
        )

    except Exception as e:
        logger.error(f"Paginated payments error: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


# Helper functions for payments
def get_payment_statistics(
    pg_id, period="month", year=None, month=None, for_export=False
):
    """Calculate payment statistics for the given period"""
    try:
        # Base query for current residents
        current_residents = Residents.query.filter_by(pg_id=pg_id).all()
        past_residents = PastResidents.query.filter_by(pg_id=pg_id).all()

        # Calculate date range based on period
        today = datetime.now().date()
        if period == "month" and year and month:
            start_date = date(int(year), int(month), 1)
            end_date = (start_date + relativedelta(months=1)) - timedelta(days=1)
        elif period == "year" and year:
            start_date = date(int(year), 1, 1)
            end_date = date(int(year), 12, 31)
        else:  # all time
            start_date = None
            end_date = None

        # Total Rent Collected (including past residents)
        total_rent = 0
        current_month_rent = 0
        pending_rent = 0

        # =====================================================
        # CURRENT MONTH RENT COLLECTION
        # Includes current + vacated residents payments
        # =====================================================

        current_month_start = today.replace(day=1)

        # Current residents payments
        current_payments = (
            db.session.query(func.sum(Payments.amount))
            .filter(
                Payments.pg_id == pg_id,
                Payments.payment_type == "Rent",
                Payments.payment_date >= current_month_start,
                Payments.payment_date <= today,
            )
            .scalar()
            or 0
        )

        # Vacated residents payments
        past_payments = (
            db.session.query(func.sum(PastPayments.amount))
            .filter(
                PastPayments.pg_id == pg_id,
                PastPayments.payment_type == "Rent",
                PastPayments.payment_date >= current_month_start,
                PastPayments.payment_date <= today,
            )
            .scalar()
            or 0
        )

        # Final current month rent
        current_month_rent = float(current_payments) + float(past_payments)

        # =====================================================
        # PENDING RENT
        # =====================================================

        for resident in current_residents:

            resident_rent = float(resident.rent_amount or 0)

            current_month_paid = Payments.query.filter(
                Payments.resident_id == resident.resident_id,
                Payments.payment_type == "Rent",
                Payments.payment_date >= current_month_start,
                Payments.payment_date <= today,
            ).first()

            if not current_month_paid:
                pending_rent += resident_rent

            # Total rent (filtered by period)
            if start_date and end_date:
                period_payments = Payments.query.filter(
                    Payments.resident_id == resident.resident_id,
                    Payments.payment_type == "Rent",
                    Payments.payment_date >= start_date,
                    Payments.payment_date <= end_date,
                ).all()
                total_rent += sum(float(p.amount) for p in period_payments)
            else:
                all_payments = Payments.query.filter_by(
                    resident_id=resident.resident_id, payment_type="Rent"
                ).all()
                total_rent += sum(float(p.amount) for p in all_payments)

        # Add past residents' rent
        for past_resident in past_residents:
            if start_date and end_date:
                # For past residents, we use the total_paid field which includes rent
                if (
                    past_resident.date_of_join
                    and past_resident.leaving_date
                    and past_resident.date_of_join <= end_date
                    and past_resident.leaving_date >= start_date
                ):
                    total_rent += float(past_resident.total_paid or 0)
            else:
                total_rent += float(past_resident.total_paid or 0)

        # Security Deposits
        total_security = sum(float(r.security_paid or 0) for r in current_residents)
        total_security += sum(float(pr.security_paid or 0) for pr in past_residents)

        # Advance Deposits (refundable)
        # Current residents
        total_advance = sum(float(r.advance_paid or 0) for r in current_residents)

        # Past residents whose advance still not refunded
        total_advance += sum(
            float((pr.advance_paid or 0) - (pr.advance_refunded or 0))
            for pr in past_residents
            if float((pr.advance_paid or 0) - (pr.advance_refunded or 0)) > 0
        )

        # Subtract refunded advances
        refunded_advances = (
            db.session.query(func.sum(Payments.amount))
            .filter(Payments.pg_id == pg_id, Payments.payment_type == "Advance Refund")
            .scalar()
            or 0
        )
        total_advance -= float(refunded_advances)

        stats = {
            "total_rent_collected": total_rent,
            "current_month_rent": current_month_rent,
            "pending_rent": pending_rent,
            "total_security_deposit": total_security,
            "total_advance_deposit": total_advance,
            "period": period,
            "year": year,
            "month": month,
        }

        if for_export:
            stats["current_residents_count"] = len(current_residents)
            stats["past_residents_count"] = len(past_residents)
            stats["refunded_advances"] = float(refunded_advances)

        return stats

    except Exception as e:
        logger.error(f"Payment statistics error: {str(e)}")
        return {}


def get_all_payments_data(pg_id, period, year, month, export=False, **kwargs):
    """Get comprehensive payments data"""
    try:
        logger.info(f"Getting payments data for PG {pg_id}")

        # Calculate date range
        today = datetime.now().date()
        start_date = None
        end_date = None

        if period == "month" and year and month:
            start_date = date(year, month, 1)
            end_date = (start_date + relativedelta(months=1)) - timedelta(days=1)
        elif period == "year" and year:
            start_date = date(year, 1, 1)
            end_date = date(year, 12, 31)

        # =====================================================
        # 1. ALL PAYMENTS
        # Current + Past + Advance Refunds
        # =====================================================

        all_payments = []

        # -----------------------------------------------------
        # CURRENT RESIDENT PAYMENTS
        # -----------------------------------------------------

        current_payments_query = (
            db.session.query(
                Payments.payment_id,
                Payments.resident_id,
                Residents.name.label("resident_name"),
                PGRooms.room_no,
                Beds.bed_number,
                Payments.amount,
                Payments.payment_date,
                Payments.payment_method,
                Payments.payment_type,
                Residents.contact_no,
            )
            .join(Residents, Payments.resident_id == Residents.resident_id)
            .outerjoin(Beds, Residents.bed_id == Beds.bed_id)
            .outerjoin(PGRooms, Beds.room_id == PGRooms.room_id)
            .filter(Payments.pg_id == pg_id)
        )

        if start_date and end_date:
            current_payments_query = current_payments_query.filter(
                Payments.payment_date.between(start_date, end_date)
            )

        current_payments = current_payments_query.all()

        for payment in current_payments:

            payment_label = payment.payment_type

            if payment.payment_type == "Advance Refund":
                payment_label = "Advance Refund Paid"

            all_payments.append(
                {
                    "resident_id": payment.resident_id,
                    "resident_name": payment.resident_name,
                    "room_no": payment.room_no or "N/A",
                    "bed_number": payment.bed_number or "N/A",
                    "amount": float(payment.amount),
                    "payment_date": payment.payment_date.strftime("%Y-%m-%d"),
                    "payment_method": payment.payment_method or "N/A",
                    "contact_no": payment.contact_no or "N/A",
                    "status": payment_label,
                }
            )

        # -----------------------------------------------------
        # PAST RESIDENT PAYMENTS
        # -----------------------------------------------------

        past_payments_query = (
            db.session.query(
                PastPayments.payment_id,
                PastPayments.resident_id,
                PastResidents.name.label("resident_name"),
                PastResidents.room_no,
                PastResidents.bed_number,
                PastPayments.amount,
                PastPayments.payment_date,
                PastPayments.payment_method,
                PastPayments.payment_type,
                PastResidents.contact_no,
            )
            .join(
                PastResidents,
                PastPayments.resident_id == PastResidents.resident_id,
            )
            .filter(PastPayments.pg_id == pg_id)
        )

        if start_date and end_date:
            past_payments_query = past_payments_query.filter(
                PastPayments.payment_date.between(start_date, end_date)
            )

        past_payments = past_payments_query.all()

        for payment in past_payments:

            payment_label = f"Past Resident {payment.payment_type}"

            if payment.payment_type == "Advance Refund":
                payment_label = "Advance Refund Paid"

            all_payments.append(
                {
                    "resident_id": payment.resident_id,
                    "resident_name": payment.resident_name,
                    "room_no": payment.room_no or "N/A",
                    "bed_number": payment.bed_number or "N/A",
                    "amount": float(payment.amount),
                    "payment_date": payment.payment_date.strftime("%Y-%m-%d"),
                    "payment_method": payment.payment_method or "N/A",
                    "contact_no": payment.contact_no or "N/A",
                    "status": payment_label,
                }
            )

        # -----------------------------------------------------
        # SORT LATEST FIRST
        # -----------------------------------------------------

        all_payments = sorted(
            all_payments, key=lambda x: x["payment_date"], reverse=True
        )

        # 2. PENDING PAYMENTS
        pending_payments = []
        current_month_start = today.replace(day=1)

        current_residents = Residents.query.filter_by(pg_id=pg_id).all()
        logger.info(
            f"Checking pending payments for {len(current_residents)} current residents"
        )

        for resident in current_residents:
            # Check if rent is paid for current month
            paid_this_month = Payments.query.filter(
                Payments.resident_id == resident.resident_id,
                Payments.payment_type == "Rent",
                Payments.payment_date >= current_month_start,
                Payments.payment_date <= today,
            ).first()

            if (
                not paid_this_month
                and resident.rent_amount
                and float(resident.rent_amount) > 0
            ):
                bed = resident.bed
                room = bed.room if bed else None

                # FIX: Handle string date conversion safely
                due_date_str = "Not set"
                is_overdue = False

                if resident.next_rent_due_date:
                    try:
                        # Try to parse the date if it's a string
                        if isinstance(resident.next_rent_due_date, str):
                            due_date = datetime.strptime(
                                resident.next_rent_due_date, "%Y-%m-%d"
                            ).date()
                        else:
                            due_date = resident.next_rent_due_date

                        due_date_str = due_date.strftime("%Y-%m-%d")
                        is_overdue = due_date < today
                    except (ValueError, AttributeError) as e:
                        logger.warning(
                            f"Error parsing due date for resident {resident.resident_id}: {e}"
                        )
                        due_date_str = str(resident.next_rent_due_date)

                pending_payments.append(
                    {
                        "resident_id": resident.resident_id,
                        "resident_name": resident.name,
                        "room_no": room.room_no if room else "N/A",
                        "bed_number": bed.bed_number if bed else "N/A",
                        "amount": float(resident.rent_amount or 0),
                        "due_date": due_date_str,
                        "contact_no": resident.contact_no or "N/A",
                        "is_overdue": is_overdue,
                    }
                )

        logger.info(f"Found {len(pending_payments)} pending payments")

        # 3. SECURITY DEPOSITS
        security_deposits = []

        # Current residents with security deposits
        for resident in current_residents:
            if resident.security_paid and float(resident.security_paid) > 0:
                bed = resident.bed
                room = bed.room if bed else None

                # FIX: Handle date conversion safely
                deposit_date_str = "N/A"
                if resident.date_of_join:
                    try:
                        if isinstance(resident.date_of_join, str):
                            deposit_date = datetime.strptime(
                                resident.date_of_join, "%Y-%m-%d"
                            ).date()
                        else:
                            deposit_date = resident.date_of_join
                        deposit_date_str = deposit_date.strftime("%Y-%m-%d")
                    except (ValueError, AttributeError) as e:
                        logger.warning(
                            f"Error parsing date_of_join for resident {resident.resident_id}: {e}"
                        )
                        deposit_date_str = str(resident.date_of_join)

                security_deposits.append(
                    {
                        "resident_id": resident.resident_id,
                        "resident_name": resident.name,
                        "room_no": room.room_no if room else "N/A",
                        "bed_number": bed.bed_number if bed else "N/A",
                        "amount": float(resident.security_paid),
                        "payment_date": deposit_date_str,
                        "status": "Active",
                        "contact_no": resident.contact_no or "N/A",
                    }
                )

        # Past residents with security deposits
        past_residents_with_security = PastResidents.query.filter(
            PastResidents.pg_id == pg_id, PastResidents.security_paid > 0
        ).all()

        for pr in past_residents_with_security:
            # FIX: Handle date conversion for past residents
            deposit_date_str = "N/A"
            if pr.date_of_join:
                try:
                    if isinstance(pr.date_of_join, str):
                        deposit_date = datetime.strptime(
                            pr.date_of_join, "%Y-%m-%d"
                        ).date()
                    else:
                        deposit_date = pr.date_of_join
                    deposit_date_str = deposit_date.strftime("%Y-%m-%d")
                except (ValueError, AttributeError) as e:
                    logger.warning(
                        f"Error parsing date_of_join for past resident {pr.past_resident_id}: {e}"
                    )
                    deposit_date_str = str(pr.date_of_join)

            security_deposits.append(
                {
                    "resident_id": pr.resident_id,
                    "resident_name": pr.name,
                    "room_no": pr.room_no or "N/A",
                    "bed_number": pr.bed_number or "N/A",
                    "amount": float(pr.security_paid),
                    "payment_date": deposit_date_str,
                    "status": "Past Resident",
                    "contact_no": pr.contact_no or "N/A",
                }
            )

        logger.info(f"Found {len(security_deposits)} security deposits")

        # 4. ADVANCE DEPOSITS
        advance_deposits = []

        # Current residents with advance deposits
        for resident in current_residents:
            if resident.advance_paid and float(resident.advance_paid) > 0:
                bed = resident.bed
                room = bed.room if bed else None

                # FIX: Handle date conversion safely
                deposit_date_str = "N/A"
                if resident.date_of_join:
                    try:
                        if isinstance(resident.date_of_join, str):
                            deposit_date = datetime.strptime(
                                resident.date_of_join, "%Y-%m-%d"
                            ).date()
                        else:
                            deposit_date = resident.date_of_join
                        deposit_date_str = deposit_date.strftime("%Y-%m-%d")
                    except (ValueError, AttributeError) as e:
                        logger.warning(
                            f"Error parsing date_of_join for resident {resident.resident_id}: {e}"
                        )
                        deposit_date_str = str(resident.date_of_join)

                advance_deposits.append(
                    {
                        "resident_id": resident.resident_id,
                        "resident_name": resident.name,
                        "room_no": room.room_no if room else "N/A",
                        "bed_number": bed.bed_number if bed else "N/A",
                        "amount": float(resident.advance_paid),
                        "payment_date": deposit_date_str,
                        "status": "Active",
                        "refundable": True,
                        "contact_no": resident.contact_no or "N/A",
                    }
                )

        # Past residents with advance deposits
        past_residents_with_advance = PastResidents.query.filter(
            PastResidents.pg_id == pg_id, PastResidents.advance_paid > 0
        ).all()

        for pr in past_residents_with_advance:
            refunded_amount = pr.advance_refunded or 0
            net_advance = float(pr.advance_paid) - float(refunded_amount)

            if net_advance > 0:
                # FIX: Handle date conversion for past residents
                deposit_date_str = "N/A"
                if pr.date_of_join:
                    try:
                        if isinstance(pr.date_of_join, str):
                            deposit_date = datetime.strptime(
                                pr.date_of_join, "%Y-%m-%d"
                            ).date()
                        else:
                            deposit_date = pr.date_of_join
                        deposit_date_str = deposit_date.strftime("%Y-%m-%d")
                    except (ValueError, AttributeError) as e:
                        logger.warning(
                            f"Error parsing date_of_join for past resident {pr.past_resident_id}: {e}"
                        )
                        deposit_date_str = str(pr.date_of_join)

                advance_deposits.append(
                    {
                        "resident_id": pr.resident_id,
                        "resident_name": pr.name,
                        "room_no": pr.room_no or "N/A",
                        "bed_number": pr.bed_number or "N/A",
                        "amount": net_advance,
                        "payment_date": deposit_date_str,
                        "status": "Past Resident",
                        "refundable": False,
                        "refunded_amount": float(refunded_amount),
                        "refund_method": pr.refund_method,
                        "contact_no": pr.contact_no or "N/A",
                    }
                )

        logger.info(f"Found {len(advance_deposits)} advance deposits")

        return {
            "all_payments": all_payments,
            "pending_payments": pending_payments,
            "security_deposits": security_deposits,
            "advance_deposits": advance_deposits,
        }

    except Exception as e:
        logger.error(f"Get all payments data error: {str(e)}", exc_info=True)
        return {
            "all_payments": [],
            "pending_payments": [],
            "security_deposits": [],
            "advance_deposits": [],
        }


def get_available_years(pg_id):
    """Get available years for filtering"""
    try:
        # Get years from payments
        payment_years = (
            db.session.query(func.extract("year", Payments.payment_date).label("year"))
            .filter(Payments.pg_id == pg_id)
            .distinct()
            .all()
        )

        # Get years from resident join dates (current residents)
        resident_years = (
            db.session.query(func.extract("year", Residents.date_of_join).label("year"))
            .filter(Residents.pg_id == pg_id)
            .distinct()
            .all()
        )

        # Get years from past residents
        past_resident_years = (
            db.session.query(
                func.extract("year", PastResidents.date_of_join).label("year")
            )
            .filter(PastResidents.pg_id == pg_id)
            .distinct()
            .all()
        )

        # Combine and get unique years
        all_years = set()

        for year_data in payment_years:
            if year_data[0]:
                all_years.add(int(year_data[0]))

        for year_data in resident_years:
            if year_data[0]:
                all_years.add(int(year_data[0]))

        for year_data in past_resident_years:
            if year_data[0]:
                all_years.add(int(year_data[0]))

        # Always include current year
        all_years.add(datetime.now().year)

        sorted_years = sorted(list(all_years), reverse=True)
        logger.info(f"Available years: {sorted_years}")

        return sorted_years

    except Exception as e:
        logger.error(f"Get available years error: {str(e)}")
        return [datetime.now().year]


def get_all_payments_paginated(pg_id, page=1, per_page=10, search=""):
    """Get paginated all payments data"""
    try:
        query = (
            db.session.query(
                Payments.payment_id,
                Payments.resident_id,
                Residents.name.label("resident_name"),
                PGRooms.room_no,
                Beds.bed_number,
                Payments.amount,
                Payments.payment_date,
                Payments.payment_method,
                Payments.payment_type,
                Residents.contact_no,
            )
            .join(Residents, Payments.resident_id == Residents.resident_id)
            .join(Beds, Residents.bed_id == Beds.bed_id)
            .join(PGRooms, Beds.room_id == PGRooms.room_id)
            .filter(Payments.pg_id == pg_id, Payments.payment_type == "Rent")
        )

        if search:
            query = query.filter(
                Residents.name.ilike(f"%{search}%")
                | PGRooms.room_no.ilike(f"%{search}%")
                | Payments.payment_method.ilike(f"%{search}%")
            )

        pagination = query.order_by(Payments.payment_date.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )

        data = []
        for payment in pagination.items:
            data.append(
                {
                    "resident_id": payment.resident_id,
                    "resident_name": payment.resident_name,
                    "room_no": payment.room_no,
                    "bed_number": payment.bed_number,
                    "amount": float(payment.amount),
                    "payment_date": payment.payment_date.strftime("%Y-%m-%d"),
                    "payment_method": payment.payment_method,
                    "contact_no": payment.contact_no,
                }
            )

        return {
            "data": data,
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total": pagination.total,
                "pages": pagination.pages,
            },
        }

    except Exception as e:
        logger.error(f"Get paginated payments error: {str(e)}")
        return {"data": [], "pagination": {}}


def get_pending_payments_paginated(pg_id, page=1, per_page=10, search=""):
    """Get paginated pending payments data"""
    try:
        current_residents = Residents.query.filter_by(pg_id=pg_id)

        if search:
            current_residents = current_residents.filter(
                Residents.name.ilike(f"%{search}%")
            )

        pagination = current_residents.paginate(
            page=page, per_page=per_page, error_out=False
        )

        today = datetime.now().date()
        current_month_start = today.replace(day=1)

        data = []
        for resident in pagination.items:
            # Check if rent is paid for current month
            paid_this_month = Payments.query.filter(
                Payments.resident_id == resident.resident_id,
                Payments.payment_type == "Rent",
                Payments.payment_date >= current_month_start,
                Payments.payment_date <= today,
            ).first()

            if not paid_this_month and resident.rent_amount:
                bed = resident.bed
                room = bed.room if bed else None

                data.append(
                    {
                        "resident_id": resident.resident_id,
                        "resident_name": resident.name,
                        "room_no": room.room_no if room else "N/A",
                        "bed_number": bed.bed_number if bed else "N/A",
                        "amount": float(resident.rent_amount or 0),
                        "due_date": (
                            resident.next_rent_due_date.strftime("%Y-%m-%d")
                            if resident.next_rent_due_date
                            else "Not set"
                        ),
                        "contact_no": resident.contact_no,
                        "is_overdue": resident.next_rent_due_date
                        and resident.next_rent_due_date < today,
                    }
                )

        return {
            "data": data,
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total": len(data),  # Note: This might not match pagination.total
                "pages": pagination.pages,
            },
        }

    except Exception as e:
        logger.error(f"Get paginated pending payments error: {str(e)}")
        return {"data": [], "pagination": {}}


def get_security_deposits_paginated(pg_id, page=1, per_page=10, search=""):
    """Get paginated security deposits data"""
    try:
        # This would need to be implemented similarly to the above functions
        # For now, returning empty as it's complex to implement fully here
        return {"data": [], "pagination": {}}

    except Exception as e:
        logger.error(f"Get paginated security deposits error: {str(e)}")
        return {"data": [], "pagination": {}}


def get_advance_deposits_paginated(pg_id, page=1, per_page=10, search=""):
    """Get paginated advance deposits data"""
    try:
        # This would need to be implemented similarly to the above functions
        # For now, returning empty as it's complex to implement fully here
        return {"data": [], "pagination": {}}

    except Exception as e:
        logger.error(f"Get paginated advance deposits error: {str(e)}")
        return {"data": [], "pagination": {}}


@app.route("/pg/<owner_mobile>/expenses", methods=["GET"])
def manage_expenses(owner_mobile):
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for("index"))

    # Calculate summary statistics
    today = datetime.today()
    monthly_total = (
        db.session.query(func.sum(Expenses.amount))
        .filter(
            Expenses.pg_id == pg.pg_id,
            func.extract("year", Expenses.date) == today.year,
            func.extract("month", Expenses.date) == today.month,
        )
        .scalar()
        or 0.0
    )
    annual_total = (
        db.session.query(func.sum(Expenses.amount))
        .filter(
            Expenses.pg_id == pg.pg_id,
            func.extract("year", Expenses.date) == today.year,
        )
        .scalar()
        or 0.0
    )
    total_expenses = (
        db.session.query(func.sum(Expenses.amount))
        .filter(Expenses.pg_id == pg.pg_id)
        .scalar()
        or 0.0
    )

    # Fetch expenses and categories
    expenses = (
        Expenses.query.filter_by(pg_id=pg.pg_id).order_by(Expenses.date.desc()).all()
    )
    categories = ExpenseCategory.query.filter_by(pg_id=pg.pg_id).all()

    # Calculate category totals
    category_totals = {}
    for category in categories:
        total = (
            db.session.query(func.sum(Expenses.amount))
            .filter(
                Expenses.pg_id == pg.pg_id, Expenses.category_id == category.category_id
            )
            .scalar()
            or 0.0
        )
        category_totals[category.category_id] = total

    # Calculate monthly expenses
    monthly_expenses = {}
    for month in range(1, 13):
        month_name = datetime(today.year, month, 1).strftime("%B %Y")
        total = (
            db.session.query(func.sum(Expenses.amount))
            .filter(
                Expenses.pg_id == pg.pg_id,
                func.extract("year", Expenses.date) == today.year,
                func.extract("month", Expenses.date) == month,
            )
            .scalar()
            or 0.0
        )
        monthly_expenses[month_name] = total

    return render_template(
        "expenses.html",
        pg=pg,
        expenses=expenses,
        categories=categories,
        monthly_total=monthly_total,
        annual_total=annual_total,
        total_expenses=total_expenses,
        category_totals=category_totals,
        monthly_expenses=monthly_expenses,
        now=datetime.now(),
    )


@app.route("/pg/<owner_mobile>/add_expense", methods=["POST"])
def add_expense(owner_mobile):
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for("index"))

    try:
        category_id = request.form.get("category_id")
        amount = float(request.form.get("amount"))
        date_str = request.form.get("date")
        payment_method = request.form.get("payment_method") or None
        description = request.form.get("description") or None
        reference_no = request.form.get("reference_no") or None
        receipt = request.files.get("receipt")

        # Parse date
        expense_date = datetime.strptime(date_str, "%Y-%m-%d").date()

        receipt_path = save_expense_file(receipt, pg.pg_name) if receipt else None

        new_expense = Expenses(
            pg_id=pg.pg_id,
            owner_mobile=owner_mobile,  # Add owner_mobile
            category_id=category_id,
            amount=amount,
            date=expense_date,
            payment_method=payment_method,
            description=description,
            reference_no=reference_no,
            receipt_path=receipt_path,
        )
        db.session.add(new_expense)
        db.session.commit()
        flash("Expense added successfully!", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error adding expense: {str(e)}")
        flash("Error adding expense.", "danger")
    return redirect(
        url_for("manage_expenses", owner_mobile=owner_mobile)
    )  # Fixed redirect


@app.route("/pg/<owner_mobile>/edit_expense/<int:expense_id>", methods=["POST"])
def edit_expense(owner_mobile, expense_id):
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for("index"))

    expense = db.session.get(Expenses, expense_id)
    if not expense or expense.pg_id != pg.pg_id:
        flash("Expense not found.", "danger")
        return redirect(url_for("manage_expenses", owner_mobile=owner_mobile))

    try:
        expense.category_id = request.form.get("category_id")
        expense.amount = float(request.form.get("amount"))
        expense.date = datetime.strptime(request.form.get("date"), "%Y-%m-%d").date()
        expense.payment_method = request.form.get("payment_method") or None
        expense.description = request.form.get("description") or None
        expense.reference_no = request.form.get("reference_no") or None
        receipt = request.files.get("receipt")
        if receipt:
            expense.receipt_path = save_expense_file(receipt, pg.pg_name)

        db.session.commit()
        flash("Expense updated successfully!", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error updating expense: {str(e)}")
        flash("Error updating expense.", "danger")
    return redirect(url_for("manage_expenses", owner_mobile=owner_mobile))


@app.route("/pg/<owner_mobile>/delete_expense/<int:expense_id>", methods=["POST"])
def delete_expense(owner_mobile, expense_id):
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for("index"))

    expense = db.session.get(Expenses, expense_id)
    if not expense or expense.pg_id != pg.pg_id:
        flash("Expense not found.", "danger")
        return redirect(url_for("manage_expenses", owner_mobile=owner_mobile))

    try:
        db.session.delete(expense)
        db.session.commit()
        flash("Expense deleted successfully!", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting expense: {str(e)}")
        flash("Error deleting expense.", "danger")
    return redirect(url_for("manage_expenses", owner_mobile=owner_mobile))


def create_default_expense_categories(pg_id, owner_mobile):

    DEFAULT_EXPENSE_CATEGORIES = [
        "Water Bill",
        "Internet/WiFi Bill",
        "Gas/Cyliner Bill",
        "Electricity Bill",
        "Salary",
        "Grocery",
        "Maintenance",
        "Security",
        "Laundry",
        "Other",
    ]

    for category_name in DEFAULT_EXPENSE_CATEGORIES:

        existing = ExpenseCategory.query.filter_by(
            pg_id=pg_id, name=category_name
        ).first()

        if not existing:
            category = ExpenseCategory(
                pg_id=pg_id, owner_mobile=owner_mobile, name=category_name
            )

            db.session.add(category)

    db.session.commit()


@app.route("/pg/<owner_mobile>/add_category", methods=["POST"])
def add_category(owner_mobile):

    session_owner = session.get("owner_mobile")

    if not session_owner:
        flash("Please login again.", "danger")
        return redirect(url_for("login"))

    pg = PGList.query.filter_by(owner_mobile=session_owner).first()

    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for("index"))

    try:
        category_name = request.form.get("category_name")

        if not category_name:
            flash("Category name is required.", "danger")
            return redirect(url_for("manage_expenses", owner_mobile=session_owner))

        existing_category = ExpenseCategory.query.filter_by(
            pg_id=pg.pg_id, name=category_name
        ).first()

        if existing_category:
            flash("Category already exists.", "warning")
            return redirect(url_for("manage_expenses", owner_mobile=session_owner))

        new_category = ExpenseCategory(
            pg_id=pg.pg_id, owner_mobile=session_owner, name=category_name
        )

        db.session.add(new_category)
        db.session.commit()

        flash("Category added successfully!", "success")

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error adding category: {str(e)}")
        flash("Error adding category.", "danger")

    return redirect(url_for("manage_expenses", owner_mobile=session_owner))


@app.route("/pg/<owner_mobile>/export_expenses")
def export_expenses(owner_mobile):
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for("index"))

    expenses = Expenses.query.filter_by(pg_id=pg.pg_id).all()
    data = [
        {
            "Date": e.date.strftime("%Y-%m-%d"),
            "Category": e.category.name if e.category else "Uncategorized",
            "Description": e.description or "-",
            "Amount (₹)": e.amount,
            "Payment Method": e.payment_method or "-",
            "Reference": e.reference_no or "-",
        }
        for e in expenses
    ]

    df = pd.DataFrame(data)
    output = BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df.to_excel(writer, index=False, sheet_name="Expenses")
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name=f"{pg.pg_name}_expenses.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/pg/<owner_mobile>/get_expense/<int:expense_id>", methods=["GET"])
def get_expense(owner_mobile, expense_id):
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        return jsonify({"error": "PG not found"}), 404

    expense = db.session.get(Expenses, expense_id)
    if not expense or expense.pg_id != pg.pg_id:
        return jsonify({"error": "Expense not found"}), 404

    # Get category name
    category_name = None
    if expense.category:
        category_name = expense.category.name

    return jsonify(
        {
            "expense_id": expense.expense_id,
            "category_id": expense.category_id,
            "category_name": category_name,
            "amount": float(expense.amount),
            "date": expense.date.strftime("%Y-%m-%d"),
            "payment_method": expense.payment_method,
            "description": expense.description,
            "reference_no": expense.reference_no,
            "receipt_path": expense.receipt_path,
        }
    )


@app.route("/pg/<owner_mobile>/expenses/category_chart_data")
def get_category_chart_data(owner_mobile):
    """Get filtered category chart data based on period"""
    if "owner_mobile" not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"success": False, "error": "PG not found"}), 404

        period = request.args.get("period", "month")  # month, year, all
        today = datetime.today().date()  # Use .date() for date-only comparisons
        start_date = None
        end_date = None

        if period == "month":
            start_date = today.replace(day=1)
            end_date = (
                today.replace(day=1) + relativedelta(months=1) - timedelta(days=1)
            )
        elif period == "year":
            start_date = today.replace(month=1, day=1)
            end_date = today.replace(month=12, day=31)
        elif period == "all":
            # No date filter needed for 'all'
            pass
        else:
            return jsonify({"success": False, "error": "Invalid period specified"}), 400

        # Base query for categorized expenses
        category_query = (
            db.session.query(
                ExpenseCategory.name, func.sum(Expenses.amount).label("total")
            )
            .join(Expenses, Expenses.category_id == ExpenseCategory.category_id)
            .filter(Expenses.pg_id == pg.pg_id)
        )

        # Base query for uncategorized expenses
        uncategorized_query = db.session.query(
            func.sum(Expenses.amount).label("total")
        ).filter(Expenses.pg_id == pg.pg_id, Expenses.category_id.is_(None))

        # Apply period filter to both queries
        if start_date and end_date:
            category_query = category_query.filter(
                Expenses.date.between(start_date, end_date)
            )
            uncategorized_query = uncategorized_query.filter(
                Expenses.date.between(start_date, end_date)
            )

        # Group and execute category query
        category_query = category_query.group_by(ExpenseCategory.name)
        category_results = category_query.all()

        # Execute uncategorized query
        uncategorized_total = uncategorized_query.scalar() or 0

        # Prepare data for chart
        labels = []
        data = []
        background_colors = [
            "#4361ee",
            "#3a56d4",
            "#3f37c9",
            "#4cc9f0",
            "#560bad",
            "#7209b7",
            "#b5179e",
            "#f72585",
            "#480ca8",
            "#4a4e69",
            "#6a994e",
            "#a7c957",
        ]

        for i, (category_name, total_amount) in enumerate(category_results):
            labels.append(category_name)
            data.append(float(total_amount or 0))

        # Add "Uncategorized" category
        if uncategorized_total > 0:
            labels.append("Uncategorized")
            data.append(float(uncategorized_total))

        return jsonify(
            {
                "success": True,
                "labels": labels,
                "data": data,
                "background_colors": background_colors[: len(labels)],
                "period": period,
                "total": sum(data),
            }
        )

    except Exception as e:
        logger.error(f"Category chart data error: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/pg/<owner_mobile>/expenses/paginated")
def get_paginated_expenses(owner_mobile):
    """Get paginated expenses data"""
    if "owner_mobile" not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"success": False, "error": "PG not found"}), 404

        page = request.args.get("page", 1, type=int)
        per_page = request.args.get("per_page", 10, type=int)
        search = request.args.get("search", "")
        category_id = request.args.get("category_id", "")

        # Base query with join
        query = (
            db.session.query(Expenses)
            .outerjoin(ExpenseCategory)
            .filter(Expenses.pg_id == pg.pg_id)
        )

        # Apply search filter
        if search:
            search_filter = (
                Expenses.description.ilike(f"%{search}%")
                | Expenses.payment_method.ilike(f"%{search}%")
                | Expenses.reference_no.ilike(f"%{search}%")
                | ExpenseCategory.name.ilike(f"%{search}%")
            )
            query = query.filter(search_filter)

        # Apply category filter
        if category_id:
            if category_id == "uncategorized":
                query = query.filter(Expenses.category_id.is_(None))
            else:
                query = query.filter(Expenses.category_id == category_id)

        # Get total count before pagination
        total_count = query.count()

        # Apply pagination and ordering
        expenses = query.order_by(Expenses.date.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )

        # Prepare response data
        expenses_data = []
        for expense in expenses.items:
            expenses_data.append(
                {
                    "expense_id": expense.expense_id,
                    "date": expense.date.strftime("%Y-%m-%d"),
                    "category": (
                        expense.category.name if expense.category else "Uncategorized"
                    ),
                    "category_id": expense.category_id,
                    "description": expense.description,
                    "amount": float(expense.amount),
                    "payment_method": expense.payment_method,
                    "reference_no": expense.reference_no,
                    "receipt_path": expense.receipt_path,
                }
            )

        return jsonify(
            {
                "success": True,
                "expenses": expenses_data,
                "pagination": {
                    "page": page,
                    "per_page": per_page,
                    "total": total_count,
                    "pages": expenses.pages,
                    "has_next": expenses.has_next,
                    "has_prev": expenses.has_prev,
                    "next_num": expenses.next_num,
                    "prev_num": expenses.prev_num,
                },
            }
        )

    except Exception as e:
        logger.error(f"Paginated expenses error: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/pg/<owner_mobile>/expenses/trend_chart_data")
def get_trend_chart_data(owner_mobile):
    """Get filtered trend chart data based on year"""
    if "owner_mobile" not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"success": False, "error": "PG not found"}), 404

        year = request.args.get("year", str(datetime.today().year))

        try:
            year_int = int(year)
        except ValueError:
            year_int = datetime.today().year

        # Get monthly expenses for the selected year
        monthly_data = []
        month_names = [
            "Jan",
            "Feb",
            "Mar",
            "Apr",
            "May",
            "Jun",
            "Jul",
            "Aug",
            "Sep",
            "Oct",
            "Nov",
            "Dec",
        ]

        for month in range(1, 13):
            total = (
                db.session.query(func.sum(Expenses.amount))
                .filter(
                    Expenses.pg_id == pg.pg_id,
                    func.extract("year", Expenses.date) == year_int,
                    func.extract("month", Expenses.date) == month,
                )
                .scalar()
                or 0
            )

            monthly_data.append(float(total))

        # Get total for the year
        yearly_total = (
            db.session.query(func.sum(Expenses.amount))
            .filter(
                Expenses.pg_id == pg.pg_id,
                func.extract("year", Expenses.date) == year_int,
            )
            .scalar()
            or 0
        )

        # Get available years for dropdown
        available_years = (
            db.session.query(func.extract("year", Expenses.date).label("year"))
            .filter(
                Expenses.pg_id == pg.pg_id,
                func.extract("year", Expenses.date).isnot(None),
            )
            .distinct()
            .order_by(func.extract("year", Expenses.date).desc())
            .all()
        )

        years = [int(year[0]) for year in available_years if year[0] is not None]

        return jsonify(
            {
                "success": True,
                "labels": month_names,
                "data": monthly_data,
                "year": year_int,
                "yearly_total": float(yearly_total),
                "available_years": years,
            }
        )

    except Exception as e:
        logger.error(f"Trend chart data error: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/pg/<owner_mobile>/expenses/download_excel")
def download_expenses_excel(owner_mobile):
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    expenses = Expenses.query.filter_by(pg_id=pg.pg_id).all()

    data = [
        {
            "Date": e.date.strftime("%Y-%m-%d"),
            "Category": e.category.name if e.category else "Uncategorized",
            "Description": e.description,
            "Amount": e.amount,
            "Payment Method": e.payment_method,
            "Reference No": e.reference_no,
            "Receipt Path": e.receipt_path or "",
        }
        for e in expenses
    ]

    df = pd.DataFrame(data)
    file_path = os.path.join(
        app.root_path, "static", "downloads", f"{pg.pg_name}_expenses.xlsx"
    )
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    df.to_excel(file_path, index=False)

    return send_file(file_path, as_attachment=True)


@app.route("/pg/<owner_mobile>/complaints")
def complaints(owner_mobile):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash("PG not found.", "danger")
            return "PG not found", 404
        complaints = Complaints.query.filter_by(pg_id=pg.pg_id).all()
        return render_template(
            "complaints.html", owner_mobile=owner_mobile, complaints=complaints
        )
    except Exception as e:
        logger.error(f"Complaints error: {str(e)}")
        flash("Error loading complaints.", "danger")
        return redirect(url_for("index"))


@app.route("/pg/<owner_mobile>/dashboard")
def dashboard(owner_mobile):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash("PG not found.", "danger")
            return "PG not found", 404
        # --- Calculate Revenue ---
        total_revenue = (
            db.session.query(func.sum(Payments.amount))
            .filter(Payments.pg_id == pg.pg_id, Payments.payment_type == "rent")
            .scalar()
            or 0.0
        )

        # --- Calculate Expenses ---
        total_expenses = (
            db.session.query(func.sum(Expenses.amount))
            .filter(Expenses.pg_id == pg.pg_id)
            .scalar()
            or 0.0
        )

        # --- Profit ---
        profit_loss = total_revenue - total_expenses

        financials = [
            {
                "revenue": float(total_revenue),
                "spent_amount": float(total_expenses),
                "profit_loss": float(profit_loss),
            }
        ]
        return render_template(
            "dashboard.html", owner_mobile=owner_mobile, financials=financials
        )
    except Exception as e:
        logger.error(f"Dashboard error: {str(e)}")
        flash("Error loading dashboard.", "danger")
        return redirect(url_for("index"))


@app.route("/pg/<owner_mobile>/resident/<int:resident_id>", methods=["GET", "POST"])
def resident_details(owner_mobile, resident_id):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash("PG not found.", "danger")
            return "PG not found", 404

        resident = Residents.query.get(resident_id)
        if not resident or resident.pg_id != pg.pg_id:
            resident = PastResidents.query.filter_by(
                pg_id=pg.pg_id, resident_id=resident_id
            ).first()
            if not resident:
                flash("Resident not found.", "danger")
                return "Resident not found", 404
            is_past_resident = True
        else:
            is_past_resident = False

        bed = resident.bed if not is_past_resident else None
        room = bed.room if bed else None
        if is_past_resident:
            room = PGRooms.query.filter_by(
                room_no=resident.room_no, floor_no=resident.floor_no, pg_id=pg.pg_id
            ).first()
            bed = (
                Beds.query.filter_by(
                    bed_number=resident.bed_number, room_id=room.room_id
                ).first()
                if room
                else None
            )

        payments = (
            (Payments.query if not is_past_resident else PastPayments.query)
            .filter_by(resident_id=resident_id, payment_type="Rent")
            .order_by(
                Payments.payment_date
                if not is_past_resident
                else PastPayments.payment_date
            )
            .all()
        )

        join_date = (
            parser.parse(str(resident.date_of_join)).date()
            if resident.date_of_join
            else date.today()
        )
        current_date = date.today()
        months = []
        current = join_date.replace(day=1)
        while current <= (
            resident.leaving_date
            if resident.leaving_date and resident.leaving_date < current_date
            else current_date
        ):
            months.append(current)
            current += relativedelta(months=1)

        monthly_status = {}
        for month in months:
            month_key = f"{month.year}-{month.month}"
            month_payments = [
                p
                for p in payments
                if parser.parse(str(p.payment_date)).date().year == month.year
                and parser.parse(str(p.payment_date)).date().month == month.month
            ]
            total_paid = sum(float(p.amount) for p in month_payments)
            status = "Paid" if month_payments else "Not Paid"
            payment_date = month_payments[0].payment_date if month_payments else None
            payment_method = (
                month_payments[0].payment_method
                if month_payments and not is_past_resident
                else (
                    month_payments[0].payment_mode
                    if month_payments
                    and is_past_resident
                    and hasattr(month_payments[0], "payment_mode")
                    else None
                )
            )
            monthly_status[month_key] = {
                "month_name": month_name[month.month],
                "year": month.year,
                "status": status,
                "total_paid": total_paid,
                "payments": month_payments,
                "payment_date": payment_date,
                "payment_method": payment_method,
            }

        total_paid = sum(float(p.amount) for p in payments) + (
            resident.security_paid or 0.0
        )
        full_invoice = {
            "join_date": join_date,
            "end_date": (
                resident.leaving_date if resident.leaving_date else date.today()
            ),
            "total_paid": total_paid,
            "security_paid": resident.security_paid or 0.0,
            "payments": payments,
        }

        if (
            request.method == "POST"
            and "payment_status" in request.form
            and not is_past_resident
        ):
            month_key = request.form.get("month_key")
            status = request.form.get("payment_status")
            payment_date = request.form.get("payment_date")
            payment_method = request.form.get("payment_method")
            year, month = map(int, month_key.split("-"))
            month_date = date(year, month, 1)

            existing_payment = Payments.query.filter_by(
                resident_id=resident_id,
                payment_type="Rent",
                payment_date=month_date.strftime("%Y-%m-%d"),
            ).first()

            if status == "Paid":
                try:
                    if not payment_date:
                        flash("Please select a payment date.", "danger")
                        return redirect(
                            url_for(
                                "resident_details",
                                owner_mobile=owner_mobile,
                                resident_id=resident_id,
                            )
                        )
                    payment_date = (
                        parser.parse(payment_date).date().strftime("%Y-%m-%d")
                    )
                    if not payment_method or payment_method not in [
                        "Debit/Credit Card",
                        "UPI",
                        "Cash",
                        "Netbanking",
                    ]:
                        flash("Please select a valid payment method.", "danger")
                        return redirect(
                            url_for(
                                "resident_details",
                                owner_mobile=owner_mobile,
                                resident_id=resident_id,
                            )
                        )
                except ValueError:
                    flash("Invalid payment date format. Use YYYY-MM-DD.", "danger")
                    return redirect(
                        url_for(
                            "resident_details",
                            owner_mobile=owner_mobile,
                            resident_id=resident_id,
                        )
                    )

                if not existing_payment:

                    new_payment = Payments(
                        pg_id=pg.pg_id,
                        resident_id=resident_id,
                        amount=resident.rent_amount or 0.0,
                        payment_date=payment_date,
                        payment_type="Rent",
                        payment_method=payment_method,
                        payment_status="Completed",
                    )

                    db.session.add(new_payment)

                    if month == current_date.month and year == current_date.year:

                        resident.is_rent_paid_this_month = True

                        resident.next_rent_due_date = (
                            month_date + relativedelta(months=1)
                        ).strftime("%Y-%m-%d")

                    db.session.commit()

                    # ================================
                    # AUTO EMAIL MONTHLY INVOICE TO RESIDENT
                    # ================================

                    try:

                        if resident.email:

                            logger.info(
                                f"Generating invoice email for {resident.email}"
                            )

                            # Refresh payment list
                            payments = (
                                Payments.query.filter_by(
                                    resident_id=resident_id,
                                    payment_type="Rent",
                                )
                                .order_by(Payments.payment_date)
                                .all()
                            )

                            # Rebuild monthly status
                            updated_monthly_status = {}

                            for m in months:

                                mk = f"{m.year}-{m.month}"

                                month_payments = [
                                    p
                                    for p in payments
                                    if parser.parse(str(p.payment_date)).date().year
                                    == m.year
                                    and parser.parse(str(p.payment_date)).date().month
                                    == m.month
                                ]

                                total_paid = sum(
                                    float(p.amount) for p in month_payments
                                )

                                payment_date_value = (
                                    month_payments[0].payment_date
                                    if month_payments
                                    else None
                                )

                                payment_method_value = (
                                    month_payments[0].payment_method
                                    if month_payments
                                    else None
                                )

                                updated_monthly_status[mk] = {
                                    "month_name": month_name[m.month],
                                    "year": m.year,
                                    "status": (
                                        "Paid" if month_payments else "Not Paid"
                                    ),
                                    "total_paid": total_paid,
                                    "payments": month_payments,
                                    "payment_date": payment_date_value,
                                    "payment_method": payment_method_value,
                                }

                            # Generate PDF
                            pdf_buffer = generate_monthly_invoice_pdf(
                                pg,
                                resident,
                                month_key,
                                updated_monthly_status,
                            )

                            # Temp folder
                            invoice_folder = os.path.join(
                                app.root_path,
                                "static",
                                "temp_invoices",
                            )

                            os.makedirs(invoice_folder, exist_ok=True)

                            # Safe filename
                            safe_name = secure_filename(resident.name.replace(" ", "_"))

                            invoice_filename = (
                                f"invoice_" f"{safe_name}_" f"{month_key}.pdf"
                            )

                            invoice_path = os.path.join(
                                invoice_folder,
                                invoice_filename,
                            )

                            # Save PDF
                            with open(invoice_path, "wb") as f:
                                f.write(pdf_buffer.getvalue())

                            logger.info(f"Invoice saved: {invoice_path}")

                            # Email body
                            email_body = f"""
                Hi {resident.name},

                Your rent payment has been successfully received.

                Payment Details
                --------------------------------

                PG Name: {pg.pg_name}

                Month:
                {month_name[month]} {year}

                Amount Paid:
                ₹{resident.rent_amount or 0.0}

                Payment Date:
                {payment_date}

                Payment Method:
                {payment_method}

                Please find the attached invoice receipt.

                Thank you for staying with us.

                Regards,
                {pg.pg_name} Management
                            """

                            # Send Email
                            send_email_notification(
                                recipient_email=resident.email,
                                subject=(
                                    f"Rent Invoice - " f"{month_name[month]} {year}"
                                ),
                                body=email_body,
                                attachment_path=(f"temp_invoices/{invoice_filename}"),
                            )

                            logger.info(f"Invoice email sent to " f"{resident.email}")

                            # Delete temp PDF
                            try:

                                if os.path.exists(invoice_path):

                                    os.remove(invoice_path)

                                    logger.info("Temporary invoice deleted")

                            except Exception as delete_error:

                                logger.error(
                                    f"Temp invoice delete error: "
                                    f"{str(delete_error)}"
                                )

                    except Exception as email_error:

                        logger.error(
                            f"Invoice email failed: " f"{str(email_error)}",
                            exc_info=True,
                        )

                    flash(
                        f"Payment marked as Paid for "
                        f"{month_name[month]} {year} "
                        f"on {payment_date} via "
                        f"{payment_method}.",
                        "success",
                    )
                else:
                    existing_payment.payment_date = payment_date
                    existing_payment.payment_method = payment_method
                    db.session.commit()
                    flash(
                        f"Payment updated for {month_name[month]} {year} on {payment_date} via {payment_method}.",
                        "success",
                    )
            elif status == "Not Paid" and existing_payment:
                db.session.delete(existing_payment)
                if month == current_date.month and year == current_date.year:
                    resident.is_rent_paid_this_month = False
                db.session.commit()
                flash(
                    f"Payment marked as Not Paid for {month_name[month]} {year}.",
                    "info",
                )

            db.session.refresh(resident)
            payments = (
                Payments.query.filter_by(resident_id=resident_id, payment_type="Rent")
                .order_by(Payments.payment_date)
                .all()
            )
            return redirect(
                url_for(
                    "resident_details",
                    owner_mobile=owner_mobile,
                    resident_id=resident_id,
                )
            )

        if request.method == "POST" and "invoice_type" in request.form:
            invoice_type = request.form.get("invoice_type")
            month_key = request.form.get("month_key", "")

            buffer = BytesIO()
            c = canvas.Canvas(buffer, pagesize=letter)
            width, height = letter

            c.setFillColor(colors.darkblue)
            c.setFont("Helvetica-Bold", 20)
            c.drawCentredString(width / 2, height - 0.8 * inch, f"{pg.pg_name} Invoice")
            c.setFillColor(colors.black)
            c.setFont("Helvetica", 12)
            c.drawString(1 * inch, height - 1.1 * inch, f"PG Address: {pg.address}")
            c.drawString(1 * inch, height - 1.3 * inch, f"Manager: {pg.manager_name}")
            c.drawString(
                1 * inch, height - 1.5 * inch, f"Manager Contact: {pg.manager_mobile}"
            )
            c.line(1 * inch, height - 1.7 * inch, width - 1 * inch, height - 1.7 * inch)

            y = height - 2.0 * inch
            c.setFont("Helvetica-Bold", 14)
            c.drawString(1 * inch, y, "Resident Details")
            c.setFont("Helvetica", 12)
            y -= 0.2 * inch
            c.drawString(1 * inch, y, f"Name: {resident.name}")
            y -= 0.2 * inch
            c.drawString(1 * inch, y, f"Contact Number: {resident.contact_no or '-'}")
            y -= 0.2 * inch
            c.drawString(1 * inch, y, f"Email: {resident.email or '-'}")
            y -= 0.2 * inch
            c.drawString(1 * inch, y, f"Gender: {resident.gender or '-'}")
            y -= 0.2 * inch
            c.drawString(1 * inch, y, f"Date of Join: {resident.date_of_join or '-'}")
            y -= 0.2 * inch
            c.drawString(1 * inch, y, f"Room Number: {room.room_no if room else '-'}")
            y -= 0.2 * inch
            c.drawString(
                1 * inch, y, f"Sharing Type: {room.sharing_type if room else '-'}"
            )
            y -= 0.2 * inch
            c.drawString(1 * inch, y, f"Bed Number: {bed.bed_number if bed else '-'}")
            y -= 0.2 * inch
            c.drawString(
                1 * inch, y, f"Accommodation Type: {resident.accommodation_type or '-'}"
            )
            y -= 0.3 * inch
            c.line(1 * inch, y, width - 1 * inch, y)

            y -= 0.3 * inch
            if invoice_type == "monthly" and month_key in monthly_status:
                invoice = monthly_status[month_key]
                if invoice["status"] != "Paid":
                    flash("Cannot generate invoice for unpaid month.", "danger")
                    return redirect(
                        url_for(
                            "resident_details",
                            owner_mobile=owner_mobile,
                            resident_id=resident_id,
                        )
                    )
                c.setFont("Helvetica-Bold", 14)
                c.drawString(
                    1 * inch,
                    y,
                    f"Monthly Invoice: {invoice['month_name']} {invoice['year']}",
                )
                y -= 0.3 * inch
                c.setFont("Helvetica", 12)
                c.drawString(
                    1 * inch, y, f"Payment Date: {invoice['payment_date'] or '-'}"
                )
                y -= 0.2 * inch
                c.drawString(
                    1 * inch, y, f"Payment Method: {invoice['payment_method'] or '-'}"
                )
                y -= 0.3 * inch
                c.line(1 * inch, y, width - 1 * inch, y)
                y -= 0.2 * inch
                c.drawString(1 * inch, y, "Description")
                c.drawString(3.5 * inch, y, "Amount (₹)")
                y -= 0.2 * inch
                c.line(1 * inch, y, width - 1 * inch, y)
                y -= 0.2 * inch
                c.drawString(
                    1 * inch, y, f"Rent for {invoice['month_name']} {invoice['year']}"
                )
                c.drawString(3.5 * inch, y, f"{float(invoice['total_paid']):.2f}")
                if resident.security_paid:
                    y -= 0.2 * inch
                    c.drawString(1 * inch, y, "Security Deposit")
                    c.drawString(3.5 * inch, y, f"{float(resident.security_paid):.2f}")
                y -= 0.2 * inch
                c.line(1 * inch, y, width - 1 * inch, y)
                y -= 0.2 * inch
                total = float(invoice["total_paid"]) + (resident.security_paid or 0.0)
                c.drawString(1 * inch, y, "Total Paid")
                c.drawString(3.5 * inch, y, f"₹{total:.2f}")
                y -= 0.3 * inch
                c.setFont("Helvetica-Oblique", 10)
                c.drawString(
                    1 * inch,
                    y,
                    f"Note: Only Advance Paid (₹{resident.advance_paid or 0:.2f}) is refundable upon leaving the PG.",
                )
                filename = f"invoice_{resident.name}_{invoice['month_name']}_{invoice['year']}.pdf"
            elif invoice_type == "full":
                c.setFont("Helvetica-Bold", 14)
                c.drawString(
                    1 * inch,
                    y,
                    f"Full Invoice: {full_invoice['join_date'].strftime('%Y-%m-%d')} to {full_invoice['end_date'].strftime('%Y-%m-%d')}",
                )
                y -= 0.3 * inch
                c.line(1 * inch, y, width - 1 * inch, y)
                y -= 0.2 * inch
                c.drawString(1 * inch, y, "Date")
                c.drawString(2.5 * inch, y, "Method")
                c.drawString(4.0 * inch, y, "Amount (₹)")
                y -= 0.2 * inch
                c.line(1 * inch, y, width - 1 * inch, y)
                y -= 0.2 * inch
                for payment in full_invoice["payments"]:
                    payment_date = parser.parse(str(payment.payment_date)).date()
                    c.drawString(1 * inch, y, payment_date.strftime("%Y-%m-%d"))
                    c.drawString(
                        2.5 * inch,
                        y,
                        (
                            payment.payment_method
                            if not is_past_resident
                            else payment.payment_mode
                        )
                        or payment.payment_type,
                    )
                    c.drawString(4.0 * inch, y, f"{float(payment.amount):.2f}")
                    y -= 0.2 * inch
                    if y < 1 * inch:
                        c.showPage()
                        y = height - 1 * inch
                        c.setFont("Helvetica", 12)
                if resident.security_paid:
                    y -= 0.2 * inch
                    c.drawString(1 * inch, y, "-")
                    c.drawString(2.5 * inch, y, "Security Deposit")
                    c.drawString(4.0 * inch, y, f"{float(resident.security_paid):.2f}")
                y -= 0.1 * inch
                c.line(1 * inch, y, width - 1 * inch, y)
                y -= 0.2 * inch
                c.drawString(1 * inch, y, "Total Paid")
                c.drawString(4.0 * inch, y, f"₹{full_invoice['total_paid']:.2f}")
                y -= 0.3 * inch
                c.setFont("Helvetica-Oblique", 10)
                c.drawString(
                    1 * inch,
                    y,
                    f"Note: Only Advance Paid (₹{resident.advance_paid or 0:.2f}) is refundable upon leaving the PG.",
                )
                filename = f"full_invoice_{resident.name}_{full_invoice['join_date'].strftime('%Y%m%d')}_to_{full_invoice['end_date'].strftime('%Y%m%d')}.pdf"
            else:
                flash("Invalid invoice request.", "danger")
                return redirect(
                    url_for(
                        "resident_details",
                        owner_mobile=owner_mobile,
                        resident_id=resident_id,
                    )
                )

            c.showPage()
            c.save()
            buffer.seek(0)
            return send_file(
                buffer,
                as_attachment=True,
                download_name=filename,
                mimetype="application/pdf",
            )

        return render_template(
            "resident_details.html",
            pg=pg,
            resident=resident,
            room=room,
            bed=bed,
            monthly_status=monthly_status,
            full_invoice=full_invoice,
            is_past_resident=is_past_resident,
        )
    except Exception as e:
        logger.error(
            f"Resident details error for resident_id {resident_id}: {str(e)}",
            exc_info=True,
        )
        flash("Error loading resident details.", "danger")
        return redirect(url_for("manage_residents", owner_mobile=owner_mobile))


@app.route(
    "/pg/<owner_mobile>/resident/<int:resident_id>/process_checkout", methods=["POST"]
)
def process_resident_checkout(owner_mobile, resident_id):
    if "owner_mobile" not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"success": False, "error": "PG not found"}), 404

        resident = db.session.get(Residents, resident_id)
        if not resident or resident.pg_id != pg.pg_id:
            return jsonify({"success": False, "error": "Resident not found"}), 404

        data = request.get_json()
        leaving_date = data.get("leaving_date")
        refund_advance = data.get("refund_advance", False)
        refund_amount = data.get("refund_amount", 0)
        refund_method = data.get("refund_method", "")
        refund_notes = data.get("refund_notes", "")

        if not leaving_date:
            return jsonify({"success": False, "error": "Leaving date is required"}), 400

        try:
            parsed_date = parser.parse(leaving_date).date()

            # Create refund payment record if advance is being refunded
            if refund_advance and refund_amount > 0 and refund_method:
                refund_payment = Payments(
                    pg_id=pg.pg_id,
                    resident_id=resident_id,
                    amount=-refund_amount,  # Negative amount for refund
                    payment_date=date.today(),
                    payment_type="Advance Refund",
                    payment_method=refund_method,
                    payment_status="Completed",
                    remarks=f"Advance refund upon checkout. {refund_notes}",
                )
                db.session.add(refund_payment)

            # Update resident leaving date
            resident.leaving_date = parsed_date

            # If leaving date is today or in the past, move to past residents
            if parsed_date <= date.today():
                bed = resident.bed
                room = bed.room if bed else None

                # Calculate total paid (rent payments + security - refunds)
                rent_payments_sum = sum(
                    payment.amount
                    for payment in Payments.query.filter_by(
                        resident_id=resident.resident_id, payment_type="Rent"
                    ).all()
                )
                refund_payments_sum = sum(
                    payment.amount
                    for payment in Payments.query.filter_by(
                        resident_id=resident.resident_id, payment_type="Advance Refund"
                    ).all()
                )

                total_paid = (
                    rent_payments_sum
                    + (resident.security_paid or 0.0)
                    + refund_payments_sum
                )

                # Transfer payments to past_payments
                payments = Payments.query.filter_by(
                    resident_id=resident.resident_id
                ).all()
                for payment in payments:
                    past_payment = PastPayments(
                        pg_id=payment.pg_id,
                        resident_id=payment.resident_id,
                        amount=payment.amount,
                        payment_date=parser.parse(str(payment.payment_date)).date(),
                        payment_type=payment.payment_type,
                        payment_method=payment.payment_method,
                        payment_status=payment.payment_status,
                        transaction_id=(
                            payment.transaction_id
                            if hasattr(payment, "transaction_id")
                            else None
                        ),
                        remarks=(
                            payment.remarks if hasattr(payment, "remarks") else None
                        ),
                    )
                    db.session.add(past_payment)
                    db.session.delete(payment)

                # Transfer resident to past_residents
                past_resident = PastResidents(
                    pg_id=pg.pg_id,
                    resident_id=resident.resident_id,
                    name=resident.name,
                    contact_no=resident.contact_no,
                    email=resident.email,
                    dob=resident.dob,
                    gender=resident.gender,
                    photo_path=resident.photo_path,
                    document_type=resident.document_type,
                    document_path=resident.document_path,
                    emergency_contact=resident.emergency_contact,
                    date_of_join=resident.date_of_join,
                    leaving_date=parsed_date,
                    stay_type=resident.stay_type,
                    accommodation_type=resident.accommodation_type,
                    rent_amount=resident.rent_amount,
                    advance_paid=resident.advance_paid,
                    security_paid=resident.security_paid,
                    notice_period_days=resident.notice_period_days,
                    next_rent_due_date=resident.next_rent_due_date,
                    is_rent_paid_this_month=resident.is_rent_paid_this_month,
                    permanent_address=resident.permanent_address,
                    town_city=resident.town_city,
                    pincode=resident.pincode,
                    district=resident.district,
                    state=resident.state,
                    floor_no=room.floor_no if room else None,
                    room_no=room.room_no if room else None,
                    bed_number=bed.bed_number if bed else None,
                    sharing_type=room.sharing_type if room else None,
                    total_paid=total_paid,
                    advance_refunded=refund_amount if refund_advance else 0,
                    refund_method=refund_method if refund_advance else None,
                )
                db.session.add(past_resident)

                # Update room availability
                if room:
                    room.available_beds += 1

                # Delete the resident from the residents table
                db.session.delete(resident)

            db.session.commit()

            message = f"Resident {resident.name} checkout processed successfully."
            if refund_advance:
                message += f" Advance refund of ₹{refund_amount} processed via {refund_method}."

            return jsonify(
                {
                    "success": True,
                    "message": message,
                    "redirect": parsed_date <= date.today(),
                }
            )

        except ValueError:
            return jsonify({"success": False, "error": "Invalid date format"}), 400

    except Exception as e:
        db.session.rollback()
        logger.error(f"Process checkout error: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/pg/<owner_mobile>/resident/<int:resident_id>/invoice/monthly/<month_key>")
def view_monthly_invoice(owner_mobile, resident_id, month_key):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for("login"))
    resident = db.session.get(Residents, resident_id)
    if not resident or resident.pg_id != pg.pg_id:
        flash("Resident not found.", "danger")
        return redirect(url_for("manage_residents", owner_mobile=owner_mobile))
    monthly_status = get_monthly_status(resident)
    if month_key not in monthly_status or monthly_status[month_key]["status"] != "Paid":
        flash("Cannot generate invoice for unpaid month.", "danger")
        return redirect(
            url_for(
                "resident_details", owner_mobile=owner_mobile, resident_id=resident_id
            )
        )
    buffer = generate_monthly_invoice_pdf(pg, resident, month_key, monthly_status)
    return send_file(
        buffer,
        as_attachment=False,
        download_name=f"invoice_{resident.name}_{month_key}.pdf",
        mimetype="application/pdf",
    )


@app.route("/pg/<owner_mobile>/resident/<int:resident_id>/invoice/full")
def view_full_invoice(owner_mobile, resident_id):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for("login"))
    resident = db.session.get(Residents, resident_id)
    if not resident or resident.pg_id != pg.pg_id:
        flash("Resident not found.", "danger")
        return redirect(url_for("manage_residents", owner_mobile=owner_mobile))
    full_invoice = get_full_invoice(resident)
    buffer = generate_full_invoice_pdf(pg, resident, full_invoice)
    return send_file(
        buffer,
        as_attachment=False,
        download_name=f"full_invoice_{resident.name}.pdf",
        mimetype="application/pdf",
    )


@app.route("/pg/<owner_mobile>/resident/<int:resident_id>/print", methods=["POST"])
def generate_resident_pdf(owner_mobile, resident_id):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash("PG not found.", "danger")
            return "PG not found", 404

        resident = db.session.get(Residents, resident_id)
        if not resident or resident.pg_id != pg.pg_id:
            flash("Resident not found.", "danger")
            return "Resident not found", 404

        bed = resident.bed
        room = bed.room if bed else None

        buffer = BytesIO()
        c = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter

        c.setFillColor(colors.darkblue)
        c.setFont("Helvetica-Bold", 20)
        c.drawCentredString(
            width / 2, height - 0.8 * inch, f"{pg.pg_name} Resident Details"
        )
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 12)
        c.drawString(1 * inch, height - 1.1 * inch, f"PG Address: {pg.address}")
        c.drawString(1 * inch, height - 1.3 * inch, f"Manager: {pg.manager_name}")
        c.drawString(
            1 * inch, height - 1.5 * inch, f"Manager Contact: {pg.manager_mobile}"
        )
        c.line(1 * inch, height - 1.7 * inch, width - 1 * inch, height - 1.7 * inch)

        y = height - 2.0 * inch
        c.setFont("Helvetica-Bold", 14)
        c.drawString(1 * inch, y, "Resident Information")
        c.setFont("Helvetica", 12)
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Name: {resident.name}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Contact Number: {resident.contact_no or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Email: {resident.email or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Gender: {resident.gender or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Date of Birth: {resident.dob or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Date of Join: {resident.date_of_join or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Room Number: {room.room_no if room else '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Bed Number: {bed.bed_number if bed else '-'}")
        y -= 0.2 * inch
        c.drawString(
            1 * inch, y, f"Accommodation Type: {resident.accommodation_type or '-'}"
        )
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Rent Amount: ₹{resident.rent_amount or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Advance Paid: ₹{resident.advance_paid or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Security Paid: ₹{resident.security_paid or '-'}")
        y -= 0.2 * inch
        c.drawString(
            1 * inch, y, f"Notice Period: {resident.notice_period_days or '-'} days"
        )
        y -= 0.2 * inch
        c.drawString(
            1 * inch, y, f"Next Rent Due: {resident.next_rent_due_date or '-'}"
        )
        y -= 0.2 * inch
        c.drawString(
            1 * inch, y, f"Permanent Address: {resident.permanent_address or '-'}"
        )
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Town/City: {resident.town_city or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Pincode: {resident.pincode or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"District: {resident.district or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"State: {resident.state or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Document Type: {resident.document_type or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Document Path: {resident.document_path or '-'}")

        c.showPage()
        c.save()
        buffer.seek(0)
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"resident_{resident.name}_details.pdf",
            mimetype="application/pdf",
        )
    except Exception as e:
        logger.error(f"Generate resident PDF error: {str(e)}")
        flash("Error generating resident PDF.", "danger")
        return redirect(
            url_for(
                "resident_details", owner_mobile=owner_mobile, resident_id=resident_id
            )
        )


@app.route(
    "/pg/<owner_mobile>/resident/<int:resident_id>/update_leaving_date",
    methods=["POST"],
)
def update_leaving_date(owner_mobile, resident_id):
    if "owner_mobile" not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({"success": False, "error": "PG not found"}), 404

        resident = db.session.get(Residents, resident_id)
        if not resident or resident.pg_id != pg.pg_id:
            return jsonify({"success": False, "error": "Resident not found"}), 404

        data = request.get_json()
        leaving_date = data.get("leaving_date")

        if leaving_date:
            try:
                parsed_date = parser.parse(leaving_date).date()
                resident.leaving_date = parsed_date

                if parsed_date <= date.today():
                    bed = resident.bed
                    room = bed.room if bed else None
                    # Updated: Include security_paid in total_paid
                    rent_payments_sum = sum(
                        payment.amount
                        for payment in Payments.query.filter_by(
                            resident_id=resident.resident_id, payment_type="Rent"
                        ).all()
                    )
                    total_paid = rent_payments_sum + (resident.security_paid or 0.0)
                    # Transfer payments to past_payments
                    payments = Payments.query.filter_by(
                        resident_id=resident.resident_id
                    ).all()
                    for payment in payments:
                        past_payment = PastPayments(
                            pg_id=payment.pg_id,
                            resident_id=payment.resident_id,
                            amount=payment.amount,
                            payment_date=parser.parse(str(payment.payment_date)).date(),
                            payment_type=payment.payment_type,
                            payment_method=payment.payment_method,  # Fixed: Changed payment_mode to payment_method
                            payment_status=payment.payment_status,
                            transaction_id=(
                                payment.transaction_id
                                if hasattr(payment, "transaction_id")
                                else None
                            ),
                            remarks=(
                                payment.remarks if hasattr(payment, "remarks") else None
                            ),
                        )
                        db.session.add(past_payment)
                        db.session.delete(payment)

                    # Transfer resident to past_residents
                    past_resident = PastResidents(
                        pg_id=pg.pg_id,
                        resident_id=resident.resident_id,
                        name=resident.name,
                        contact_no=resident.contact_no,
                        email=resident.email,
                        dob=resident.dob,
                        gender=resident.gender,
                        photo_path=resident.photo_path,
                        document_type=resident.document_type,
                        document_path=resident.document_path,
                        emergency_contact=resident.emergency_contact,
                        date_of_join=resident.date_of_join,
                        leaving_date=parsed_date,
                        stay_type=resident.stay_type,
                        accommodation_type=resident.accommodation_type,
                        rent_amount=resident.rent_amount,
                        advance_paid=resident.advance_paid,
                        security_paid=resident.security_paid,
                        notice_period_days=resident.notice_period_days,
                        next_rent_due_date=resident.next_rent_due_date,
                        is_rent_paid_this_month=resident.is_rent_paid_this_month,
                        permanent_address=resident.permanent_address,
                        town_city=resident.town_city,
                        pincode=resident.pincode,
                        district=resident.district,
                        state=resident.state,
                        floor_no=room.floor_no if room else None,
                        room_no=room.room_no if room else None,
                        bed_number=bed.bed_number if bed else None,
                        sharing_type=room.sharing_type if room else None,
                        total_paid=total_paid,
                    )
                    db.session.add(past_resident)

                    # Update room availability
                    if room:
                        room.available_beds += 1

                    # Delete the resident from the residents table
                    db.session.delete(resident)
                    db.session.commit()
                    flash(
                        f"Resident {past_resident.name} moved to past residents.",
                        "success",
                    )
                    logger.info(
                        f"Resident checked out: {past_resident.name}, ID: {resident_id}"
                    )
                    return jsonify(
                        {
                            "success": True,
                            "redirect": url_for(
                                "manage_residents", owner_mobile=owner_mobile
                            ),
                        }
                    )
            except ValueError:
                return jsonify({"success": False, "error": "Invalid date format"}), 400
        else:
            resident.leaving_date = None
            db.session.commit()
            return jsonify({"success": True})

        db.session.commit()
        return jsonify({"success": True})
    except Exception as e:
        db.session.rollback()
        logger.error(f"Update leaving date error: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/pg/<owner_mobile>/menu", methods=["GET"])
def menu(owner_mobile):
    """Show menu page for a specific PG, by owner_mobile in URL."""
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    if session["owner_mobile"] != owner_mobile:
        flash("You are not authorized to view this PG's menu.", "danger")
        return redirect(url_for("index"))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found", "danger")
        return redirect(url_for("index"))

    regular_menus = (
        MealMenu.query.filter_by(pg_id=pg.pg_id, menu_type="regular")
        .order_by(MealMenu.day)
        .all()
    )
    special_menus = (
        MealMenu.query.filter_by(pg_id=pg.pg_id, menu_type="special")
        .order_by(MealMenu.specific_date)
        .all()
    )
    upcoming_menus = get_upcoming_menus_for_pg(pg.pg_id, days=30)

    return render_template(
        "menu.html",
        date=date,
        pgs=[pg],
        regular_menus=regular_menus,
        special_menus=special_menus,
        upcoming_menus=upcoming_menus,
        owner_mobile=owner_mobile,
    )


@app.route("/pg/<owner_mobile>/add_menu", methods=["POST"])
def add_menu(owner_mobile):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for("index"))

    try:
        menu_id = request.form.get("menu_id")  # used for edit
        menu_type = request.form.get("menu_type")
        meal_type = request.form.get("meal_type")
        sweets = request.form.get("sweets", "").strip()

        # Extract breakfast, lunch, dinner depending on meal_type
        if meal_type == "Both":
            breakfast_veg = request.form.get("breakfast_veg", "").strip()
            breakfast_nonveg = request.form.get("breakfast_nonveg", "").strip()
            lunch_veg = request.form.get("lunch_veg", "").strip()
            lunch_nonveg = request.form.get("lunch_nonveg", "").strip()
            dinner_veg = request.form.get("dinner_veg", "").strip()
            dinner_nonveg = request.form.get("dinner_nonveg", "").strip()
        else:
            single_b = request.form.get("breakfast_single", "").strip()
            single_l = request.form.get("lunch_single", "").strip()
            single_d = request.form.get("dinner_single", "").strip()

            breakfast_veg = single_b if meal_type == "Veg" else None
            breakfast_nonveg = single_b if meal_type == "Non-Veg" else None
            lunch_veg = single_l if meal_type == "Veg" else None
            lunch_nonveg = single_l if meal_type == "Non-Veg" else None
            dinner_veg = single_d if meal_type == "Veg" else None
            dinner_nonveg = single_d if meal_type == "Non-Veg" else None

        # --- EDIT FLOW (menu_id present) ---
        if menu_id:
            mm = MealMenu.query.get(int(menu_id))
            if not mm or mm.pg_id != pg.pg_id:
                flash("Menu not found or not authorized.", "danger")
                return redirect(url_for("menu", owner_mobile=owner_mobile))

            if menu_type == "regular":
                weekdays = request.form.getlist("weekdays")
                if weekdays:
                    mm.day = weekdays[0]  # edit only this row (Option A)
                mm.meal_type = meal_type
                mm.breakfast_veg = breakfast_veg
                mm.breakfast_nonveg = breakfast_nonveg
                mm.lunch_veg = lunch_veg
                mm.lunch_nonveg = lunch_nonveg
                mm.dinner_veg = dinner_veg
                mm.dinner_nonveg = dinner_nonveg
                mm.sweets = sweets

            elif menu_type == "special":
                date_str = request.form.get("specific_date", "").strip()
                occasion = request.form.get("occasion", "").strip()

                if not date_str:
                    flash("Please select a date for the special occasion.", "danger")
                    return redirect(url_for("menu", owner_mobile=owner_mobile))

                try:
                    specific_date = datetime.strptime(date_str, "%Y-%m-%d").date()
                except ValueError:
                    flash("Invalid date format for special occasion.", "danger")
                    return redirect(url_for("menu", owner_mobile=owner_mobile))

                mm.specific_date = specific_date
                mm.occasion = occasion
                mm.meal_type = meal_type
                mm.breakfast_veg = breakfast_veg
                mm.breakfast_nonveg = breakfast_nonveg
                mm.lunch_veg = lunch_veg
                mm.lunch_nonveg = lunch_nonveg
                mm.dinner_veg = dinner_veg
                mm.dinner_nonveg = dinner_nonveg
                mm.sweets = sweets

            db.session.commit()
            flash("Menu updated successfully!", "success")
            return redirect(url_for("menu", owner_mobile=owner_mobile))

        # --- CREATE FLOW (no menu_id) ---
        if menu_type == "regular":
            weekdays = request.form.getlist("weekdays")
            if not weekdays:
                flash("Please select at least one weekday for regular menu.", "danger")
                return redirect(url_for("menu", owner_mobile=owner_mobile))

            for wd in weekdays:
                new_menu = MealMenu(
                    pg_id=pg.pg_id,
                    menu_type="regular",
                    day=wd,
                    meal_type=meal_type,
                    breakfast_veg=breakfast_veg,
                    breakfast_nonveg=breakfast_nonveg,
                    lunch_veg=lunch_veg,
                    lunch_nonveg=lunch_nonveg,
                    dinner_veg=dinner_veg,
                    dinner_nonveg=dinner_nonveg,
                    sweets=sweets,
                )
                db.session.add(new_menu)

        elif menu_type == "special":
            date_str = request.form.get("specific_date", "").strip()
            occasion = request.form.get("occasion", "").strip()

            if not date_str:
                flash("Please select a date for the special occasion.", "danger")
                return redirect(url_for("menu", owner_mobile=owner_mobile))

            try:
                specific_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            except ValueError:
                flash("Invalid date format for special occasion.", "danger")
                return redirect(url_for("menu", owner_mobile=owner_mobile))

            new_menu = MealMenu(
                pg_id=pg.pg_id,
                menu_type="special",
                specific_date=specific_date,
                occasion=occasion,
                meal_type=meal_type,
                breakfast_veg=breakfast_veg,
                breakfast_nonveg=breakfast_nonveg,
                lunch_veg=lunch_veg,
                lunch_nonveg=lunch_nonveg,
                dinner_veg=dinner_veg,
                dinner_nonveg=dinner_nonveg,
                sweets=sweets,
            )
            db.session.add(new_menu)

        db.session.commit()
        flash("Menu saved successfully!", "success")

    except Exception as e:
        db.session.rollback()
        flash(f"Error saving menu: {str(e)}", "danger")

    return redirect(url_for("menu", owner_mobile=owner_mobile))


@app.route("/pg/<owner_mobile>/menu/delete/<int:menu_id>", methods=["POST"])
def delete_menu(owner_mobile, menu_id):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    if session["owner_mobile"] != owner_mobile:
        flash("You are not authorized to delete menu for this PG.", "danger")
        return redirect(url_for("index"))

    try:
        mm = MealMenu.query.get(menu_id)
        if not mm:
            flash("Menu not found.", "warning")
            return redirect(url_for("menu", owner_mobile=owner_mobile))

        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if mm.pg_id != pg.pg_id:
            flash("You are not authorized to delete this menu.", "danger")
            return redirect(url_for("menu", owner_mobile=owner_mobile))

        db.session.delete(mm)
        db.session.commit()
        flash("Menu deleted.", "success")
    except Exception:
        db.session.rollback()
        app.logger.exception("Error deleting menu")
        flash("Error deleting menu.", "danger")

    return redirect(url_for("menu", owner_mobile=owner_mobile))


############
@app.route("/pg/<owner_mobile>/report", methods=["GET"])
def business_report(owner_mobile):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash("PG not found.", "danger")
            return redirect(url_for("index"))

        # ---- Filters (same pattern as payments) ----
        period = request.args.get("period", "year")  # 'month', 'year', 'all'
        year = request.args.get("year", datetime.now().year, type=int)
        month = request.args.get("month", datetime.now().month, type=int)

        today = datetime.now().date()
        start_date = None
        end_date = None

        if period == "month" and year and month:
            start_date = date(int(year), int(month), 1)
            end_date = (start_date + relativedelta(months=1)) - timedelta(days=1)
        elif period == "year" and year:
            start_date = date(int(year), 1, 1)
            end_date = date(int(year), 12, 31)
        # for 'all' we keep None

        # ---- Revenue & deposits (reuse existing helper) ----
        # uses the latest get_payment_statistics with for_export support
        stats = get_payment_statistics(pg.pg_id, period, year, month, for_export=True)

        total_rent_collected = float(stats.get("total_rent_collected", 0) or 0)
        total_security_deposit = float(stats.get("total_security_deposit", 0) or 0)
        total_advance_deposit = float(stats.get("total_advance_deposit", 0) or 0)

        # ---- Expenses (for selected period) ----
        expenses_query = db.session.query(func.sum(Expenses.amount)).filter(
            Expenses.pg_id == pg.pg_id
        )
        if start_date and end_date:
            expenses_query = expenses_query.filter(
                Expenses.date.between(start_date, end_date)
            )

        total_expenses = float(expenses_query.scalar() or 0)

        # Expense totals by category (for table + pie chart if needed later)
        category_query = (
            db.session.query(
                ExpenseCategory.name, func.sum(Expenses.amount).label("total")
            )
            .outerjoin(Expenses, Expenses.category_id == ExpenseCategory.category_id)
            .filter(ExpenseCategory.pg_id == pg.pg_id)
        )

        if start_date and end_date:
            category_query = category_query.filter(
                Expenses.date.between(start_date, end_date)
            )

        category_query = category_query.group_by(ExpenseCategory.name).order_by(
            func.sum(Expenses.amount).desc()
        )
        expense_categories = [
            {
                "category_name": name or "Uncategorized",
                "total_amount": float(total or 0),
            }
            for name, total in category_query.all()
        ]

        # ---- Profit / loss ----
        profit = total_rent_collected - total_expenses

        # ---- Occupancy summary ----
        rooms = PGRooms.query.filter_by(pg_id=pg.pg_id).all()
        total_beds = sum((room.total_beds or 0) for room in rooms)
        total_available_beds = sum((room.available_beds or 0) for room in rooms)
        total_occupied_beds = max(total_beds - total_available_beds, 0)
        occupancy_rate = (
            round((total_occupied_beds / total_beds) * 100, 2)
            if total_beds > 0
            else 0.0
        )

        occupancy = {
            "total_rooms": len(rooms),
            "total_beds": total_beds,
            "occupied_beds": total_occupied_beds,
            "available_beds": total_available_beds,
            "occupancy_rate": occupancy_rate,
        }

        # ---- Occupancy by sharing type ----
        occupancy_by_sharing_dict = {}
        for room in rooms:
            stype = str(room.sharing_type or "NA")
            if stype not in occupancy_by_sharing_dict:
                occupancy_by_sharing_dict[stype] = {
                    "total_beds": 0,
                    "available_beds": 0,
                }
            occupancy_by_sharing_dict[stype]["total_beds"] += room.total_beds or 0
            occupancy_by_sharing_dict[stype]["available_beds"] += (
                room.available_beds or 0
            )

        occupancy_by_sharing = []
        for stype, d in occupancy_by_sharing_dict.items():
            total_b = d["total_beds"]
            available_b = d["available_beds"]
            occupied_b = max(total_b - available_b, 0)
            rate = round((occupied_b / total_b) * 100, 2) if total_b > 0 else 0.0
            occupancy_by_sharing.append(
                {
                    "sharing_type": stype,
                    "total_beds": total_b,
                    "occupied_beds": occupied_b,
                    "available_beds": available_b,
                    "occupancy_rate": rate,
                }
            )

        # ---- Resident summary ----
        current_residents_q = Residents.query.filter_by(pg_id=pg.pg_id)
        past_residents_q = PastResidents.query.filter_by(pg_id=pg.pg_id)

        current_count = current_residents_q.count()
        past_count = past_residents_q.count()

        # New joins in selected period
        new_joins_q = current_residents_q
        if start_date and end_date:
            new_joins_q = new_joins_q.filter(
                Residents.date_of_join.between(start_date, end_date)
            )
        new_joins = new_joins_q.count()

        # Move-outs in selected period (from PastResidents.leaving_date)
        moveouts_q = past_residents_q
        if start_date and end_date:
            moveouts_q = moveouts_q.filter(
                PastResidents.leaving_date.between(start_date, end_date)
            )
        moveouts = moveouts_q.count()

        residents_summary = {
            "current_count": current_count,
            "past_count": past_count,
            "new_joins": new_joins,
            "moveouts": moveouts,
        }

        # ---- Complaints & announcements health ----
        complaints_count = Complaints.query.filter_by(pg_id=pg.pg_id).count()
        announcements_count = Announcements.query.filter_by(pg_id=pg.pg_id).count()

        # ---- Monthly revenue vs expenses trend (for chosen year) ----
        trend_year = int(year) if year else today.year
        month_names_short = [
            "Jan",
            "Feb",
            "Mar",
            "Apr",
            "May",
            "Jun",
            "Jul",
            "Aug",
            "Sep",
            "Oct",
            "Nov",
            "Dec",
        ]

        monthly_labels = month_names_short
        monthly_revenue = []
        monthly_expenses = []

        for m in range(1, 13):
            m_start = date(trend_year, m, 1)
            m_end = (m_start + relativedelta(months=1)) - timedelta(days=1)

            m_revenue = (
                db.session.query(func.sum(Payments.amount))
                .filter(
                    Payments.pg_id == pg.pg_id,
                    Payments.payment_type == "Rent",
                    Payments.payment_date.between(m_start, m_end),
                )
                .scalar()
                or 0
            )

            m_expense = (
                db.session.query(func.sum(Expenses.amount))
                .filter(
                    Expenses.pg_id == pg.pg_id, Expenses.date.between(m_start, m_end)
                )
                .scalar()
                or 0
            )

            monthly_revenue.append(float(m_revenue))
            monthly_expenses.append(float(m_expense))

        # ---- Available years for filter (reuse existing helper) ----
        available_years = get_available_years(pg.pg_id)

        return render_template(
            "report.html",
            pg=pg,
            period=period,
            year=year,
            month=month,
            stats=stats,
            occupancy=occupancy,
            residents_summary=residents_summary,
            total_expenses=total_expenses,
            profit=profit,
            expense_categories=expense_categories,
            occupancy_by_sharing=occupancy_by_sharing,
            monthly_labels=monthly_labels,
            monthly_revenue=monthly_revenue,
            monthly_expenses=monthly_expenses,
            complaints_count=complaints_count,
            announcements_count=announcements_count,
            available_years=available_years,
            month_name=month_name,  # from calendar import month_name
            today=today,
        )

    except Exception as e:
        logger.error(f"Business report error: {str(e)}", exc_info=True)
        flash("Error loading business report.", "danger")
        return redirect(url_for("index"))


def get_or_create_notification_settings(pg):
    """Return NotificationSettings for a PG, creating default if missing."""
    settings = NotificationSettings.query.filter_by(pg_id=pg.pg_id).first()
    if not settings:
        settings = NotificationSettings(pg_id=pg.pg_id)
        db.session.add(settings)
        db.session.commit()
    return settings


def save_notification_attachment(file, pg):
    """Use the same PG file saving logic for notification attachments."""
    if not file or not getattr(file, "filename", ""):
        return None
    # store under uploads/<pg_name>/notifications/
    return save_pg_file(file, pg.pg_name, pg.owner_mobile, "notifications")


def send_email_notification(recipient_email, subject, body, attachment_path=None):
    """Send email notification - Working version"""

    if not recipient_email:
        print(f"ERROR: No recipient email provided")
        return False

    if not subject or not body:
        print(f"ERROR: Missing subject or body for email to {recipient_email}")
        return False

    try:
        from email.mime.text import MIMEText
        from email.mime.multipart import MIMEMultipart
        from email.mime.base import MIMEBase
        from email import encoders
        import smtplib

        # Create message
        msg = MIMEMultipart()
        msg["From"] = app.config["MAIL_USERNAME"]
        msg["To"] = recipient_email
        msg["Subject"] = subject

        # Plain text version
        msg.attach(MIMEText(body, "plain"))

        # Handle attachment if provided
        if attachment_path:
            if attachment_path.startswith("static/"):
                abs_path = os.path.join(app.root_path, attachment_path)
            else:
                abs_path = os.path.join(app.root_path, "static", attachment_path)

            if os.path.exists(abs_path):
                with open(abs_path, "rb") as attachment:
                    part = MIMEBase("application", "octet-stream")
                    part.set_payload(attachment.read())
                    encoders.encode_base64(part)
                    part.add_header(
                        "Content-Disposition",
                        f"attachment; filename={os.path.basename(abs_path)}",
                    )
                    msg.attach(part)

        # Send email
        server = smtplib.SMTP(app.config["MAIL_SERVER"], app.config["MAIL_PORT"])
        server.starttls()
        server.login(app.config["MAIL_USERNAME"], app.config["MAIL_PASSWORD"])
        server.send_message(msg)
        server.quit()

        print(f"Email sent successfully to {recipient_email}")
        return True

    except Exception as e:
        print(f"Email failed to {recipient_email}: {str(e)}")
        import traceback

        traceback.print_exc()
        return False


def send_sms_notification(phone, body):
    if not phone:
        return

    try:
        client = Client(app.config["TWILIO_SID"], app.config["TWILIO_AUTH"])
        client.messages.create(
            body=body,
            from_=app.config["TWILIO_SMS_NUMBER"],
            to=f"+91{phone}",  # India format
        )
        logger.info(f"SMS sent → {phone}")

    except Exception as e:
        logger.error(f"SMS error: {str(e)}")


def send_whatsapp_notification(phone, body):
    if not phone:
        return

    try:
        url = f"https://graph.facebook.com/v18.0/{app.config['WHATSAPP_PHONE_ID']}/messages"
        headers = {
            "Authorization": f"Bearer {app.config['WHATSAPP_TOKEN']}",
            "Content-Type": "application/json",
        }

        data = {
            "messaging_product": "whatsapp",
            "to": f"91{phone}",
            "type": "text",
            "text": {"body": body},
        }

        response = requests.post(url, headers=headers, json=data)
        logger.info(f"WhatsApp sent → {phone}, API Response: {response.text}")

    except Exception as e:
        logger.error(f"WhatsApp error: {str(e)}")


def dispatch_notification_to_resident(pg, resident, notification, settings):
    channels = (notification.channel or "in_app").split(",")

    # EMAIL
    if "email" in channels and settings.email_enabled:
        try:
            send_email_notification(
                recipient_email=resident.email,
                subject=notification.title,
                body=notification.message,
                attachment_path=notification.attachment_path,
            )
        except Exception as e:
            logger.error(f"Email notify error: {str(e)}")

    # SMS
    if "sms" in channels and settings.sms_enabled:
        try:
            send_sms_notification(resident.contact_no, notification.message)
        except Exception as e:
            logger.error(f"SMS notify error: {str(e)}")

    # WHATSAPP
    if "whatsapp" in channels and settings.whatsapp_enabled:
        try:
            send_whatsapp_notification(resident.contact_no, notification.message)
        except Exception as e:
            logger.error(f"WhatsApp notify error: {str(e)}")


# ------------ COMMUNICATIONS -------------------


@app.route("/pg/<owner_mobile>/communications", methods=["GET", "POST"])
def communications(owner_mobile):
    if "owner_mobile" not in session:
        return redirect(url_for("login"))

    if session["owner_mobile"] != owner_mobile:
        flash("Unauthorized access.", "danger")
        return redirect(url_for("index"))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash("PG not found.", "danger")
            return redirect(url_for("index"))

        settings = get_or_create_notification_settings(pg)

        # For drop-downs
        residents = (
            Residents.query.filter_by(pg_id=pg.pg_id)
            .order_by(Residents.name.asc())
            .all()
        )
        rooms = (
            PGRooms.query.filter_by(pg_id=pg.pg_id)
            .order_by(PGRooms.floor_no, PGRooms.room_no)
            .all()
        )
        floors = sorted({r.floor_no for r in rooms})

        # Handle POST (send message or update settings)
        if request.method == "POST":
            form_name = request.form.get("form_name", "send_message")

            # --- Update settings ---
            if form_name == "settings":
                settings.email_enabled = "email_enabled" in request.form
                settings.sms_enabled = "sms_enabled" in request.form
                settings.whatsapp_enabled = "whatsapp_enabled" in request.form
                settings.payment_due_auto = "payment_due_auto" in request.form
                settings.payment_paid_auto = "payment_paid_auto" in request.form
                settings.menu_change_auto = "menu_change_auto" in request.form
                try:
                    days = request.form.get("days_before_due")
                    if days:
                        settings.days_before_due = int(days)
                except ValueError:
                    pass

                db.session.commit()
                flash("Notification settings updated.", "success")
                return redirect(url_for("communications", owner_mobile=owner_mobile))

            # --- Send message ---
            title = request.form.get("title", "").strip()
            message = request.form.get("message", "").strip()
            target_type = request.form.get("target_type", "all")
            message_type = request.form.get("message_type", "general")
            is_urgent = "is_urgent" in request.form
            channels = request.form.getlist("channels")

            # CRITICAL FIX: Ensure channels is not empty
            if not channels:
                channels = ["in_app"]

            channel_str = ",".join(channels)

            if not title or not message:
                flash("Title and message are required.", "danger")
                return redirect(url_for("communications", owner_mobile=owner_mobile))

            # Target values
            resident_id = request.form.get("resident_id") or None
            target_floor = request.form.get("target_floor") or None
            target_room_no = request.form.get("target_room_no") or None

            if resident_id and resident_id != "":
                try:
                    resident_id = int(resident_id)
                except ValueError:
                    resident_id = None
            else:
                resident_id = None

            if target_floor and target_floor != "":
                try:
                    target_floor = int(target_floor)
                except ValueError:
                    target_floor = None
            else:
                target_floor = None

            if target_room_no and target_room_no == "":
                target_room_no = None

            # Attachment
            attachment = request.files.get("attachment")
            attachment_path = None
            if attachment and attachment.filename:
                attachment_path = save_notification_attachment(attachment, pg)

            # Optional meta (for payment/menu)
            meta = {}
            if message_type == "payment":
                meta["payment_related"] = True
                meta["payment_status"] = request.form.get("payment_status", "pending")
            if message_type == "menu":
                meta["menu_related"] = True
                meta["menu_date"] = request.form.get("menu_date", "")

            meta_json = json.dumps(meta) if meta else None

            # Determine recipients
            selected_residents = []

            if target_type == "all":
                selected_residents = residents
            elif target_type == "resident" and resident_id:
                r = Residents.query.filter_by(
                    pg_id=pg.pg_id, resident_id=resident_id
                ).first()
                if r:
                    selected_residents = [r]
            elif target_type == "floor" and target_floor is not None:
                room_ids = [
                    room.room_id for room in rooms if room.floor_no == target_floor
                ]
                if room_ids:
                    selected_residents = Residents.query.filter(
                        Residents.bed_id.in_(
                            db.session.query(Beds.bed_id).filter(
                                Beds.room_id.in_(room_ids)
                            )
                        )
                    ).all()
            elif target_type == "room" and target_room_no:
                room_ids = [
                    room.room_id for room in rooms if room.room_no == target_room_no
                ]
                if room_ids:
                    selected_residents = Residents.query.filter(
                        Residents.bed_id.in_(
                            db.session.query(Beds.bed_id).filter(
                                Beds.room_id.in_(room_ids)
                            )
                        )
                    ).all()

            # If no residents found create a general notification
            if not selected_residents:
                notif = Notification(
                    pg_id=pg.pg_id,
                    resident_id=None,
                    title=title,
                    message=message,
                    message_type=message_type,
                    channel=channel_str,
                    is_urgent=is_urgent,
                    target_type=target_type,
                    target_floor=target_floor,
                    target_room_no=target_room_no,
                    attachment_path=attachment_path,
                    meta_json=meta_json,
                )
                db.session.add(notif)
                db.session.commit()

                # Send email to manager if email channel selected
                if "email" in channels and settings.email_enabled and pg.manager_email:
                    email_body = f"Title: {title}\n\nMessage: {message}\n\nThis is a general announcement.\n\nPG: {pg.pg_name}"
                    if is_urgent:
                        email_body = f"URGENT: {email_body}"

                    send_email_notification(
                        recipient_email=pg.manager_email,
                        subject=f"[{pg.pg_name}] {title}",
                        body=email_body,
                        attachment_path=attachment_path,
                    )

                flash("Notification saved (no active residents matched).", "info")
                return redirect(url_for("communications", owner_mobile=owner_mobile))

            # Create per-resident notifications & send based on channels
            successful_emails = 0
            failed_emails = 0

            for res in selected_residents:
                notif = Notification(
                    pg_id=pg.pg_id,
                    resident_id=res.resident_id,
                    title=title,
                    message=message,
                    message_type=message_type,
                    channel=channel_str,
                    is_urgent=is_urgent,
                    target_type=target_type,
                    target_floor=target_floor,
                    target_room_no=target_room_no,
                    attachment_path=attachment_path,
                    meta_json=meta_json,
                )
                db.session.add(notif)
                db.session.flush()

                # Send EMAIL - CRITICAL PART
                if "email" in channels:
                    if settings.email_enabled:
                        if res.email and res.email.strip():
                            # Get room info for context
                            room_info = "N/A"
                            if res.bed and res.bed.room:
                                room_info = f"Floor {res.bed.room.floor_no}, Room {res.bed.room.room_no}, Bed {res.bed.bed_number}"

                            email_body = f"""Title: {title}

Message: {message}

Resident Details:
-----------------
Name: {res.name}
PG: {pg.pg_name}
Room: {room_info}
Contact: {res.contact_no}

This is an automated message from your PG Management System."""

                            if is_urgent:
                                email_subject = f"URGENT: [{pg.pg_name}] {title}"
                                email_body = f"URGENT NOTICE\n\n{email_body}"
                            else:
                                email_subject = f"[{pg.pg_name}] {title}"

                            # Send the email
                            success = send_email_notification(
                                recipient_email=res.email,
                                subject=email_subject,
                                body=email_body,
                                attachment_path=attachment_path,
                            )
                            if success:
                                successful_emails += 1
                            else:
                                failed_emails += 1
                    else:
                        pass  # Email disabled in settings

                # Send SMS if enabled
                if "sms" in channels and settings.sms_enabled and res.contact_no:
                    try:
                        send_sms_notification(res.contact_no, message[:160])
                    except Exception as e:
                        logger.error(f"SMS error: {str(e)}")

                # Send WhatsApp if enabled
                if (
                    "whatsapp" in channels
                    and settings.whatsapp_enabled
                    and res.contact_no
                ):
                    try:
                        send_whatsapp_notification(res.contact_no, message)
                    except Exception as e:
                        logger.error(f"WhatsApp error: {str(e)}")

            db.session.commit()

            # Create feedback message
            if successful_emails > 0:
                flash(
                    f"Notification sent successfully! Emails sent to {successful_emails} resident(s).",
                    "success",
                )
            elif failed_emails > 0:
                flash(
                    f"Notification saved but email sending failed. Check resident email addresses.",
                    "warning",
                )
            else:
                flash(
                    f"Notification sent to {len(selected_residents)} resident(s).",
                    "success",
                )

            return redirect(url_for("communications", owner_mobile=owner_mobile))

        # --- GET: list notifications with search & pagination ---
        page = request.args.get("page", 1, type=int)
        search = request.args.get("search", "").strip()
        msg_type_filter = request.args.get("msg_type", "")

        query = Notification.query.filter_by(pg_id=pg.pg_id)

        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(Notification.title.ilike(like), Notification.message.ilike(like))
            )

        if msg_type_filter:
            query = query.filter(Notification.message_type == msg_type_filter)

        query = query.order_by(Notification.created_at.desc())
        pagination = query.paginate(page=page, per_page=10, error_out=False)
        notifications = pagination.items

        # Map resident_id -> resident object for display
        resident_map = {r.resident_id: r for r in residents}

        return render_template(
            "communications.html",
            pg=pg,
            owner_mobile=owner_mobile,
            residents=residents,
            rooms=rooms,
            floors=floors,
            notifications=notifications,
            pagination=pagination,
            resident_map=resident_map,
            search=search,
            msg_type_filter=msg_type_filter,
            settings=settings,
        )

    except Exception as e:
        logger.error(f"Communications error: {str(e)}", exc_info=True)
        flash("Error loading communications page.", "danger")
        return redirect(url_for("index"))


@app.route("/pg/<owner_mobile>/resident/<int:resident_id>/notifications")
def resident_notifications(owner_mobile, resident_id):
    """
    Read-only mobile-view style page for a resident to see announcements.
    No login required here by default; you can add auth if you want.
    """
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return "PG not found", 404

        resident = Residents.query.filter_by(
            pg_id=pg.pg_id, resident_id=resident_id
        ).first()
        if not resident:
            return "Resident not found", 404

        # Find room/floor
        bed = resident.bed
        room = bed.room if bed else None
        floor_no = room.floor_no if room else None
        room_no = room.room_no if room else None

        # Notifications visible to this resident:
        # 1. Global (all)
        # 2. Floor-specific
        # 3. Room-specific
        # 4. Direct resident-specific
        q = (
            Notification.query.filter(Notification.pg_id == pg.pg_id)
            .filter(
                or_(
                    Notification.target_type == "all",
                    (Notification.target_type == "floor")
                    & (Notification.target_floor == floor_no),
                    (Notification.target_type == "room")
                    & (Notification.target_room_no == room_no),
                    (Notification.target_type == "resident")
                    & (Notification.resident_id == resident.resident_id),
                )
            )
            .order_by(Notification.created_at.desc())
        )

        notifications = q.all()

        # Optionally mark "read" only for resident-specific ones
        for n in notifications:
            if (
                n.target_type == "resident"
                and n.resident_id == resident.resident_id
                and not n.is_read
            ):
                n.is_read = True
        db.session.commit()

        return render_template(
            "resident_notifications.html",
            pg=pg,
            resident=resident,
            room=room,
            notifications=notifications,
        )

    except Exception as e:
        logger.error(f"Resident notifications error: {str(e)}", exc_info=True)
        return "Error loading notifications", 500


####### Raise Complaints #######


@app.errorhandler(Exception)
def handle_error(error):
    logger.error(f"Unhandled error: {str(error)}")
    flash("An unexpected error occurred. Please try again.", "danger")
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
    app.run(host="0.0.0.0", port=5000, debug=False)  # ❗ NOT 127.0.0.1
