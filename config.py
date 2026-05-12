import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    SQLALCHEMY_DATABASE_URI = "mssql+pyodbc://@DESKTOP-KFNLGD1/PG_MANAGEMENT?driver=ODBC+Driver+17+for+SQL+Server&trusted_connection=yes"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SECRET_KEY = "070c093b2db7eb0ce2a68d899ac90facfd0891a83ec685301a838157da713287"
    UPLOAD_FOLDER = "static/uploads"
    ALLOWED_EXTENSIONS = {"jpg", "png", "jpeg", "pdf"}

    # Email Configuration - Make sure these are correct
    MAIL_SERVER = "smtp.gmail.com"
    MAIL_PORT = 587
    MAIL_USE_TLS = True
    MAIL_USE_SSL = False  # Important: Set to False when using TLS
    MAIL_USERNAME = "basavarajmagadum548@gmail.com"
    MAIL_PASSWORD = "pkzk alju mppn ywbm"  # This is an App Password
    MAIL_DEFAULT_SENDER = "basavarajmagadum548@gmail.com"
    MAIL_MAX_EMAILS = None
    MAIL_ASCII_ATTACHMENTS = False

    # TWILIO
    TWILIO_SID = os.getenv("TWILIO_SID")
    TWILIO_AUTH = os.getenv("TWILIO_AUTH")
    TWILIO_SMS_NUMBER = os.getenv("TWILIO_SMS_NUMBER")

    # WHATSAPP
    WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN")
    WHATSAPP_PHONE_ID = os.getenv("WHATSAPP_PHONE_ID")
