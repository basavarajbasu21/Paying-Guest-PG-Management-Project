# --- Helpdesk FAQ data & bot matcher ---

HELPDESK_FAQ = [
    {
        "id": 1,
        "category": "Getting Started",
        "question": "How do I register a new PG in this system?",
        "answer": (
            "Go to the registration page, fill PG owner details, PG address, number of floors, "
            "sharing prices, upload documents and photos, then click 'Save PG' to go to Step 5. "
            "Add rooms and finalize to complete registration."
        ),
        "keywords": ["register", "new pg", "sign up", "create pg", "registration"]
    },
    {
        "id": 2,
        "category": "Rooms & Beds",
        "question": "How do I add or edit rooms and beds?",
        "answer": (
            "After logging in, go to 'Manage Rooms'. Choose the floor, add room number, "
            "select sharing type, and the system will enforce correct number of beds. "
            "You can also update rooms, and extra beds will be added automatically."
        ),
        "keywords": ["room", "rooms", "bed", "beds", "add room", "edit room", "sharing type"]
    },
    {
        "id": 3,
        "category": "Residents",
        "question": "How do I add a new resident to a bed?",
        "answer": (
            "Open 'Residents' page, click 'Add Resident', choose floor, room, and free bed. "
            "Fill resident details, rent amount, and next rent due date, then save. "
            "The system will mark that bed as occupied."
        ),
        "keywords": ["resident", "add resident", "bed assign", "assign bed", "tenant"]
    },
    {
        "id": 4,
        "category": "Payments & Invoices",
        "question": "How do I record rent payments and generate invoices?",
        "answer": (
            "Use the 'Payments' or 'Residents' section to record a rent payment for a resident. "
            "The dashboard updates revenue and pending amounts. "
            "You can generate monthly or full invoices as PDF from the resident detail page."
        ),
        "keywords": ["payment", "rent", "invoice", "pdf", "bill", "receipt"]
    },
    {
        "id": 5,
        "category": "Finance & Reports",
        "question": "What financial reports are available in this PG system?",
        "answer": (
            "The dashboard shows total rent collected, expenses, and profit. "
            "You can filter by month, year, or all time. "
            "It also shows monthly payment trends and total pending rent from residents."
        ),
        "keywords": ["report", "financial", "profit", "expenses", "revenue", "summary"]
    },
    {
        "id": 6,
        "category": "Meal Menu",
        "question": "How does the meal menu feature work?",
        "answer": (
            "You can configure regular weekly menus (by weekday) and special menus for specific dates. "
            "The system automatically expands the regular menus for the next days and combines them with special menus "
            "to show upcoming meals to residents."
        ),
        "keywords": ["meal", "menu", "food", "breakfast", "lunch", "dinner", "sweets"]
    },
    {
        "id": 7,
        "category": "Notifications",
        "question": "Does the system support SMS or WhatsApp notifications?",
        "answer": (
            "Yes. The system integrates with Twilio and WhatsApp Cloud API. "
            "You can use it to send payment reminders, announcements, or alerts to residents' mobile numbers."
        ),
        "keywords": ["sms", "whatsapp", "notification", "reminder", "twilio"]
    },
    {
        "id": 8,
        "category": "Security & Login",
        "question": "How do I reset my password if I forget it?",
        "answer": (
            "Click 'Forgot Password' on the login page, enter your registered mobile number, "
            "and the system will send a password reset link to your manager email. "
            "Use that link to set a new password."
        ),
        "keywords": ["password", "reset", "forgot", "login", "email"]
    },
    {
        "id": 9,
        "category": "Helpdesk & Complaints",
        "question": "How can residents raise complaints or service requests?",
        "answer": (
            "Residents can contact the PG manager directly, and you can record complaints inside the system. "
            "From this Helpdesk page, you can also capture common issues and maintain Q&A for quick answers."
        ),
        "keywords": ["complaint", "service request", "issue", "helpdesk", "support"]
    },
    {
        "id": 10,
        "category": "General",
        "question": "What is included in this PG Management project?",
        "answer": (
            "The project includes PG registration, room and bed management, resident onboarding, rent & payment tracking, "
            "invoice generation, financial reports, meal menu planning, announcements, notifications, complaint handling, "
            "and this Service Helpdesk with a smart FAQ bot."
        ),
        "keywords": ["project", "features", "modules", "what included", "overview"]
    },
]


def match_helpdesk_answer(user_question: str):
    """
    Simple FAQ matcher: finds the best FAQ based on keyword matches.
    Returns (best_faq, suggestions_list)
    """
    if not user_question:
        return None, []

    text = user_question.lower()
    scored = []

    for faq in HELPDESK_FAQ:
        score = 0
        for kw in faq["keywords"]:
            if kw in text:
                score += len(kw)  # longer match -> slightly higher score
        if score > 0:
            scored.append((score, faq))

    if not scored:
        return None, []

    scored.sort(key=lambda x: x[0], reverse=True)
    best_faq = scored[0][1]
    suggestions = [faq["question"] for _, faq in scored[:3]]

    return best_faq, suggestions
