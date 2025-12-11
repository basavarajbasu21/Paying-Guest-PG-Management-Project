# company_side/auth.py
from functools import wraps
from flask import session, redirect, url_for, flash

def require_role(role):
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if session.get('staff_role') != role:
                flash('Please login with correct role to access this page.', 'warning')
                return redirect(url_for(f'{role.lower()}.login' if role else 'index'))
            return f(*args, **kwargs)
        return wrapped
    return decorator

def login_staff(session, staff):
    session['staff_id'] = staff.id
    session['staff_role'] = staff.role
