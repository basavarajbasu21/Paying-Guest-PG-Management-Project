# company_side/employee/routes.py
import os
import json
from datetime import datetime
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, current_app, jsonify
from werkzeug.utils import secure_filename
from sqlalchemy import or_, cast, String
from complaints.complaint_utils import WORKSTATE_STATUS_MAP
from models import (
    db, StaffUser, OwnerComplaint, TicketChat, EmployeePGRequest,
    PlanningTask, StaffActivityLog, PGList, PGRooms, Beds, OwnerComplaintMessage, EmployeeAssignment
)
from forms import RoomForm
from complaints.complaint_utils import is_chat_enabled


employee_bp = Blueprint('employee', __name__, url_prefix='/company/employee')


# -------------------- HELPERS --------------------

def save_pg_file(file, pg_name, folder_type):
    """
    Save uploaded file under static/uploads/employee_pending/<pg_name>/<folder_type>/filename
    Return relative path under static (so url_for('static', filename=path) works).
    """
    try:
        if not file or not getattr(file, 'filename', None):
            return None
        safe_pg = secure_filename(pg_name.replace(" ", "_")[:100])
        base_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'employee_pending', safe_pg)
        os.makedirs(base_folder, exist_ok=True)
        sub_folder = os.path.join(base_folder, folder_type or "files")
        os.makedirs(sub_folder, exist_ok=True)
        filename = datetime.utcnow().strftime("%Y%m%d_%H%M%S_") + secure_filename(file.filename)
        file_path = os.path.join(sub_folder, filename)
        file.save(file_path)
        # return path relative to static
        rel = os.path.relpath(file_path, start=os.path.join(current_app.root_path, 'static'))
        return rel.replace("\\", "/")
    except Exception as e:
        current_app.logger.error(f"save_pg_file error: {e}", exc_info=True)
        return None

def employee_login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if session.get('staff_role') != 'EMPLOYEE' or not session.get('staff_id'):
            flash('Please login as Employee to access that page.', 'warning')
            return redirect(url_for('employee.employee_login'))
        return f(*args, **kwargs)
    return wrapper

def log_staff_action(staff_id, staff_role, action, target_type=None, target_id=None, details=None):
    """Write an entry to StaffActivityLog to keep audit trail (CEO can view)."""
    try:
        log = StaffActivityLog(
            staff_id=staff_id,
            staff_role=staff_role,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details
        )
        db.session.add(log)
        db.session.commit()
    except Exception as e:
        current_app.logger.error(f"Failed to create StaffActivityLog: {e}", exc_info=True)
        db.session.rollback()


def ticket_response(ticket):
    return {
        "id": ticket.id,
        "title": ticket.title,
        "description": ticket.description,
        "status": ticket.status,
        "chat_enabled": ticket.status in ["ASSIGNED", "IN_PROGRESS"]
    }


# -------------------- AUTH --------------------

@employee_bp.route('/login', methods=['GET', 'POST'])
def employee_login():
    if request.method == 'POST':
        login_id = (request.form.get('login_id') or '').strip()
        password = request.form.get('password') or ''

        if not login_id or not password:
            flash('Email/mobile and password required', 'danger')
            return render_template('company/employee/login.html', form=request.form)

        staff = StaffUser.query.filter(
            or_(StaffUser.email == login_id, StaffUser.mobile == login_id)
        ).first()

        if not staff or staff.role != 'EMPLOYEE' or not staff.check_password(password):
            flash('Invalid credentials', 'danger')
            return render_template('company/employee/login.html', form=request.form)

        if not staff.is_active:
            flash('Your account is inactive. Contact manager/CEO.', 'danger')
            return render_template('company/employee/login.html', form=request.form)

        session['staff_id'] = staff.id
        session['staff_role'] = staff.role
        session['staff_name'] = staff.full_name

        log_staff_action(staff.id, 'EMPLOYEE', 'LOGIN', target_type='SELF', target_id=staff.id)
        return redirect(url_for('employee.employee_dashboard'))

    return render_template('company/employee/login.html', form=request.form)


@employee_bp.route('/logout')
def employee_logout():
    sid = session.get('staff_id')
    if sid:
        log_staff_action(sid, 'EMPLOYEE', 'LOGOUT', target_type='SELF', target_id=sid)
    session.clear()
    flash('Logged out', 'success')
    return redirect(url_for('employee.employee_login'))


# -------------------- DASHBOARD --------------------

@employee_bp.route('/dashboard')
@employee_login_required
def employee_dashboard():
    employee_id = session['staff_id']
    timeframe = request.args.get('timeframe', 'month')  # Default to month

    # Get tickets assigned to this employee
    assigned_tickets = OwnerComplaint.query.filter_by(
        assigned_employee_id=employee_id
    ).order_by(OwnerComplaint.created_at.desc()).all()

    # Get planning tasks assigned to this employee
    tasks = PlanningTask.query.filter_by(
        assignee_id=employee_id
    ).order_by(PlanningTask.created_at.desc()).all()

    # Get employee's reporting manager from EmployeeAssignment table
    reporting_manager = None
    manager_assignment = EmployeeAssignment.query.filter_by(
        employee_id=employee_id
    ).order_by(EmployeeAssignment.created_at.desc()).first()
    
    if manager_assignment and manager_assignment.manager:
        reporting_manager = manager_assignment.manager

    # Calculate PG registration statistics
    pg_stats = calculate_pg_registration_stats(employee_id, timeframe)
    
    # Calculate ticket statistics
    ticket_stats = calculate_ticket_stats(employee_id)

    return render_template(
        'company/employee/dashboard.html',
        tickets=assigned_tickets,
        tasks=tasks,
        reporting_manager=reporting_manager,
        pg_stats=pg_stats,
        ticket_stats=ticket_stats,
        timeframe=timeframe
    )


def calculate_pg_registration_stats(employee_id, timeframe='month'):
    """
    Calculate PG registration statistics for an employee
    """
    from datetime import datetime, timedelta
    from sqlalchemy import and_, extract
    
    now = datetime.utcnow()
    
    # Timeframe filters
    timeframe_filters = {
        'today': and_(
            extract('year', EmployeePGRequest.created_at) == now.year,
            extract('month', EmployeePGRequest.created_at) == now.month,
            extract('day', EmployeePGRequest.created_at) == now.day
        ),
        'week': EmployeePGRequest.created_at >= now - timedelta(days=7),
        'month': and_(
            extract('year', EmployeePGRequest.created_at) == now.year,
            extract('month', EmployeePGRequest.created_at) == now.month
        ),
        'quarter': EmployeePGRequest.created_at >= now - timedelta(days=90),
        'year': extract('year', EmployeePGRequest.created_at) == now.year,
        'all': True  # No filter for all time
    }
    
    # Base query for PG requests by this employee
    base_query = EmployeePGRequest.query.filter_by(employee_id=employee_id)
    
    # Get PG requests count for the timeframe
    timeframe_filter = timeframe_filters.get(timeframe, timeframe_filters['month'])
    if timeframe_filter is not True:  # 'all' case
        pg_requests_query = base_query.filter(timeframe_filter)
    else:
        pg_requests_query = base_query
    
    # Count total PG registrations (approved and pending)
    total_registered = pg_requests_query.count()
    
    # Count pending approvals
    pending_approval = pg_requests_query.filter_by(status='PENDING').count()
    
    # Get approved PG requests
    approved_requests = base_query.filter_by(status='APPROVED').all()
    
    # Extract PG IDs from approved requests
    approved_pg_ids = []
    for req in approved_requests:
        try:
            data = json.loads(req.pg_data_json)
            pg_name = data.get('pg', {}).get('pg_name')
            owner_mobile = data.get('pg', {}).get('owner_mobile')
            if pg_name and owner_mobile:
                # Find the actual PG in PGList
                pg = PGList.query.filter_by(
                    pg_name=pg_name, 
                    owner_mobile=owner_mobile
                ).first()
                if pg:
                    approved_pg_ids.append(pg.pg_id)  # Note: using pg_id
        except Exception as e:
            current_app.logger.error(f"Error processing PG request {req.id}: {e}")
            continue
    
    # Count active/inactive PGs
    active_count = 0
    inactive_count = 0
    
    if approved_pg_ids:
        active_count = PGList.query.filter(
            PGList.pg_id.in_(approved_pg_ids),
            PGList.is_active == True
        ).count()
        
        inactive_count = PGList.query.filter(
            PGList.pg_id.in_(approved_pg_ids),
            PGList.is_active == False
        ).count()
    
    return {
        'total_registered': total_registered,
        'pending_approval': pending_approval,
        'active': active_count,
        'inactive': inactive_count,
        'timeframe_count': total_registered  # Count for the selected timeframe
    }


def calculate_ticket_stats(employee_id):
    """
    Calculate ticket statistics for an employee
    """
    # Count tickets by status
    assigned_count = OwnerComplaint.query.filter_by(
        assigned_employee_id=employee_id,
        work_state='ASSIGNED'
    ).count()
    
    in_progress_count = OwnerComplaint.query.filter_by(
        assigned_employee_id=employee_id,
        work_state='IN_PROGRESS'
    ).count()
    
    resolved_count = OwnerComplaint.query.filter_by(
        assigned_employee_id=employee_id,
        work_state='RESOLVED'
    ).count()
    
    closed_count = OwnerComplaint.query.filter_by(
        assigned_employee_id=employee_id,
        work_state='CLOSED'
    ).count()
    
    return {
        'assigned': assigned_count,
        'in_progress': in_progress_count,
        'resolved': resolved_count,
        'closed': closed_count,
        'total': assigned_count + in_progress_count + resolved_count + closed_count
    }

# -------------------- LIST / VIEW TICKETS --------------------

@employee_bp.route('/tickets')
@employee_login_required
def employee_tickets():
    employee_id = session['staff_id']
    
    # Get tickets assigned to this employee
    tickets = OwnerComplaint.query.filter_by(
        assigned_employee_id=employee_id
    ).order_by(OwnerComplaint.created_at.desc()).all()
    
    # Get PG details for each ticket
    tickets_with_pg = []
    for ticket in tickets:
        pg = PGList.query.get(ticket.pg_id) if ticket.pg_id else None
        tickets_with_pg.append({
            'ticket': ticket,
            'pg': pg
        })

    return render_template('company/employee/tickets.html', tickets=tickets_with_pg)

@employee_bp.route('/assign_ticket', methods=['POST'])
@employee_login_required
def assign_ticket_to_self():
    employee_id = session['staff_id']
    ticket_id = request.form.get('ticket_id', type=int)
    
    if not ticket_id:
        flash('Ticket ID is required', 'danger')
        return redirect(url_for('employee.employee_helpdesk'))
    
    ticket = OwnerComplaint.query.get_or_404(ticket_id)
    
    # Check if ticket is already assigned
    if ticket.assigned_employee_id:
        flash('This ticket is already assigned to another employee', 'warning')
        return redirect(url_for('employee.employee_helpdesk'))
    
    try:
        # Assign ticket to current employee
        ticket.assigned_employee_id = employee_id
        ticket.work_state = 'ASSIGNED'
        ticket.status = 'Accepted'
        ticket.updated_at = datetime.utcnow()
        
        # Log the assignment
        log_staff_action(
            employee_id, 'EMPLOYEE',
            'ASSIGN_TICKET_TO_SELF',
            target_type='OWNER_COMPLAINT',
            target_id=ticket.id,
            details=f"Assigned ticket {ticket.tracking_id} to self"
        )
        
        db.session.commit()
        flash(f'Ticket {ticket.tracking_id} assigned to you successfully', 'success')
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error assigning ticket: {e}", exc_info=True)
        flash('Error assigning ticket', 'danger')
    
    return redirect(url_for('employee.employee_helpdesk'))


# In employee/routes.py, update the employee_ticket_chat route:

@employee_bp.route('/tickets/<int:ticket_id>', methods=['GET', 'POST'])
@employee_login_required
def employee_ticket_chat(ticket_id):
    ticket = OwnerComplaint.query.get_or_404(ticket_id)
    employee_id = session['staff_id']
    
    # Check if employee is assigned to this ticket
    if ticket.assigned_employee_id != employee_id:
        flash("You don't have access to this ticket.", "danger")
        return redirect(url_for('employee.employee_tickets'))

    # Get PG details for the ticket
    pg = PGList.query.get(ticket.pg_id) if ticket.pg_id else None
    
    if request.method == 'POST':
        msg = (request.form.get('message') or '').strip()
        
        # Check if either message or file is provided
        if not msg and 'attachment' not in request.files:
            flash('Message or attachment is required', 'warning')
            return redirect(url_for('employee.employee_ticket_chat', ticket_id=ticket_id))
        
        # Handle file attachment
        attachment_path = None
        attachment_name = None
        attachment_type = None
        
        if 'attachment' in request.files:
            file = request.files['attachment']
            if file and file.filename:
                # Save the file
                try:
                    # Create upload directory
                    upload_dir = os.path.join(current_app.root_path, 'static', 'uploads', 'ticket_chat', str(ticket_id))
                    os.makedirs(upload_dir, exist_ok=True)
                    
                    # Generate safe filename
                    timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
                    safe_filename = secure_filename(f"{timestamp}_{file.filename}")
                    file_path = os.path.join(upload_dir, safe_filename)
                    
                    # Save file
                    file.save(file_path)
                    
                    # Get relative path for database
                    rel_path = os.path.relpath(file_path, 
                                             start=os.path.join(current_app.root_path, 'static'))
                    attachment_path = rel_path.replace("\\", "/")
                    attachment_name = file.filename
                    attachment_type = file.content_type
                    
                except Exception as e:
                    current_app.logger.error(f"Error saving attachment: {e}", exc_info=True)
                    flash('Error saving attachment', 'danger')
        
        # Create chat message
        chat = TicketChat(
            complaint_id=ticket.id,
            sender_role="EMPLOYEE",
            sender_id=employee_id,
            message=msg or f"[File attached: {attachment_name}]",
            attachment_path=attachment_path,
            attachment_name=attachment_name,
            attachment_type=attachment_type
        )
        
        db.session.add(chat)
        
        # Update ticket info
        ticket.last_actor = 'EMPLOYEE'
        if msg:
            ticket.last_message_snippet = msg[:200]
        elif attachment_name:
            ticket.last_message_snippet = f"File: {attachment_name}"[:200]
        ticket.updated_at = datetime.utcnow()
        
        if ticket.work_state in ('ASSIGNED', 'CREATED'):
            ticket.work_state = 'IN_PROGRESS'
        
        if ticket.status == 'Created':
            ticket.status = 'In-Progress'

        try:
            db.session.commit()
            
            # Log the action
            action_details = msg[:400] if msg else f"File: {attachment_name}"
            log_staff_action(
                employee_id, 'EMPLOYEE', 
                'SEND_TICKET_MESSAGE', 
                target_type='OWNER_COMPLAINT', 
                target_id=ticket.id, 
                details=action_details
            )
            
            flash('Message sent', 'success')
            return redirect(url_for('employee.employee_ticket_chat', ticket_id=ticket_id))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error saving ticket chat: {e}", exc_info=True)
            flash('Error sending message', 'danger')
    
    # Fetch all chat messages
    ticket_chats = TicketChat.query.filter_by(complaint_id=ticket.id).order_by(TicketChat.created_at.asc()).all()
    
    # Get owner messages too
    owner_messages = OwnerComplaintMessage.query.filter_by(
        complaint_id=ticket.id
    ).order_by(OwnerComplaintMessage.created_at.asc()).all()
    
    # Combine and sort all messages
    all_messages = []
    
    # Add owner messages
    for msg in owner_messages:
        all_messages.append({
            'id': msg.id,
            'sender_type': 'owner',
            'sender_role': 'OWNER',
            'message': msg.message,
            'created_at': msg.created_at,
            'attachment_path': msg.attachment_path,
            'attachment_name': msg.attachment_name,
            'is_owner': True
        })
    
    # Add employee messages (from TicketChat)
    for chat in ticket_chats:
        sender_type = 'employee' if chat.sender_role == 'EMPLOYEE' else chat.sender_role.lower()
        all_messages.append({
            'id': chat.id,
            'sender_type': sender_type,
            'sender_role': chat.sender_role,
            'message': chat.message,
            'created_at': chat.created_at,
            'attachment_path': chat.attachment_path,
            'attachment_name': chat.attachment_name,
            'is_owner': False
        })
    
    # Sort by creation time
    all_messages.sort(key=lambda x: x['created_at'])
    
    return render_template(
        'company/employee/ticket_chat.html', 
        ticket=ticket, 
        chats=all_messages,
        pg=pg
    )

@employee_bp.route("/tickets/<int:ticket_id>/update", methods=["POST"])
def update_ticket_state(ticket_id):
    complaint = Complaint.query.get_or_404(ticket_id)

    # ✅ Get value from form
    new_state = request.form.get("work_state")

    if not new_state:
        flash("Invalid work state", "danger")
        return redirect(request.referrer)

    from company_side.common.complaint_utils import WORKSTATE_STATUS_MAP
    from datetime import datetime

    # ✅ APPLY FIX-1 HERE
    complaint.work_state = new_state

    if new_state in WORKSTATE_STATUS_MAP:
        complaint.status = WORKSTATE_STATUS_MAP[new_state]

    complaint.last_updated_at = datetime.utcnow()
    db.session.commit()

    flash("Work state updated successfully", "success")
    return redirect(request.referrer)


@employee_bp.route('/tickets/update_state', methods=['POST'])
@employee_login_required
def employee_update_ticket_state():
    ticket_id = request.form.get('ticket_id', type=int)
    new_state = (request.form.get('state') or '').upper()

    allowed_states = {'IN_PROGRESS', 'RESOLVED', 'CLOSED'}

    ticket = OwnerComplaint.query.get_or_404(ticket_id)
    employee_id = session['staff_id']

    # 🔐 Permission: only assigned employee
    if ticket.assigned_employee_id != employee_id:
        flash('You are not allowed to update this ticket.', 'danger')
        return redirect(url_for('employee.employee_tickets'))

    if new_state not in allowed_states:
        flash('Invalid state.', 'danger')
        return redirect(url_for('employee.employee_ticket_chat', ticket_id=ticket_id))

    # 🔁 State transition rules
    if new_state == 'IN_PROGRESS' and ticket.work_state not in ('ASSIGNED', 'CREATED'):
        flash('Ticket cannot be moved to In Progress.', 'danger')
        return redirect(url_for('employee.employee_ticket_chat', ticket_id=ticket_id))

    if new_state == 'RESOLVED' and ticket.work_state != 'IN_PROGRESS':
        flash('Ticket must be In Progress before resolving.', 'danger')
        return redirect(url_for('employee.employee_ticket_chat', ticket_id=ticket_id))

    if new_state == 'CLOSED' and ticket.work_state != 'RESOLVED':
        flash('Ticket must be Resolved before closing.', 'danger')
        return redirect(url_for('employee.employee_ticket_chat', ticket_id=ticket_id))

    # ✅ Apply update
    ticket.work_state = new_state
    ticket.status = 'Closed' if new_state == 'CLOSED' else ticket.status
    ticket.updated_at = datetime.utcnow()

    db.session.commit()

    flash(f'Ticket moved to {new_state.replace("_", " ")}.', 'success')
    return redirect(url_for('employee.employee_ticket_chat', ticket_id=ticket_id))


# -------------------- EMPLOYEE PG REGISTRATION (FINAL VERSION) --------------------

@employee_bp.route('/register', methods=['GET', 'POST'])
@employee_login_required
def employee_register_full():
    """
    Full multi-step PG registration flow for employees.
    Identical to owner registration, but the final action stores a request for manager approval.
    """

    try:
        # -------------------- GET REQUEST = Load correct wizard step --------------------
        if request.method == 'GET':

            pending_pg = session.get('employee_pending_pg')
            rooms_session = session.get('employee_rooms', [])

            # STEP 1 (no saved PG)
            if not pending_pg:
                return render_template(
                    'company/employee/employee_register.html',
                    active_step=1,
                    form=None,
                    owner_mobile=None,
                    no_of_floors=None,
                    floors=[],
                    rooms_by_floor={},
                    resident_details={}
                )

            # STEP 5 (PG saved → load rooms)
            owner_mobile = pending_pg.get('owner_mobile')
            no_of_floors = int(pending_pg.get('no_of_floors', 1))
            floors = list(range(1, no_of_floors + 1))

            rooms_by_floor = {}
            resident_details = {}

            for r in rooms_session:
                floor = r['floor_no']
                rooms_by_floor.setdefault(floor, []).append(r)
                resident_details[(floor, r['room_no'])] = []

            room_form = RoomForm()
            room_form.floor_no.choices = [(f, f"Floor {f}") for f in floors]

            return render_template(
                'company/employee/employee_register.html',
                active_step=5,
                owner_mobile=owner_mobile,
                no_of_floors=no_of_floors,
                floors=floors,
                rooms_by_floor=rooms_by_floor,
                resident_details=resident_details,
                form=room_form
            )
        # -------------------- POST REQUEST = Handle form submissions --------------------  

        # -------------------- POST REQUEST HANDLERS --------------------
        action = request.form.get('action')

        # ------------------------------------------------------------------------
        # ACTION 1: SAVE PG (Steps 1–4)
        # ------------------------------------------------------------------------
        if action == 'save_pg':

            owner_mobile = (request.form.get('owner_mobile') or '').strip()

            # VALIDATE DUPLICATE OWNER ONLY ON FIRST SAVE
            if not session.get('employee_pending_pg'):
                if PGList.query.filter_by(owner_mobile=owner_mobile).first():
                    flash("Mobile number already registered.", "warning")
                    return redirect(url_for('employee.employee_register_full'))

            # Validate PG Name
            pg_name = (request.form.get('pg_name') or '').strip()
            if not pg_name:
                flash("PG Name cannot be empty.", "danger")
                return redirect(url_for('employee.employee_register_full'))

            # Validate floors
            no_of_floors = int(request.form.get('no_of_floors', 0))
            if no_of_floors < 1:
                flash("Number of floors must be at least 1.", "danger")
                return redirect(url_for('employee.employee_register_full'))

            # Parse sharing prices
            sharing_count = int(request.form.get('sharing_count', 0))
            sharing_prices = {}
            for i in range(1, sharing_count + 1):
                price = request.form.get(f'price_{i}_sharing')
                if not price:
                    flash(f"Price for {i}-sharing missing.", "danger")
                    return redirect(url_for('employee.employee_register_full'))
                sharing_prices[str(i)] = float(price)

            # Save uploaded files temporarily
            pg_logo_path = None
            if 'pg_logo' in request.files:
                pg_logo_path = save_pg_file(request.files['pg_logo'], pg_name, "photos")

            pg_banner_path = None
            if 'pg_banner' in request.files:
                pg_banner_path = save_pg_file(request.files['pg_banner'], pg_name, "photos")

            pg_images_paths = []
            if 'pg_images' in request.files:
                for f in request.files.getlist('pg_images'):
                    p = save_pg_file(f, pg_name, "photos")
                    if p:
                        pg_images_paths.append(p)

            owner_pan_path = save_pg_file(request.files.get('owner_pan'), pg_name, "documents") \
                if 'owner_pan' in request.files else None

            owner_aadhar_path = save_pg_file(request.files.get('owner_aadhar'), pg_name, "documents") \
                if 'owner_aadhar' in request.files else None

            # Build pending PG session object
            pending_pg = {
                'owner_mobile': owner_mobile,
                'owner_name': request.form.get('owner_name'),
                'pg_name': pg_name,
                'address': request.form.get('address'),
                'town_city': request.form.get('town_city'),
                'pincode': request.form.get('pincode'),
                'district': request.form.get('district'),
                'state': request.form.get('state'),
                'google_map_link': request.form.get('google_map_link'),
                'manager_mobile': request.form.get('manager_mobile'),
                'manager_name': request.form.get('manager_name'),
                'manager_email': request.form.get('manager_email'),
                'pg_for': request.form.get('pg_for'),
                'accommodation_type': request.form.get('accommodation_type'),
                'sharing_prices': json.dumps(sharing_prices),
                'advance_amount': request.form.get('advance_amount'),
                'security_amount': request.form.get('security_amount'),
                'no_of_floors': no_of_floors,
                'owner_pan_path': owner_pan_path,
                'owner_aadhar_path': owner_aadhar_path,
                'pg_logo_path': pg_logo_path,
                'pg_banner_path': pg_banner_path,
                'pg_images': pg_images_paths,
                'is_active': bool(request.form.get('is_active')),
                'password': request.form.get('password'),
            }

            session['employee_pending_pg'] = pending_pg
            session['employee_rooms'] = []  # refresh rooms if PG data changed
            session.modified = True

            flash("PG details saved. Please add rooms.", "success")
            return redirect(url_for('employee.employee_register_full'))

        # ------------------------------------------------------------------------
        # ACTION 2: ADD ROOM (Step 5)
        # ------------------------------------------------------------------------
        if action == 'add_room':

            if 'employee_rooms' not in session:
                session['employee_rooms'] = []

            session['employee_rooms'].append({
                'floor_no': int(request.form.get('floor_no') or 1),
                'room_no': request.form.get('room_no'),
                'sharing_type': request.form.get('sharing_type'),
                'total_beds': int(request.form.get('total_beds') or 1),
                'available_beds': int(request.form.get('available_beds') or 0),
            })

            session.modified = True

            flash(f"Room {request.form.get('room_no')} added.", "success")
            return redirect(url_for('employee.employee_register_full'))

        # ------------------------------------------------------------------------
        # ACTION 3: FINALIZE (send request for manager approval)
        # ------------------------------------------------------------------------
        if action == 'finalize':
            pending_pg = session.get('employee_pending_pg')
            rooms = session.get('employee_rooms', [])

            if not pending_pg:
                flash("Session expired. Restart registration.", "warning")
                return redirect(url_for('employee.employee_register_full'))

            if not rooms:
                flash("Add at least one room before submitting.", "warning")
                return redirect(url_for('employee.employee_register_full'))

            try:
                # Build JSON to store in manager approval table
                data_blob = {
                    'pg': pending_pg,
                    'rooms': rooms,
                    'submitted_by_employee_id': session['staff_id'],
                    'submitted_at': datetime.utcnow().isoformat(),
                    'files': {
                        'pg_logo': pending_pg.get('pg_logo_path'),
                        'pg_banner': pending_pg.get('pg_banner_path'),
                        'pg_images': pending_pg.get('pg_images', []),
                        'owner_pan': pending_pg.get('owner_pan_path'),
                        'owner_aadhar': pending_pg.get('owner_aadhar_path'),
                    }
                }

                # Store into EmployeePGRequest
                req = EmployeePGRequest(
                    employee_id=session['staff_id'],
                    pg_name=pending_pg.get('pg_name'),
                    owner_name=pending_pg.get('owner_name'),
                    owner_mobile=pending_pg.get('owner_mobile'),
                    address=pending_pg.get('address'),
                    city=pending_pg.get('town_city'),
                    status='PENDING',
                    pg_data_json=json.dumps(data_blob)
                )

                db.session.add(req)
                db.session.commit()

                log_staff_action(
                    session['staff_id'], 'EMPLOYEE',
                    'SUBMIT_PG_REG_FOR_APPROVAL',
                    target_type='EMPLOYEE_PG_REQUEST',
                    target_id=req.id,
                    details=pending_pg.get('pg_name')
                )

                # Clear session
                session.pop('employee_pending_pg', None)
                session.pop('employee_rooms', None)

                flash("PG registration submitted to manager for approval.", "success")
                return redirect(url_for('employee.employee_dashboard'))

            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Error saving PG request: {e}", exc_info=True)
                flash("Error submitting PG registration.", "danger")
                return redirect(url_for('employee.employee_register_full'))

        # Invalid action fallback
        flash("Invalid action.", "danger")
        return redirect(url_for('employee.employee_register_full'))

    except Exception as e:
        current_app.logger.error(f"Unexpected error in PG registration: {e}", exc_info=True)
        flash("Unexpected error occurred.", "danger")
        return redirect(url_for('employee.employee_register_full'))

@employee_bp.route("/pg-requests")
@employee_login_required
def employee_pg_requests():
    requests = EmployeePGRequest.query.filter_by(
        employee_id=session['staff_id']
    ).order_by(EmployeePGRequest.id.desc()).all()

    return render_template(
        "company/employee/employee_pg_requests.html",
        requests=requests
    )

@employee_bp.route("/pg-requests/<int:req_id>")
@employee_login_required
def employee_pg_request_details(req_id):

    req = EmployeePGRequest.query.filter_by(
        id=req_id,
        employee_id=session['staff_id']
    ).first_or_404()

    data = json.loads(req.pg_data_json)

    pg = data.get("pg", {})
    rooms = data.get("rooms", [])
    files = data.get("files", {})

    return render_template(
        "company/employee/employee_pg_request_details.html",
        req=req,
        pg=pg,
        rooms=rooms,
        files=files
    )


# -------------------- HELP DESK (list) --------------------

@employee_bp.route('/helpdesk')
@employee_login_required
def employee_helpdesk():
    employee_id = session['staff_id']
    search = (request.args.get('q') or '').strip()

    # Base query: assigned to me OR unassigned
    query = OwnerComplaint.query.filter(
        or_(
            OwnerComplaint.assigned_employee_id == employee_id,
            OwnerComplaint.assigned_employee_id.is_(None)
        )
    )

    # 🔍 SEARCH LOGIC (FIXED)
    if search:
        query = query.filter(
            or_(
                # Cast tracking_id to string
                cast(OwnerComplaint.tracking_id, String).ilike(f"%{search}%"),
                OwnerComplaint.category.ilike(f"%{search}%")
            )
        )

    tickets = query.order_by(OwnerComplaint.created_at.desc()).all()

    tickets_with_pg = []
    for ticket in tickets:
        pg = PGList.query.get(ticket.pg_id) if ticket.pg_id else None
        assigned_employee = None
        if ticket.assigned_employee_id:
            assigned_employee = StaffUser.query.get(ticket.assigned_employee_id)

        tickets_with_pg.append({
            'ticket': ticket,
            'pg': pg,
            'assigned_employee': assigned_employee
        })

    return render_template(
        'company/employee/helpdesk.html',
        tickets=tickets_with_pg,
        search=search
    )

# -------------------- NOTIFICATIONS (simple polling) --------------------

@employee_bp.route('/notifications')
@employee_login_required
def employee_notifications():
    employee_id = session['staff_id']

    pg_requests = EmployeePGRequest.query.filter(
        EmployeePGRequest.employee_id == employee_id,
        EmployeePGRequest.status != 'PENDING'
    ).order_by(EmployeePGRequest.created_at.desc()).limit(20).all()

    assigned_tickets = OwnerComplaint.query.filter(
        OwnerComplaint.assigned_employee_id == employee_id
    ).order_by(OwnerComplaint.updated_at.desc()).limit(20).all()

    pr_list = [{
        'id': r.id,
        'pg_name': r.pg_name,
        'status': r.status,
        'created_at': r.created_at.isoformat() if getattr(r, 'created_at', None) else None
    } for r in pg_requests]

    t_list = [{
        'id': t.id,
        'subject': getattr(t, 'subject', None),
        'work_state': getattr(t, 'work_state', None),
        'updated_at': t.updated_at.isoformat() if getattr(t, 'updated_at', None) else None
    } for t in assigned_tickets]

    return jsonify({
        'pg_requests': pr_list,
        'assigned_tickets': t_list
    })
