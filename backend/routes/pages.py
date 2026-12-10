"""صفحات HTML — كل قسم بقى صفحة مستقلة بـURL خاص بيها.

قبل كده كان كل النظام صفحة واحدة والأقسام بتتخفي وتظهر بالجافاسكريبت،
فأي ريفرش كان بيرجّعك للرئيسية ويضيّع مكانك. دلوقتي كل صفحة ليها لينك
حقيقي — الريفرش بيفضّلك مكانك، وزراير الرجوع/التقدّم في المتصفح بتشتغل،
وكل صفحة بتحمّل الـHTML والجافاسكريبت والداتا بتاعتها هي بس.
"""
from flask import Blueprint, render_template

bp = Blueprint("pages", __name__)

# key -> (template, عنوان الصفحة, الوصف تحته, مفتاح التبويب النشط في القايمة)
PAGES = {
    "dashboard": ("dashboard.html", "الرئيسية", "نظرة عامة على القوة والتشغيل اليومي"),
    "officers": ("force.html", "الضباط", "سجل الضباط والأرشيف"),
    "personnel": ("force.html", "الأفراد", "سجل الأفراد والأرشيف"),
    "target_commanders": ("target_commanders.html", "قادة الأهداف",
                          "تعيين القائد الثابت لكل هدف بتاريخ سريان"),
    "departments": ("departments.html", "إدارة الأقسام والمناصب",
                    "إدارة الأقسام ورؤسائها وأعضائها وقيادة الإدارة بتاريخ سريان"),
    "duty": ("duty.html", "يومية الضباط", "تشغيل الضباط اليومي وجدول الإجمالي"),
    "assignments_roster": ("assignments_roster.html", "يومية التعيينات",
                            "كشف أسماء الضباط وحالتهم التشغيلية ليوم الغد"),
    "dry_meals": ("dry_meals.html", "أمر صرف وجبات جافة",
                  "إعداد أمر صرف الوجبات الجافة للخدمات الثابتة والطوارئ"),
    "duty_stats": ("duty_stats.html", "إحصائيات التشغيل",
                    "توازن وانتظام التشغيل الفعلي — عدالة التوزيع، تغطية الأهداف، والتقصيرات"),
    "board": ("board.html", "اليومية التفصيلية", "خدمات اليوم بأقسامها — الضباط والأفراد والمجندين"),
    "counts": ("counts.html", "أعداد الخدمات",
                "الخدمات الأساسية الصباحية والمسائية + إجمالي الطوارئ من اليومية التفصيلية"),
    "afraad": ("afraad.html", "يومية الأفراد",
                "الخدمات الأساسية الثابتة (دليل الخدمات) + الطارئة من اليومية التفصيلية"),
    "daily_print": ("daily_print.html", "طباعة اليوميات",
                     "طباعة مجموعة يوميات كل ضابط أو جهة من ملفات الأرشيف"),
    "service_catalog": ("service_catalog.html", "دليل الخدمات",
                         "اسم كل خدمة أساسية وفترتها وقوامها المطلوب وتعليماتها"),
    "officer_log": ("officer_log.html", "سجل خدمات الضابط",
                     "سجل زمني لكل خدمة أو حالة للضابط في مدى تاريخ محدد"),
    "changes": ("changes.html", "تغيير تشغيل",
                 "المُعدِّل، وما عُدِّل، وموعد التعديل — يُسجَّل وقت تأكيد اليومية، لا وقت الحفظ"),
    "audit": ("audit.html", "سجل النشاط", "من فعل ماذا ومتى — الدخول والخروج وكل تعديل"),
    "tech_logs": ("tech_logs.html", "السجلات الفنية",
                  "سجلات تشخيص النظام — الطلبات والأخطاء والأحداث الداخلية"),
    "activity_stats": ("activity_stats.html", "إحصائيات استخدام النظام",
                       "نشاط الحسابات والدخول والتعديلات خلال المدة المحددة"),
    "users": ("users.html", "إدارة الحسابات", "إنشاء حسابات الضباط والأفراد والمجندين وإدارتها"),
    "missions": ("missions.html", "المأموريات والتراحيل",
                  "عرض يومي للخدمات الداخلية والخارجية المحددة من اليومية التفصيلية"),
    "vehicles": ("vehicles.html", "سجل المركبات", "بيانات مركبات الحملة وحالتها التشغيلية"),
    "drivers": ("drivers.html", "السواقين", "الأفراد والمجندون المحددون للعمل كسائقين"),
    "campaign": ("campaign.html", "يومية الحملة", "تسكين سواقين ومركبات الحملة يومًا بيوم"),
    "courses": ("courses.html", "الفِرق والدورات",
                 "الدورات التي يلتحق بها الضباط ومدة كل التحاق"),
    "register": ("register.html", "حصر تشغيل الضباط",
                  "موقف كل ضابط يوم بيوم — صف لكل ضابط وعمود لكل يوم"),
    "officer_register": ("officer_register.html", "دفتر الضابط",
                          "موقفه في كل يوم وحصر خدماته"),
    "leaves": ("leaves.html", "سجل الراحات",
                "سجل راحات الضباط — الأسبوعية والنصف شهرية والشهرية والاستثنائية"),
    "outsiders": ("outsiders.html", "قسم الخوارج",
                  "سجل موحد لمدد الخوارج والراحات المسجلة"),
    "leaves_stats": ("leaves_stats.html", "إحصائيات الراحات",
                     "رسوم بيانية وإحصائيات تفصيلية لراحات وإجازات الضباط"),
    "leaves_monthly": ("leaves_monthly.html", "كشف الراحات",
                        "تاريخ راحة واحد لكل ضابط شهري أو نصف شهري — يصل من المديرية شهريًا"),
    "rest_suspension": ("rest_suspension.html", "وقف الراحات",
                        "أوامر وقف الراحات للضباط — سارية حتى «فتح الراحات»"),
    "map": ("map.html", "خريطة السويس",
            "استكشاف محافظة السويس دون اتصال بالإنترنت"),
}


def _render(page):
    template, title, subtitle = PAGES[page]
    return render_template(f"pages/{template}", page=page, page_title=title,
                            page_subtitle=subtitle)


@bp.get("/")
def dashboard():
    return _render("dashboard")


@bp.get("/officers")
def officers():
    return _render("officers")


@bp.get("/personnel")
def personnel():
    return _render("personnel")


@bp.get("/target-commanders")
def target_commanders():
    return _render("target_commanders")


@bp.get("/departments")
def departments():
    return _render("departments")


@bp.get("/duty")
def duty():
    return _render("duty")


@bp.get("/assignments-roster")
def assignments_roster():
    return _render("assignments_roster")


@bp.get("/dry-meals")
def dry_meals():
    return _render("dry_meals")


@bp.get("/duty/stats")
def duty_stats():
    return _render("duty_stats")


@bp.get("/board")
def board():
    return _render("board")


@bp.get("/counts")
def counts():
    return _render("counts")


@bp.get("/afraad")
def afraad():
    return _render("afraad")


@bp.get("/daily-print")
def daily_print():
    return _render("daily_print")


@bp.get("/service-catalog")
def service_catalog():
    return _render("service_catalog")


@bp.get("/officer-log")
def officer_log():
    return _render("officer_log")


@bp.get("/changes")
def changes():
    return _render("changes")


@bp.get("/audit")
def audit():
    return _render("audit")


@bp.get("/tech-logs")
def tech_logs():
    return _render("tech_logs")


@bp.get("/activity-stats")
def activity_stats():
    return _render("activity_stats")


@bp.get("/users")
def users():
    return _render("users")


@bp.get("/missions")
def missions():
    return _render("missions")


@bp.get("/vehicles")
def vehicles():
    return _render("vehicles")


@bp.get("/drivers")
def drivers():
    return _render("drivers")


@bp.get("/campaign")
def campaign():
    return _render("campaign")


@bp.get("/leaves")
def leaves():
    return _render("leaves")


@bp.get("/outsiders")
def outsiders():
    return _render("outsiders")


@bp.get("/leaves/stats")
def leaves_stats():
    return _render("leaves_stats")


@bp.get("/leaves/monthly")
def leaves_monthly():
    return _render("leaves_monthly")


@bp.get("/leaves/suspension")
def rest_suspension():
    return _render("rest_suspension")


@bp.get("/courses")
def courses():
    return _render("courses")


@bp.get("/register")
def register():
    return _render("register")


@bp.get("/register/<officer_id>")
def officer_register(officer_id):
    template, title, subtitle = PAGES["officer_register"]
    return render_template(f"pages/{template}", page="register", page_title=title,
                            page_subtitle=subtitle, officer_id=officer_id)


@bp.get("/map")
def suez_map():
    return _render("map")
