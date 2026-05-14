from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import case
from datetime import datetime, date
from werkzeug.security import generate_password_hash, check_password_hash
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SubmitField
from wtforms.validators import DataRequired

db = SQLAlchemy()

# ------------- PG Management Models for PG Owner --------------


class PGList(db.Model):
    __tablename__ = "pg_list"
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

    pg_images = db.Column(db.String(200))

    pg_logo_path = db.Column(db.String(200))
    pg_banner_path = db.Column(db.String(200))
    pg_images_folder = db.Column(db.String(200))

    is_active = db.Column(db.Boolean, nullable=False, default=True)
    password = db.Column(db.String(128), nullable=False)

    rooms = db.relationship("PGRooms", backref="pg", lazy=True)
    residents = db.relationship("Residents", backref="pg", lazy=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class PGRooms(db.Model):
    __tablename__ = "pg_rooms"
    room_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
    floor_no = db.Column(db.Integer, nullable=False)
    room_no = db.Column(db.String(10), nullable=False)
    sharing_type = db.Column(db.String(20), nullable=False)
    total_beds = db.Column(db.Integer, nullable=False)
    available_beds = db.Column(db.Integer, nullable=False)
    beds = db.relationship("Beds", backref="room", lazy=True)


class Beds(db.Model):
    __tablename__ = "beds"
    bed_id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey("pg_rooms.room_id"), nullable=False)
    bed_number = db.Column(db.Integer, nullable=False)


class Residents(db.Model):
    __tablename__ = "residents"
    resident_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
    bed_id = db.Column(db.Integer, db.ForeignKey("beds.bed_id"), nullable=True)
    name = db.Column(db.String(100), nullable=False)
    contact_no = db.Column(db.String(15), nullable=False)
    email = db.Column(db.String(100))
    dob = db.Column(db.String(10))
    gender = db.Column(db.String(10))
    photo_path = db.Column(db.String(200))  # New field for photo
    document_type = db.Column(db.String(50))  # New field for document type
    document_path = db.Column(db.String(200))
    emergency_contact = db.Column(db.String(15))
    date_of_join = db.Column(db.Date)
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
    bed = db.relationship(
        "Beds", backref="resident", uselist=False, foreign_keys=[bed_id]
    )
    leaving_date = db.Column(db.Date, nullable=True)
    payments = db.relationship("Payments", backref="resident", lazy="dynamic")


class PastResidents(db.Model):
    __tablename__ = "past_residents"
    past_resident_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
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
    __tablename__ = "payments"
    payment_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
    resident_id = db.Column(
        db.Integer, db.ForeignKey("residents.resident_id"), nullable=False
    )
    amount = db.Column(db.Float, nullable=False)
    payment_date = db.Column(db.Date, nullable=False)
    payment_type = db.Column(db.String(50), nullable=False)
    payment_method = db.Column(db.String(50))
    payment_status = db.Column(db.String(20), nullable=False)
    payment_for_month = db.Column(db.Date, nullable=True)
    transaction_id = db.Column(db.String(100))  # Add this
    remarks = db.Column(db.String(255))  # Add this


class PastPayments(db.Model):
    __tablename__ = "past_payments"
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
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
    owner_mobile = db.Column(db.String(15), nullable=False)
    name = db.Column(db.String(50), nullable=False, unique=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Expenses(db.Model):
    __tablename__ = "expenses"
    expense_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
    owner_mobile = db.Column(db.String(15), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("expense_categories.category_id"))
    amount = db.Column(db.Float, nullable=False)
    date = db.Column(db.Date, default=date.today)
    description = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    receipt_path = db.Column(db.String(255), nullable=True)
    payment_method = db.Column(db.String(50), nullable=True)
    reference_no = db.Column(db.String(100), nullable=True)

    category = db.relationship("ExpenseCategory", backref="expenses")
    pg = db.relationship("PGList", backref="expenses")


class Announcements(db.Model):
    __tablename__ = "announcements"
    announcement_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    date_posted = db.Column(db.String(10), nullable=False)


class Complaints(db.Model):
    __tablename__ = "complaints"
    complaint_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
    resident_id = db.Column(
        db.Integer, db.ForeignKey("residents.resident_id"), nullable=False
    )
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    date_raised = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(20), nullable=False)


class MealMenu(db.Model):
    __tablename__ = "meal_menu"
    menu_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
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
    __tablename__ = "owner_financials"
    financial_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
    month = db.Column(db.String(7), nullable=False)
    total_revenue = db.Column(db.Float, nullable=False)
    total_expenses = db.Column(db.Float, nullable=False)
    net_profit = db.Column(db.Float, nullable=False)


class Notification(db.Model):
    __tablename__ = "notifications"

    notification_id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
    resident_id = db.Column(
        db.Integer, db.ForeignKey("residents.resident_id"), nullable=True
    )

    # Core content
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)

    # Classification / meta
    message_type = db.Column(db.String(20), default="general")  # general, payment, menu
    channel = db.Column(db.String(100), default="in_app")  # e.g. "in_app,email,sms"
    is_urgent = db.Column(db.Boolean, default=False)

    # Targeting
    target_type = db.Column(db.String(20), default="all")  # all, resident, floor, room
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

    pg = db.relationship("PGList", backref=db.backref("notifications", lazy=True))
    resident = db.relationship(
        "Residents", backref=db.backref("notifications", lazy=True)
    )


class NotificationSettings(db.Model):
    __tablename__ = "notification_settings"

    id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(
        db.Integer, db.ForeignKey("pg_list.pg_id"), unique=True, nullable=False
    )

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
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    pg = db.relationship(
        "PGList", backref=db.backref("notification_settings", uselist=False)
    )


class OwnerComplaint(db.Model):
    __tablename__ = "owner_complaints"

    id = db.Column(db.Integer, primary_key=True)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
    owner_mobile = db.Column(db.String(15), nullable=False)

    tracking_id = db.Column(
        db.String(50), unique=True, nullable=False
    )  # CMP-<PGID>-<YYYYMM>-0001

    category = db.Column(db.String(50), nullable=False)
    subcategory = db.Column(db.String(100), nullable=False)
    subject = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False)

    status = db.Column(db.String(20), nullable=False, default="Created")
    # Created, Accepted, In-Progress, Committed, Resolved, Closed, Rejected

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    closed_by_owner = db.Column(db.Boolean, default=False)
    closed_at = db.Column(db.DateTime, nullable=True)

    # quick fields for last activity
    last_actor = db.Column(db.String(20), nullable=True)  # 'owner' or 'developer'
    last_message_snippet = db.Column(db.String(200), nullable=True)

    messages = db.relationship(
        "OwnerComplaintMessage",
        backref="complaint",
        lazy=True,
        cascade="all, delete-orphan",
    )
    attachments = db.relationship(
        "OwnerComplaintAttachment",
        backref="complaint",
        lazy=True,
        cascade="all, delete-orphan",
    )

    # NEW for Manager/Employee ticket handling
    assigned_manager_id = db.Column(
        db.Integer, db.ForeignKey("staff_users.id"), nullable=True
    )
    assigned_employee_id = db.Column(
        db.Integer, db.ForeignKey("staff_users.id"), nullable=True
    )
    work_state = db.Column(db.String(30), nullable=False, default="CREATED")
    # e.g. CREATED / ASSIGNED / IN_PROGRESS / SUBMITTED / APPROVED / REJECTED / CLOSED

    manager = db.relationship("StaffUser", foreign_keys=[assigned_manager_id])
    employee = db.relationship("StaffUser", foreign_keys=[assigned_employee_id])


class OwnerComplaintMessage(db.Model):
    __tablename__ = "owner_complaint_messages"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(
        db.Integer, db.ForeignKey("owner_complaints.id"), nullable=False
    )

    sender_type = db.Column(db.String(20), nullable=False)  # 'owner' or 'developer'
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # For simplicity, one attachment per message (you can extend later)
    attachment_path = db.Column(db.String(255), nullable=True)
    attachment_name = db.Column(db.String(255), nullable=True)


class OwnerComplaintAttachment(db.Model):
    __tablename__ = "owner_complaint_attachments"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(
        db.Integer, db.ForeignKey("owner_complaints.id"), nullable=False
    )

    file_path = db.Column(db.String(255), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    uploaded_by = db.Column(db.String(20), nullable=False)  # 'owner' or 'developer'
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)


# ------------- End of PG Management Models for PG Owner --------------


# ------------- CEO Management for Company Side --------------


class CEOLoginForm(FlaskForm):
    login_id = StringField("Email / Mobile", validators=[DataRequired()])
    password = PasswordField("Password", validators=[DataRequired()])
    submit = SubmitField("Login")


class StaffUser(db.Model):
    """
    Company-side staff: CEO / MANAGER / EMPLOYEE
    """

    __tablename__ = "staff_users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    mobile = db.Column(db.String(15), unique=True, nullable=False)
    role = db.Column(db.String(20), nullable=False)  # 'CEO', 'MANAGER', 'EMPLOYEE'

    password_hash = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    base_salary = db.Column(db.Float, nullable=True)
    profile_image_path = db.Column(db.String(255))
    documents_json = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    def set_password(self, raw_password: str):
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)


class CompanyTransaction(db.Model):
    """
    Company-wide finances (NOT per-PG rent/expenses):
    - INCOME: service fees, consulting, etc.
    - EXPENSE: salaries, office rent, software subscriptions, etc.
    """

    __tablename__ = "company_transactions"

    id = db.Column(db.Integer, primary_key=True)
    tx_type = db.Column(db.String(10), nullable=False)  # 'INCOME' or 'EXPENSE'
    category = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    tx_date = db.Column(db.Date, nullable=False, default=date.today)
    description = db.Column(db.Text, nullable=True)

    created_by_id = db.Column(
        db.Integer, db.ForeignKey("staff_users.id"), nullable=True
    )
    created_by = db.relationship("StaffUser", backref="company_transactions")

    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class StaffActivityLog(db.Model):
    """
    CEO can see all manager/employee actions here.
    Use this from other modules later as well.
    """

    __tablename__ = "staff_activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    staff_id = db.Column(db.Integer, db.ForeignKey("staff_users.id"), nullable=False)
    staff_role = db.Column(
        db.String(20), nullable=False
    )  # 'CEO', 'MANAGER', 'EMPLOYEE'

    action = db.Column(db.String(100), nullable=False)  # e.g. 'CREATE_MANAGER'
    target_type = db.Column(
        db.String(50), nullable=True
    )  # e.g. 'PG', 'STAFF', 'TICKET'
    target_id = db.Column(db.Integer, nullable=True)
    details = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    staff = db.relationship("StaffUser", backref="activity_logs")


class StaffRequest(db.Model):
    """
    Requests raised by Managers / Employees that CEO has to approve/reject.
    Examples:
    - EMPLOYEE_HIRE
    - SALARY_CHANGE
    - PG_ACCESS
    - BUDGET_APPROVAL
    payload can store JSON string or description.
    """

    __tablename__ = "staff_requests"

    id = db.Column(db.Integer, primary_key=True)
    requester_id = db.Column(
        db.Integer, db.ForeignKey("staff_users.id"), nullable=False
    )
    requester_role = db.Column(db.String(20), nullable=False)

    request_type = db.Column(db.String(50), nullable=False)
    payload = db.Column(db.Text, nullable=True)

    status = db.Column(
        db.String(20), nullable=False, default="PENDING"
    )  # PENDING / APPROVED / REJECTED
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    decided_at = db.Column(db.DateTime, nullable=True)
    decided_by_id = db.Column(
        db.Integer, db.ForeignKey("staff_users.id"), nullable=True
    )

    requester = db.relationship("StaffUser", foreign_keys=[requester_id])
    decided_by = db.relationship("StaffUser", foreign_keys=[decided_by_id])


class PlanningTask(db.Model):
    """
    CEO planning tasks for managers/employees.
    """

    __tablename__ = "planning_tasks"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)

    assignee_id = db.Column(db.Integer, db.ForeignKey("staff_users.id"), nullable=True)
    assignee = db.relationship("StaffUser", foreign_keys=[assignee_id])

    created_by_id = db.Column(
        db.Integer, db.ForeignKey("staff_users.id"), nullable=False
    )
    created_by = db.relationship("StaffUser", foreign_keys=[created_by_id])

    status = db.Column(
        db.String(20), nullable=False, default="PENDING"
    )  # PENDING/IN_PROGRESS/DONE/CANCELLED
    due_date = db.Column(db.Date, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


# ------------- Manager Management for Company Side --------------


class ManagerPGAccess(db.Model):
    """
    Which PGs a manager can access / impersonate.
    CEO will manage this mapping.
    """

    __tablename__ = "manager_pg_access"

    id = db.Column(db.Integer, primary_key=True)
    manager_id = db.Column(db.Integer, db.ForeignKey("staff_users.id"), nullable=False)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=False)
    can_impersonate = db.Column(db.Boolean, nullable=False, default=True)

    manager = db.relationship("StaffUser", backref="pg_access")
    pg = db.relationship("PGList", backref="manager_access")


class EmployeeAssignment(db.Model):
    """
    Link between a manager and an employee (optionally to a PG).
    """

    __tablename__ = "employee_assignments"

    id = db.Column(db.Integer, primary_key=True)
    manager_id = db.Column(db.Integer, db.ForeignKey("staff_users.id"), nullable=False)
    employee_id = db.Column(db.Integer, db.ForeignKey("staff_users.id"), nullable=False)
    pg_id = db.Column(db.Integer, db.ForeignKey("pg_list.pg_id"), nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    manager = db.relationship(
        "StaffUser", foreign_keys=[manager_id], backref="employee_assignments"
    )
    employee = db.relationship(
        "StaffUser", foreign_keys=[employee_id], backref="manager_assignments"
    )
    pg = db.relationship("PGList")


# -------------- Employees Management for Company Side --------------------------


class TicketChat(db.Model):
    __tablename__ = "ticket_chat"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("owner_complaints.id"))
    sender_role = db.Column(db.String(20))  # OWNER / EMPLOYEE / MANAGER
    sender_id = db.Column(db.Integer)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    attachment_path = db.Column(db.String(500), nullable=True)
    attachment_name = db.Column(db.String(255), nullable=True)
    attachment_type = db.Column(db.String(50), nullable=True)

    complaint = db.relationship("OwnerComplaint", backref="ticket_chats")


class EmployeePGRequest(db.Model):
    __tablename__ = "employee_pg_requests"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("staff_users.id"))
    pg_name = db.Column(db.String(200))
    owner_name = db.Column(db.String(100))
    owner_mobile = db.Column(db.String(20))
    address = db.Column(db.Text)
    city = db.Column(db.String(50))
    status = db.Column(
        db.String(20), default="PENDING"
    )  # PENDING / APPROVED / REJECTED
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    employee = db.relationship("StaffUser")
    pg_data_json = db.Column(db.Text)  # Stores full PG + room structure from employee
