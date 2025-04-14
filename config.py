import os

class Config:
    SQLALCHEMY_DATABASE_URI = 'mssql+pyodbc://@DESKTOP-KFNLGD1/PG_MANAGEMENT?driver=ODBC+Driver+17+for+SQL+Server&trusted_connection=yes'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SECRET_KEY = '070c093b2db7eb0ce2a68d899ac90facfd0891a83ec685301a838157da713287'  # Replace with a secure key
    UPLOAD_FOLDER = 'static/uploads'
    ALLOWED_EXTENSIONS = {'jpg', 'png', 'jpeg', 'pdf'}
    MAIL_SERVER = 'smtp.gmail.com'  # Example for Gmail
    MAIL_PORT = 587
    MAIL_USE_TLS = True
    MAIL_USERNAME = 'basavarajmagadum548@gmail.com'  # Replace with your email
    MAIL_PASSWORD = 'pkzk alju mppn ywbm'  # Replace with your email password or app-specific password





# your-secret-key-here    
# import secrets
# print(secrets.token_hex(32))