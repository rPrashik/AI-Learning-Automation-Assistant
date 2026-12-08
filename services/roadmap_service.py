"""Build and validate a structured Gemini learning roadmap."""

from __future__ import annotations

import json

from prompts.roadmap_prompt import ROADMAP_PROMPT
from services.course_service import list_courses, relevant_courses
from utils.validators import EXPERIENCE_LEVELS, lead_text

TEXT_FIELDS = ("assessment", "required_skills", "skill_gaps", "expected_outcomes")
MILESTONE_FIELDS = ("title", "exercise", "project", "outcome")
ROADMAP_SCHEMA = {
    "title": "LearningRoadmap",
    "type": "object",
    "properties": {
        **{key: {"type": "string"} for key in TEXT_FIELDS},
        "milestones": {
            "type": "array", "minItems": 2, "maxItems": 6,
            "items": {
                "type": "object",
                "properties": {
                    **{key: {"type": "string"} for key in MILESTONE_FIELDS},
                    "start_week": {"type": "integer"}, "end_week": {"type": "integer"},
                    "course_ids": {"type": "array", "maxItems": 2,
                                   "items": {"type": "integer"}},
                },
                "required": [*MILESTONE_FIELDS, "start_week", "end_week", "course_ids"],
            },
        },
    },
    "required": [*TEXT_FIELDS, "milestones"],
}


def invoke_model(*args, **kwargs):
    """Load the Gemini client only when a roadmap is requested."""
    from services.llm_service import invoke_model as invoke

    return invoke(*args, **kwargs)


def validate_roadmap(value: object, courses: list[dict], weeks: int) -> dict:
    """Validate milestone ranges and resolve course IDs to catalogue records."""
    def fields(item: dict, names: tuple[str, ...]) -> dict:
        return {name: lead_text(item.get(name), name, 600, 1) for name in names}

    try:
        if not isinstance(value, dict):
            raise ValueError
        result = fields(value, TEXT_FIELDS)
        raw = value.get("milestones")
        if not isinstance(raw, list) or not 2 <= len(raw) <= 6:
            raise ValueError
        by_id = {course["id"]: course for course in courses}
        next_week = 1
        milestones = []
        for item in raw:
            start, end = item["start_week"], item["end_week"]
            ids = item["course_ids"]
            if (
                type(start) is not int or type(end) is not int
                or start != next_week or not start <= end <= weeks
                or not isinstance(ids, list) or len(ids) > 2
                or any(type(key) is not int or key not in by_id for key in ids)
            ):
                raise ValueError
            milestones.append({
                **fields(item, MILESTONE_FIELDS),
                "start_week": start, "end_week": end,
                "courses": [by_id[key] for key in dict.fromkeys(ids)],
            })
            next_week = end + 1
        if next_week != weeks + 1:
            raise ValueError
        result["milestones"] = milestones
        return result
    except (AttributeError, KeyError, TypeError, ValueError):
        from services.llm_service import ChatError

        raise ChatError("The roadmap response could not be validated. Try generating it again.") from None


def generate_roadmap(
    *, background: str, target_role: str, skills: str, experience: str,
    hours_per_week: int, weeks: int, interests: str, budget: int | None,
) -> dict:
    """Validate a learning profile and request a bounded study plan."""
    from langchain_core.messages import HumanMessage, SystemMessage

    profile = {
        "background": lead_text(background, "Background", 350, 1),
        "target_role": lead_text(target_role, "Target role", 120, 1),
        "existing_skills": lead_text(skills, "Existing skills", 350),
        "interests": lead_text(interests, "Interests", 250),
        "experience": experience, "hours_per_week": hours_per_week, "weeks": weeks,
        "budget_per_course_inr": budget,
    }
    if experience not in EXPERIENCE_LEVELS or (
        type(hours_per_week) is not int or not 1 <= hours_per_week <= 40
    ) or (type(weeks) is not int or not 2 <= weeks <= 52):
        raise ValueError("Choose a valid experience level, study time, and duration.")
    if budget is not None and (type(budget) is not int or not 0 <= budget <= 100_000):
        raise ValueError("Enter a valid illustrative budget per course.")
    courses = relevant_courses(
        " ".join([target_role, interests, skills, background]),
        list_courses(max_price=budget), limit=8,
    )
    raw = invoke_model([
        SystemMessage(content=ROADMAP_PROMPT + "\nCatalogue records:\n" + json.dumps(courses)),
        HumanMessage(content=json.dumps(profile)),
    ], schema=ROADMAP_SCHEMA, max_tokens=3000)
    return validate_roadmap(raw, courses, weeks)
