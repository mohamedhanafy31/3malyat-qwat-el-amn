"""«متابعة اعمال القسم» في يومية الضباط — نفس عبارة اليومية التفصيلية.

اليومية التفصيلية بتحسب مين بيغطي كل قسم (رئيسه أو بديله أو تقسيم بالوقت)،
ويومية الضباط لازم تطبع نفس العبارة جنب تشغيل الضابط. الحساب هنا بيرجّع
`dept_follow_up` على صف الضابط من غير ما يغيّر نصه أو تصنيفه أو العدّ.
"""


def attach(data, day, payload):
    """يضيف `dept_follow_up` (قايمة عبارات) لصفوف من بيتولّى قسمًا في اليوم."""
    from .board import department_follow_ups, department_rows_for_day

    rows = payload.get("rows") or []
    depts = department_rows_for_day(data, day, full_rows=rows)
    if not depts:
        return payload
    labels = {}
    for officer, items in department_follow_ups(depts)[0]:
        if officer.get("id"):
            labels[officer["id"]] = items
    for row in rows:
        if row["id"] in labels:
            row["dept_follow_up"] = labels[row["id"]]
    return payload
