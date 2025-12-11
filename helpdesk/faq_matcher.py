from .faq_data import HELPDESK_FAQ

def match_helpdesk_answer(user_question: str):
    if not user_question:
        return None, []

    text = user_question.lower()
    scored = []

    for faq in HELPDESK_FAQ:
        score = 0
        for kw in faq["keywords"]:
            if kw in text:
                score += len(kw)
        if score > 0:
            scored.append((score, faq))

    if not scored:
        return None, []

    scored.sort(key=lambda x: x[0], reverse=True)
    best_faq = scored[0][1]
    suggestions = [faq["question"] for _, faq in scored[:3]]

    return best_faq, suggestions
