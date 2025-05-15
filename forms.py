from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileAllowed
from wtforms import StringField, FloatField, SelectField, IntegerField, PasswordField, SubmitField, HiddenField, BooleanField
from wtforms.validators import DataRequired, Optional, Email, NumberRange

class PGForm(FlaskForm):
    owner_mobile = StringField('Owner Mobile', validators=[DataRequired()])
    owner_name = StringField('Owner Name', validators=[DataRequired()])
    pg_name = StringField('PG Name', validators=[DataRequired()])
    address = StringField('Address', validators=[DataRequired()])
    manager_mobile = StringField('Manager Mobile', validators=[DataRequired()])
    manager_name = StringField('Manager Name', validators=[DataRequired()])
    manager_email = StringField('Manager Email', validators=[DataRequired(), Email()])
    pg_for = SelectField('PG For', choices=[('Men', 'Men'), ('Women', 'Women'), ('Both', 'Both')], validators=[DataRequired()])
    accommodation_type = SelectField('Accommodation Type', choices=[('AC', 'AC'), ('Non-AC', 'Non-AC'), ('Both', 'Both')], validators=[DataRequired()])
    sharing_count = IntegerField('Number of Sharing Types', validators=[DataRequired(), NumberRange(min=1, max=10)])
    advance_amount = FloatField('Advance Amount', validators=[DataRequired()])
    security_amount = FloatField('Security Amount', validators=[DataRequired()])
    no_of_floors = IntegerField('Number of Floors', validators=[DataRequired(), NumberRange(min=1)])
    pg_images = FileField('PG Images', validators=[FileAllowed(['jpg', 'png', 'jpeg'])])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Update PG')

class RoomForm(FlaskForm):
    floor_no = SelectField('Floor Number', coerce=int)
    room_no = StringField('Room Number', validators=[DataRequired()])
    sharing_type = SelectField('Sharing Type', choices=[('1', '1-sharing'), ('2', '2-sharing'), ('3', '3-sharing'), ('4', '4-sharing')], validators=[DataRequired()])
    total_beds = IntegerField('Total Beds', validators=[DataRequired()])
    available_beds = IntegerField('Available Beds', validators=[DataRequired()])
    room_id = HiddenField()
    submit = SubmitField('Save')

class DeleteRoomForm(FlaskForm):
    room_id = HiddenField('Room ID', validators=[DataRequired()])
    submit = SubmitField('Delete Room')

class ResidentForm(FlaskForm):
    resident_id = HiddenField('Resident ID')
    floor_no = SelectField('Floor Number', choices=[], coerce=int, validators=[DataRequired()])
    room_id = SelectField('Room Number', choices=[], coerce=int, validators=[DataRequired()])
    bed_id = SelectField('Bed Number', choices=[], coerce=int, validators=[DataRequired()])
    name = StringField('Name', validators=[DataRequired()])
    contact_no = StringField('Contact Number', validators=[DataRequired()])
    email = StringField('Email', validators=[Optional(), Email()])
    dob = StringField('Date of Birth (YYYY-MM-DD)', validators=[Optional()])
    gender = SelectField('Gender', choices=[('Male', 'Male'), ('Female', 'Female'), ('Other', 'Other')], validators=[Optional()])
    photo = FileField('Passport Size Photo', validators=[FileAllowed(['jpg', 'png', 'jpeg'])])
    document_type = SelectField('Document Type', choices=[('Aadhar Card', 'Aadhar Card'), ('Voting Card', 'Voting Card'), ('Passport', 'Passport'), ('Other', 'Other')], validators=[DataRequired()])
    document = FileField('Document', validators=[FileAllowed(['jpg', 'png', 'jpeg', 'pdf'])])
    emergency_contact = StringField('Emergency Contact', validators=[Optional()])
    date_of_join = StringField('Date of Join (YYYY-MM-DD)', validators=[Optional()])
    stay_type = SelectField('Stay Type', choices=[('Temporary', 'Temporary'), ('Regular', 'Regular')], validators=[Optional()])
    accommodation_type = SelectField('Accommodation Type', choices=[('AC', 'AC'), ('Non-AC', 'Non-AC'), ('Both', 'Both')], validators=[Optional()])
    rent_amount = FloatField('Rent Amount', validators=[DataRequired()])
    advance_paid = FloatField('Advance Paid', validators=[Optional()])
    security_paid = FloatField('Security Paid', validators=[Optional()])
    notice_period_days = IntegerField('Notice Period Days', validators=[Optional()])
    next_rent_due_date = StringField('Next Rent Due Date (YYYY-MM-DD)', validators=[DataRequired()])
    is_rent_paid_this_month = BooleanField('Is Rent Paid This Month', validators=[Optional()])
    permanent_address = StringField('Permanent Address', validators=[Optional()])
    town_city = StringField('Town/City', validators=[Optional()])
    pincode = StringField('Pincode', validators=[Optional()])
    district = StringField('District', validators=[Optional()])
    state = StringField('State', validators=[Optional()])
    submit = SubmitField('Save Resident')

class LoginForm(FlaskForm):
    owner_mobile = StringField('Owner Mobile', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')

class ForgotPasswordForm(FlaskForm):
    owner_mobile = StringField('Owner Mobile', validators=[DataRequired()])
    submit = SubmitField('Send Recovery Email')