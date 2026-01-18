from flask import (
    Blueprint, render_template, request, redirect,
    url_for, flash, session, current_app
)
from werkzeug.utils import secure_filename

from datetime import datetime, date
from sqlalchemy import func, or_

from models import (
    db,
    PGList,
    Payments,
    Expenses,
    OwnerComplaint,
    StaffUser,
    StaffActivityLog,
    StaffRequest,
    PlanningTask,
    ManagerPGAccess,
    EmployeeAssignment,
    EmployeePGRequest,
    PGRooms,
    Beds
)
import json
import os
from flask import send_file
import pandas as pd

manager_bp = Blueprint('manager', __name__, url_prefix='/company/manager')


# ---------- Helpers ----------

def manager_login_required(f):
    from functools import wraps

    @wraps(f)
    def wrapper(*args, **kwargs):
        staff_id = session.get('staff_id')
        staff_role = session.get('staff_role')

        if not staff_id or staff_role != 'MANAGER':
            flash('Please login as Manager to access this page.', 'warning')
            return redirect(url_for('manager.manager_login'))
        return f(*args, **kwargs)

    return wrapper


def log_staff_action(staff_id, staff_role, action, target_type=None, target_id=None, details=None):
    from models import StaffActivityLog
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
        current_app.logger.error(f"Failed to log staff action: {e}", exc_info=True)
        db.session.rollback()


def get_manager_employees(manager_id):
    """Return list of employees assigned to this manager."""
    # Using join to ensure we get all assigned employees
    employees = StaffUser.query.join(
        EmployeeAssignment,
        EmployeeAssignment.employee_id == StaffUser.id
    ).filter(
        EmployeeAssignment.manager_id == manager_id,
        StaffUser.role == 'EMPLOYEE',
        StaffUser.is_active == True
    ).all()
    
    # Add documents list to each employee object
    for e in employees:
        try:
            e._documents_list = json.loads(e.documents_json) if e.documents_json else []
        except Exception:
            e._documents_list = []
    
    return employees

def get_manager_pg_ids(manager_id):
    accesses = ManagerPGAccess.query.filter_by(manager_id=manager_id, can_impersonate=True).all()
    return [a.pg_id for a in accesses]


# ---------- Manager AUTH ----------

@manager_bp.route('/login', methods=['GET', 'POST'])
def manager_login():
    if request.method == 'POST':
        login_id = (request.form.get('login_id') or '').strip()
        password = request.form.get('password') or ''

        if not login_id or not password:
            flash('Email/Mobile and password are required.', 'danger')
            return render_template('company/manager/login.html')

        staff = StaffUser.query.filter(
            or_(StaffUser.email == login_id, StaffUser.mobile == login_id)
        ).first()

        if not staff or staff.role != 'MANAGER' or not staff.check_password(password):
            flash('Invalid Manager credentials.', 'danger')
            return render_template('company/manager/login.html')

        if not staff.is_active:
            flash('Your manager account is deactivated. Contact CEO.', 'danger')
            return render_template('company/manager/login.html')

        # Store manager details in session
        session['staff_id'] = staff.id
        session['staff_role'] = staff.role
        session['staff_full_name'] = staff.full_name  # Add this line
        
        flash(f'Welcome Manager, {staff.full_name}', 'success')
        return redirect(url_for('manager.manager_dashboard'))

    return render_template('company/manager/login.html')


@manager_bp.route('/logout')
def manager_logout():
    session.pop('staff_id', None)
    session.pop('staff_role', None)
    flash('Manager logged out.', 'success')
    return redirect(url_for('manager.manager_login'))


# ---------- Manager DASHBOARD ----------

@manager_bp.route('/dashboard')
@manager_login_required
def manager_dashboard():
    manager_id = session.get('staff_id')

    # Employees under this manager
    employees = get_manager_employees(manager_id)
    employee_ids = [e.id for e in employees]

    # PGs accessible to this manager
    manager_pg_ids = get_manager_pg_ids(manager_id)

    # Employee work stats based on complaints assigned to them
    total_tickets = OwnerComplaint.query.filter(
        OwnerComplaint.pg_id.in_(manager_pg_ids)
    ).count()

    open_tickets = OwnerComplaint.query.filter(
        OwnerComplaint.pg_id.in_(manager_pg_ids),
        OwnerComplaint.status.in_(['Created', 'Accepted', 'In-Progress', 'Committed'])
    ).count()

    closed_tickets = total_tickets - open_tickets

    # Tickets assigned to employees
    employee_tickets = 0
    if employee_ids:
        employee_tickets = OwnerComplaint.query.filter(
            OwnerComplaint.assigned_employee_id.in_(employee_ids)
        ).count()

    # PG stats (only PGs CEO gave access)
    pg_count = len(manager_pg_ids)
    active_pgs = PGList.query.filter(
        PGList.pg_id.in_(manager_pg_ids),
        PGList.is_active == True
    ).count()
    inactive_pgs = pg_count - active_pgs

    # Complaint statistics
    complaints_per_pg = []
    if manager_pg_ids:
        complaints_per_pg = db.session.query(
            OwnerComplaint.pg_id,
            func.count(OwnerComplaint.id).label('cnt')
        ).filter(
            OwnerComplaint.pg_id.in_(manager_pg_ids)
        ).group_by(OwnerComplaint.pg_id).all()


    # Recent employee logs
    logs = []
    if employee_ids:
        logs = StaffActivityLog.query.filter(
            StaffActivityLog.staff_role == 'EMPLOYEE',
            StaffActivityLog.staff_id.in_(employee_ids)
        ).order_by(StaffActivityLog.created_at.desc()).limit(50).all()

    return render_template(
        'company/manager/dashboard.html',
        employees=employees,
        pg_count=pg_count,
        active_pgs=active_pgs,
        inactive_pgs=inactive_pgs,
        total_tickets=total_tickets,
        open_tickets=open_tickets,
        closed_tickets=closed_tickets,
        employee_tickets=employee_tickets,
        complaints_per_pg=complaints_per_pg,
        logs=logs
    )


# ---------- EMPLOYEES: track + hire (request to CEO) ----------

@manager_bp.route('/employees', methods=['GET', 'POST'])
@manager_login_required
def manager_employees():
    """
    GET:
      - Show employees under this manager
      - Show their recent logs
    POST:
      - Raise StaffRequest EMPLOYEE_HIRE (CEO will approve and create user)
    """
    manager_id = session.get('staff_id')

    if request.method == 'POST':
        full_name = (request.form.get('full_name') or '').strip()
        email = (request.form.get('email') or '').strip()
        mobile = (request.form.get('mobile') or '').strip() 
        password = request.form.get('password')
        documents = request.files.getlist('documents')
        base_salary = request.form.get('base_salary', type=float)
        note = request.form.get('note') or ''

        if not (full_name and email and mobile):
            flash('Name, email and mobile are required.', 'danger')
            return redirect(url_for('manager.manager_employees'))
        
        doc_paths = []
        upload_dir = os.path.join(current_app.root_path, 'static/uploads/employee_docs')
        os.makedirs(upload_dir, exist_ok=True)

        for f in documents:
            if f and f.filename:
                filename = f"{datetime.utcnow().timestamp()}_{f.filename}"
                path = os.path.join(upload_dir, filename)
                f.save(path)
                doc_paths.append(f"uploads/employee_docs/{filename}") 
        
        profile_image = request.files.get('profile_image')
        profile_image_path = None

        if profile_image and profile_image.filename:
            img_dir = os.path.join(current_app.root_path, 'static/uploads/employee_profiles')
            os.makedirs(img_dir, exist_ok=True)

            filename = f"{datetime.utcnow().timestamp()}_{secure_filename(profile_image.filename)}"
            img_path = os.path.join(img_dir, filename)
            profile_image.save(img_path)

            profile_image_path = f"uploads/employee_profiles/{filename}"

        payload = json.dumps({
            'full_name': full_name,
            'email': email,
            'mobile': mobile,
            'base_salary': base_salary,
            'password': password,
            'profile_image': profile_image_path,
            'documents': doc_paths,
            'note': note,
            'manager_id': manager_id
        })

        try:
            req = StaffRequest(
                requester_id=manager_id,
                requester_role='MANAGER',
                request_type='EMPLOYEE_HIRE',
                payload=payload
            )
            db.session.add(req)
            db.session.commit()

            log_staff_action(
                staff_id=manager_id,
                staff_role='MANAGER',
                action='REQUEST_EMPLOYEE_HIRE',
                target_type='STAFF_REQUEST',
                target_id=req.id,
                details=f'Hire request for {full_name} ({email})'
            )

            flash('Employee hire request sent to CEO.', 'success')
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error creating employee hire request: {e}", exc_info=True)
            flash('Error creating hire request.', 'danger')

        return redirect(url_for('manager.manager_employees'))

    # GET
    employees = get_manager_employees(manager_id)
    
    # ✅ FIXED: Fetch ALL approved hire requests by this manager
    # (including those where employee might not be in get_manager_employees yet)
    approved_hires = StaffRequest.query.filter(
        StaffRequest.requester_id == manager_id,
        StaffRequest.request_type == 'EMPLOYEE_HIRE',
        StaffRequest.status == 'APPROVED'
    ).order_by(StaffRequest.decided_at.desc()).all()

    # ✅ Also check for employees that might have been approved but not showing
    # This is a backup query to ensure all employees assigned to manager appear
    hire_data_list = []
    for hire in approved_hires:
        try:
            hire_data = {
                'request': hire,
                'payload': json.loads(hire.payload) if hire.payload else {}
            }
            hire_data_list.append(hire_data)
        except json.JSONDecodeError:
            # If payload is not valid JSON, create empty dict
            hire_data_list.append({
                'request': hire,
                'payload': {}
            })

    logs = []
    employee_ids = [e.id for e in employees]
    if employee_ids:
        logs = StaffActivityLog.query.filter(
            StaffActivityLog.staff_role == 'EMPLOYEE',
            StaffActivityLog.staff_id.in_(employee_ids)
        ).order_by(StaffActivityLog.created_at.desc()).limit(200).all()

    return render_template(
        'company/manager/employees.html',
        employees=employees,  # Use the comprehensive list
        logs=logs,
        approved_hires=hire_data_list
    )

@manager_bp.route('/employees/<int:emp_id>/toggle-status', methods=['POST'])
@manager_login_required
def toggle_employee_status(emp_id):
    manager_id = session.get('staff_id')

    emp = StaffUser.query.get_or_404(emp_id)

    assignment = EmployeeAssignment.query.filter_by(
        manager_id=manager_id,
        employee_id=emp.id
    ).first()

    if not assignment:
        flash('Not authorized.', 'danger')
        return redirect(url_for('manager.manager_employees'))

    emp.is_active = not emp.is_active
    db.session.commit()

    log_staff_action(
        staff_id=manager_id,
        staff_role='MANAGER',
        action='TOGGLE_EMPLOYEE_STATUS',
        target_type='STAFF_USER',
        target_id=emp.id,
        details='Activated' if emp.is_active else 'Deactivated'
    )

    flash('Employee status updated.', 'success')
    return redirect(url_for('manager.manager_employees'))

@manager_bp.route('/employees/logs/export')
@manager_login_required
def export_employee_logs():
    manager_id = session.get('staff_id')
    employees = get_manager_employees(manager_id)
    employee_ids = [e.id for e in employees]

    logs = StaffActivityLog.query.filter(
        StaffActivityLog.staff_id.in_(employee_ids)
    ).order_by(StaffActivityLog.created_at.desc()).all()

    data = [{
        'Employee ID': l.staff_id,
        'Employee Name': l.staff.full_name if l.staff else '',
        'Action': l.action,
        'Target Type': l.target_type,
        'Target ID': l.target_id,
        'Details': l.details,
        'Time': l.created_at.strftime('%Y-%m-%d %H:%M:%S')
    } for l in logs]

    df = pd.DataFrame(data)

    # ✅ REAL directory inside your project
    export_dir = os.path.join(current_app.root_path, 'static', 'exports')
    os.makedirs(export_dir, exist_ok=True)

    file_path = os.path.join(export_dir, 'employee_activity_logs.xlsx')
    df.to_excel(file_path, index=False)

    return send_file(
        file_path,
        as_attachment=True,
        download_name='employee_activity_logs.xlsx'
    )


# ---------- TICKETS: assign & approve employee work ----------

@manager_bp.route('/tickets', methods=['GET'])
@manager_login_required
def manager_tickets():
    manager_id = session.get('staff_id')

    tickets = OwnerComplaint.query.filter(
        or_(
            OwnerComplaint.assigned_manager_id == None,      # 👈 NEW tickets
            OwnerComplaint.assigned_manager_id == manager_id # 👈 Assigned to me
        )
    ).order_by(OwnerComplaint.created_at.desc()).all()

    employees = get_manager_employees(manager_id)

    return render_template(
        'company/manager/tickets.html',
        tickets=tickets,
        employees=employees
    )



@manager_bp.route('/tickets/assign', methods=['POST'])
@manager_login_required
def manager_assign_ticket():
    manager_id = session.get('staff_id')
    complaint_id = request.form.get('complaint_id', type=int)
    employee_id = request.form.get('employee_id', type=int)

    complaint = OwnerComplaint.query.get_or_404(complaint_id)

    # Optional: verify PG is accessible to this manager
    manager_pg_ids = get_manager_pg_ids(manager_id)
    # Allow assignment if ticket is unassigned
    if complaint.assigned_manager_id is not None and complaint.assigned_manager_id != manager_id:
        flash('You are not allowed to update this ticket.', 'danger')
        return redirect(url_for('manager.manager_tickets'))

    try:
        complaint.assigned_manager_id = manager_id
        complaint.assigned_employee_id = employee_id
        complaint.work_state = 'ASSIGNED'
        complaint.updated_at = datetime.utcnow()

        db.session.commit()

        log_staff_action(
            staff_id=manager_id,
            staff_role='MANAGER',
            action='ASSIGN_TICKET',
            target_type='OWNER_COMPLAINT',
            target_id=complaint.id,
            details=f'Assigned to employee {employee_id}'
        )

        flash('Ticket assigned to employee.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error assigning ticket: {e}", exc_info=True)
        flash('Error assigning ticket.', 'danger')

    return redirect(url_for('manager.manager_tickets'))


@manager_bp.route('/tickets/decision', methods=['POST'])
@manager_login_required
def manager_ticket_decision():
    manager_id = session.get('staff_id')
    complaint_id = request.form.get('complaint_id', type=int)
    decision = request.form.get('decision')  # APPROVE / REJECT

    complaint = OwnerComplaint.query.get_or_404(complaint_id)

    # 🔐 Permission check — ONLY assigned manager
    if complaint.assigned_manager_id != manager_id:
        flash('You are not allowed to update this ticket.', 'danger')
        return redirect(url_for('manager.manager_tickets'))

    try:
        if decision == 'APPROVE':
            complaint.work_state = 'APPROVED'
            complaint.status = 'Resolved'
        elif decision == 'REJECT':
            complaint.work_state = 'REJECTED'
        else:
            flash('Invalid decision.', 'danger')
            return redirect(url_for('manager.manager_tickets'))

        complaint.updated_at = datetime.utcnow()
        db.session.commit()

        flash(f'Ticket {decision.lower()} successfully.', 'success')

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(e, exc_info=True)
        flash('Error updating ticket.', 'danger')

    return redirect(url_for('manager.manager_tickets'))


# ---------- PG STATS + IMPERSONATE PG ----------

@manager_bp.route('/pgs')
@manager_login_required
def manager_pgs():
    manager_id = session.get('staff_id')
    manager_pg_ids = get_manager_pg_ids(manager_id)

    pgs = PGList.query.filter(PGList.pg_id.in_(manager_pg_ids)).all()

    # Complaint stats per PG
    complaint_stats = db.session.query(
        OwnerComplaint.pg_id,
        func.count(OwnerComplaint.id).label('cnt')
    ).filter(
        OwnerComplaint.pg_id.in_(manager_pg_ids)
    ).group_by(OwnerComplaint.pg_id).all()

    stats_map = {row.pg_id: row.cnt for row in complaint_stats}

    return render_template(
        'company/manager/pgs.html',
        pgs=pgs,
        stats_map=stats_map
    )


# snippet to add into company_side/manager/routes.py
@manager_bp.route('/impersonate/<int:pg_id>')
@manager_login_required
def manager_impersonate(pg_id):
    manager_id = session.get('staff_id')
    access = ManagerPGAccess.query.filter_by(manager_id=manager_id, pg_id=pg_id, can_impersonate=True).first()
    if not access:
        flash('No access to impersonate this PG', 'danger')
        return redirect(url_for('manager.manager_dashboard'))

    # set session so manager can act as PG (only basic: do NOT persist password)
    session['impersonate_pg_id'] = pg_id
    flash('You are now impersonating the PG. Use the PG pages carefully.', 'info')
    return redirect(url_for('owner.pg_dashboard', pg_id=pg_id))  # adjust endpoint to your PG owner dashboard


# ---------- PLANNING: tasks to employees ----------

@manager_bp.route('/planning', methods=['GET', 'POST'])
@manager_login_required
def manager_planning():
    manager_id = session.get('staff_id')

    employees = get_manager_employees(manager_id)

    if request.method == 'POST':
        title = (request.form.get('title') or '').strip()
        description = request.form.get('description') or ''
        assignee_id = request.form.get('assignee_id', type=int)
        due_date_str = request.form.get('due_date') or ''

        if not title:
            flash('Title is required.', 'danger')
            return redirect(url_for('manager.manager_planning'))

        try:
            if due_date_str:
                due_date = datetime.strptime(due_date_str, '%Y-%m-%d').date()
            else:
                due_date = None

            task = PlanningTask(
                title=title,
                description=description,
                assignee_id=assignee_id if assignee_id else None,
                created_by_id=manager_id,
                due_date=due_date,
                status='PENDING'
            )
            db.session.add(task)
            db.session.commit()

            log_staff_action(
                staff_id=manager_id,
                staff_role='MANAGER',
                action='CREATE_EMPLOYEE_TASK',
                target_type='PLANNING_TASK',
                target_id=task.id,
                details=f'Task: {title}'
            )

            flash('Task created successfully.', 'success')
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error creating task: {e}", exc_info=True)
            flash('Error creating task.', 'danger')

        return redirect(url_for('manager.manager_planning'))

    # Show tasks created by this manager
    tasks = PlanningTask.query.filter_by(created_by_id=manager_id).order_by(
        PlanningTask.created_at.desc()
    ).all()

    return render_template(
        'company/manager/planning.html',
        tasks=tasks,
        employees=employees,
        today=date.today()
    )


@manager_bp.route('/planning/<int:task_id>/update', methods=['POST'])
@manager_login_required
def manager_update_task(task_id):
    manager_id = session.get('staff_id')
    new_status = request.form.get('status')

    task = PlanningTask.query.get_or_404(task_id)
    if task.created_by_id != manager_id:
        flash('You can only update your own tasks.', 'danger')
        return redirect(url_for('manager.manager_planning'))

    if new_status not in ('PENDING', 'IN_PROGRESS', 'DONE', 'CANCELLED'):
        flash('Invalid status.', 'danger')
        return redirect(url_for('manager.manager_planning'))

    try:
        task.status = new_status
        task.updated_at = datetime.utcnow()
        db.session.commit()

        log_staff_action(
            staff_id=manager_id,
            staff_role='MANAGER',
            action='UPDATE_EMPLOYEE_TASK',
            target_type='PLANNING_TASK',
            target_id=task.id,
            details=f'Status set to {new_status}'
        )

        flash('Task updated.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating task: {e}", exc_info=True)
        flash('Error updating task.', 'danger')

    return redirect(url_for('manager.manager_planning'))


# ---------- FINANCE REQUESTS: expenses + salary (to CEO) ----------

@manager_bp.route('/finance', methods=['GET', 'POST'])
@manager_login_required
def manager_finance():
    """
    Manager can:
    - Request company expenditure (COMPANY_EXPENSE)
    - Request salary allocation for employee (SALARY_ALLOCATION)
    CEO will approve via ceo_requests.
    """
    manager_id = session.get('staff_id')
    employees = get_manager_employees(manager_id)

    if request.method == 'POST':
        form_type = request.form.get('form_type')

        if form_type == 'expense':
            category = (request.form.get('category') or '').strip()
            amount = request.form.get('amount', type=float)
            description = request.form.get('description') or ''

            if not category or not amount:
                flash('Category and amount are required.', 'danger')
                return redirect(url_for('manager.manager_finance'))

            payload = json.dumps({
                'category': category,
                'amount': amount,
                'description': description,
                'manager_id': manager_id
            })

            try:
                req = StaffRequest(
                    requester_id=manager_id,
                    requester_role='MANAGER',
                    request_type='COMPANY_EXPENSE',
                    payload=payload
                )
                db.session.add(req)
                db.session.commit()

                log_staff_action(
                    staff_id=manager_id,
                    staff_role='MANAGER',
                    action='REQUEST_COMPANY_EXPENSE',
                    target_type='STAFF_REQUEST',
                    target_id=req.id,
                    details=f'{category} - {amount}'
                )

                flash('Company expense request sent to CEO.', 'success')
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Error creating company expense request: {e}", exc_info=True)
                flash('Error creating expense request.', 'danger')

        elif form_type == 'salary':
            employee_id = request.form.get('employee_id', type=int)
            month = (request.form.get('month') or '').strip()
            amount = request.form.get('salary_amount', type=float)
            note = request.form.get('note') or ''

            if not (employee_id and month and amount):
                flash('Employee, month and amount are required.', 'danger')
                return redirect(url_for('manager.manager_finance'))

            payload = {
                'employee_id': employee_id,
                'month': month,
                'amount': amount,
                'note': note,
                'manager_id': manager_id
            }

            payload_str = json.dumps(payload)

            try:
                req = StaffRequest(
                    requester_id=manager_id,
                    requester_role='MANAGER',
                    request_type='SALARY_ALLOCATION',
                    payload=payload_str
                )
                db.session.add(req)
                db.session.commit()

                log_staff_action(
                    staff_id=manager_id,
                    staff_role='MANAGER',
                    action='REQUEST_SALARY_ALLOCATION',
                    target_type='STAFF_REQUEST',
                    target_id=req.id,
                    details=f'Salary {amount} for employee {employee_id} ({month})'
                )

                flash('Salary allocation request sent to CEO.', 'success')
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Error creating salary allocation request: {e}", exc_info=True)
                flash('Error creating salary request.', 'danger')

        else:
            flash('Unknown form type.', 'danger')

        return redirect(url_for('manager.manager_finance'))

    # GET: show this manager's finance-related requests
    finance_requests = StaffRequest.query.filter(
        StaffRequest.requester_id == manager_id,
        StaffRequest.request_type.in_(['COMPANY_EXPENSE', 'SALARY_ALLOCATION'])
    ).order_by(StaffRequest.created_at.desc()).all()

    return render_template(
        'company/manager/finance.html',
        employees=employees,
        finance_requests=finance_requests
    )



# ---------- EMPLOYEE PG REGISTRATION APPROVAL ----------

@manager_bp.route('/employee-pg-requests')
@manager_login_required
def employee_pg_requests_list():
    """
    List all pending employee PG registration requests.
    """
    requests = EmployeePGRequest.query.filter_by(status='PENDING').order_by(
        EmployeePGRequest.created_at.desc()
    ).all()
    return render_template(
        'company/manager/employee_pg_requests.html',
        requests=requests,
        StaffUser=StaffUser
    )

@manager_bp.route('/employee-pg-requests/<int:req_id>')
@manager_login_required
def employee_pg_request_details(req_id):
    req = EmployeePGRequest.query.get_or_404(req_id)
    data = json.loads(req.pg_data_json)

    pg = data.get('pg', {})
    rooms = data.get('rooms', [])
    files = data.get('files', {})

    return render_template(
        'company/manager/employee_pg_request_details.html',
        req=req,
        pg=pg,
        rooms=rooms,
        files=files
    )


@manager_bp.route('/employee-pg-requests/<int:req_id>/approve', methods=['POST'])
@manager_login_required
def employee_pg_request_approve(req_id):
    req = EmployeePGRequest.query.get_or_404(req_id)

    if req.status != 'PENDING':
        flash('Request already processed.', 'warning')
        return redirect(url_for('manager.employee_pg_requests_list'))

    try:
        from werkzeug.security import generate_password_hash

        data = json.loads(req.pg_data_json)
        pg = data.get('pg', {})
        rooms = data.get('rooms', [])
        files = data.get('files', {})

        # HASH the password before storing it into PGList
        hashed_password = generate_password_hash(pg.get('password'))

        new_pg = PGList(
            owner_mobile=pg.get('owner_mobile'),
            owner_name=pg.get('owner_name'),
            pg_name=pg.get('pg_name'),
            address=pg.get('address'),
            town_city=pg.get('town_city'),
            pincode=pg.get('pincode'),
            district=pg.get('district'),
            state=pg.get('state'),
            google_map_link=pg.get('google_map_link'),
            manager_mobile=pg.get('manager_mobile'),
            manager_name=pg.get('manager_name'),
            manager_email=pg.get('manager_email'),
            pg_for=pg.get('pg_for'),
            accommodation_type=pg.get('accommodation_type'),
            sharing_prices=pg.get('sharing_prices'),
            advance_amount=float(pg.get('advance_amount') or 0),
            security_amount=float(pg.get('security_amount') or 0),
            no_of_floors=int(pg.get('no_of_floors') or 1),
            owner_pan_path=files.get('owner_pan'),
            owner_aadhar_path=files.get('owner_aadhar'),
            pg_logo_path=files.get('pg_logo'),
            pg_banner_path=files.get('pg_banner'),

            # Store list of images correctly
            pg_images_folder=json.dumps(files.get('pg_images', [])),

            is_active=pg.get('is_active', False),
            password=hashed_password
        )

        db.session.add(new_pg)
        db.session.flush()

        # --- Create Rooms & Beds ---
        for r in rooms:
            room = PGRooms(
                pg_id=new_pg.pg_id,
                floor_no=r.get('floor_no'),
                room_no=r.get('room_no'),
                sharing_type=r.get('sharing_type'),
                total_beds=r.get('total_beds'),
                available_beds=r.get('available_beds')
            )
            db.session.add(room)
            db.session.flush()

            # Create beds
            for i in range(1, int(r.get('total_beds', 1)) + 1):
                db.session.add(Beds(room_id=room.room_id, bed_number=i))

        # Update request status
        req.status = 'APPROVED'
        req.manager_id = session.get('staff_id')
        req.approved_at = datetime.utcnow()

        db.session.commit()
        flash('PG successfully created and request approved.', 'success')

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error approving employee PG request: {e}", exc_info=True)
        flash('Error approving request.', 'danger')

    return redirect(url_for('manager.employee_pg_requests_list'))


@manager_bp.route('/employee-pg-requests/<int:req_id>/reject', methods=['POST'])
@manager_login_required
def employee_pg_request_reject(req_id):
    req = EmployeePGRequest.query.get_or_404(req_id)

    if req.status != 'PENDING':
        flash('Request already processed.', 'warning')
        return redirect(url_for('manager.employee_pg_requests_list'))

    req.status = 'REJECTED'
    req.manager_id = session.get('staff_id')
    req.approved_at = datetime.utcnow()
    db.session.commit()

    flash('Request rejected.', 'success')
    return redirect(url_for('manager.employee_pg_requests_list'))
