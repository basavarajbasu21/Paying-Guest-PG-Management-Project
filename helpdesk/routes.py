from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash
from models import (
    db, PGList, OwnerComplaint, OwnerComplaintMessage,
    OwnerComplaintAttachment, TicketChat
)
from .faq_data import HELPDESK_FAQ
from .faq_matcher import match_helpdesk_answer
from extensions import csrf
from complaints.complaint_utils import (
    save_complaint_file,
    generate_owner_complaint_tracking_id
)
from flask import current_app as app
from datetime import datetime
from complaints.complaint_utils import is_chat_enabled


# ✅ CORRECT BLUEPRINT (Do NOT change this)
helpdesk_bp = Blueprint('helpdesk', __name__, url_prefix='/pg')


# -------------------- FAQ PAGE --------------------
@helpdesk_bp.route('/helpdesk', methods=['GET'])
def helpdesk_page():
    owner_mobile = session.get('owner_mobile')
    return render_template('helpdesk.html', faqs=HELPDESK_FAQ, owner_mobile=owner_mobile)


# -------------------- FAQ API --------------------
@csrf.exempt
@helpdesk_bp.route('/api/helpdesk/ask', methods=['POST'])
def helpdesk_ask():
    data = request.get_json() or {}
    question = (data.get('question') or "").strip()

    if not question:
        return jsonify({"success": False, "message": "Please type a question."}), 400

    best_faq, suggestions = match_helpdesk_answer(question)

    if not best_faq:
        return jsonify({
            "success": True,
            "answer": "No exact match found. Try checking the FAQ list.",
            "matched_question": None,
            "suggestions": suggestions
        })

    return jsonify({
        "success": True,
        "answer": best_faq["answer"],
        "matched_question": best_faq["question"],
        "category": best_faq["category"],
        "suggestions": suggestions
    })


# -------------------- OWNER COMPLAINT PORTAL --------------------
@helpdesk_bp.route('/<owner_mobile>/complaints', methods=['GET', 'POST'])
def owner_complaints(owner_mobile):

    # Auth check
    if 'owner_mobile' not in session:
        return redirect(url_for('login'))

    if session['owner_mobile'] != owner_mobile:
        flash("Unauthorized access.", "danger")
        return redirect(url_for('index'))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for('index'))

    complaints = OwnerComplaint.query.filter_by(pg_id=pg.pg_id).all()

    # ---------------- POST: Create new complaint ----------------
    if request.method == 'POST':
        try:
            category = request.form.get('category')
            subcategory = request.form.get('subcategory')
            subject = request.form.get('subject')
            description = request.form.get('description')

            if not (category and subcategory and subject and description):
                flash("All fields are required.", "danger")
                return redirect(url_for('helpdesk.owner_complaints', owner_mobile=owner_mobile))

            tracking_id = generate_owner_complaint_tracking_id(pg.pg_id)

            complaint = OwnerComplaint(
                pg_id=pg.pg_id,
                owner_mobile=owner_mobile,
                tracking_id=tracking_id,
                category=category,
                subcategory=subcategory,
                subject=subject,
                description=description,
                status='Created',
                last_actor='owner',
                last_message_snippet=description[:180]
            )

            db.session.add(complaint)
            db.session.flush()

            # Attachments
            files = request.files.getlist('attachments')
            for f in files:
                rel_path = save_complaint_file(f, pg)
                if rel_path:
                    att = OwnerComplaintAttachment(
                        complaint_id=complaint.id,
                        file_path=rel_path,
                        original_name=f.filename,
                        uploaded_by='owner'
                    )
                    db.session.add(att)

            # First message log
            first_msg = OwnerComplaintMessage(
                complaint_id=complaint.id,
                sender_type='owner',
                message=description
            )
            db.session.add(first_msg)

            db.session.commit()
            flash(f"Complaint raised successfully. ID: {tracking_id}", "success")
            return redirect(url_for('helpdesk.owner_complaints', owner_mobile=owner_mobile))

        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Error creating complaint: {str(e)}", exc_info=True)
            flash("Error raising complaint.", "danger")
            return redirect(url_for('helpdesk.owner_complaints', owner_mobile=owner_mobile))

    # ---------------- GET: Show complaints page -----------------
    status_filter = request.args.get('status', 'all')

    complaints_query = OwnerComplaint.query.filter_by(
        pg_id=pg.pg_id,
        owner_mobile=owner_mobile
    ).order_by(OwnerComplaint.created_at.desc())

    if status_filter != 'all':
        complaints_query = complaints_query.filter_by(status=status_filter)

    complaints = complaints_query.all()

    selected_id = request.args.get('selected_id', type=int)
    selected_complaint = None
    messages = []

    # In the owner side routes.py, update the messages section:

    if selected_id:
        selected_complaint = OwnerComplaint.query.filter_by(
            id=selected_id,
            pg_id=pg.pg_id,
            owner_mobile=owner_mobile
        ).first()

        if selected_complaint:
            # Get owner messages
            owner_messages = OwnerComplaintMessage.query.filter_by(
                complaint_id=selected_complaint.id
            ).order_by(OwnerComplaintMessage.created_at.asc()).all()
            
            # Get ticket chats (employee messages)
            ticket_chats = TicketChat.query.filter_by(
                complaint_id=selected_complaint.id
            ).order_by(TicketChat.created_at.asc()).all()
            
            # Combine messages for display
            all_messages = []
            
            # Add owner messages
            for msg in owner_messages:
                all_messages.append({
                    'id': msg.id,
                    'sender_type': 'owner',
                    'sender_role': 'OWNER',
                    'message': msg.message,
                    'attachment_path': msg.attachment_path,
                    'attachment_name': msg.attachment_name,
                    'created_at': msg.created_at,
                    'is_owner': True
                })
            
            # Add employee messages
            for chat in ticket_chats:
                all_messages.append({
                    'id': chat.id,
                    'sender_type': 'employee' if chat.sender_role == 'EMPLOYEE' else chat.sender_role.lower(),
                    'sender_role': chat.sender_role,
                    'message': chat.message,
                    'attachment_path': chat.attachment_path,   
                    'attachment_name': chat.attachment_name,   
                    'created_at': chat.created_at,
                    'is_owner': False
                })
            
            # Sort by creation time
            all_messages.sort(key=lambda x: x['created_at'])
            messages = all_messages

    return render_template(
        'owner_complaints.html',
        owner_mobile=owner_mobile,
        pg=pg,
        complaints=complaints,
        status_filter=status_filter,
        selected_complaint=selected_complaint,
        messages=messages,
        is_chat_enabled=is_chat_enabled
    )


# -------------------- ADD REPLY --------------------
@helpdesk_bp.route('/<owner_mobile>/complaints/<int:complaint_id>/reply', methods=['POST'])
def owner_complaint_reply(owner_mobile, complaint_id):

    if 'owner_mobile' not in session:
        return redirect(url_for('login'))

    if session['owner_mobile'] != owner_mobile:
        flash("Unauthorized access.", "danger")
        return redirect(url_for('index'))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for('index'))

    complaint = OwnerComplaint.query.filter_by(
        id=complaint_id,
        pg_id=pg.pg_id,
        owner_mobile=owner_mobile
    ).first()

    if not complaint:
        flash("Complaint not found.", "danger")
        return redirect(url_for('helpdesk.owner_complaints', owner_mobile=owner_mobile))
    
    if not is_chat_enabled(complaint):
        flash("Conversation is locked for this ticket.", "warning")
        return redirect(
            url_for(
                'helpdesk.owner_complaints',
                owner_mobile=owner_mobile,
                selected_id=complaint_id
            )
        )

    message_text = request.form.get('message')

    message_text = request.form.get('message')
    if not message_text:
        flash("Message cannot be empty.", "warning")
        return redirect(url_for('helpdesk.owner_complaints', owner_mobile=owner_mobile, selected_id=complaint_id))

    try:
        attachment_file = request.files.get('message_attachment')
        attachment_path = None
        attachment_name = None

        if attachment_file and attachment_file.filename:
            attachment_path = save_complaint_file(attachment_file, pg)
            attachment_name = attachment_file.filename

        msg = OwnerComplaintMessage(
            complaint_id=complaint.id,
            sender_type='owner',
            message=message_text,
            attachment_path=attachment_path,
            attachment_name=attachment_name
        )
        db.session.add(msg)

        # Update complaint
        complaint.last_actor = 'owner'
        complaint.last_message_snippet = message_text[:180]

        if complaint.work_state not in ['ASSIGNED', 'IN_PROGRESS']:
            complaint.work_state = 'IN_PROGRESS'

        complaint.status = 'In-Progress'

        db.session.commit()
        flash("Reply added.", "success")

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Reply error: {str(e)}", exc_info=True)
        flash("Error adding reply.", "danger")

    return redirect(url_for('helpdesk.owner_complaints', owner_mobile=owner_mobile, selected_id=complaint_id))


# -------------------- CLOSE COMPLAINT --------------------
@helpdesk_bp.route('/<owner_mobile>/complaints/<int:complaint_id>/close', methods=['POST'])
def owner_close_complaint(owner_mobile, complaint_id):

    if 'owner_mobile' not in session:
        return redirect(url_for('login'))

    if session['owner_mobile'] != owner_mobile:
        flash("Unauthorized access.", "danger")
        return redirect(url_for('index'))

    pg = PGList.query.filter_by(owner_mobile=owner_mobile).first()
    if not pg:
        flash("PG not found.", "danger")
        return redirect(url_for('index'))

    complaint = OwnerComplaint.query.filter_by(
        id=complaint_id,
        pg_id=pg.pg_id,
        owner_mobile=owner_mobile
    ).first()

    if not complaint:
        flash("Complaint not found.", "danger")
        return redirect(url_for('helpdesk.owner_complaints', owner_mobile=owner_mobile))

    try:
        close_comment = request.form.get('close_comment', '').strip()

        if close_comment:
            msg = OwnerComplaintMessage(
                complaint_id=complaint.id,
                sender_type='owner',
                message=f"[Owner closed complaint] {close_comment}"
            )
            db.session.add(msg)

        complaint.status = 'Closed'
        complaint.closed_by_owner = True
        complaint.closed_at = datetime.utcnow()
        complaint.last_actor = 'owner'

        if close_comment:
            complaint.last_message_snippet = close_comment[:180]

        db.session.commit()
        flash("Complaint closed successfully.", "success")

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Close complaint error: {str(e)}", exc_info=True)
        flash("Error closing complaint.", "danger")

    return redirect(url_for('helpdesk.owner_complaints', owner_mobile=owner_mobile))
