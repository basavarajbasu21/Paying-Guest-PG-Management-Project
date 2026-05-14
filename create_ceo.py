from app import app
from models import db, StaffUser

with app.app_context():
    # Check if CEO already exists by email OR mobile
    existing_ceo = StaffUser.query.filter(
        (StaffUser.email == "ceo@example.com") | (StaffUser.mobile == "9999999999")
    ).first()

    if existing_ceo:
        print(
            f"User already exists! ID: {existing_ceo.id}, Email: {existing_ceo.email}"
        )

        # Update existing user to CEO
        existing_ceo.full_name = "Main CEO"
        existing_ceo.role = "CEO"
        existing_ceo.is_active = True
        existing_ceo.set_password("PasswordCEO")

        db.session.commit()
        print(f"Updated existing user to CEO: {existing_ceo.email}")
    else:
        # Create new CEO
        ceo = StaffUser(
            full_name="CEO - Basavaraj",
            email="ceo@example.com",
            mobile="9999999999",
            role="CEO",
            is_active=True,
        )
        ceo.set_password("PasswordCEO")
        db.session.add(ceo)
        db.session.commit()
        print(f"CEO created successfully with ID: {ceo.id}")
