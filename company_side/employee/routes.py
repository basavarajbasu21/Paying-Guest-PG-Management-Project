# company_side/employee/routes.py
import os
import json
from datetime import datetime
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, current_app, jsonify
from werkzeug.utils import secure_filename
from sqlalchemy import or_

from models import (
    db, StaffUser, OwnerComplaint, TicketChat, EmployeePGRequest,
    PlanningTask, StaffActivityLog, PGList, PGRooms, Beds
)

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

    # tickets assigned to this employee
    assigned_tickets = OwnerComplaint.query.filter_by(
        assigned_employee_id=employee_id
    ).order_by(OwnerComplaint.created_at.desc()).all()

    # planning tasks assigned to this employee
    tasks = PlanningTask.query.filter_by(
        assignee_id=employee_id
    ).order_by(PlanningTask.created_at.desc()).all()

    return render_template(
        'company/employee/dashboard.html',
        tickets=assigned_tickets,
        tasks=tasks
    )

# -------------------- LIST / VIEW TICKETS --------------------

@employee_bp.route('/tickets')
@employee_login_required
def employee_tickets():
    employee_id = session['staff_id']
    tickets = OwnerComplaint.query.filter_by(
        assigned_employee_id=employee_id
    ).order_by(OwnerComplaint.created_at.desc()).all()

    return render_template('company/employee/tickets.html', tickets=tickets)

@employee_bp.route('/tickets/<int:ticket_id>', methods=['GET', 'POST'])
@employee_login_required
def employee_ticket_chat(ticket_id):
    ticket = OwnerComplaint.query.get_or_404(ticket_id)
    employee_id = session['staff_id']

    if ticket.assigned_employee_id != employee_id:
        flash("You don't have access to this ticket.", "danger")
        return redirect(url_for('employee.employee_tickets'))

    if request.method == 'POST':
        msg = (request.form.get('message') or '').strip()
        if msg:
            chat = TicketChat(
                complaint_id=ticket.id,
                sender_role='EMPLOYEE',
                sender_id=employee_id,
                message=msg
            )
            db.session.add(chat)

            ticket.last_actor = 'EMPLOYEE'
            ticket.last_message_snippet = msg[:200]
            ticket.updated_at = datetime.utcnow()

            if ticket.work_state in ('ASSIGNED','CREATED'):
                ticket.work_state = 'IN_PROGRESS'

            try:
                db.session.commit()
                log_staff_action(employee_id, 'EMPLOYEE', 'SEND_TICKET_MESSAGE', target_type='OWNER_COMPLAINT', target_id=ticket.id, details=msg[:400])
                flash('Message sent', 'success')
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Error saving ticket chat: {e}", exc_info=True)
                flash('Error sending message', 'danger')
        else:
            flash('Message cannot be empty', 'warning')

    chats = TicketChat.query.filter_by(complaint_id=ticket.id).order_by(TicketChat.created_at.asc()).all()
    return render_template('company/employee/ticket_chat.html', ticket=ticket, chats=chats)


@employee_bp.route('/tickets/update_state', methods=['POST'])
@employee_login_required
def employee_update_ticket_state():
    ticket_id = request.form.get('ticket_id', type=int)
    new_state = (request.form.get('state') or '').strip().upper()
    allowed = {'IN_PROGRESS', 'RESOLVED', 'CLOSED', 'SUBMITTED'}

    ticket = OwnerComplaint.query.get_or_404(ticket_id)
    employee_id = session['staff_id']

    if ticket.assigned_employee_id != employee_id:
        flash('Not allowed to update this ticket', 'danger')
        return redirect(url_for('employee.employee_tickets'))

    if new_state not in allowed:
        flash('Invalid state', 'danger')
        return redirect(url_for('employee.employee_ticket_chat', ticket_id=ticket_id))

    ticket.work_state = new_state
    ticket.updated_at = datetime.utcnow()
    try:
        db.session.commit()
        log_staff_action(employee_id, 'EMPLOYEE', 'UPDATE_TICKET_STATE', target_type='OWNER_COMPLAINT', target_id=ticket.id, details=new_state)
        flash('Ticket state updated', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating ticket state: {e}", exc_info=True)
        flash('Error updating state', 'danger')

    return redirect(url_for('employee.employee_ticket_chat', ticket_id=ticket_id))


# -------------------- REGISTER NEW PG (by employee) --------------------

@employee_bp.route('/register', methods=['GET', 'POST'])
@employee_login_required
def employee_register_full():
    try:
        if request.method == 'GET':
            pending_pg = session.get('employee_pending_pg')
            rooms_session = session.get('employee_rooms', [])
            if not pending_pg:
                return render_template('company/employee/employee_register.html', active_step=1, form=None, owner_mobile=None, no_of_floors=None, floors=[], rooms_by_floor={}, resident_details={})
            owner_mobile = pending_pg.get('owner_mobile')
            no_of_floors = int(pending_pg.get('no_of_floors', 1))
            floors = list(range(1, no_of_floors+1))
            rooms_by_floor = {}
            resident_details = {}
            for r in rooms_session:
                floor = r['floor_no']
                rooms_by_floor.setdefault(floor, []).append(r)
                resident_details[(floor, r['room_no'])] = []
            return render_template('company/employee/employee_register.html', active_step=5, owner_mobile=owner_mobile, no_of_floors=no_of_floors, floors=floors, rooms_by_floor=rooms_by_floor, resident_details=resident_details)

        action = request.form.get('action')

        if action == 'save_pg':
            owner_mobile = (request.form.get('owner_mobile') or '').strip()
            if PGList.query.filter_by(owner_mobile=owner_mobile).first():
                flash("Mobile number already registered.", "warning")
                return redirect(url_for('employee.employee_register_full'))

            sharing_count = int(request.form.get('sharing_count', 0) or 0)
            sharing_prices = {}
            for i in range(1, sharing_count+1):
                price = request.form.get(f'price_{i}_sharing')
                if price is None or price=='':
                    flash(f"Price for {i}-sharing is missing.", "danger")
                    return redirect(url_for('employee.employee_register_full'))
                sharing_prices[str(i)] = float(price)

            pg_name = request.form.get('pg_name') or 'temp_pg'
            pg_logo_path = None
            if 'pg_logo' in request.files:
                pg_logo_path = save_pg_file(request.files['pg_logo'], pg_name, 'photos')
            pg_banner_path = None
            if 'pg_banner' in request.files:
                pg_banner_path = save_pg_file(request.files['pg_banner'], pg_name, 'photos')

            pg_images_paths = []
            if 'pg_images' in request.files:
                files = request.files.getlist('pg_images')
                for f in files:
                    p = save_pg_file(f, pg_name, 'photos')
                    if p:
                        pg_images_paths.append(p)

            owner_pan_path = None
            if 'owner_pan' in request.files:
                owner_pan_path = save_pg_file(request.files['owner_pan'], pg_name, 'documents')
            owner_aadhar_path = None
            if 'owner_aadhar' in request.files:
                owner_aadhar_path = save_pg_file(request.files['owner_aadhar'], pg_name, 'documents')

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
                'no_of_floors': int(request.form.get('no_of_floors') or 1),
                'owner_pan_path': owner_pan_path,
                'owner_aadhar_path': owner_aadhar_path,
                'pg_logo_path': pg_logo_path,
                'pg_banner_path': pg_banner_path,
                'pg_images': pg_images_paths,
                'is_active': bool(request.form.get('is_active')),
                'password': request.form.get('password'),
            }
            session['employee_pending_pg'] = pending_pg
            session['employee_rooms'] = []
            session.modified = True
            flash("PG details saved. Please add rooms.", "success")
            return redirect(url_for('employee.employee_register_full'))

        if action == 'add_room':
            room_no = request.form.get('room_no')
            floor_no = int(request.form.get('floor_no') or 1)
            sharing_type = request.form.get('sharing_type')
            total_beds = int(request.form.get('total_beds') or 1)
            available_beds = int(request.form.get('available_beds') or 0)
            if 'employee_rooms' not in session:
                session['employee_rooms'] = []
            session['employee_rooms'].append({
                'floor_no': floor_no,
                'room_no': room_no,
                'sharing_type': sharing_type,
                'total_beds': total_beds,
                'available_beds': available_beds
            })
            session.modified = True
            flash(f'Room {room_no} added.', 'success')
            return redirect(url_for('employee.employee_register_full'))

        if action == 'finalize':
            pending_pg = session.get('employee_pending_pg')
            rooms = session.get('employee_rooms', [])
            if not pending_pg:
                flash('Session expired. Start registration again.', 'warning')
                return redirect(url_for('employee.employee_register_full'))
            if not rooms:
                flash('Add at least one room before finalizing.', 'warning')
                return redirect(url_for('employee.employee_register_full'))

            try:
                data_blob = {
                    'pg': pending_pg,
                    'rooms': rooms,
                    'submitted_by_employee_id': session['staff_id'],
                    'submitted_at': datetime.utcnow().isoformat()
                }
                data_blob['files'] = {
                    'pg_logo': pending_pg.get('pg_logo_path'),
                    'pg_banner': pending_pg.get('pg_banner_path'),
                    'pg_images': pending_pg.get('pg_images', []),
                    'owner_pan': pending_pg.get('owner_pan_path'),
                    'owner_aadhar': pending_pg.get('owner_aadhar_path')
                }
                req = EmployeePGRequest(
                    employee_id = session['staff_id'],
                    pg_name = pending_pg.get('pg_name'),
                    owner_name = pending_pg.get('owner_name'),
                    owner_mobile = pending_pg.get('owner_mobile'),
                    address = pending_pg.get('address'),
                    city = pending_pg.get('town_city'),
                    status = 'PENDING',
                    pg_data_json = json.dumps(data_blob)
                )
                db.session.add(req)
                db.session.commit()
                log_staff_action(session['staff_id'], 'EMPLOYEE', 'SUBMIT_PG_REG_FOR_APPROVAL', target_type='EMPLOYEE_PG_REQUEST', target_id=req.id, details=pending_pg.get('pg_name'))
                session.pop('employee_pending_pg', None)
                session.pop('employee_rooms', None)
                flash('PG registration submitted to manager for approval', 'success')
                return redirect(url_for('employee.employee_dashboard'))
            except Exception as e:
                db.session.rollback()
                current_app.logger.error("Error saving EmployeePGRequest: %s", e)
                flash('Error submitting PG request', 'danger')
                return redirect(url_for('employee.employee_register_full'))

        flash('Invalid action', 'danger')
        return redirect(url_for('employee.employee_register_full'))

    except Exception as e:
        current_app.logger.error("Registration flow error: %s", e)
        flash('Error in registration flow', 'danger')
        return redirect(url_for('employee.employee_register_full'))


# -------------------- HELP DESK (list) --------------------

@employee_bp.route('/helpdesk')
@employee_login_required
def employee_helpdesk():
    employee_id = session['staff_id']

    tickets = OwnerComplaint.query.filter(
        (OwnerComplaint.assigned_employee_id == employee_id) |
        (OwnerComplaint.assigned_employee_id == None)
    ).order_by(OwnerComplaint.created_at.desc()).all()

    return render_template('company/employee/helpdesk.html', tickets=tickets)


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
