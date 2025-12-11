# run inside your project's virtualenv
from app import app
from models import db, StaffUser

with app.app_context():
    # find the employee (list all employees)
    for e in StaffUser.query.filter_by(role='EMPLOYEE').all():
        print(e.id, e.full_name, e.email, e.mobile, e.is_active)

    # OR create a new employee
    emp = StaffUser(
        full_name='Test Employee',
        email='employee@example.com',
        mobile='7777777777',
        role='EMPLOYEE',
        is_active=True
    )
    emp.set_password('Employee')   # hashes the password securely
    db.session.add(emp)
    db.session.commit()
    print('Created employee id:', emp.id)
