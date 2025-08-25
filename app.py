from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify, send_file
from flask_wtf import FlaskForm
from flask_sqlalchemy import SQLAlchemy
from flask_mail import Mail, Message
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from config import Config
from models import db, PGList, PGRooms, Residents, Payments, Announcements, Complaints, MealMenu, OwnerFinancials, Beds, PastResidents, PastPayments, ExpenseCategory, Expenses
from forms import PGForm, RoomForm, DeleteRoomForm, LoginForm, ResidentForm, ForgotPasswordForm, ResetPasswordForm, MenuForm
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
from sqlalchemy import case
from flask import jsonify
from dateutil import parser
from calendar import month_name
from dateutil.parser import parse as date_parser
from dateutil.relativedelta import relativedelta
from itsdangerous import URLSafeTimedSerializer
import pandas as pd
from collections import defaultdict
from flask_wtf.csrf import CSRFProtect



app = Flask(__name__)
app.config.from_object(Config)
db.init_app(app)
mail = Mail(app)
csrf = CSRFProtect(app)  # Add CSRF protection


logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

if not hasattr(app, '_routes_initialized'):
    with app.app_context():
        try:
            db.create_all()
            logger.info("Database tables created successfully.")
        except Exception as e:
            logger.error(f"Failed to create database tables: {str(e)}")
    app._routes_initialized = True

def generate_reset_token(email):
    serializer = URLSafeTimedSerializer(app.config['SECRET_KEY'])
    return serializer.dumps(email, salt='password-reset-salt')

def verify_reset_token(token, expiration=3600):
    serializer = URLSafeTimedSerializer(app.config['SECRET_KEY'])
    try:
        data = serializer.loads(token, salt='password-reset-salt', max_age=expiration)
        return data  # now returns 'owner_mobile||manager_email'
    except Exception as e:
        print(f"Token verification failed: {e}")
        return None


def save_expense_file(file, pg_name):
    """Wrapper around save_file for expense receipts."""
    try:
        if file and hasattr(file, 'filename') and file.filename:
            safe_pg = secure_filename(pg_name.replace(" ", "_"))
            folder = os.path.join(app.config['UPLOAD_FOLDER'], safe_pg, "expenses")
            os.makedirs(folder, exist_ok=True)

            filename = datetime.now().strftime("%Y%m%d_%H%M%S_") + secure_filename(file.filename)
            file_path = os.path.join(folder, filename)
            file.save(file_path)

            # Return relative path so it works with url_for('static', filename=...)
            return os.path.relpath(file_path, start=os.path.join(app.root_path, "static")).replace("\\", "/")
        return None
    except Exception as e:
        logger.error(f"Error saving expense file: {str(e)}")
        return None


def save_pg_file(file, pg_name, owner_mobile, folder_type):
    try:
        if file and hasattr(file, 'filename') and file.filename:
            base_folder = os.path.join(app.root_path, 'static', 'uploads', secure_filename(pg_name.replace(" ", "_")), folder_type)
            os.makedirs(base_folder, exist_ok=True)

            filename = secure_filename(file.filename)
            file_path = os.path.join(base_folder, filename)
            file.save(file_path)

            return os.path.relpath(file_path, start=os.path.join(app.root_path, 'static')).replace("\\", "/")
        return None
    except Exception as e:
        app.logger.error(f"File save error: {str(e)}")
        return None


@app.route('/favicon.ico')
def favicon():
    return send_file(os.path.join(app.config['STATIC_FOLDER'], 'favicon.ico'), mimetype='image/x-icon')

# Add this to your Flask application
@app.template_filter('format_currency')
def format_currency(value):
    try:
        value = float(value)
        return "₹{:.2f}".format(value)
    except (ValueError, TypeError):
        return "₹0.00"

def get_monthly_status(resident):
    payments = Payments.query.filter_by(resident_id=resident.resident_id, payment_type='Rent').order_by(Payments.payment_for_month).all()
    join_date = parser.parse(str(resident.date_of_join)).date() if resident.date_of_join else date.today()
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
        status = 'Paid' if month_payments else 'Not Paid'
        payment_date = month_payments[0].payment_date if month_payments else None
        payment_method = month_payments[0].payment_method if month_payments else None
        monthly_status[month_key] = {
            'month_name': month_name[month.month],
            'year': month.year,
            'status': status,
            'total_paid': total_paid,
            'payments': month_payments,
            'payment_date': payment_date,
            'payment_method': payment_method
        }
    return monthly_status

def get_full_invoice(resident):
    payments = Payments.query.filter_by(resident_id=resident.resident_id, payment_type='Rent').order_by(Payments.payment_date).all()
    total_paid = sum(float(p.amount) for p in payments) + (resident.security_paid or 0.0)
    join_date = parser.parse(str(resident.date_of_join)).date() if resident.date_of_join else date.today()
    full_invoice = {
        'join_date': join_date,
        'end_date': date.today(),
        'total_paid': total_paid,
        'security_paid': resident.security_paid or 0.0,
        'payments': payments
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
    c.drawString(1 * inch, y, f"Accommodation Type: {resident.accommodation_type or '-'}")
    y -= 0.3 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.3 * inch
    c.setFont("Helvetica-Bold", 14)
    c.drawString(1 * inch, y, f"Monthly Invoice: {invoice['month_name']} {invoice['year']}")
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
    total = float(invoice['total_paid']) + (resident.security_paid or 0.0)
    c.drawString(1 * inch, y, "Total Paid")
    c.drawString(3.5 * inch, y, f"₹{total:.2f}")
    y -= 0.3 * inch
    c.setFont("Helvetica-Oblique", 10)
    c.drawString(1 * inch, y, f"Note: Only Advance Paid (₹{resident.advance_paid or 0:.2f}) is refundable upon leaving the PG.")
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
    c.drawString(1 * inch, y, f"Accommodation Type: {resident.accommodation_type or '-'}")
    y -= 0.3 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.3 * inch
    c.setFont("Helvetica-Bold", 14)
    c.drawString(1 * inch, y, f"Full Invoice: {full_invoice['join_date'].strftime('%Y-%m-%d')} to {full_invoice['end_date'].strftime('%Y-%m-%d')}")
    y -= 0.3 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.2 * inch
    c.drawString(1 * inch, y, "Date")
    c.drawString(2.5 * inch, y, "Method")
    c.drawString(4.0 * inch, y, "Amount (₹)")
    y -= 0.2 * inch
    c.line(1 * inch, y, width - 1 * inch, y)
    y -= 0.2 * inch
    for payment in full_invoice['payments']:
        payment_date = parser.parse(str(payment.payment_date)).date()
        c.drawString(1 * inch, y, payment_date.strftime('%Y-%m-%d'))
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
    c.drawString(1 * inch, y, f"Note: Only Advance Paid (₹{resident.advance_paid or 0:.2f}) is refundable upon leaving the PG.")
    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer

def weekday_name_to_index(name):
    """Monday=0 ... Sunday=6"""
    mapping = {
        'Monday': 0, 'Tuesday': 1, 'Wednesday': 2, 'Thursday': 3,
        'Friday': 4, 'Saturday': 5, 'Sunday': 6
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
                results.append({
                    'date': current,
                    'menu_id': m.menu_id,
                    'meal_type': m.meal_type,
                    'breakfast_veg': m.breakfast_veg,
                    'breakfast_nonveg': m.breakfast_nonveg,
                    'lunch_veg': m.lunch_veg,
                    'lunch_nonveg': m.lunch_nonveg,
                    'dinner_veg': m.dinner_veg,
                    'dinner_nonveg': m.dinner_nonveg,
                    'sweets': m.sweets,
                    'source_type': 'regular',
                    'source_day': m.day
                })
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

    special = MealMenu.query.filter(
        MealMenu.pg_id == pg_id,
        MealMenu.menu_type == 'special',
        MealMenu.specific_date >= today,
        MealMenu.specific_date <= end
    ).order_by(MealMenu.specific_date).all()

    # fetch all regular menus for this pg
    regular = MealMenu.query.filter(
        MealMenu.pg_id == pg_id,
        MealMenu.menu_type == 'regular'
    ).all()

    expanded_regular = expand_regular_menus_to_dates(regular, start_date=today, days=days)

    # transform special into same dict shape
    special_list = []
    for s in special:
        special_list.append({
            'date': s.specific_date,
            'menu_id': s.menu_id,
            'meal_type': s.meal_type,
            'breakfast_veg': s.breakfast_veg,
            'breakfast_nonveg': s.breakfast_nonveg,
            'lunch_veg': s.lunch_veg,
            'lunch_nonveg': s.lunch_nonveg,
            'dinner_veg': s.dinner_veg,
            'dinner_nonveg': s.dinner_nonveg,
            'sweets': s.sweets,
            'source_type': 'special',
            'occasion': s.occasion
        })

    combined = expanded_regular + special_list
    combined.sort(key=lambda x: x['date'])
    return combined

@app.route('/login', methods=['GET', 'POST'])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        try:
            pg = PGList.query.filter_by(owner_mobile=form.owner_mobile.data).first()
            if pg and check_password_hash(pg.password, form.password.data):
                session['owner_mobile'] = pg.owner_mobile
                logger.info(f"User logged in: {pg.owner_mobile}")
                flash('Login successful!', 'success')
                return redirect(url_for('index'))
            flash('Invalid mobile number or password.', 'danger')
        except Exception as e:
            logger.error(f"Login error: {str(e)}")
            flash('An error occurred during login.', 'danger')
    return render_template('login.html', form=form)

@app.route('/register', methods=['GET', 'POST'])
def register():
    form = PGForm()
    if form.validate_on_submit():
        try:
            if PGList.query.filter_by(owner_mobile=form.owner_mobile.data).first():
                flash('Mobile number already registered.', 'warning')
                return redirect(url_for('register'))

            sharing_prices = {}
            for i in range(1, form.sharing_count.data + 1):
                price = request.form.get(f'price_{i}_sharing')
                if not price:
                    flash(f'Price for {i}-sharing is missing.', 'danger')
                    return redirect(url_for('register'))
                sharing_prices[str(i)] = float(price)

            pg_logo_path = save_pg_file(form.pg_logo.data, form.pg_name.data, form.owner_mobile.data, "photos")
            pg_banner_path = save_pg_file(form.pg_banner.data, form.pg_name.data, form.owner_mobile.data, "photos")
            
            pg_images_folder = None
            if form.pg_images.data:
                folder_path = os.path.join(app.config['UPLOAD_FOLDER'], secure_filename(form.pg_name.data.replace(" ", "_")), "photos")
                os.makedirs(folder_path, exist_ok=True)
                for img in form.pg_images.data:
                    save_pg_file(img, form.pg_name.data, form.owner_mobile.data, "photos")
                pg_images_folder = folder_path

            owner_pan_path = save_pg_file(form.owner_pan.data, form.pg_name.data, form.owner_mobile.data, "documents")
            owner_aadhar_path = save_pg_file(form.owner_aadhar.data, form.pg_name.data, form.owner_mobile.data, "documents")

            new_pg = PGList(
                owner_mobile=form.owner_mobile.data,
                owner_name=form.owner_name.data,
                pg_name=form.pg_name.data,
                address=form.address.data,
                town_city=form.town_city.data,
                pincode=form.pincode.data,
                district=form.district.data,
                state=form.state.data,
                google_map_link=form.google_map_link.data,
                manager_mobile=form.manager_mobile.data,
                manager_name=form.manager_name.data,
                manager_email=form.manager_email.data,
                pg_for=form.pg_for.data,
                accommodation_type=form.accommodation_type.data,
                sharing_prices=json.dumps(sharing_prices),
                advance_amount=form.advance_amount.data,
                security_amount=form.security_amount.data,
                no_of_floors=form.no_of_floors.data,
                owner_pan_path=owner_pan_path,
                owner_aadhar_path=owner_aadhar_path,
                pg_logo_path=pg_logo_path,
                pg_banner_path=pg_banner_path,
                pg_images_folder=pg_images_folder,
                is_active=form.is_active.data,
                password=generate_password_hash(form.password.data)
            )

            db.session.add(new_pg)
            db.session.commit()

            flash('PG registered successfully! Please add rooms.', 'success')
            return redirect(url_for('register_rooms', owner_mobile=form.owner_mobile.data))

        except Exception as e:
            logger.error(f"Registration error: {str(e)}")
            db.session.rollback()
            flash('Error occurred while registering PG.', 'danger')

    return render_template('register.html', form=form)


@app.route('/register/rooms/<owner_mobile>', methods=['GET', 'POST'])
def register_rooms(owner_mobile):
    if 'pending_pg' not in session or session['pending_pg']['owner_mobile'] != owner_mobile:
        flash('Session expired. Please start registration again.', 'warning')
        logger.warning(f"Invalid session for owner_mobile: {owner_mobile}")
        return redirect(url_for('register'))

    no_of_floors = session['pending_pg']['no_of_floors']
    form = RoomForm()
    form.floor_no.choices = [(i, f'Floor {i}') for i in range(1, no_of_floors + 1)]

    if request.method == 'POST' and form.validate_on_submit():
        try:
            floor_no = form.floor_no.data
            room_no = form.room_no.data
            sharing_type = form.sharing_type.data
            total_beds = form.total_beds.data
            available_beds = form.available_beds.data

            expected_beds = int(sharing_type)
            if total_beds != expected_beds:
                flash(f'Total beds must be {expected_beds} for {sharing_type}-sharing.', 'danger')
                return redirect(url_for('register_rooms', owner_mobile=owner_mobile))

            if available_beds > total_beds:
                flash('Available beds cannot exceed total beds.', 'danger')
                return redirect(url_for('register_rooms', owner_mobile=owner_mobile))

            if 'rooms' not in session:
                session['rooms'] = []
            session['rooms'].append({
                'floor_no': floor_no,
                'room_no': room_no,
                'sharing_type': sharing_type,
                'total_beds': total_beds,
                'available_beds': available_beds
            })
            session.modified = True
            flash(f'Room {room_no} on floor {floor_no} added.', 'success')
            logger.info(f"Added room {room_no} for {owner_mobile}")
            return redirect(url_for('register_rooms', owner_mobile=owner_mobile))
        except Exception as e:
            logger.error(f"Room addition error: {str(e)}")
            flash('Error adding room.', 'danger')
            return redirect(url_for('register_rooms', owner_mobile=owner_mobile))

    if request.method == 'POST' and 'finalize' in request.form:
        try:
            pg_data = session['pending_pg']
            new_pg = PGList(
                owner_mobile=pg_data['owner_mobile'],
                owner_name=pg_data['owner_name'],
                pg_name=pg_data['pg_name'],
                address=pg_data['address'],
                manager_mobile=pg_data['manager_mobile'],
                manager_name=pg_data['manager_name'],
                manager_email=pg_data['manager_email'],
                pg_for=pg_data['pg_for'],
                accommodation_type=pg_data['accommodation_type'],
                sharing_prices=pg_data['sharing_prices'],
                advance_amount=pg_data['advance_amount'],
                security_amount=pg_data['security_amount'],
                no_of_floors=pg_data['no_of_floors'],
                pg_images=pg_data['pg_images'],
                password=generate_password_hash(pg_data['password'])
            )
            db.session.add(new_pg)
            db.session.flush()

            if 'rooms' in session and session['rooms']:
                for room_data in session['rooms']:
                    room = PGRooms(
                        pg_id=new_pg.pg_id,
                        floor_no=room_data['floor_no'],
                        room_no=room_data['room_no'],
                        sharing_type=room_data['sharing_type'],
                        total_beds=room_data['total_beds'],
                        available_beds=room_data['available_beds']
                    )
                    db.session.add(room)
                    db.session.flush()
                    for i in range(1, room_data['total_beds'] + 1):
                        bed = Beds(room_id=room.room_id, bed_number=i)
                        db.session.add(bed)
            else:
                flash('No rooms added. Please add at least one room.', 'warning')
                return redirect(url_for('register_rooms', owner_mobile=owner_mobile))

            db.session.commit()
            logger.info(f"PG registered: {new_pg.owner_mobile}")
            flash('PG and rooms registered successfully! Please login.', 'success')
            session.pop('pending_pg', None)
            session.pop('rooms', None)
            return redirect(url_for('login'))
        except Exception as e:
            db.session.rollback()
            logger.error(f"Finalize error: {str(e)}")
            flash(f'Error finalizing registration: {str(e)}', 'danger')
            return redirect(url_for('register_rooms', owner_mobile=owner_mobile))

    floors = list(range(1, no_of_floors + 1))
    rooms_by_floor = {}
    resident_details = {}
    if 'rooms' in session:
        for room in session['rooms']:
            floor = room['floor_no']
            if floor not in rooms_by_floor:
                rooms_by_floor[floor] = []
            rooms_by_floor[floor].append(room)
            resident_details[(floor, room['room_no'])] = []
    
    return render_template('register_rooms.html', form=form, owner_mobile=owner_mobile, no_of_floors=no_of_floors, floors=floors, rooms_by_floor=rooms_by_floor, resident_details=resident_details)

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    form = ForgotPasswordForm()
    if form.validate_on_submit():
        try:
            pg = PGList.query.filter_by(owner_mobile=form.owner_mobile.data).first()
            if pg:
                if pg.manager_email:
                    token = generate_reset_token(f"{pg.owner_mobile}||{pg.manager_email}")
                    reset_link = url_for('reset_password', token=token, _external=True)
                    msg = Message('Password Reset Request',
                                  sender=app.config['MAIL_USERNAME'],
                                  recipients=[pg.manager_email])
                    msg.body = f'''Hi,

To reset your password, click the following link:
{reset_link}

If you did not make this request, ignore this email.
'''
                    mail.send(msg)
                    flash('Password reset link sent to your email.', 'success')
                else:
                    flash('No email is registered for this PG.', 'warning')
            else:
                flash('Mobile number not found.', 'danger')
            return redirect(url_for('login'))
        except Exception as e:
            logger.error(f"Forgot password error: {str(e)}")
            flash('Error sending recovery email.', 'danger')
    return render_template('forgot_password.html', form=form)

@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    try:
        data = verify_reset_token(token)
        if not data or '||' not in data:
            flash('Invalid or expired reset link.', 'danger')
            return redirect(url_for('forgot_password'))

        owner_mobile, email = data.split('||')
        pg = PGList.query.filter_by(owner_mobile=owner_mobile, manager_email=email).first()
        if not pg:
            flash('PG not found for reset.', 'danger')
            return redirect(url_for('forgot_password'))

        form = ResetPasswordForm()
        if form.validate_on_submit():
            hashed_password = generate_password_hash(form.new_password.data)
            pg.password = hashed_password
            db.session.commit()
            flash('Your password has been updated successfully.', 'success')
            return redirect(url_for('login'))

        return render_template('reset_password.html', form=form)

    except Exception as e:
        flash(f'Reset failed: {str(e)}', 'danger')
        return redirect(url_for('forgot_password'))


@app.route('/logout')
def logout():
    session.pop('owner_mobile', None)
    flash('Logged out successfully.', 'success')
    return redirect(url_for('login'))

@app.route('/', methods=['GET'])
def index():
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))
    
    try:
        pgs = PGList.query.filter_by(owner_mobile=session['owner_mobile']).all()
        if pgs:
            pg = pgs[0]

            # ✅ Collect PG images dynamically from folder
            pg_images = []
            if pg.pg_images_folder and os.path.exists(pg.pg_images_folder):
                for file_name in os.listdir(pg.pg_images_folder):
                    if file_name.lower().endswith(('.jpg', '.jpeg', '.png')):
                        rel_path = os.path.relpath(
                            os.path.join(pg.pg_images_folder, file_name),
                            start=os.path.join(app.root_path, 'static')
                        )
                        pg_images.append(rel_path.replace("\\", "/"))

            # Fetch rooms and organize by floor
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
                total_occupied_beds += (room.total_beds - room.available_beds)

                residents = Residents.query.filter(
                    Residents.bed_id.in_(
                        db.session.query(Beds.bed_id).filter(Beds.room_id == room.room_id)
                    )
                ).all()
                resident_details[(floor, room.room_no)] = residents

            # Financials
            financials = OwnerFinancials.query.filter_by(pg_id=pg.pg_id).all()

            # Monthly payments
            payments = Payments.query.filter_by(pg_id=pg.pg_id).all()
            monthly_payments = {}
            for payment in payments:
                payment_date = parser.parse(str(payment.payment_date)).date()
                month_key = f"{payment_date.year}-{payment_date.month}"
                if month_key not in monthly_payments:
                    monthly_payments[month_key] = {
                        'month_name': month_name[payment_date.month],
                        'year': payment_date.year,
                        'month': payment_date.month,
                        'total': 0.0
                    }
                monthly_payments[month_key]['total'] += float(payment.amount)

            monthly_payments = {
                k: v for k, v in sorted(
                    monthly_payments.items(),
                    key=lambda x: (x[1]['year'], x[1]['month']),
                    reverse=True
                )
            }

            # Pending payments
            today = date.today()
            residents = Residents.query.filter_by(pg_id=pg.pg_id).all()
            pending_payments = {'total': 0.0, 'residents': []}
            for resident in residents:
                if not resident.is_rent_paid_this_month:
                    is_overdue = False
                    if resident.next_rent_due_date:
                        try:
                            due_date = parser.parse(str(resident.next_rent_due_date)).date()
                            if due_date < today:
                                is_overdue = True
                        except ValueError:
                            logger.warning(f"Invalid due date for resident {resident.resident_id}")
                    room = PGRooms.query.filter_by(room_id=resident.bed.room_id).first() if resident.bed else None
                    pending_payments['residents'].append({
                        'name': resident.name,
                        'rent_amount': resident.rent_amount,
                        'room_no': room.room_no if room else 'N/A',
                        'is_overdue': is_overdue
                    })
                    pending_payments['total'] += float(resident.rent_amount)

            return render_template(
                'index.html',
                pgs=pgs,
                financials=financials,
                rooms_by_floor=rooms_by_floor,
                resident_details=resident_details,
                monthly_payments=monthly_payments,
                pending_payments=pending_payments,
                pg_images=pg_images,  # ✅ pass new pg_images list
                total_rooms=total_rooms,
                total_available_beds=total_available_beds,
                total_occupied_beds=total_occupied_beds
            )
        return render_template('index.html', pgs=pgs)

    except Exception as e:
        logger.error(f"Index error: {str(e)}")
        flash('Error loading PG listings.', 'danger')
        return redirect(url_for('login'))

@app.route('/pg/<owner_mobile>', methods=['GET', 'POST'])
def pg_details(owner_mobile):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash('PG not found.', 'danger')
        return redirect(url_for('index'))

    form = PGForm(obj=pg)

    # Load existing sharing prices
    try:
        sharing_prices = json.loads(pg.sharing_prices) if getattr(pg, 'sharing_prices', None) else {}
        form.sharing_count.data = len(sharing_prices) if isinstance(sharing_prices, dict) else form.sharing_count.data
    except Exception:
        sharing_prices = {}
        form.sharing_count.data = form.sharing_count.data

    if form.validate_on_submit():
        try:
            # ---- textual fields (explicit assignments) ----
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
            pg.is_active = form.is_active.data if form.is_active.data is not None else pg.is_active

            # ---- sharing prices ----
            sharing_count = form.sharing_count.data or 0
            new_sharing_prices = {}
            for i in range(1, sharing_count + 1):
                raw = request.form.get(f"sharing_price_{i}", "")
                try:
                    new_sharing_prices[f"{i}-sharing"] = float(raw) if raw != "" else 0.0
                except ValueError:
                    new_sharing_prices[f"{i}-sharing"] = 0.0
            pg.sharing_prices = json.dumps(new_sharing_prices)

            # ---- DOCUMENTS: handle both explicit form fields and legacy 'document_file' upload ----
            selected_doc_type = (form.document_type.data or "").strip() if hasattr(form, 'document_type') else None

            # prefer named fields if present
            if hasattr(form, 'owner_aadhar') and form.owner_aadhar.data:
                path = save_pg_file(form.owner_aadhar.data, pg.pg_name, owner_mobile, 'documents/aadhar')
                setattr(pg, 'owner_aadhar_path', path)
                selected_doc_type = 'aadhar'
            if hasattr(form, 'owner_pan') and form.owner_pan.data:
                path = save_pg_file(form.owner_pan.data, pg.pg_name, owner_mobile, 'documents/pan')
                setattr(pg, 'owner_pan_path', path)
                selected_doc_type = 'pan'
            if hasattr(form, 'owner_passport') and form.owner_passport.data:
                path = save_pg_file(form.owner_passport.data, pg.pg_name, owner_mobile, 'documents/passport')
                setattr(pg, 'owner_passport_path', path)
                selected_doc_type = 'passport'
            if hasattr(form, 'owner_other_doc') and form.owner_other_doc.data:
                path = save_pg_file(form.owner_other_doc.data, pg.pg_name, owner_mobile, 'documents/other')
                setattr(pg, 'owner_other_doc_path', path)
                selected_doc_type = 'other'

            # fallback: if somebody used a single file input named 'document_file' in older templates
            if 'document_file' in request.files:
                f = request.files.get('document_file')
                if f and getattr(f, 'filename', ''):
                    dtype = selected_doc_type or 'other'
                    folder = f"documents/{dtype}"
                    path = save_pg_file(f, pg.pg_name, owner_mobile, folder)
                    # write into the appropriate DB column
                    if dtype == 'aadhar':
                        setattr(pg, 'owner_aadhar_path', path)
                    elif dtype == 'pan':
                        setattr(pg, 'owner_pan_path', path)
                    elif dtype == 'passport':
                        setattr(pg, 'owner_passport_path', path)
                    else:
                        setattr(pg, 'owner_other_doc_path', path)
                    selected_doc_type = dtype

            # persist the chosen document type (if available)
            if selected_doc_type:
                setattr(pg, 'document_type', selected_doc_type)

            # ---- Branding ----
            if hasattr(form, 'pg_logo') and form.pg_logo.data:
                pg.pg_logo_path = save_pg_file(form.pg_logo.data, pg.pg_name, owner_mobile, 'logo')
            if hasattr(form, 'pg_banner') and form.pg_banner.data:
                pg.pg_banner_path = save_pg_file(form.pg_banner.data, pg.pg_name, owner_mobile, 'banner')

            # ---- Gallery images ----
            if hasattr(form, 'pg_images') and form.pg_images.data:
                # set images folder relative path e.g. uploads/PG_Name/photos
                photos_rel = os.path.join('uploads', secure_filename(pg.pg_name.replace(" ", "_")), 'photos').replace("\\", "/")
                pg.pg_images_folder = photos_rel

                abs_photos_folder = os.path.join(app.root_path, 'static', photos_rel)
                os.makedirs(abs_photos_folder, exist_ok=True)

                for uploaded in form.pg_images.data:
                    if uploaded and getattr(uploaded, 'filename', ''):
                        save_pg_file(uploaded, pg.pg_name, owner_mobile, 'photos')

            # ---- Password update (only if provided) ----
            if form.password.data:
                pg.password = generate_password_hash(form.password.data)

            db.session.commit()
            flash('PG details updated successfully!', 'success')
            return redirect(url_for('pg_details', owner_mobile=owner_mobile))

        except Exception as e:
            db.session.rollback()
            logger.error(f"Error updating PG details: {e}", exc_info=True)
            flash(f'Error updating PG details: {str(e)}', 'danger')

    # --- Prepare gallery list (exclude logo/banner files) ---
    pg_images = []
    try:
        folder_rel = getattr(pg, 'pg_images_folder', None)
        if folder_rel:
            abs_folder = os.path.join(app.root_path, 'static', folder_rel)
            if os.path.exists(abs_folder):
                exclude = set()
                if getattr(pg, 'pg_logo_path', None):
                    exclude.add(os.path.basename(pg.pg_logo_path))
                if getattr(pg, 'pg_banner_path', None):
                    exclude.add(os.path.basename(pg.pg_banner_path))

                for fname in os.listdir(abs_folder):
                    if fname.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')):
                        if fname in exclude:
                            continue
                        pg_images.append(f"{folder_rel}/{fname}".replace("\\", "/"))
    except Exception:
        logger.exception("Failed to build pg_images list")

    # --- Owner document to show (based on pg.document_type) ---
    owner_document_path = None
    doc_type_val = getattr(pg, 'document_type', None)
    if doc_type_val:
        doc_map = {
            'aadhar': getattr(pg, 'owner_aadhar_path', None),
            'pan': getattr(pg, 'owner_pan_path', None),
            'passport': getattr(pg, 'owner_passport_path', None),
            'other': getattr(pg, 'owner_other_doc_path', None)
        }
        owner_document_path = doc_map.get(doc_type_val)

    # Ensure paths are safe for url_for('static', filename=...)
    def to_rel(p):
        return p.replace("\\", "/") if p else None

    return render_template(
        'pg_details.html',
        form=form,
        pg=pg,
        sharing_prices=sharing_prices,
        pg_images=pg_images,
        owner_document_path=to_rel(owner_document_path),
        pg_logo_path=to_rel(getattr(pg, 'pg_logo_path', None)),
        pg_banner_path=to_rel(getattr(pg, 'pg_banner_path', None))
    )


@app.route('/pg/<owner_mobile>/edit', methods=['GET', 'POST'])
def edit_pg(owner_mobile):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))
    
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash('PG not found.', 'danger')
        return redirect(url_for('index'))
    
    form = PGForm(obj=pg)
    
    # Parse sharing_prices to set sharing_count
    try:
        sharing_prices = json.loads(pg.sharing_prices) if pg.sharing_prices else {}
        form.sharing_count.data = len(sharing_prices) if isinstance(sharing_prices, dict) else 0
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
            sharing_prices = {f"{i}-sharing": form.data.get(f"sharing_price_{i}", 0) for i in range(1, sharing_count + 1)}
            pg.sharing_prices = json.dumps(sharing_prices)

            # Handle file uploads
            if form.owner_pan.data:
                pg.owner_pan_path = save_pg_file(form.owner_pan.data, pg.pg_name, owner_mobile, 'owner_documents')
            if form.owner_aadhar.data:
                pg.owner_aadhar_path = save_pg_file(form.owner_aadhar.data, pg.pg_name, owner_mobile, 'owner_documents')
            if form.pg_logo.data:
                pg.pg_logo_path = save_pg_file(form.pg_logo.data, pg.pg_name, owner_mobile, 'pg_images')
            if form.pg_banner.data:
                pg.pg_banner_path = save_pg_file(form.pg_banner.data, pg.pg_name, owner_mobile, 'pg_images')
            if form.pg_images.data:
                pg_images_folder = os.path.join(app.config['UPLOAD_FOLDER'], secure_filename(pg.pg_name.replace(" ", "_")), 'pg_images')
                pg.pg_images_folder = pg_images_folder
                for img in form.pg_images.data:
                    save_pg_file(img, pg.pg_name, owner_mobile, 'pg_images')

            # Update password only if provided
            if form.password.data:
                pg.password = generate_password_hash(form.password.data)

            db.session.commit()
            flash('PG details updated successfully!', 'success')
            return redirect(url_for('index'))
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error updating PG details: {str(e)}")
            flash('Error updating PG details.', 'danger')

    return render_template('pg_details.html', form=form, pg=pg, pg_images=pg.pg_images_folder)

@app.route('/pg/<owner_mobile>/rooms', methods=['GET', 'POST'])
def manage_rooms(owner_mobile):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash('PG not found.', 'danger')
            return jsonify({'success': False, 'message': 'PG not found'}), 404

        room_form = RoomForm()
        delete_form = DeleteRoomForm()
        room_form.floor_no.choices = [(i, f'Floor {i}') for i in range(1, pg.no_of_floors + 1)]

        if request.method == 'POST' and room_form.validate_on_submit() and 'save_room' in request.form:
            floor_no = room_form.floor_no.data
            room_no = room_form.room_no.data
            sharing_type = room_form.sharing_type.data
            total_beds = room_form.total_beds.data
            available_beds = room_form.available_beds.data
            room_id = room_form.room_id.data

            logger.info(f"Processing room form: room_id={room_id}, floor_no={floor_no}, room_no={room_no}")

            expected_beds = int(sharing_type)
            if total_beds != expected_beds:
                return jsonify({'success': False, 'message': f'Total beds must be {expected_beds} for {sharing_type}-sharing.'}), 400

            if available_beds > total_beds:
                return jsonify({'success': False, 'message': 'Available beds cannot exceed total beds.'}), 400

            if room_id:
                room = db.session.get(PGRooms, room_id)
                if not room or room.pg_id != pg.pg_id:
                    return jsonify({'success': False, 'message': 'Invalid room ID.'}), 400

                residents_count = Residents.query.filter(Residents.bed_id.in_(
                    db.session.query(Beds.bed_id).filter(Beds.room_id == room_id)
                )).count()
                if available_beds < residents_count:
                    return jsonify({'success': False, 'message': f'Cannot set available beds to {available_beds}. {residents_count} beds are occupied.'}), 400

                existing_room = PGRooms.query.filter_by(pg_id=pg.pg_id, floor_no=floor_no, room_no=room_no).first()
                if existing_room and existing_room.room_id != room.room_id:
                    return jsonify({'success': False, 'message': f'Room {room_no} already exists on floor {floor_no}.'}), 400

                current_beds = Beds.query.filter_by(room_id=room_id).count()
                if total_beds > current_beds:
                    for i in range(current_beds + 1, total_beds + 1):
                        bed = Beds(room_id=room_id, bed_number=i)
                        db.session.add(bed)
                elif total_beds < current_beds:
                    beds_to_delete = Beds.query.filter(
                        Beds.room_id == room_id,
                        Beds.bed_number > total_beds,
                        ~Beds.bed_id.in_(db.session.query(Residents.bed_id))
                    ).all()
                    if Residents.query.filter(Residents.bed_id.in_(
                        db.session.query(Beds.bed_id).filter(Beds.room_id == room_id, Beds.bed_number > total_beds)
                    )).count() > 0:
                        return jsonify({'success': False, 'message': 'Cannot reduce beds. Some beds are occupied.'}), 400
                    for bed in beds_to_delete:
                        db.session.delete(bed)

                room.floor_no = floor_no
                room.room_no = room_no
                room.sharing_type = sharing_type
                room.total_beds = total_beds
                room.available_beds = available_beds
                message = f'Room {room_no} updated successfully.'
            else:
                if PGRooms.query.filter_by(pg_id=pg.pg_id, floor_no=floor_no, room_no=room_no).first():
                    return jsonify({'success': False, 'message': f'Room {room_no} already exists on floor {floor_no}.'}), 400

                room = PGRooms(
                    pg_id=pg.pg_id,
                    floor_no=floor_no,
                    room_no=room_no,
                    sharing_type=sharing_type,
                    total_beds=total_beds,
                    available_beds=available_beds
                )
                db.session.add(room)
                db.session.flush()
                for i in range(1, total_beds + 1):
                    bed = Beds(room_id=room.room_id, bed_number=i)
                    db.session.add(bed)
                message = f'Room {room_no} added successfully.'

            db.session.commit()
            logger.info(f"Room {'updated' if room_id else 'added'}: {room_no} for {owner_mobile}")
            return jsonify({'success': True, 'message': message})

        if request.method == 'POST' and 'delete_room' in request.form:
            if not delete_form.validate_on_submit():
                logger.warning(f"Delete form validation failed: {delete_form.errors}")
                return jsonify({'success': False, 'message': 'Form validation failed: ' + str(delete_form.errors)}), 400

            room_id = delete_form.room_id.data
            logger.info(f"Attempting to delete room_id: {room_id}")
            room = db.session.get(PGRooms, room_id)
            if not room or room.pg_id != pg.pg_id:
                logger.warning(f"Invalid room_id: {room_id} for pg_id: {pg.pg_id}")
                return jsonify({'success': False, 'message': 'Invalid room ID.'}), 400

            residents_count = Residents.query.filter(Residents.bed_id.in_(
                db.session.query(Beds.bed_id).filter(Beds.room_id == room_id)
            )).count()
            if residents_count > 0:
                return jsonify({'success': False, 'message': f'Cannot delete room {room.room_no} with {residents_count} assigned residents.'}), 400

            Beds.query.filter_by(room_id=room_id).delete()
            db.session.delete(room)
            db.session.commit()
            logger.info(f"Room deleted: {room.room_no} for {owner_mobile}")
            return jsonify({'success': True, 'message': f'Room {room.room_no} deleted successfully.'})

        rooms = PGRooms.query.filter_by(pg_id=pg.pg_id).all()
        rooms_by_floor = {}
        resident_details = {}
        for room in rooms:
            floor = room.floor_no
            if floor not in rooms_by_floor:
                rooms_by_floor[floor] = []
            rooms_by_floor[floor].append(room)
            residents = Residents.query.filter(Residents.bed_id.in_(
                db.session.query(Beds.bed_id).filter(Beds.room_id == room.room_id)
            )).all()
            resident_details[(floor, room.room_no)] = residents

        floors = list(range(1, pg.no_of_floors + 1))
        return render_template('manage_rooms.html', pg=pg, room_form=room_form, delete_form=delete_form, floors=floors, rooms_by_floor=rooms_by_floor, resident_details=resident_details)
    except Exception as e:
        import traceback
        logger.error(f"Error managing rooms: {e}")
        traceback.print_exc()
        return jsonify({"success": False, "message": f"Error managing rooms: {str(e)}"})


@app.route('/pg/<owner_mobile>/rooms_data', methods=['GET'])
def get_rooms_data(owner_mobile):
    try:
        if 'owner_mobile' not in session or session['owner_mobile'] != owner_mobile:
            return jsonify({'success': False, 'message': 'Unauthorized'}), 401

        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({'success': False, 'message': 'PG not found'}), 404

        # Get all rooms with their residents
        rooms = db.session.query(
            PGRooms
        ).filter(
            PGRooms.pg_id == pg.pg_id
        ).all()

        rooms_by_floor = defaultdict(list)
        
        for room in rooms:
            # Get residents for this room
            residents = db.session.query(
                Residents.name,
                Residents.contact_no,
                Residents.resident_id
            ).join(
                Beds, Residents.bed_id == Beds.bed_id
            ).filter(
                Beds.room_id == room.room_id
            ).all()

            resident_list = [{
                'name': r.name,
                'contact_no': r.contact_no,
                'resident_id': r.resident_id
            } for r in residents]

            rooms_by_floor[room.floor_no].append({
                'room_id': room.room_id,
                'floor_no': room.floor_no,
                'room_no': room.room_no,
                'sharing_type': room.sharing_type,
                'total_beds': room.total_beds,
                'available_beds': room.available_beds,
                'residents': resident_list
            })

        return jsonify({
            'success': True,
            'rooms_by_floor': [
                {'floor': k, 'rooms': v} 
                for k, v in sorted(rooms_by_floor.items())
            ]
        })

    except Exception as e:
        logger.error(f"Rooms data error: {str(e)}", exc_info=True)
        return jsonify({
            'success': False,
            'message': 'Failed to load room data',
            'error': str(e)
        }), 500

@app.route('/pg/<owner_mobile>/get_room/<int:room_id>', methods=['GET'])
def get_room(owner_mobile, room_id):
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({'error': 'PG not found'}), 404
        room = db.session.get(PGRooms, room_id)
        if not room or room.pg_id != pg.pg_id:
            return jsonify({'error': 'Room not found'}), 404
        return jsonify({
            'room_id': room.room_id,
            'floor_no': room.floor_no,
            'room_no': room.room_no,
            'sharing_type': room.sharing_type,
            'total_beds': room.total_beds,
            'available_beds': room.available_beds
        })
    except Exception as e:
        logger.error(f"Get room error: {str(e)}")
        return jsonify({'error': 'Server error'}), 500

@app.route('/pg/<owner_mobile>/residents', methods=['GET', 'POST'])
def manage_residents(owner_mobile):
    if 'owner_mobile' not in session:
        flash('Please log in to access this page.', 'danger')
        return redirect(url_for('login'))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash('PG not found.', 'danger')
            logger.error(f"PG not found for owner_mobile: {owner_mobile}")
            return redirect(url_for('index'))

        form = ResidentForm()
        form.floor_no.choices = [(0, 'Select Floor')] + [(i, f'Floor {i}') for i in range(1, pg.no_of_floors + 1)]
        form.room_id.choices = [(0, 'Select Room')]
        form.bed_id.choices = [(0, 'Select Bed')]
        form.gender.choices = [('', 'Select Gender'), ('Male', 'Male'), ('Female', 'Female'), ('Other', 'Other')]
        form.document_type.choices = [('', 'Select Document Type'), ('Aadhar Card', 'Aadhar Card'), ('PAN Card', 'PAN Card'), ('Passport', 'Passport'), ('Other', 'Other')]
        form.stay_type.choices = [('', 'Select Stay Type'), ('Short-term', 'Short-term'), ('Long-term', 'Long-term')]
        form.accommodation_type.choices = [('', 'Select Accommodation Type'), ('AC', 'AC'), ('Non-AC', 'Non-AC')]

        # Fetch resident details
        resident_details = []
        residents = Residents.query.filter_by(pg_id=pg.pg_id).all()

        for resident in residents:
            bed = resident.bed
            room = bed.room if bed else None
            payments = Payments.query.filter_by(resident_id=resident.resident_id, payment_type='Rent').all()
            total_paid = sum(payment.amount for payment in payments)
            is_overdue = False

            try:
                join_date = resident.date_of_join if resident.date_of_join else date.today()
                current_date = date.today()
                current_month = current_date.replace(day=1)

                current_month_payment = any(
                    date_parser(str(p.payment_date)).date().replace(day=1) == current_month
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
                            logger.warning(f"Invalid next_rent_due_date for resident {resident.resident_id}: {resident.next_rent_due_date}")
                            due_date = join_date + relativedelta(months=1)
                            resident.next_rent_due_date = due_date
                    else:
                        due_date = resident.next_rent_due_date

                    if current_month_payment and due_date <= current_date:
                        resident.next_rent_due_date = due_date + relativedelta(months=1)

                if resident.next_rent_due_date and resident.next_rent_due_date < current_date and not resident.is_rent_paid_this_month:
                    is_overdue = True

                db.session.commit()
            except ValueError as ve:
                logger.warning(f"Invalid date for resident {resident.resident_id}: {str(ve)}")
                db.session.rollback()
                continue

            detail = {
                'resident': resident,
                'floor_no': room.floor_no if room else None,
                'room_no': room.room_no if room else None,
                'bed_number': bed.bed_number if bed else None,
                'sharing_type': room.sharing_type if room else None,
                'total_paid': total_paid,
                'is_overdue': is_overdue
            }
            resident_details.append(detail)

        if not residents:
            logger.info(f"No residents found for pg_id: {pg.pg_id}")

        if request.method == 'POST':
            resident_id = form.resident_id.data if form.resident_id.data else None
            logger.info(f"Processing resident form for owner_mobile: {owner_mobile}, resident_id: {resident_id or 'New Resident'}")
            logger.info(f"Form data: {request.form}")

            if not (form.name.data and form.contact_no.data and form.rent_amount.data and form.next_rent_due_date.data):
                flash('Please fill all required fields (Name, Contact Number, Rent Amount, Next Rent Due Date).', 'danger')
                return render_template('residents.html', owner_mobile=owner_mobile, pg=pg, form=form, resident_details=resident_details, past_resident_details=[])

            room_id = form.room_id.data
            bed_id = form.bed_id.data

            if room_id == 0:
                flash('Please select a valid room.', 'danger')
                return render_template('residents.html', owner_mobile=owner_mobile, pg=pg, form=form, resident_details=resident_details, past_resident_details=[])

            if bed_id == 0:
                flash('Please select a valid bed.', 'danger')
                return render_template('residents.html', owner_mobile=owner_mobile, pg=pg, form=form, resident_details=resident_details, past_resident_details=[])

            room = PGRooms.query.filter_by(room_id=room_id, pg_id=pg.pg_id).first()
            if not room:
                flash('Selected room does not exist or is not part of this PG.', 'danger')
                return render_template('residents.html', owner_mobile=owner_mobile, pg=pg, form=form, resident_details=resident_details, past_resident_details=[])

            bed = Beds.query.filter_by(bed_id=bed_id, room_id=room_id).first()
            if not bed:
                flash('Selected bed does not exist or is not in the selected room.', 'danger')
                return render_template('residents.html', owner_mobile=owner_mobile, pg=pg, form=form, resident_details=resident_details, past_resident_details=[])

            existing_resident = Residents.query.filter(Residents.bed_id == bed_id, Residents.resident_id != resident_id).first()
            if existing_resident:
                flash('Selected bed is already occupied by another resident.', 'danger')
                return render_template('residents.html', owner_mobile=owner_mobile, pg=pg, form=form, resident_details=resident_details, past_resident_details=[])

            try:
                photo_file = form.photo.data
                document_file = form.document.data
                photo_path = None
                document_path = None

                # Only save new photo if provided
                if photo_file and hasattr(photo_file, 'filename') and photo_file.filename:
                    photo_filename = f"{form.contact_no.data}_photo_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{photo_file.filename.split('.')[-1]}"
                    photo_path = os.path.join('Uploads', photo_filename).replace('\\', '/')
                    photo_file.save(os.path.join(app.config['UPLOAD_FOLDER'], photo_filename))
                else:
                    # Retain existing photo_path if editing
                    if resident_id:
                        resident = Residents.query.get(resident_id)
                        photo_path = resident.photo_path

                # Only save new document if provided
                if document_file and hasattr(document_file, 'filename') and document_file.filename:
                    document_filename = f"{form.contact_no.data}_doc_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{document_file.filename.split('.')[-1]}"
                    document_path = os.path.join('Uploads', document_filename).replace('\\', '/')
                    document_file.save(os.path.join(app.config['UPLOAD_FOLDER'], document_filename))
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
                        flash('Resident not found.', 'danger')
                        logger.error(f"Resident not found: {resident_id}")
                        return redirect(url_for('manage_residents', owner_mobile=owner_mobile))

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
                    resident.leaving_date = form.leaving_date.data if form.leaving_date.data else None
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
                        total_paid = sum(payment.amount for payment in Payments.query.filter_by(resident_id=resident.resident_id, payment_type='Rent').all())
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
                            total_paid=total_paid
                        )
                        db.session.add(past_resident)
                        room.available_beds += 1
                        db.session.delete(resident)
                        db.session.commit()
                        flash(f'Resident {resident.name} checked out and moved to past residents.', 'success')
                        logger.info(f"Resident checked out: {resident.name}, ID: {resident.resident_id}")
                        return redirect(url_for('manage_residents', owner_mobile=owner_mobile))

                    flash(f'Resident {resident.name} updated successfully.', 'success')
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
                        leaving_date=form.leaving_date.data if form.leaving_date.data else None,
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
                        state=form.state.data
                    )
                    db.session.add(resident)
                    room.available_beds -= 1
                    db.session.commit()

                    if resident.leaving_date and resident.leaving_date <= date.today():
                        total_paid = sum(payment.amount for payment in Payments.query.filter_by(resident_id=resident.resident_id, payment_type='Rent').all())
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
                            total_paid=total_paid
                        )
                        db.session.add(past_resident)
                        room.available_beds += 1
                        db.session.delete(resident)
                        db.session.commit()
                        flash(f'Resident {resident.name} checked out and moved to past residents.', 'success')
                        logger.info(f"Resident checked out: {resident.name}, ID: {resident.resident_id}")
                        return redirect(url_for('manage_residents', owner_mobile=owner_mobile))

                    flash(f'Resident {resident.name} added successfully.', 'success')
                    logger.info(f"New resident added: {resident.name}, ID: {resident.resident_id}")

                return redirect(url_for('manage_residents', owner_mobile=owner_mobile))

            except Exception as e:
                db.session.rollback()
                flash(f'Error adding/updating resident: {str(e)}', 'danger')
                logger.error(f"Error in resident form processing: {str(e)}")
                return render_template('residents.html', owner_mobile=owner_mobile, pg=pg, form=form, resident_details=resident_details, past_resident_details=[])

        past_residents = PastResidents.query.filter_by(pg_id=pg.pg_id).all()
        past_resident_details = []
        for pr in past_residents:
            detail = {
                'resident': pr,
                'floor_no': pr.floor_no,
                'room_no': pr.room_no,
                'bed_number': pr.bed_number,
                'sharing_type': pr.sharing_type,
                'total_paid': pr.total_paid,
                'is_overdue': False
            }
            past_resident_details.append(detail)

        return render_template('residents.html', owner_mobile=owner_mobile, pg=pg, form=form, resident_details=resident_details, past_resident_details=past_resident_details)

    except Exception as e:
        logger.error(f"Manage residents error: {str(e)}")
        flash(f'Error loading residents page: {str(e)}', 'danger')
        return redirect(url_for('index'))

@app.route('/past_residents/<owner_mobile>', methods=['GET'])
def past_residents(owner_mobile):
    if 'owner_mobile' not in session or session['owner_mobile'] != owner_mobile:
        flash('Please log in to access past residents.', 'danger')
        logger.warning(f"Unauthorized access attempt to past residents: {owner_mobile}")
        return redirect(url_for('login'))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash('PG not found.', 'danger')
            logger.error(f"PG not found for owner_mobile: {owner_mobile}")
            return redirect(url_for('index'))

        query = PastResidents.query.filter_by(pg_id=pg.pg_id)
        search_name = request.args.get('search_name', '')
        filter_floor = request.args.get('filter_floor', type=int, default=None)
        filter_room = request.args.get('filter_room', '')

        if search_name:
            query = query.filter(PastResidents.name.ilike(f'%{search_name}%'))
        if filter_floor is not None:
            query = query.filter(PastResidents.floor_no == filter_floor)
        if filter_room:
            query = query.filter(PastResidents.room_no == filter_room)

        past_residents = query.all()
        past_resident_details = []
        for pr in past_residents:
            detail = {
                'resident': pr,
                'floor_no': pr.floor_no if pr.floor_no is not None else '-',
                'room_no': pr.room_no if pr.room_no else '-',
                'bed_number': pr.bed_number if pr.bed_number is not None else '-',
                'sharing_type': pr.sharing_type if pr.sharing_type else '-',
                'total_paid': pr.total_paid if pr.total_paid is not None else 0.0
            }
            past_resident_details.append(detail)

        unique_rooms = db.session.query(PastResidents.room_no).filter_by(pg_id=pg.pg_id).distinct().all()
        unique_rooms = [room.room_no for room in unique_rooms if room.room_no]

        return render_template(
            'past_residents.html',
            pg=pg,
            owner_mobile=owner_mobile,
            past_resident_details=past_resident_details,
            unique_rooms=unique_rooms,
            filter_floor=filter_floor,  # Pass the converted filter_floor to the template
            filter_room=filter_room,
            search_name=search_name
        )

    except Exception as e:
        logger.error(f"Error loading past residents: {str(e)}", exc_info=True)
        flash(f'Error loading past residents: {str(e)}', 'danger')
        return redirect(url_for('manage_residents', owner_mobile=owner_mobile))  # Fixed redirect to 'manage_residents'

@app.route('/pg/<owner_mobile>/export_past_residents', methods=['GET'])
def export_past_residents(owner_mobile):
    if 'owner_mobile' not in session:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            logger.error(f"PG not found for owner_mobile: {owner_mobile}")
            return jsonify({'success': False, 'error': 'PG not found'}), 404

        past_residents = PastResidents.query.filter_by(pg_id=pg.pg_id).all()
        past_data = []
        for resident in past_residents:
            past_data.append({
                'Past Resident ID': resident.past_resident_id or '-',
                'Resident ID': resident.resident_id or '-',
                'Name': resident.name or '-',
                'Contact No': resident.contact_no or '-',
                'Email': resident.email or '-',
                'DOB': resident.dob.strftime('%Y-%m-%d') if resident.dob else '-',
                'Gender': resident.gender or '-',
                'Photo Path': resident.photo_path or '-',
                'Document Type': resident.document_type or '-',
                'Document Path': resident.document_path or '-',
                'Emergency Contact': resident.emergency_contact or '-',
                'Date of Join': resident.date_of_join.strftime('%Y-%m-%d') if resident.date_of_join else '-',
                'Leaving Date': resident.leaving_date.strftime('%Y-%m-%d') if resident.leaving_date else '-',
                'Stay Type': resident.stay_type or '-',
                'Accommodation Type': resident.accommodation_type or '-',
                'Rent Amount': f"{float(resident.rent_amount):.2f}" if resident.rent_amount is not None else '0.00',
                'Advance Paid': f"{float(resident.advance_paid):.2f}" if resident.advance_paid is not None else '0.00',
                'Security Paid': f"{float(resident.security_paid):.2f}" if resident.security_paid is not None else '0.00',
                'Notice Period Days': resident.notice_period_days or '-',
                'Next Rent Due Date': resident.next_rent_due_date.strftime('%Y-%m-%d') if resident.next_rent_due_date else '-',
                'Rent Paid This Month': 'Yes' if resident.is_rent_paid_this_month else 'No',
                'Permanent Address': resident.permanent_address or '-',
                'Town/City': resident.town_city or '-',
                'Pincode': resident.pincode or '-',
                'District': resident.district or '-',
                'State': resident.state or '-',
                'Floor No': resident.floor_no if resident.floor_no is not None else '-',
                'Room No': resident.room_no or '-',
                'Bed Number': resident.bed_number if resident.bed_number is not None else '-',
                'Sharing Type': resident.sharing_type or '-',
                'Total Paid': f"{float(resident.total_paid):.2f}" if resident.total_paid is not None else '0.00'
            })

        output = BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            df_past = pd.DataFrame(past_data) if past_data else pd.DataFrame()
            df_past.to_excel(writer, sheet_name='Past Residents', index=False)

            workbook = writer.book
            worksheet = writer.sheets['Past Residents']
            header_format = workbook.add_format({
                'bold': True,
                'bg_color': '#D3E0EA',
                'border': 1,
                'align': 'center',
                'valign': 'vcenter'
            })
            cell_format = workbook.add_format({
                'border': 1,
                'align': 'left',
                'valign': 'vcenter'
            })
            for col_num, value in enumerate(df_past.columns.values):
                worksheet.write(0, col_num, value, header_format)
            for row_num in range(1, len(df_past) + 1):
                for col_num in range(len(df_past.columns)):
                    worksheet.write(row_num, col_num, df_past.iloc[row_num - 1, col_num], cell_format)

        output.seek(0)
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=f'PG_{owner_mobile}_Past_Residents_{date.today().strftime("%Y%m%d")}.xlsx'
        )

    except Exception as e:
        logger.error(f"Export past residents error: {str(e)}", exc_info=True)
        flash(f'Error exporting past residents: {str(e)}', 'danger')
        return redirect(url_for('past_residents', owner_mobile=owner_mobile))

# Add export_residents route
@app.route('/pg/<owner_mobile>/export_residents', methods=['GET'])
def export_residents(owner_mobile):
    if 'owner_mobile' not in session:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({'success': False, 'error': 'PG not found'}), 404

        # Fetch current residents
        current_residents = Residents.query.filter_by(pg_id=pg.pg_id).all()
        current_data = []
        for resident in current_residents:
            bed = resident.bed
            room = bed.room if bed else None
            current_data.append({
                'Resident ID': resident.resident_id,
                'Name': resident.name,
                'Contact No': resident.contact_no,
                'Email': resident.email,
                'DOB': resident.dob,
                'Gender': resident.gender,
                'Photo Path': resident.photo_path,
                'Document Type': resident.document_type,
                'Document Path': resident.document_path,
                'Emergency Contact': resident.emergency_contact,
                'Date of Join': resident.date_of_join,
                'Leaving Date': resident.leaving_date.strftime('%Y-%m-%d') if resident.leaving_date else None,
                'Stay Type': resident.stay_type,
                'Accommodation Type': resident.accommodation_type,
                'Rent Amount': resident.rent_amount,
                'Advance Paid': resident.advance_paid,
                'Security Paid': resident.security_paid,
                'Notice Period Days': resident.notice_period_days,
                'Next Rent Due Date': resident.next_rent_due_date,
                'Rent Paid This Month': resident.is_rent_paid_this_month,
                'Permanent Address': resident.permanent_address,
                'Town/City': resident.town_city,
                'Pincode': resident.pincode,
                'District': resident.district,
                'State': resident.state,
                'Floor No': room.floor_no if room else None,
        'Room No': room.room_no if room else None,
        'Bed Number': bed.bed_number if bed else None,
        'Sharing Type': room.sharing_type if room else None
            })

        # Fetch past residents
        past_residents = PastResidents.query.filter_by(pg_id=pg.pg_id).all()
        past_data = []
        for resident in past_residents:
            past_data.append({
                'Past Resident ID': resident.past_resident_id,
                'Resident ID': resident.resident_id,
                'Name': resident.name,
                'Contact No': resident.contact_no,
                'Email': resident.email,
                'DOB': resident.dob.strftime('%Y-%m-%d') if resident.dob else None,
                'Gender': resident.gender,
                'Photo Path': resident.photo_path,
                'Document Type': resident.document_type,
                'Document Path': resident.document_path,
                'Emergency Contact': resident.emergency_contact,
                'Date of Join': resident.date_of_join.strftime('%Y-%m-%d') if resident.date_of_join else None,
                'Leaving Date': resident.leaving_date.strftime('%Y-%m-%d') if resident.leaving_date else None,
                'Stay Type': resident.stay_type,
                'Accommodation Type': resident.accommodation_type,
                'Rent Amount': resident.rent_amount,
                'Advance Paid': resident.advance_paid,
                'Security Paid': resident.security_paid,
                'Notice Period Days': resident.notice_period_days,
                'Next Rent Due Date': resident.next_rent_due_date.strftime('%Y-%m-%d') if resident.next_rent_due_date else None,
                'Rent Paid This Month': resident.is_rent_paid_this_month,
                'Permanent Address': resident.permanent_address,
                'Town/City': resident.town_city,
                'Pincode': resident.pincode,
                'District': resident.district,
                'State': resident.state,
                'Floor No': resident.floor_no,
                'Room No': resident.room_no,
                'Bed Number': resident.bed_number,
                'Sharing Type': resident.sharing_type,
                'Total Paid': resident.total_paid
            })

        # Create Excel file with two sheets
        output = BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            # Current Residents sheet
            if current_data:
                df_current = pd.DataFrame(current_data)
                df_current.to_excel(writer, sheet_name='Current Residents', index=False)
            else:
                pd.DataFrame().to_excel(writer, sheet_name='Current Residents', index=False)

            # Past Residents sheet
            if past_data:
                df_past = pd.DataFrame(past_data)
                df_past.to_excel(writer, sheet_name='Past Residents', index=False)
            else:
                pd.DataFrame().to_excel(writer, sheet_name='Past Residents', index=False)

        output.seek(0)
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=f'PG_{owner_mobile}_Residents_{date.today().strftime("%Y%m%d")}.xlsx'
        )

    except Exception as e:
        logger.error(f"Export residents error: {str(e)}")
        flash('Error exporting residents.', 'danger')
        return redirect(url_for('manage_residents', owner_mobile=owner_mobile))

@app.route('/pg/<owner_mobile>/get_rooms/<int:floor_no>', methods=['GET'])
def get_rooms(owner_mobile, floor_no):
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({'error': 'PG not found'}), 404
            
        rooms = PGRooms.query.filter_by(pg_id=pg.pg_id, floor_no=floor_no).all()
        
        rooms_data = [{
            'room_id': room.room_id,
            'room_no': room.room_no,
            'sharing_type': room.sharing_type,
            'total_beds': room.total_beds,
            'available_beds': room.available_beds
        } for room in rooms]
        
        return jsonify({'rooms': rooms_data})
        
    except Exception as e:
        logger.error(f"Error getting rooms: {str(e)}")
        return jsonify({'error': 'Failed to load rooms'}), 500

@app.route('/pg/<owner_mobile>/get_beds/<int:room_id>', methods=['GET'])
def get_beds(owner_mobile, room_id):
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            logger.error(f"PG not found for owner_mobile: {owner_mobile}")
            return jsonify({'beds': []}), 404
        resident_id = request.args.get('resident_id', type=int)
        beds = Beds.query.filter(Beds.room_id == room_id).outerjoin(Residents, Beds.bed_id == Residents.bed_id).filter(
            (Residents.resident_id == None) | (Residents.resident_id == resident_id)
        ).all()
        logger.info(f"Retrieved {len(beds)} beds for room_id: {room_id}")
        return jsonify({'beds': [{'bed_id': bed.bed_id, 'bed_number': bed.bed_number} for bed in beds]})
    except Exception as e:
        logger.error(f"Get beds error: {str(e)}")
        return jsonify({'beds': []}), 500
    
    
@app.route('/pg/<owner_mobile>/get_rent/<int:room_id>', methods=['GET'])
def get_rent(owner_mobile, room_id):
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({'rent_amount': 0.0}), 404
        room = db.session.get(PGRooms, room_id)
        if not room:
            return jsonify({'rent_amount': 0.0}), 404
        sharing_prices = json.loads(pg.sharing_prices) if pg.sharing_prices else {}
        rent_amount = sharing_prices.get(str(room.sharing_type), 0.0)
        return jsonify({'rent_amount': rent_amount})
    except Exception as e:
        logger.error(f"Get rent error: {str(e)}")
        return jsonify({'rent_amount': 0.0}), 500

@app.route('/pg/<owner_mobile>/payments')
def payments(owner_mobile):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash('PG not found.', 'danger')
            return "PG not found", 404
        payments = Payments.query.filter_by(pg_id=pg.pg_id).all()
        return render_template('payments.html', owner_mobile=owner_mobile, payments=payments)
    except Exception as e:
        logger.error(f"Payments error: {str(e)}")
        flash('Error loading payments.', 'danger')
        return redirect(url_for('index'))

@app.route('/pg/<owner_mobile>/expenses', methods=['GET', 'POST'])
def manage_expenses(owner_mobile):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first_or_404()
    categories = ExpenseCategory.query.filter_by(pg_id=pg.pg_id).all()
    expenses = Expenses.query.filter_by(pg_id=pg.pg_id).order_by(Expenses.date.desc()).all()

    if request.method == 'POST':
        # ---- Add new expense ----
        if 'add_expense' in request.form:
            category_id = request.form.get('category_id')
            amount = request.form.get('amount')
            date_val = request.form.get('date') or date.today()
            description = request.form.get('description')
            file = request.files.get('receipt')

            receipt_path = None
            if file and file.filename:
                receipt_path = save_expense_file(file, pg.pg_name)

            new_expense = Expenses(
                pg_id=pg.pg_id,
                owner_mobile=owner_mobile,
                category_id=category_id,
                amount=amount,
                date=date_val,
                description=description,
                receipt_path=receipt_path
            )
            db.session.add(new_expense)
            db.session.commit()
            flash("Expense added successfully!", "success")
            return redirect(url_for('manage_expenses', owner_mobile=owner_mobile))

    # ---- Build chart data ----
    monthly_totals = {}
    category_totals = {}
    for e in expenses:
        month_key = e.date.strftime("%Y-%m")
        monthly_totals[month_key] = monthly_totals.get(month_key, 0) + e.amount
        cat_name = e.category.name if e.category else "Uncategorized"
        category_totals[cat_name] = category_totals.get(cat_name, 0) + e.amount

    return render_template(
        "expenses.html",
        pg=pg,
        categories=categories,
        expenses=expenses,
        monthly_totals=monthly_totals,
        category_totals=category_totals
    )

@app.route('/expenses/<int:expense_id>/edit', methods=['POST'])
def edit_expense(expense_id):
    expense = Expenses.query.get_or_404(expense_id)

    expense.category_id = request.form.get('category_id')
    expense.amount = request.form.get('amount')
    expense.date = request.form.get('date') or expense.date
    expense.description = request.form.get('description')

    file = request.files.get('receipt')
    if file and file.filename:
        pg = PGList.query.get(expense.pg_id)   # ✅ fetch PG explicitly
        expense.receipt_path = save_expense_file(file, pg.pg_name)

    db.session.commit()
    flash("Expense updated successfully!", "success")
    return redirect(url_for('manage_expenses', owner_mobile=expense.owner_mobile))


@app.route('/pg/<owner_mobile>/expenses/download_excel')
def download_expenses_excel(owner_mobile):
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    expenses = Expenses.query.filter_by(pg_id=pg.pg_id).all()

    data = [{
        "Date": e.date.strftime("%Y-%m-%d"),
        "Category": e.category.name,
        "Description": e.description,
        "Amount": e.amount,
        "Receipt Path": e.receipt_path or ""
    } for e in expenses]

    df = pd.DataFrame(data)
    file_path = os.path.join(app.root_path, "static", "downloads", f"{pg.pg_name}_expenses.xlsx")
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    df.to_excel(file_path, index=False)

    return send_file(file_path, as_attachment=True)

@app.route('/pg/<owner_mobile>/complaints')
def complaints(owner_mobile):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash('PG not found.', 'danger')
            return "PG not found", 404
        complaints = Complaints.query.filter_by(pg_id=pg.pg_id).all()
        return render_template('complaints.html', owner_mobile=owner_mobile, complaints=complaints)
    except Exception as e:
        logger.error(f"Complaints error: {str(e)}")
        flash('Error loading complaints.', 'danger')
        return redirect(url_for('index'))

@app.route('/pg/<owner_mobile>/announcements')
def announcements(owner_mobile):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash('PG not found.', 'danger')
            return "PG not found", 404
        announcements = Announcements.query.filter_by(pg_id=pg.pg_id).all()
        return render_template('announcements.html', owner_mobile=owner_mobile, announcements=announcements)
    except Exception as e:
        logger.error(f"Announcements error: {str(e)}")
        flash('Error loading announcements.', 'danger')
        return redirect(url_for('index'))

@app.route('/pg/<owner_mobile>/dashboard')
def dashboard(owner_mobile):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))
    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash('PG not found.', 'danger')
            return "PG not found", 404
        financials = OwnerFinancials.query.filter_by(pg_id=pg.pg_id).all()
        return render_template('dashboard.html', owner_mobile=owner_mobile, financials=financials)
    except Exception as e:
        logger.error(f"Dashboard error: {str(e)}")
        flash('Error loading dashboard.', 'danger')
        return redirect(url_for('index'))

@app.route('/pg/<owner_mobile>/resident/<int:resident_id>', methods=['GET', 'POST'])
def resident_details(owner_mobile, resident_id):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash('PG not found.', 'danger')
            return "PG not found", 404

        resident = Residents.query.get(resident_id)
        if not resident or resident.pg_id != pg.pg_id:
            resident = PastResidents.query.filter_by(pg_id=pg.pg_id, resident_id=resident_id).first()
            if not resident:
                flash('Resident not found.', 'danger')
                return "Resident not found", 404
            is_past_resident = True
        else:
            is_past_resident = False

        bed = resident.bed if not is_past_resident else None
        room = bed.room if bed else None
        if is_past_resident:
            room = PGRooms.query.filter_by(room_no=resident.room_no, floor_no=resident.floor_no, pg_id=pg.pg_id).first()
            bed = Beds.query.filter_by(bed_number=resident.bed_number, room_id=room.room_id).first() if room else None

        payments = (Payments.query if not is_past_resident else PastPayments.query).filter_by(resident_id=resident_id, payment_type='Rent').order_by(
            Payments.payment_date if not is_past_resident else PastPayments.payment_date
        ).all()

        join_date = parser.parse(str(resident.date_of_join)).date() if resident.date_of_join else date.today()
        current_date = date.today()
        months = []
        current = join_date.replace(day=1)
        while current <= (resident.leaving_date if resident.leaving_date and resident.leaving_date < current_date else current_date):
            months.append(current)
            current += relativedelta(months=1)

        monthly_status = {}
        for month in months:
            month_key = f"{month.year}-{month.month}"
            month_payments = [p for p in payments if parser.parse(str(p.payment_date)).date().year == month.year and parser.parse(str(p.payment_date)).date().month == month.month]
            total_paid = sum(float(p.amount) for p in month_payments)
            status = 'Paid' if month_payments else 'Not Paid'
            payment_date = month_payments[0].payment_date if month_payments else None
            payment_method = month_payments[0].payment_method if month_payments and not is_past_resident else (month_payments[0].payment_mode if month_payments and is_past_resident and hasattr(month_payments[0], 'payment_mode') else None)
            monthly_status[month_key] = {
                'month_name': month_name[month.month],
                'year': month.year,
                'status': status,
                'total_paid': total_paid,
                'payments': month_payments,
                'payment_date': payment_date,
                'payment_method': payment_method
            }

        total_paid = sum(float(p.amount) for p in payments) + (resident.security_paid or 0.0)
        full_invoice = {
            'join_date': join_date,
            'end_date': resident.leaving_date if resident.leaving_date else date.today(),
            'total_paid': total_paid,
            'security_paid': resident.security_paid or 0.0,
            'payments': payments
        }

        if request.method == 'POST' and 'payment_status' in request.form and not is_past_resident:
            month_key = request.form.get('month_key')
            status = request.form.get('payment_status')
            payment_date = request.form.get('payment_date')
            payment_method = request.form.get('payment_method')
            year, month = map(int, month_key.split('-'))
            month_date = date(year, month, 1)

            existing_payment = Payments.query.filter_by(
                resident_id=resident_id,
                payment_type='Rent',
                payment_date=month_date.strftime('%Y-%m-%d')
            ).first()

            if status == 'Paid':
                try:
                    if not payment_date:
                        flash('Please select a payment date.', 'danger')
                        return redirect(url_for('resident_details', owner_mobile=owner_mobile, resident_id=resident_id))
                    payment_date = parser.parse(payment_date).date().strftime('%Y-%m-%d')
                    if not payment_method or payment_method not in ['Debit/Credit Card', 'UPI', 'Cash', 'Netbanking']:
                        flash('Please select a valid payment method.', 'danger')
                        return redirect(url_for('resident_details', owner_mobile=owner_mobile, resident_id=resident_id))
                except ValueError:
                    flash('Invalid payment date format. Use YYYY-MM-DD.', 'danger')
                    return redirect(url_for('resident_details', owner_mobile=owner_mobile, resident_id=resident_id))

                if not existing_payment:
                    new_payment = Payments(
                        pg_id=pg.pg_id,
                        resident_id=resident_id,
                        amount=resident.rent_amount or 0.0,
                        payment_date=payment_date,
                        payment_type='Rent',
                        payment_method=payment_method,
                        payment_status='Completed'
                    )
                    db.session.add(new_payment)
                    if month == current_date.month and year == current_date.year:
                        resident.is_rent_paid_this_month = True
                        resident.next_rent_due_date = (month_date + relativedelta(months=1)).strftime('%Y-%m-%d')
                    db.session.commit()
                    flash(f'Payment marked as Paid for {month_name[month]} {year} on {payment_date} via {payment_method}.', 'success')
                else:
                    existing_payment.payment_date = payment_date
                    existing_payment.payment_method = payment_method
                    db.session.commit()
                    flash(f'Payment updated for {month_name[month]} {year} on {payment_date} via {payment_method}.', 'success')
            elif status == 'Not Paid' and existing_payment:
                db.session.delete(existing_payment)
                if month == current_date.month and year == current_date.year:
                    resident.is_rent_paid_this_month = False
                db.session.commit()
                flash(f'Payment marked as Not Paid for {month_name[month]} {year}.', 'info')

            db.session.refresh(resident)
            payments = Payments.query.filter_by(resident_id=resident_id, payment_type='Rent').order_by(Payments.payment_date).all()
            return redirect(url_for('resident_details', owner_mobile=owner_mobile, resident_id=resident_id))

        if request.method == 'POST' and 'invoice_type' in request.form:
            invoice_type = request.form.get('invoice_type')
            month_key = request.form.get('month_key', '')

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
            y -= 0.2 * inch
            c.drawString(1 * inch, y, f"Room Number: {room.room_no if room else '-'}")
            y -= 0.2 * inch
            c.drawString(1 * inch, y, f"Sharing Type: {room.sharing_type if room else '-'}")
            y -= 0.2 * inch
            c.drawString(1 * inch, y, f"Bed Number: {bed.bed_number if bed else '-'}")
            y -= 0.2 * inch
            c.drawString(1 * inch, y, f"Accommodation Type: {resident.accommodation_type or '-'}")
            y -= 0.3 * inch
            c.line(1 * inch, y, width - 1 * inch, y)

            y -= 0.3 * inch
            if invoice_type == 'monthly' and month_key in monthly_status:
                invoice = monthly_status[month_key]
                if invoice['status'] != 'Paid':
                    flash('Cannot generate invoice for unpaid month.', 'danger')
                    return redirect(url_for('resident_details', owner_mobile=owner_mobile, resident_id=resident_id))
                c.setFont("Helvetica-Bold", 14)
                c.drawString(1 * inch, y, f"Monthly Invoice: {invoice['month_name']} {invoice['year']}")
                y -= 0.3 * inch
                c.setFont("Helvetica", 12)
                c.drawString(1 * inch, y, f"Payment Date: {invoice['payment_date'] or '-'}")
                y -= 0.2 * inch
                c.drawString(1 * inch, y, f"Payment Method: {invoice['payment_method'] or '-'}")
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
                total = float(invoice['total_paid']) + (resident.security_paid or 0.0)
                c.drawString(1 * inch, y, "Total Paid")
                c.drawString(3.5 * inch, y, f"₹{total:.2f}")
                y -= 0.3 * inch
                c.setFont("Helvetica-Oblique", 10)
                c.drawString(1 * inch, y, f"Note: Only Advance Paid (₹{resident.advance_paid or 0:.2f}) is refundable upon leaving the PG.")
                filename = f"invoice_{resident.name}_{invoice['month_name']}_{invoice['year']}.pdf"
            elif invoice_type == 'full':
                c.setFont("Helvetica-Bold", 14)
                c.drawString(1 * inch, y, f"Full Invoice: {full_invoice['join_date'].strftime('%Y-%m-%d')} to {full_invoice['end_date'].strftime('%Y-%m-%d')}")
                y -= 0.3 * inch
                c.line(1 * inch, y, width - 1 * inch, y)
                y -= 0.2 * inch
                c.drawString(1 * inch, y, "Date")
                c.drawString(2.5 * inch, y, "Method")
                c.drawString(4.0 * inch, y, "Amount (₹)")
                y -= 0.2 * inch
                c.line(1 * inch, y, width - 1 * inch, y)
                y -= 0.2 * inch
                for payment in full_invoice['payments']:
                    payment_date = parser.parse(str(payment.payment_date)).date()
                    c.drawString(1 * inch, y, payment_date.strftime('%Y-%m-%d'))
                    c.drawString(2.5 * inch, y, (payment.payment_method if not is_past_resident else payment.payment_mode) or payment.payment_type)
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
                c.drawString(1 * inch, y, f"Note: Only Advance Paid (₹{resident.advance_paid or 0:.2f}) is refundable upon leaving the PG.")
                filename = f"full_invoice_{resident.name}_{full_invoice['join_date'].strftime('%Y%m%d')}_to_{full_invoice['end_date'].strftime('%Y%m%d')}.pdf"
            else:
                flash('Invalid invoice request.', 'danger')
                return redirect(url_for('resident_details', owner_mobile=owner_mobile, resident_id=resident_id))

            c.showPage()
            c.save()
            buffer.seek(0)
            return send_file(buffer, as_attachment=True, download_name=filename, mimetype='application/pdf')

        return render_template(
            'resident_details.html',
            pg=pg,
            resident=resident,
            room=room,
            bed=bed,
            monthly_status=monthly_status,
            full_invoice=full_invoice,
            is_past_resident=is_past_resident
        )
    except Exception as e:
        logger.error(f"Resident details error for resident_id {resident_id}: {str(e)}", exc_info=True)
        flash('Error loading resident details.', 'danger')
        return redirect(url_for('manage_residents', owner_mobile=owner_mobile))
    
@app.route('/pg/<owner_mobile>/resident/<int:resident_id>/invoice/monthly/<month_key>')
def view_monthly_invoice(owner_mobile, resident_id, month_key):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash('PG not found.', 'danger')
        return redirect(url_for('login'))
    resident = db.session.get(Residents, resident_id)
    if not resident or resident.pg_id != pg.pg_id:
        flash('Resident not found.', 'danger')
        return redirect(url_for('manage_residents', owner_mobile=owner_mobile))
    monthly_status = get_monthly_status(resident)
    if month_key not in monthly_status or monthly_status[month_key]['status'] != 'Paid':
        flash('Cannot generate invoice for unpaid month.', 'danger')
        return redirect(url_for('resident_details', owner_mobile=owner_mobile, resident_id=resident_id))
    buffer = generate_monthly_invoice_pdf(pg, resident, month_key, monthly_status)
    return send_file(buffer, as_attachment=False, download_name=f"invoice_{resident.name}_{month_key}.pdf", mimetype='application/pdf')

@app.route('/pg/<owner_mobile>/resident/<int:resident_id>/invoice/full')
def view_full_invoice(owner_mobile, resident_id):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))
    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash('PG not found.', 'danger')
        return redirect(url_for('login'))
    resident = db.session.get(Residents, resident_id)
    if not resident or resident.pg_id != pg.pg_id:
        flash('Resident not found.', 'danger')
        return redirect(url_for('manage_residents', owner_mobile=owner_mobile))
    full_invoice = get_full_invoice(resident)
    buffer = generate_full_invoice_pdf(pg, resident, full_invoice)
    return send_file(buffer, as_attachment=False, download_name=f"full_invoice_{resident.name}.pdf", mimetype='application/pdf')

@app.route('/pg/<owner_mobile>/resident/<int:resident_id>/print', methods=['POST'])
def generate_resident_pdf(owner_mobile, resident_id):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            flash('PG not found.', 'danger')
            return "PG not found", 404

        resident = db.session.get(Residents, resident_id)
        if not resident or resident.pg_id != pg.pg_id:
            flash('Resident not found.', 'danger')
            return "Resident not found", 404

        bed = resident.bed
        room = bed.room if bed else None

        buffer = BytesIO()
        c = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter

        c.setFillColor(colors.darkblue)
        c.setFont("Helvetica-Bold", 20)
        c.drawCentredString(width / 2, height - 0.8 * inch, f"{pg.pg_name} Resident Details")
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 12)
        c.drawString(1 * inch, height - 1.1 * inch, f"PG Address: {pg.address}")
        c.drawString(1 * inch, height - 1.3 * inch, f"Manager: {pg.manager_name}")
        c.drawString(1 * inch, height - 1.5 * inch, f"Manager Contact: {pg.manager_mobile}")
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
        c.drawString(1 * inch, y, f"Accommodation Type: {resident.accommodation_type or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Rent Amount: ₹{resident.rent_amount or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Advance Paid: ₹{resident.advance_paid or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Security Paid: ₹{resident.security_paid or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Notice Period: {resident.notice_period_days or '-'} days")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Next Rent Due: {resident.next_rent_due_date or '-'}")
        y -= 0.2 * inch
        c.drawString(1 * inch, y, f"Permanent Address: {resident.permanent_address or '-'}")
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
        return send_file(buffer, as_attachment=True, download_name=f"resident_{resident.name}_details.pdf", mimetype='application/pdf')
    except Exception as e:
        logger.error(f"Generate resident PDF error: {str(e)}")
        flash('Error generating resident PDF.', 'danger')
        return redirect(url_for('resident_details', owner_mobile=owner_mobile, resident_id=resident_id))

@app.route('/pg/<owner_mobile>/resident/<int:resident_id>/update_leaving_date', methods=['POST'])
def update_leaving_date(owner_mobile, resident_id):
    if 'owner_mobile' not in session:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401

    try:
        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if not pg:
            return jsonify({'success': False, 'error': 'PG not found'}), 404

        resident = db.session.get(Residents, resident_id)
        if not resident or resident.pg_id != pg.pg_id:
            return jsonify({'success': False, 'error': 'Resident not found'}), 404

        data = request.get_json()
        leaving_date = data.get('leaving_date')

        if leaving_date:
            try:
                parsed_date = parser.parse(leaving_date).date()
                resident.leaving_date = parsed_date

                if parsed_date <= date.today():
                    bed = resident.bed
                    room = bed.room if bed else None
                    total_paid = sum(payment.amount for payment in Payments.query.filter_by(resident_id=resident.resident_id, payment_type='Rent').all())

                    # Transfer payments to past_payments
                    payments = Payments.query.filter_by(resident_id=resident.resident_id).all()
                    for payment in payments:
                        past_payment = PastPayments(
                            pg_id=payment.pg_id,
                            resident_id=payment.resident_id,
                            amount=payment.amount,
                            payment_date=parser.parse(str(payment.payment_date)).date(),
                            payment_type=payment.payment_type,
                            payment_method=payment.payment_method,  # Fixed: Changed payment_mode to payment_method
                            payment_status=payment.payment_status,
                            transaction_id=payment.transaction_id if hasattr(payment, 'transaction_id') else None,
                            remarks=payment.remarks if hasattr(payment, 'remarks') else None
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
                        total_paid=total_paid
                    )
                    db.session.add(past_resident)

                    # Update room availability
                    if room:
                        room.available_beds += 1

                    # Delete the resident from the residents table
                    db.session.delete(resident)
                    db.session.commit()
                    flash(f'Resident {past_resident.name} moved to past residents.', 'success')
                    logger.info(f"Resident checked out: {past_resident.name}, ID: {resident_id}")
                    return jsonify({'success': True, 'redirect': url_for('manage_residents', owner_mobile=owner_mobile)})
            except ValueError:
                return jsonify({'success': False, 'error': 'Invalid date format'}), 400
        else:
            resident.leaving_date = None
            db.session.commit()
            return jsonify({'success': True})

        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        logger.error(f"Update leaving date error: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/pg/<owner_mobile>/menu', methods=['GET'])
def menu(owner_mobile):
    """Show menu page for a specific PG, by owner_mobile in URL."""
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))

    if session['owner_mobile'] != owner_mobile:
        flash("You are not authorized to view this PG's menu.", "danger")
        return redirect(url_for('index'))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash('PG not found', 'danger')
        return redirect(url_for('index'))

    regular_menus = MealMenu.query.filter_by(pg_id=pg.pg_id, menu_type='regular').order_by(MealMenu.day).all()
    special_menus = MealMenu.query.filter_by(pg_id=pg.pg_id, menu_type='special').order_by(MealMenu.specific_date).all()
    upcoming_menus = get_upcoming_menus_for_pg(pg.pg_id, days=30)

    return render_template(
        'menu.html',
        date=date,
        pgs=[pg],
        regular_menus=regular_menus,
        special_menus=special_menus,
        upcoming_menus=upcoming_menus
    )

@app.route('/pg/<owner_mobile>/add_menu', methods=['POST'])
def add_menu(owner_mobile):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash('PG not found.', 'danger')
        return redirect(url_for('index'))

    try:
        menu_id = request.form.get('menu_id')
        menu_type = request.form.get('menu_type')
        meal_type = request.form.get('meal_type')
        sweets = request.form.get('sweets', '').strip()

        # Extract breakfast, lunch, dinner depending on meal_type
        if meal_type == 'Both':
            breakfast_veg = request.form.get('breakfast_veg', '').strip()
            breakfast_nonveg = request.form.get('breakfast_nonveg', '').strip()
            lunch_veg = request.form.get('lunch_veg', '').strip()
            lunch_nonveg = request.form.get('lunch_nonveg', '').strip()
            dinner_veg = request.form.get('dinner_veg', '').strip()
            dinner_nonveg = request.form.get('dinner_nonveg', '').strip()
        else:
            single_b = request.form.get('breakfast_single', '').strip()
            single_l = request.form.get('lunch_single', '').strip()
            single_d = request.form.get('dinner_single', '').strip()

            breakfast_veg = single_b if meal_type == 'Veg' else None
            breakfast_nonveg = single_b if meal_type == 'Non-Veg' else None
            lunch_veg = single_l if meal_type == 'Veg' else None
            lunch_nonveg = single_l if meal_type == 'Non-Veg' else None
            dinner_veg = single_d if meal_type == 'Veg' else None
            dinner_nonveg = single_d if meal_type == 'Non-Veg' else None

        # Special handling for menu type
        day = None
        specific_date = None
        occasion = None

        if menu_type == 'regular':
            weekdays = request.form.getlist('weekdays')
            if not weekdays:
                flash('Please select at least one weekday for regular menu.', 'danger')
                return redirect(url_for('food_menu', owner_mobile=owner_mobile))

            for wd in weekdays:
                new_menu = MealMenu(
                    pg_id=pg.pg_id,
                    menu_type='regular',
                    day=wd,
                    meal_type=meal_type,
                    breakfast_veg=breakfast_veg,
                    breakfast_nonveg=breakfast_nonveg,
                    lunch_veg=lunch_veg,
                    lunch_nonveg=lunch_nonveg,
                    dinner_veg=dinner_veg,
                    dinner_nonveg=dinner_nonveg,
                    sweets=sweets
                )
                db.session.add(new_menu)

        elif menu_type == 'special':
            date_str = request.form.get('specific_date', '').strip()
            occasion = request.form.get('occasion', '').strip()

            if not date_str:
                flash("Please select a date for the special occasion.", "danger")
                return redirect(url_for('food_menu', owner_mobile=owner_mobile))

            try:
                specific_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            except ValueError:
                flash("Invalid date format for special occasion.", "danger")
                return redirect(url_for('food_menu', owner_mobile=owner_mobile))

            new_menu = MealMenu(
                pg_id=pg.pg_id,
                menu_type='special',
                specific_date=specific_date,
                occasion=occasion,
                meal_type=meal_type,
                breakfast_veg=breakfast_veg,
                breakfast_nonveg=breakfast_nonveg,
                lunch_veg=lunch_veg,
                lunch_nonveg=lunch_nonveg,
                dinner_veg=dinner_veg,
                dinner_nonveg=dinner_nonveg,
                sweets=sweets
            )
            db.session.add(new_menu)

        db.session.commit()
        flash('Menu saved successfully!', 'success')

    except Exception as e:
        db.session.rollback()
        flash(f'Error saving menu: {str(e)}', 'danger')

    return redirect(url_for('food_menu', owner_mobile=owner_mobile))


@app.route('/pg/<owner_mobile>/menu/delete/<int:menu_id>', methods=['POST'])
def delete_menu(owner_mobile, menu_id):
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))

    if session['owner_mobile'] != owner_mobile:
        flash("You are not authorized to delete menu for this PG.", "danger")
        return redirect(url_for('index'))

    try:
        mm = MealMenu.query.get(menu_id)
        if not mm:
            flash('Menu not found.', 'warning')
            return redirect(url_for('menu', owner_mobile=owner_mobile))

        pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
        if mm.pg_id != pg.pg_id:
            flash('You are not authorized to delete this menu.', 'danger')
            return redirect(url_for('menu', owner_mobile=owner_mobile))

        db.session.delete(mm)
        db.session.commit()
        flash('Menu deleted.', 'success')
    except Exception:
        db.session.rollback()
        app.logger.exception("Error deleting menu")
        flash('Error deleting menu.', 'danger')

    return redirect(url_for('menu', owner_mobile=owner_mobile))


@app.errorhandler(Exception)
def handle_error(error):
    logger.error(f"Unhandled error: {str(error)}")
    flash("An unexpected error occurred. Please try again.", "danger")
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(debug=True)