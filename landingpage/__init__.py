# landingpage/__init__.py
from flask import Blueprint

bp = Blueprint(
    "landingpage",
    __name__,
    template_folder="../templates/landingpage",
    static_folder="../static/landingpage",
    static_url_path="/static/landingpage",
)

from . import routes
