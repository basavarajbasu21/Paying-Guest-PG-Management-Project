from flask_wtf import CSRFProtect

csrf = CSRFProtect()

def create_app():
    app = Flask(__name__)

    app.config['SECRET_KEY'] = 'your-strong-secret-key'
    app.config['WTF_CSRF_ENABLED'] = True

    csrf.init_app(app)

    return app
