"""مولدات موحّدة لملفات أرشيف اليوم."""

from copy import deepcopy

from . import campaign, counts
from .afraad import build_afraad
from .afraad_export import build_docx as build_afraad_docx
from .board import build_board
from .board_export import build_docx as build_board_docx, clinic_search_ids
from .campaign_export import build_docx as build_campaign_docx
from .day_open import needs_prepare, prepare
from .duty import summarise
from .duty_export import build_docx as build_duty_docx
from .regularity import build as build_regularity, effective_inputs
from .regularity_export import build_docx as build_regularity_docx
from .formation import build as build_formation
from .formation_export import build_docx as build_formation_docx
from .store import load_data
from .utils import around, command_priority_map
from .assignments_roster_export import build_docx as build_assignments_roster_docx
from .dry_meals_export import build_docx as build_dry_meals_docx


def _bytes(value):
    """يحوّل BytesIO أو bytes إلى bytes."""
    return value.getvalue() if hasattr(value, "getvalue") else bytes(value)


def build_board_bytes(day):
    """يبني نسخة اللوحة المطابقة لمنطق preview في route
    اللوحة.
    """
    data = load_data(around(day, -1, 0))
    preview = deepcopy(data)
    if needs_prepare(data, day, include_inspections=True):
        prepare(preview, day, include_inspections=True)
    return _bytes(build_board_docx(build_board(preview, day), clinic_search_ids(preview, day),
                                   command_priority_map(preview, day)))


def build_duty_bytes(day):
    """يبني يومية الضباط من نفس نطاق ومسار العرض."""
    data = load_data(around(day, -1, 0))
    preview = deepcopy(data)
    if needs_prepare(data, day):
        prepare(preview, day)
    from .dept_follow_up import attach
    return _bytes(build_duty_docx(attach(preview, day, summarise(preview, day))))


def build_roster_bytes(day):
    """يومية التعيينات من نفس تجهيز يوم الغد/اليوم المعروض."""
    from .assignments_roster import prepare_view

    _data, _preview, payload = prepare_view(day)
    return _bytes(build_assignments_roster_docx(payload))


# اسم وصفي إضافي للمستهلكين الذين لا يمررون من خلال daily_files.KINDS.
build_assignments_roster_bytes = build_roster_bytes


def build_dry_meals_bytes(day):
    """أمر صرف الوجبات الجافة من نفس لقطة اليوم المستخدمة في الصفحة."""
    from .dry_meals import prepare_view

    _data, _preview, payload = prepare_view(day)
    return _bytes(build_dry_meals_docx(payload))


def _afraad_scope(day):
    from .routes.afraad import _afraad_scope

    return _afraad_scope(day)


def build_afraad_bytes(day):
    """يبني يومية الأفراد من نطاق الأفراد الصريح."""
    data = load_data(_afraad_scope(day))
    return _bytes(build_afraad_docx(build_afraad(data, day)))


def build_campaign_bytes(day):
    """يبني يومية الحملة من نطاق الحملة الصريح."""
    from .routes.campaign import _scope

    data = load_data(_scope(day))
    return _bytes(build_campaign_docx(campaign.build_campaign(data, day)))


def build_counts_bytes(day):
    """يبني ملف أعداد الخدمات.

    غياب المصدّر يُعامل كنوع غير متاح أثناء التطوير.
    """
    try:
        from .counts_export import build_xlsx
    except ImportError as exc:
        raise RuntimeError("مولد أعداد الخدمات غير متاح بعد") from exc

    return _bytes(build_xlsx(counts.build(load_data([day]), day)))


def build_regularity_bytes(day):
    """يبني يومية الانتظام من نفس تجهيز الذاكرة المستخدم في مسار التصدير."""
    data = load_data(around(day, 0, -1, -2, -3))
    preview = deepcopy(data)
    if needs_prepare(data, day, include_inspections=True):
        prepare(preview, day, include_inspections=True)
    inputs, _ = effective_inputs(preview, day)
    payload = build_regularity(preview, day, inputs)
    payload["day"] = day
    return _bytes(build_regularity_docx(payload))


def build_formation_morning_bytes(day):
    data = load_data(around(day, -1, 0))
    return _bytes(build_formation_docx(build_formation(data, day, "morning")))


def build_formation_night_bytes(day):
    data = load_data(around(day, -1, 0))
    return _bytes(build_formation_docx(build_formation(data, day, "night")))


def _special_data(day):
    data = load_data(around(day, -1, 0))
    if needs_prepare(data, day, include_inspections=True):
        data = deepcopy(data)
        prepare(data, day, include_inspections=True)
    return data


def special_groups(day):
    """أسماء مجموعات الخدمات الخاصة (الأقسام المخصّصة) في اليوم."""
    from .special_formation import sections
    return [item["name"] for item in sections(_special_data(day), day)]


def build_special_formation_bytes(day, section):
    """-> (اسم الملف، bytes) لخط تشكيل مجموعة خدمات خاصة."""
    from .special_formation import build, file_name
    from .special_formation_export import build_docx
    payload = build(_special_data(day), day, section)
    return file_name(payload["section"]), _bytes(build_docx(payload))


def build_special_regularity_bytes(day, section):
    """-> (اسم الملف، bytes) ليومية انتظام مجموعة خدمات خاصة."""
    from .regularity import build_special
    from .regularity_export import build_special_docx
    from .special_formation import file_name
    payload = build_special(_special_data(day), day, section)
    name = file_name(payload["section"]).replace("خط تشكيل ", "يومية انتظام ", 1)
    return name, _bytes(build_special_docx(payload))



def build_service_order_bytes(day):
    """مسودة «أمر خدمة يوم …» من اليومية التفصيلية ومدخلات يومية الانتظام."""
    from .service_order import build, build_docx
    data = load_data(around(day, 0, -1, -2, -3))
    preview = deepcopy(data)
    if needs_prepare(data, day, include_inspections=True):
        prepare(preview, day, include_inspections=True)
    inputs, _ = effective_inputs(preview, day)
    return _bytes(build_docx(build(build_board(preview, day), inputs, preview, day)))
