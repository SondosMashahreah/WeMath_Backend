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


KEY = "student_library"
# Scope is derived from the category, never from a client-selected audience.
TYPES = {
    "textbook": ("الكتب المدرسية", "book"),
    "past_exam": ("الاختبارات السابقة", "book"),
    "dictionary": ("قاموس الرياضيات", "book"),
    "summary": ("ملخصات الوحدات", "unit"),
    "map": ("الخرائط الذهنية", "unit"),
    "formula": ("بنك القوانين", "lesson"),
    "solution": ("حلول الكتاب المدرسي", "lesson"),
    "mistake": ("الأخطاء الشائعة", "lesson"),
    "life": ("الرياضيات في حياتنا", "lesson"),
    "audio": ("المحتوى الصوتي", "lesson"),
    "support": ("مواد علاجية", "lesson"),
    "extension": ("مواد إثرائية", "lesson"),
}
LABELS = {k: v[0] for k, v in TYPES.items()}
SCOPES = {k: v[1] for k, v in TYPES.items()}


MODULES[KEY] = dict(label="مكتبة الطالب", resource=False, categories=LABELS, scopes=SCOPES)

LEVELS = {"support": "دعم الأساسيات", "practice": "تثبيت المهارات", "enrich": "إثراء وتحدٍّ"}
FAMILY = {
    "parent_home": "أنشطة رياضية منزلية مع الأبناء",
    "parent_lesson": "كيف أشرح لطفلي هذا الدرس؟",
    "parent_difficulties": "صعوبات تعلّم الرياضيات",
    "parent_anxiety": "التعامل مع الخوف من الرياضيات",
    "parent_games": "ألعاب عائلية تعليمية",
    "parent_video": "فيديوهات توعوية للأهل",
    "parent_weekly": "خطط المتابعة الأسبوعية",
}
PARENT_MODULES = ("parent_quiz", "parent_guide", *FAMILY)
for key, label in FAMILY.items():
    MODULES[key] = dict(label=label, resource=False, family=True,
                        categories=LEVELS if key == "parent_weekly" else {"general": label})
for key, label, category in [("parent_quiz", "اختبار للأهل", "تقييم ذاتي"),
                              ("parent_guide", "دليل للأهل", "دعم التعلّم"),
                              ("assistant", "دليل المساعد الذكي", "إرشادات وأسئلة شائعة")]:
    MODULES[key] = dict(label=label, resource=False, categories={"general": category})


def blank_template(module):
    return {"title": "", "summary": "", "body": "", "source_url": "", "lesson_id": "", "category": "",
            "event_date": "", "organizer": "", "audience": "", "location": "", "registration_start": "",
            "registration_end": "", "attachments": [], "questions": [], "results": "", "examples": []}

TEAM_MODULES = {"students": (*STUDENT_KINDS, KEY), "teachers": TEACHER_KINDS,
                "other": tuple(SECTION_LABELS)}
MAIN = "admin"


def effective_modules(workspace):
    # Never expand a delegated grant, even for boards saved before team scoping.
    if workspace.team_type == MAIN:
        return list(MODULES)
    return [key for key in TEAM_MODULES.get(workspace.team_type, ()) if key in workspace.modules]

# Separate grants, independent of teacher lesson resources and student supplements.
TEACHER_LIBRARY = {
    "t_plans": ("الخطط الفصلية والسنوية", ("book", "year")),
    "t_guide": ("دليل المعلم", ("book",)),
    "t_aids": ("الوسائل التعليمية", ("unit", "lesson")),
    "t_methods": ("استراتيجيات التدريس", ("book", "unit", "lesson")),
    "t_diagnostic": ("الاختبارات التشخيصية", ("unit",)),
    "t_remedial": ("الخطط العلاجية", ("unit", "lesson")),
    "t_enrichment": ("الخطط الإثرائية", ("unit", "lesson")),
    "t_rubrics": ("أدوات التقييم", ("book", "unit", "lesson")),
    "t_slides": ("العروض التقديمية", ("unit", "lesson")),
    "t_practice": ("التجارب الصفية الناجحة", ("book", "unit", "lesson")),
}
_LEVELS = dict(year="خطة سنوية لكل فصول الصف والمسار", book="الفصل الدراسي", unit="الوحدة", lesson="الدرس")
for key, (label, levels) in TEACHER_LIBRARY.items():
    MODULES[key] = dict(label=label, resource=False, teacherLibrary=True,
                        categories={v: _LEVELS[v] for v in levels}, scopes={v: v for v in levels})
TEAM_MODULES["teachers"] = (*TEACHER_KINDS, *TEACHER_LIBRARY)
