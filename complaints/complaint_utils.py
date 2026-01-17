import os
from datetime import datetime
from werkzeug.utils import secure_filename
from models import OwnerComplaint
from flask import current_app as app


def save_complaint_file(file, pg):
    """
    Save complaint-related files under:
    static/uploads/<pg_name>/complaints/
    Returns relative path from /static
    """
    try:
        if not file or not getattr(file, 'filename', ''):
            return None

        base_folder = os.path.join(
            app.root_path,
            'static',
            'uploads',
            secure_filename(pg.pg_name.replace(" ", "_")),
            'complaints'
        )
        os.makedirs(base_folder, exist_ok=True)

        filename = datetime.now().strftime("%Y%m%d_%H%M%S_") + secure_filename(file.filename)
        file_path = os.path.join(base_folder, filename)
        file.save(file_path)

        return os.path.relpath(file_path, start=os.path.join(app.root_path, 'static')).replace("\\", "/")
    except Exception as e:
        app.logger.error(f"Complaint file save error: {str(e)}")
        return None


def generate_owner_complaint_tracking_id(pg_id):
    """
    CMP-<PGID>-<YYYYMM>-<0001>
    """
    prefix = f"CMP-{pg_id}-{datetime.now().strftime('%Y%m')}"

    last = OwnerComplaint.query.filter(
        OwnerComplaint.tracking_id.like(f"{prefix}-%")
    ).order_by(OwnerComplaint.id.desc()).first()

    seq = 1
    if last:
        try:
            last_seq = int(last.tracking_id.split('-')[-1])
            seq = last_seq + 1
        except:
            pass

    return f"{prefix}-{seq:04d}"

# complaint_utils.py

WORKSTATE_STATUS_MAP = {
    "ASSIGNED": "Accepted",
    "IN_PROGRESS": "In-Progress",
    "RESOLVED": "Resolved",
    "REJECTED": "Closed"
}

def is_chat_enabled(complaint):
    """
    Chat enabled logic:
    - For employee tickets → uses work_state
    - For owner complaints → uses status
    """

    # OwnerComplaint flow (PG Owner)
    if hasattr(complaint, "status"):
        return complaint.status in ("In-Progress", "Accepted")

    # Employee Ticket flow
    return getattr(complaint, "work_state", None) in ("ASSIGNED", "IN_PROGRESS")

