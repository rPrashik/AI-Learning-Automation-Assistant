"""Deterministic scoring for course enquiry follow-up."""

INTENT_POINTS = {
    "Just exploring": 5,
    "Interested in learning": 15,
    "Considering enrollment": 30,
    "Ready to enroll": 50,
}
TIMELINE_POINTS = {
    "Not decided": 0,
    "Within three months": 10,
    "Within one month": 20,
    "Within one week": 30,
}
PRIORITIES = ("High", "Medium", "Low")


def lead_priority(score: int) -> str:
    """Map a score to the published priority bands."""
    if type(score) is not int or not 0 <= score <= 100:
        raise ValueError("Lead score must be between 0 and 100.")
    if score >= 70:
        return "High"
    return "Medium" if score >= 40 else "Low"


def score_lead(intent: str, timeline: str, course_id: int | None) -> tuple[int, str]:
    """Score using only intent, timeline, and specific course selection."""
    if not isinstance(intent, str) or intent not in INTENT_POINTS:
        raise ValueError("Choose a listed enrollment intention.")
    if not isinstance(timeline, str) or timeline not in TIMELINE_POINTS:
        raise ValueError("Choose a listed learning timeline.")
    score = INTENT_POINTS[intent] + TIMELINE_POINTS[timeline] + (20 if course_id else 0)
    return score, lead_priority(score)
