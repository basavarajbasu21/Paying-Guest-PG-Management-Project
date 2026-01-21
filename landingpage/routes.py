from flask import Blueprint, render_template

landingpage_bp = Blueprint("landingpage", __name__, url_prefix="/landingpage")


@landingpage_bp.route("/", methods=["GET"])
def landingpage():
    return render_template("landingpage/landingpage.html")
