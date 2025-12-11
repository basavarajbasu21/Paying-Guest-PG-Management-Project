from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileAllowed
from wtforms import StringField, FloatField, SelectField, IntegerField, PasswordField, SubmitField, HiddenField, BooleanField, DateField, URLField, MultipleFileField
from wtforms.validators import DataRequired, Optional, Email, NumberRange, Length, EqualTo

class PGForm(FlaskForm):
    owner_mobile = StringField('Owner Mobile', validators=[DataRequired()])
    owner_name = StringField('Owner Name', validators=[DataRequired()])
    pg_name = StringField('PG Name', validators=[DataRequired()])

    address = StringField('PG Address', validators=[DataRequired()])
    town_city = StringField('Town/City', validators=[DataRequired()])
    pincode = StringField('Pincode', validators=[DataRequired()])
    district = StringField('District', validators=[DataRequired()])
    state = StringField('State', validators=[DataRequired()])
    google_map_link = URLField('Google Map Link', validators=[Optional(), Length(max=255)])

    manager_mobile = StringField('Manager Mobile', validators=[DataRequired()])
    manager_name = StringField('Manager Name', validators=[DataRequired()])
    manager_email = StringField('Manager Email', validators=[DataRequired(), Email()])

    pg_for = SelectField('PG For', choices=[('Men', 'Men'), ('Women', 'Women'), ('Both', 'Both')], validators=[DataRequired()])
    accommodation_type = SelectField('Accommodation Type', choices=[('AC', 'AC'), ('Non-AC', 'Non-AC'), ('Both', 'Both')], validators=[DataRequired()])
    sharing_count = IntegerField('Number of Sharing Types', validators=[DataRequired(), NumberRange(min=1, max=10)])
    advance_amount = FloatField('Advance Amount', validators=[DataRequired()])
    security_amount = FloatField('Security Amount', validators=[DataRequired()])
    no_of_floors = IntegerField('Number of Floors', validators=[DataRequired(), NumberRange(min=1)])

    document_type = SelectField('Document Type',
        choices=[('', 'Select Document'), ('aadhar', 'Aadhaar Card'), ('pan', 'PAN Card'),
                 ('passport', 'Passport'), ('other', 'Other')],
        validators=[Optional()])

    owner_aadhar = FileField('Owner Aadhaar Card', validators=[Optional(), FileAllowed(['jpg', 'png', 'jpeg', 'pdf'])])
    owner_pan = FileField('Owner PAN Card', validators=[Optional(), FileAllowed(['jpg', 'png', 'jpeg', 'pdf'])])
    owner_passport = FileField('Owner Passport', validators=[Optional(), FileAllowed(['jpg', 'png', 'jpeg', 'pdf'])])
    owner_other_doc = FileField('Other Document', validators=[Optional(), FileAllowed(['jpg', 'png', 'jpeg', 'pdf'])])


    pg_logo = FileField('PG Logo', validators=[Optional(), FileAllowed(['jpg', 'png', 'jpeg'])])
    pg_banner = FileField('PG Banner', validators=[Optional(), FileAllowed(['jpg', 'png', 'jpeg'])])
    pg_images = MultipleFileField('PG Images', validators=[Optional(), FileAllowed(['jpg', 'png', 'jpeg'])])

    is_active = BooleanField('Active PG?')
    password = PasswordField('Password', validators=[Optional(), Length(min=6)])
    submit = SubmitField('Register PG')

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
    name = StringField('Name', validators=[DataRequired(), Length(max=100)])
    contact_no = StringField('Contact Number', validators=[DataRequired(), Length(max=15)])
    email = StringField('Email', validators=[Optional(), Email(), Length(max=120)])
    dob = DateField('Date of Birth', validators=[Optional()], format='%Y-%m-%d')
    gender = SelectField('Gender', choices=[('', 'Select Gender'), ('Male', 'Male'), ('Female', 'Female'), ('Other', 'Other')], validators=[Optional()])
    emergency_contact = StringField('Emergency Contact', validators=[Optional(), Length(max=15)])
    document_type = SelectField('Document Type', choices=[('', 'Select Document'), ('Aadhar', 'Aadhar'), ('Passport', 'Passport'), ('Driving License', 'Driving License')], validators=[Optional()])
    photo = FileField('Photo', validators=[Optional()])
    document = FileField('Document', validators=[Optional()])
    floor_no = SelectField('Floor Number', coerce=int, validators=[DataRequired()])
    room_id = SelectField('Room', coerce=int, validators=[DataRequired()])
    bed_id = SelectField('Bed', coerce=int, validators=[DataRequired()])
    date_of_join = DateField('Date of Join', validators=[Optional()], format='%Y-%m-%d')
    leaving_date = DateField('Leaving Date', validators=[Optional()], format='%Y-%m-%d')  # Add this line
    stay_type = SelectField('Stay Type', choices=[('', 'Select Stay Type'), ('Permanent', 'Permanent'), ('Temporary', 'Temporary')], validators=[Optional()])
    accommodation_type = SelectField('Accommodation Type', choices=[('', 'Select Accommodation Type'), ('Single', 'Single'), ('Shared', 'Shared')], validators=[Optional()])
    rent_amount = FloatField('Rent Amount', validators=[DataRequired(), NumberRange(min=0)])
    advance_paid = FloatField('Advance Paid', validators=[Optional(), NumberRange(min=0)])
    security_paid = FloatField('Security Paid', validators=[Optional(), NumberRange(min=0)])
    notice_period_days = IntegerField('Notice Period (Days)', validators=[Optional(), NumberRange(min=0)])
    next_rent_due_date = DateField('Next Rent Due Date', validators=[DataRequired()], format='%Y-%m-%d')
    is_rent_paid_this_month = BooleanField('Rent Paid This Month', validators=[Optional()])
    permanent_address = StringField('Permanent Address', validators=[Optional(), Length(max=255)])
    town_city = StringField('Town/City', validators=[Optional(), Length(max=100)])
    pincode = StringField('Pincode', validators=[Optional(), Length(max=10)])
    district = StringField('District', validators=[Optional(), Length(max=100)])
    state = StringField('State', validators=[Optional(), Length(max=100)])

class LoginForm(FlaskForm):
    owner_mobile = StringField('Owner Mobile', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')

class ForgotPasswordForm(FlaskForm):
    owner_mobile = StringField('Owner Mobile', validators=[DataRequired()])
    submit = SubmitField('Send Recovery Email')
    
class ResetPasswordForm(FlaskForm):
    new_password = PasswordField('New Password', validators=[DataRequired(), Length(min=6)])
    confirm_password = PasswordField('Confirm Password', validators=[DataRequired(), EqualTo('new_password')])
    submit = SubmitField('Reset Password')
    
class MenuForm(FlaskForm):
    menu_type = SelectField('Menu Type', choices=[
        ('', 'Select Menu Type'),
        ('regular', 'Regular Day'),
        ('upcoming', 'Upcoming Day'),
        ('special', 'Special Occasion')
    ], validators=[DataRequired()])
    day = SelectField('Day', choices=[
        ('', 'Select Day'),
        ('Monday', 'Monday'),
        ('Tuesday', 'Tuesday'),
        ('Wednesday', 'Wednesday'),
        ('Thursday', 'Thursday'),
        ('Friday', 'Friday'),
        ('Saturday', 'Saturday'),
        ('Sunday', 'Sunday')
    ], validators=[Optional()])
    specific_date = DateField('Specific Date', format='%Y-%m-%d', validators=[Optional()])
    occasion = StringField('Occasion', validators=[Optional()])
    meal_type = SelectField('Meal Type', choices=[
        ('', 'Select Meal Type'),
        ('Veg', 'Vegetarian'),
        ('Non-Veg', 'Non-Vegetarian')
    ], validators=[DataRequired()])
    breakfast = StringField('Breakfast', validators=[DataRequired()])
    lunch = StringField('Lunch', validators=[DataRequired()])
    dinner = StringField('Dinner', validators=[DataRequired()])
    sweets = StringField('Sweets', validators=[Optional()])
    submit = SubmitField('Save Menu')
    
#------------- CEO Forms for Company Side --------------

class CEOLoginForm(FlaskForm):
    login_id = StringField('Email / Mobile', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')