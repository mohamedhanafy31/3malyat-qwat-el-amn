"""ترقيم ضباط يومية التعيينات حسب ترتيب ظهورهم في الكشف."""


def number_sections(right, targets, left, overflow, doctors):
    """يرجع نسخًا مرقمة من الأقسام؛ تصنيفات الذيل ليست صفوف ضباط.

    ترتيب القراءة على الورقة: النصف الأيمن، الأهداف وباقي النصف الأيسر،
    ثم العيادة بعد الذيل. لا نعتمد على أرقام قديمة في الـpayload أو ترقيم Word.
    """
    number = 1
    result = []
    for section in (right, targets, left, overflow, doctors):
        numbered = []
        for item in section:
            numbered.append({**item, "number": number})
            number += 1
        result.append(numbered)
    return tuple(result)
