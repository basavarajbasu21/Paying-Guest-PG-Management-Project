# company_side/ceo/routes.py

from flask import (
    Blueprint, render_template, request, redirect,
    url_for, flash, session, current_app
)
from datetime import datetime, date
from sqlalchemy import func, or_

from models import (
    db,
    PGList,
    Payments,
    Expenses,
    OwnerFinancials,
    OwnerComplaint,
    StaffUser,
    CompanyTransaction,
    StaffActivityLog,
    StaffRequest,
    PlanningTask
)

ceo_bp = Blueprint('ceo', __name__, url_prefix='/company/ceo')


# ---------- Helpers ----------

def ceo_login_required(f):
    from functools import wraps

    @wraps(f)
    def wrapper(*args, **kwargs):
        staff_id = session.get('staff_id')
        staff_role = session.get('staff_role')

        if not staff_id or staff_role != 'CEO':
            flash('Please login as CEO to access this page.', 'warning')
            return redirect(url_for('ceo.ceo_login'))
        return f(*args, **kwargs)

    return wrapper


def log_staff_action(staff_id, staff_role, action, target_type=None, target_id=None, details=None):
    """Write an entry to StaffActivityLog."""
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


# ---------- CEO AUTH ----------
@ceo_bp.route('/login', methods=['GET', 'POST'])
def ceo_login():
    """
    Simple form-based login, no WTForms.
    """
    if request.method == 'POST':
        login_id = (request.form.get('login_id') or '').strip()  # email or mobile
        password = request.form.get('password') or ''

        if not login_id or not password:
            flash('Email/Mobile and password are required.', 'danger')
            return render_template('company/ceo/login.html')

        staff = StaffUser.query.filter(
            or_(StaffUser.email == login_id, StaffUser.mobile == login_id)
        ).first()

        if not staff or staff.role != 'CEO' or not staff.check_password(password):
            flash('Invalid CEO credentials.', 'danger')
            return render_template('company/ceo/login.html')

        if not staff.is_active:
            flash('Your CEO account is deactivated. Contact admin.', 'danger')
            return render_template('company/ceo/login.html')

        session['staff_id'] = staff.id
        session['staff_role'] = staff.role
        flash(f'Welcome CEO, {staff.full_name}', 'success')
        return redirect(url_for('ceo.ceo_dashboard'))

    # GET request - just render the template
    return render_template('company/ceo/login.html')

@ceo_bp.route('/logout')
def ceo_logout():
    session.pop('staff_id', None)
    session.pop('staff_role', None)
    flash('CEO logged out.', 'success')
    return redirect(url_for('ceo.ceo_login'))


# ---------- CEO DASHBOARD: track everything ----------

@ceo_bp.route('/dashboard')
@ceo_login_required
def ceo_dashboard():
    """
    CEO overview:
    - PG stats
    - Staff stats
    - Ticket stats
    - Financial summary (PG + company)
    """
    # PG stats
    total_pgs = PGList.query.count()
    active_pgs = PGList.query.filter_by(is_active=True).count()
    inactive_pgs = total_pgs - active_pgs

    # Staff stats
    total_managers = StaffUser.query.filter_by(role='MANAGER').count()
    total_employees = StaffUser.query.filter_by(role='EMPLOYEE').count()

    # Ticket stats
    total_tickets = OwnerComplaint.query.count()
    open_tickets = OwnerComplaint.query.filter(
        OwnerComplaint.status.in_(['Created', 'Accepted', 'In-Progress', 'Committed'])
    ).count()
    closed_tickets = total_tickets - open_tickets

    # Financial summary
    total_rent = db.session.query(func.sum(Payments.amount)).filter(
        Payments.payment_type == 'Rent'
    ).scalar() or 0.0

    total_pg_expenses = db.session.query(func.sum(Expenses.amount)).scalar() or 0.0

    total_company_income = db.session.query(func.sum(CompanyTransaction.amount)).filter(
        CompanyTransaction.tx_type == 'INCOME'
    ).scalar() or 0.0

    total_company_expense = db.session.query(func.sum(CompanyTransaction.amount)).filter(
        CompanyTransaction.tx_type == 'EXPENSE'
    ).scalar() or 0.0

    total_income = float(total_rent) + float(total_company_income)
    total_expenses = float(total_pg_expenses) + float(total_company_expense)
    profit = total_income - total_expenses

    # Recent PG monthly summaries
    recent_owner_financials = OwnerFinancials.query.order_by(
        OwnerFinancials.financial_id.desc()
    ).limit(10).all()

    return render_template(
        'company/ceo/dashboard.html',
        total_pgs=total_pgs,
        active_pgs=active_pgs,
        inactive_pgs=inactive_pgs,
        total_managers=total_managers,
        total_employees=total_employees,
        total_tickets=total_tickets,
        open_tickets=open_tickets,
        closed_tickets=closed_tickets,
        total_rent=total_rent,
        total_pg_expenses=total_pg_expenses,
        total_company_income=total_company_income,
        total_company_expense=total_company_expense,
        total_income=total_income,
        total_expenses=total_expenses,
        profit=profit,
        recent_owner_financials=recent_owner_financials
    )


# ---------- PG LIST & PER-PG FINANCIALS ----------

@ceo_bp.route('/pgs')
@ceo_login_required
def ceo_pg_list():
    pgs = PGList.query.order_by(PGList.created_at.desc()).all()
    return render_template('company/ceo/pg_list.html', pgs=pgs)


@ceo_bp.route('/pgs/<int:pg_id>/financials')
@ceo_login_required
def ceo_pg_financials(pg_id):
    pg = PGList.query.get_or_404(pg_id)

    total_rent = db.session.query(func.sum(Payments.amount)).filter(
        Payments.pg_id == pg.pg_id,
        Payments.payment_type == 'Rent'
    ).scalar() or 0.0

    total_expenses = db.session.query(func.sum(Expenses.amount)).filter(
        Expenses.pg_id == pg.pg_id
    ).scalar() or 0.0

    net_profit = float(total_rent) - float(total_expenses)

    monthly_summaries = OwnerFinancials.query.filter_by(pg_id=pg.pg_id).order_by(
        OwnerFinancials.month.desc()
    ).all()

    return render_template(
        'company/ceo/pg_financials.html',
        pg=pg,
        total_rent=total_rent,
        total_expenses=total_expenses,
        net_profit=net_profit,
        monthly_summaries=monthly_summaries
    )


# ---------- MANAGERS: hiring & status ----------

@ceo_bp.route('/managers', methods=['GET', 'POST'])
@ceo_login_required
def ceo_manage_managers():
    """
    CEO:
    - Create (hire) managers with login credentials
    - View all managers
    - Activate/deactivate managers
    """
    if request.method == 'POST':
        full_name = (request.form.get('full_name') or '').strip()
        email = (request.form.get('email') or '').strip()
        mobile = (request.form.get('mobile') or '').strip()
        password = request.form.get('password') or ''
        base_salary = request.form.get('base_salary', type=float)

        if not (full_name and email and mobile and password):
            flash('All fields except salary are required.', 'danger')
            return redirect(url_for('ceo.ceo_manage_managers'))

        if StaffUser.query.filter(
            or_(StaffUser.email == email, StaffUser.mobile == mobile)
        ).first():
            flash('Email or mobile already used by another staff.', 'danger')
            return redirect(url_for('ceo.ceo_manage_managers'))

        try:
            ceo_id = session.get('staff_id')

            manager = StaffUser(
                full_name=full_name,
                email=email,
                mobile=mobile,
                role='MANAGER',
                is_active=True,
                base_salary=base_salary
            )
            manager.set_password(password)

            db.session.add(manager)
            db.session.commit()

            log_staff_action(
                staff_id=ceo_id,
                staff_role='CEO',
                action='CREATE_MANAGER',
                target_type='STAFF',
                target_id=manager.id,
                details=f'Created manager {full_name} ({email})'
            )

            flash('Manager created successfully.', 'success')
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error creating manager: {e}", exc_info=True)
            flash('Error creating manager.', 'danger')

        return redirect(url_for('ceo.ceo_manage_managers'))

    managers = StaffUser.query.filter_by(role='MANAGER').order_by(StaffUser.created_at.desc()).all()
    return render_template('company/ceo/managers.html', managers=managers)


@ceo_bp.route('/managers/<int:manager_id>/toggle', methods=['POST'])
@ceo_login_required
def ceo_toggle_manager(manager_id):
    manager = StaffUser.query.get_or_404(manager_id)
    if manager.role != 'MANAGER':
        flash('Selected staff is not a manager.', 'danger')
        return redirect(url_for('ceo.ceo_manage_managers'))

    try:
        manager.is_active = not manager.is_active
        db.session.commit()

        ceo_id = session.get('staff_id')
        status = 'ACTIVATE' if manager.is_active else 'DEACTIVATE'
        log_staff_action(
            staff_id=ceo_id,
            staff_role='CEO',
            action=f'{status}_MANAGER',
            target_type='STAFF',
            target_id=manager.id,
            details=f'{status} manager {manager.full_name}'
        )

        flash(f'Manager {"activated" if manager.is_active else "deactivated"} successfully.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error toggling manager status: {e}", exc_info=True)
        flash('Error updating manager status.', 'danger')

    return redirect(url_for('ceo.ceo_manage_managers'))


# ---------- COMPANY FINANCIAL OVERVIEW ----------

@ceo_bp.route('/company-financials', methods=['GET', 'POST'])
@ceo_login_required
def ceo_company_financials():
    """
    CEO:
    - Add income/expense entries
    - See totals and net profit/loss
    """
    if request.method == 'POST':
        tx_type = (request.form.get('tx_type') or '').upper()
        category = (request.form.get('category') or '').strip()
        amount = request.form.get('amount', type=float)
        tx_date_str = request.form.get('tx_date') or ''
        description = request.form.get('description') or ''

        if tx_type not in ('INCOME', 'EXPENSE') or not category or not amount:
            flash('Type, category and amount are required.', 'danger')
            return redirect(url_for('ceo.ceo_company_financials'))

        try:
            if tx_date_str:
                tx_date = datetime.strptime(tx_date_str, '%Y-%m-%d').date()
            else:
                tx_date = date.today()

            ceo_id = session.get('staff_id')

            tx = CompanyTransaction(
                tx_type=tx_type,
                category=category,
                amount=amount,
                tx_date=tx_date,
                description=description,
                created_by_id=ceo_id
            )
            db.session.add(tx)
            db.session.commit()

            log_staff_action(
                staff_id=ceo_id,
                staff_role='CEO',
                action=f'ADD_{tx_type}_TX',
                target_type='COMPANY_TX',
                target_id=tx.id,
                details=f'{tx_type} {category} {amount}'
            )

            flash('Transaction added successfully.', 'success')
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error adding transaction: {e}", exc_info=True)
            flash('Error adding transaction.', 'danger')

        return redirect(url_for('ceo.ceo_company_financials'))

    txs = CompanyTransaction.query.order_by(
        CompanyTransaction.tx_date.desc(), CompanyTransaction.id.desc()
    ).all()

    total_income = db.session.query(func.sum(CompanyTransaction.amount)).filter(
        CompanyTransaction.tx_type == 'INCOME'
    ).scalar() or 0.0

    total_expense = db.session.query(func.sum(CompanyTransaction.amount)).filter(
        CompanyTransaction.tx_type == 'EXPENSE'
    ).scalar() or 0.0

    net = float(total_income) - float(total_expense)

    return render_template(
        'company/ceo/company_financials.html',
        transactions=txs,
        total_income=total_income,
        total_expense=total_expense,
        net=net
    )


# ---------- REQUESTS: approve/reject from managers & employees ----------

@ceo_bp.route('/requests', methods=['GET', 'POST'])
@ceo_login_required
def ceo_requests():
    """
    CEO view all requests from managers/employees.
    Approve or reject them.
    """
    if request.method == 'POST':
        req_id = request.form.get('request_id', type=int)
        action = request.form.get('action')  # APPROVE or REJECT

        req = StaffRequest.query.get_or_404(req_id)

        if req.status != 'PENDING':
            flash('Request already processed.', 'warning')
            return redirect(url_for('ceo.ceo_requests'))

        ceo_id = session.get('staff_id')

        try:
            # -----------------------------
            # APPROVE: EMPLOYEE HIRE
            # -----------------------------
            if action == 'APPROVE' and req.request_type == 'EMPLOYEE_HIRE':
                import json
                from models import StaffUser, EmployeeAssignment
                from werkzeug.security import generate_password_hash
                
                data = json.loads(req.payload)
                
                # Check if employee already exists
                existing = StaffUser.query.filter(
                    (StaffUser.email == data['email']) |
                    (StaffUser.mobile == data['mobile'])
                ).first()
                
                if existing:
                    flash('Employee already exists with this email/mobile.', 'danger')
                    return redirect(url_for('ceo.ceo_requests'))
                
                # Create employee
                employee = StaffUser(
                    full_name=data['full_name'],
                    email=data['email'],
                    mobile=data['mobile'],
                    role='EMPLOYEE',
                    is_active=True,
                    base_salary=data.get('base_salary'),
                    profile_image_path=data.get('profile_image'),
                    documents_json=json.dumps(data.get('documents', []))
                )
                employee.password_hash = generate_password_hash(data['password'])
                
                db.session.add(employee)
                db.session.flush()  # Get the employee ID
                
                # ✅ CRITICAL: Create the EmployeeAssignment record
                assignment = EmployeeAssignment(
                    manager_id=data['manager_id'],  # This comes from the request payload
                    employee_id=employee.id
                )
                db.session.add(assignment)
                
                # Update request status
                req.status = 'APPROVED'
                req.decided_at = datetime.utcnow()
                req.decided_by_id = ceo_id
                
                db.session.commit()
                
                log_staff_action(
                    staff_id=ceo_id,
                    staff_role='CEO',
                    action='APPROVE_EMPLOYEE_HIRE',
                    target_type='STAFF_USER',
                    target_id=employee.id,
                    details=f"Employee {employee.full_name} approved and assigned to manager {data['manager_id']}"
                )
                
                flash('Employee approved and created successfully.', 'success')

            # -----------------------------
            # REJECT (any request)
            # -----------------------------
            elif action == 'REJECT':
                req.status = 'REJECTED'
                req.decided_at = datetime.utcnow()
                req.decided_by_id = ceo_id

                db.session.commit()

                log_staff_action(
                    staff_id=ceo_id,
                    staff_role='CEO',
                    action='REJECT_REQUEST',
                    target_type='STAFF_REQUEST',
                    target_id=req.id,
                    details=f"Rejected {req.request_type}"
                )

                flash('Request rejected successfully.', 'success')

            else:
                flash('Invalid action.', 'danger')

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Request processing failed: {e}", exc_info=True)
            flash('Error processing request.', 'danger')

        return redirect(url_for('ceo.ceo_requests'))

    # -------- GET --------
    pending = StaffRequest.query.filter_by(status='PENDING').order_by(
        StaffRequest.created_at.desc()
    ).all()

    processed = StaffRequest.query.filter(
        StaffRequest.status.in_(['APPROVED', 'REJECTED'])
    ).order_by(StaffRequest.decided_at.desc()).all()

    return render_template(
        'company/ceo/requests.html',
        pending=pending,
        processed=processed
    )



# ---------- PLANNING: tasks for managers/employees ----------

@ceo_bp.route('/planning', methods=['GET', 'POST'])
@ceo_login_required
def ceo_planning():
    """
    CEO planning page:
    - Create tasks
    - Assign to managers/employees
    - See all tasks
    """
    ceo_id = session.get('staff_id')

    if request.method == 'POST':
        title = (request.form.get('title') or '').strip()
        description = request.form.get('description') or ''
        assignee_id = request.form.get('assignee_id', type=int)
        due_date_str = request.form.get('due_date') or ''

        if not title:
            flash('Title is required.', 'danger')
            return redirect(url_for('ceo.ceo_planning'))

        try:
            if due_date_str:
                due_date = datetime.strptime(due_date_str, '%Y-%m-%d').date()
            else:
                due_date = None

            task = PlanningTask(
                title=title,
                description=description,
                assignee_id=assignee_id if assignee_id else None,
                created_by_id=ceo_id,
                due_date=due_date,
                status='PENDING'
            )
            db.session.add(task)
            db.session.commit()

            log_staff_action(
                staff_id=ceo_id,
                staff_role='CEO',
                action='CREATE_TASK',
                target_type='PLANNING_TASK',
                target_id=task.id,
                details=f'Task: {title}'
            )

            flash('Task created successfully.', 'success')
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error creating planning task: {e}", exc_info=True)
            flash('Error creating task.', 'danger')

        return redirect(url_for('ceo.ceo_planning'))

    # GET
    tasks = PlanningTask.query.order_by(PlanningTask.created_at.desc()).all()
    assignees = StaffUser.query.filter(
        StaffUser.role.in_(('MANAGER', 'EMPLOYEE')),
        StaffUser.is_active == True
    ).order_by(StaffUser.role.asc(), StaffUser.full_name.asc()).all()

    return render_template(
        'company/ceo/planning.html',
        tasks=tasks,
        assignees=assignees
    )


@ceo_bp.route('/planning/<int:task_id>/update', methods=['POST'])
@ceo_login_required
def ceo_update_task(task_id):
    new_status = request.form.get('status')

    task = PlanningTask.query.get_or_404(task_id)
    if new_status not in ('PENDING', 'IN_PROGRESS', 'DONE', 'CANCELLED'):
        flash('Invalid status.', 'danger')
        return redirect(url_for('ceo.ceo_planning'))

    try:
        task.status = new_status
        task.updated_at = datetime.utcnow()
        db.session.commit()
        flash('Task updated.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating task: {e}", exc_info=True)
        flash('Error updating task.', 'danger')

    return redirect(url_for('ceo.ceo_planning'))


# ---------- MANAGER LOGS ----------

@ceo_bp.route('/manager-logs')
@ceo_login_required
def ceo_manager_logs():
    logs = StaffActivityLog.query.filter_by(staff_role='MANAGER').order_by(
        StaffActivityLog.created_at.desc()
    ).limit(200).all()

    return render_template('company/ceo/manager_logs.html', logs=logs)
