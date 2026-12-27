from app.platform.domain import SECTIONS

SHARED = {"worksheet": "ورقة عمل", "class_activity": "نشاط صفي", "quiz": "بنك الاختبارات", "activity": "نشاط",
          "film": "فيديو", "story_video": "قصة"}
STUDENT_KINDS = tuple(k for k in SHARED if k != "class_activity") + ("game",)
TEACHER_KINDS = ("plan", *SHARED)
TEACHER_TYPES = tuple("teacher_" + kind for kind in TEACHER_KINDS)
RESOURCE_LABELS = {"plan": "دفتر التحضير", **SHARED, "game": "لعبة"}
SECTION_LABELS = {"workshops": "الورشات", "competitions": "المسابقات", "initiatives": "المبادرات وقصص النجاح"}
MODULES = {**{key: {"label": label, "resource": True, "categories": {}} for key, label in RESOURCE_LABELS.items()},
           **{key: {"label": SECTION_LABELS[key], "resource": False, "categories": categories} for key, categories in SECTIONS.items() if key in SECTION_LABELS}}


PARENT_MODULES = ("parent_quiz", "parent_guide")
for key, label, category in [("parent_quiz", "اختبار للأهل", "تقييم ذاتي"),
                              ("parent_guide", "دليل للأهل", "دعم التعلّم"),
                              ("assistant", "دليل المساعد الذكي", "إرشادات وأسئلة شائعة")]:
    MODULES[key] = dict(label=label, resource=False, categories={"general": category})


def blank_template(module):
    return {"title": "", "summary": "", "body": "", "source_url": "", "lesson_id": "", "category": "",
            "event_date": "", "organizer": "", "audience": "", "location": "", "registration_start": "",
            "registration_end": "", "attachments": [], "questions": [], "results": "", "examples": []}

TEAM_MODULES = {"students": STUDENT_KINDS, "teachers": TEACHER_KINDS,
                "other": tuple(SECTION_LABELS)}
MAIN = "admin"


def effective_modules(workspace):
    # Never expand a delegated grant, even for boards saved before team scoping.
    if workspace.team_type == MAIN:
        return list(MODULES)
    return [key for key in TEAM_MODULES.get(workspace.team_type, ()) if key in workspace.modules]
