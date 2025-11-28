from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import case
from datetime import datetime, date

db = SQLAlchemy()

class PGList(db.Model):
    __tablename__ = 'pg_list'
    pg_id = db.Column(db.Integer, primary_key=True)
    owner_mobile = db.Column(db.String(15), unique=True, nullable=False)
    owner_name = db.Column(db.String(100), nullable=False)
    pg_name = db.Column(db.String(100), nullable=False)

    address = db.Column(db.String(200), nullable=False)
    town_city = db.Column(db.String(100), nullable=False)
    pincode = db.Column(db.String(10), nullable=False)
    district = db.Column(db.String(100), nullable=False)
    state = db.Column(db.String(100), nullable=False)
    google_map_link = db.Column(db.String(255))

    manager_mobile = db.Column(db.String(15), nullable=False)
    manager_name = db.Column(db.String(100), nullable=False)
    manager_email = db.Column(db.String(100), nullable=False)

    pg_for = db.Column(db.String(20), nullable=False)
    accommodation_type = db.Column(db.String(20), nullable=False)
    sharing_prices = db.Column(db.Text, nullable=False)
    advance_amount = db.Column(db.Float, nullable=False)
    security_amount = db.Column(db.Float, nullable=False)
    no_of_floors = db.Column(db.Integer, nullable=False)

    document_type = db.Column(db.String(20), nullable=True)
    owner_pan_path = db.Column(db.String(200))
    owner_aadhar_path = db.Column(db.String(200))
    owner_passport_path = db.Column(db.String(200))
    owner_other_doc_path = db.Column(db.String(200))

    pg_logo_path = db.Column(db.String(200))
    pg_banner_path = db.Column(db.String(200))
    pg_images_folder = db.Column(db.String(200))

    is_active = db.Column(db.Boolean, nullable=False, default=True)
    password = db.Column(db.String(128), nullable=False)

    rooms = db.relationship('PGRooms', backref='pg', lazy=True)
    residents = db.relationship('Residents', backref='pg', lazy=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class PGRooms(db.Model):
    __tablename__ = 'pg_rooms'
    room_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), nullable=False)
    floor_no = db.Column(db.Integer, nullable=False)
    room_no = db.Column(db.String(10), nullable=False)
    sharing_type = db.Column(db.String(20), nullable=False)
    total_beds = db.Column(db.Integer, nullable=False)
    available_beds = db.Column(db.Integer, nullable=False)
    beds = db.relationship('Beds', backref='room', lazy=True)

class Beds(db.Model):
    __tablename__ = 'beds'
    bed_id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('pg_rooms.room_id'), nullable=False)
    bed_number = db.Column(db.Integer, nullable=False)

class Residents(db.Model):
    __tablename__ = 'residents'
    resident_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), nullable=False)
    bed_id = db.Column(db.Integer, db.ForeignKey('beds.bed_id'), nullable=True)
    name = db.Column(db.String(100), nullable=False)
    contact_no = db.Column(db.String(15), nullable=False)
    email = db.Column(db.String(100))
    dob = db.Column(db.String(10))
    gender = db.Column(db.String(10))
    photo_path = db.Column(db.String(200))  # New field for photo
    document_type = db.Column(db.String(50))  # New field for document type
    document_path = db.Column(db.String(200))
    emergency_contact = db.Column(db.String(15))
    date_of_join = db.Column(db.String(10))
    stay_type = db.Column(db.String(20))
    accommodation_type = db.Column(db.String(20))
    rent_amount = db.Column(db.Float)
    advance_paid = db.Column(db.Float)
    security_paid = db.Column(db.Float)
    notice_period_days = db.Column(db.Integer)
    next_rent_due_date = db.Column(db.String(10))
    is_rent_paid_this_month = db.Column(db.Boolean, nullable=False, default=False)
    permanent_address = db.Column(db.String(200))  # New field for address
    town_city = db.Column(db.String(100))  # New field for town/city
    pincode = db.Column(db.String(10))  # New field for pincode
    district = db.Column(db.String(100))  # New field for district
    state = db.Column(db.String(100))  # New field for state
    bed = db.relationship('Beds', backref='resident', uselist=False, foreign_keys=[bed_id])
    leaving_date = db.Column(db.Date, nullable=True)
    payments = db.relationship('Payments', backref='resident', lazy='dynamic')

    
class PastResidents(db.Model):
    __tablename__ = 'past_residents'
    past_resident_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), nullable=False)
    resident_id = db.Column(db.Integer, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    contact_no = db.Column(db.String(15), nullable=False)
    email = db.Column(db.String(100))
    dob = db.Column(db.Date)
    gender = db.Column(db.String(10))
    photo_path = db.Column(db.String(200))
    document_type = db.Column(db.String(20), nullable=True)
    document_path = db.Column(db.String(200))
    emergency_contact = db.Column(db.String(15))
    date_of_join = db.Column(db.Date)
    leaving_date = db.Column(db.Date)
    stay_type = db.Column(db.String(20))
    accommodation_type = db.Column(db.String(20))
    rent_amount = db.Column(db.Float)
    advance_paid = db.Column(db.Float)
    security_paid = db.Column(db.Float)
    notice_period_days = db.Column(db.Integer)
    next_rent_due_date = db.Column(db.Date)
    is_rent_paid_this_month = db.Column(db.Boolean, nullable=False, default=False)
    permanent_address = db.Column(db.String(200))
    town_city = db.Column(db.String(100))
    pincode = db.Column(db.String(10))
    district = db.Column(db.String(100))
    state = db.Column(db.String(100))
    floor_no = db.Column(db.Integer)
    room_no = db.Column(db.String(10))
    bed_number = db.Column(db.Integer)
    sharing_type = db.Column(db.String(20))
    total_paid = db.Column(db.Float)
    advance_refunded = db.Column(db.Float, default=0.0)
    refund_method = db.Column(db.String(50))

# In models.py, update Payments class
class Payments(db.Model):
    __tablename__ = 'payments'
    payment_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), nullable=False)
    resident_id = db.Column(db.Integer, db.ForeignKey('residents.resident_id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    payment_date = db.Column(db.Date, nullable=False)
    payment_type = db.Column(db.String(50), nullable=False)
    payment_method = db.Column(db.String(50))
    payment_status = db.Column(db.String(20), nullable=False)
    payment_for_month = db.Column(db.Date, nullable=True)
    transaction_id = db.Column(db.String(100))  # Add this
    remarks = db.Column(db.String(255))        # Add this
    
class PastPayments(db.Model):
    __tablename__ = 'past_payments'
    payment_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, nullable=False)
    resident_id = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    payment_date = db.Column(db.Date, nullable=False)
    payment_type = db.Column(db.String(50), nullable=False)
    payment_method = db.Column(db.String(50))  # Changed from payment_mode
    payment_status = db.Column(db.String(20), nullable=False)
    transaction_id = db.Column(db.String(100))
    remarks = db.Column(db.String(255))

class ExpenseCategory(db.Model):
    __tablename__ = "expense_categories"
    category_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), nullable=False)
    owner_mobile = db.Column(db.String(15), nullable=False)
    name = db.Column(db.String(50), nullable=False, unique=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Expenses(db.Model):
    __tablename__ = "expenses"
    expense_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), nullable=False)
    owner_mobile = db.Column(db.String(15), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('expense_categories.category_id'))
    amount = db.Column(db.Float, nullable=False)
    date = db.Column(db.Date, default=date.today)
    description = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    receipt_path = db.Column(db.String(255), nullable=True)
    payment_method = db.Column(db.String(50), nullable=True)
    reference_no = db.Column(db.String(100), nullable=True)

    category = db.relationship("ExpenseCategory", backref="expenses")
    pg = db.relationship('PGList', backref='expenses')


class Announcements(db.Model):
    __tablename__ = 'announcements'
    announcement_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    date_posted = db.Column(db.String(10), nullable=False)

class Complaints(db.Model):
    __tablename__ = 'complaints'
    complaint_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), nullable=False)
    resident_id = db.Column(db.Integer, db.ForeignKey('residents.resident_id'), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    date_raised = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(20), nullable=False)

class MealMenu(db.Model):
    __tablename__ = 'meal_menu'
    menu_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), nullable=False)
    menu_type = db.Column(db.String(20), nullable=False)  # regular, special
    day = db.Column(db.String(20))  # For regular menus
    specific_date = db.Column(db.Date)  # For special menus
    occasion = db.Column(db.String(100))  # For special menus
    meal_type = db.Column(db.String(20), nullable=False)  # Veg, Non-Veg, Both
    breakfast_veg = db.Column(db.String(200))
    breakfast_nonveg = db.Column(db.String(200))
    lunch_veg = db.Column(db.String(200))
    lunch_nonveg = db.Column(db.String(200))
    dinner_veg = db.Column(db.String(200))
    dinner_nonveg = db.Column(db.String(200))
    sweets = db.Column(db.String(200))  # For special menus

class OwnerFinancials(db.Model):
    __tablename__ = 'owner_financials'
    financial_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), nullable=False)
    month = db.Column(db.String(7), nullable=False)
    total_revenue = db.Column(db.Float, nullable=False)
    total_expenses = db.Column(db.Float, nullable=False)
    net_profit = db.Column(db.Float, nullable=False)
    
class Notification(db.Model):
    __tablename__ = 'notifications'

    notification_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), nullable=False)
    resident_id = db.Column(db.Integer, db.ForeignKey('residents.resident_id'), nullable=True)

    # Core content
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)

    # Classification / meta
    message_type = db.Column(db.String(20), default='general')  # general, payment, menu
    channel = db.Column(db.String(100), default='in_app')       # e.g. "in_app,email,sms"
    is_urgent = db.Column(db.Boolean, default=False)

    # Targeting
    target_type = db.Column(db.String(20), default='all')  # all, resident, floor, room
    target_floor = db.Column(db.Integer, nullable=True)
    target_room_no = db.Column(db.String(20), nullable=True)

    # Attachments
    attachment_path = db.Column(db.String(255), nullable=True)

    # Scheduling / status
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    scheduled_for = db.Column(db.DateTime, nullable=True)
    is_read = db.Column(db.Boolean, default=False)

    # Misc extra data in JSON string (payment_id, invoice_month, menu_date, etc.)
    meta_json = db.Column(db.Text, nullable=True)

    pg = db.relationship('PGList', backref=db.backref('notifications', lazy=True))
    resident = db.relationship('Residents', backref=db.backref('notifications', lazy=True))


class NotificationSettings(db.Model):
    __tablename__ = 'notification_settings'

    id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey('pg_list.pg_id'), unique=True, nullable=False)

    # Channels
    email_enabled = db.Column(db.Boolean, default=True)
    sms_enabled = db.Column(db.Boolean, default=False)
    whatsapp_enabled = db.Column(db.Boolean, default=False)

    # Auto rules
    payment_due_auto = db.Column(db.Boolean, default=True)
    payment_paid_auto = db.Column(db.Boolean, default=True)
    menu_change_auto = db.Column(db.Boolean, default=True)
    days_before_due = db.Column(db.Integer, default=3)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    pg = db.relationship('PGList', backref=db.backref('notification_settings', uselist=False))
