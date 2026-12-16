from app.platform.domain import SECTIONS

RESOURCE_LABELS = {"quiz": "الامتحانات", "worksheet": "أوراق العمل", "film": "الأفلام", "activity": "الأنشطة", "game": "الألعاب", "story_video": "القصص والفيديو"}
SECTION_LABELS = {"workshops": "الورشات", "competitions": "المسابقات", "initiatives": "المبادرات وقصص النجاح"}
MODULES = {**{key: {"label": label, "resource": True, "categories": {}} for key, label in RESOURCE_LABELS.items()},
           **{key: {"label": SECTION_LABELS[key], "resource": False, "categories": categories} for key, categories in SECTIONS.items() if key in SECTION_LABELS}}


def blank_template(module):
    return {"title": "", "summary": "", "body": "", "source_url": "", "lesson_id": "", "category": "",
            "event_date": "", "organizer": "", "audience": "", "location": "", "registration_start": "",
            "registration_end": "", "attachments": [], "questions": [], "results": "", "examples": []}

TEAM_MODULES = {"students": tuple(RESOURCE_LABELS), "teachers": tuple(RESOURCE_LABELS),
                "other": tuple(SECTION_LABELS)}
MAIN = "admin"


def effective_modules(workspace):
    # Never expand a delegated grant, even for boards saved before team scoping.
    if workspace.team_type == MAIN:
        return list(MODULES)
    return [key for key in TEAM_MODULES.get(workspace.team_type, ()) if key in workspace.modules]
