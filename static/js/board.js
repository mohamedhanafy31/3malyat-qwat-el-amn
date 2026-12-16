/* اليومية التفصيلية — الأقسام الرسمية والصافي على سجل تكليف واحد.
   اسم الخدمة حر بيكتبه المشغّل على الخانة نفسها، والتصنيف (خارجية/داخلية/
   حراسات/طبية) بيتحدد معاه — مفيش كتالوج منفصل يتربط بيه. */
let BOARD = null, DAY = null;
let NOTE_EDIT_ID = null;
let SECTION_HISTORY = null, SECTION_HISTORY_TIMER = null, SECTION_HISTORY_SEQ = 0;
let SELECTED_ROW_ID = null, MOVING_ROW = false, ENTRY_AFTER_ID = null;

/* زرار «Word» العام (export.js) بيلف أي صفحة كـHTML متلبّس .doc — هنا
   لازم يبقى ملف Word حقيقي بنفس شكل الورقة الرسمية (نفس التقسيمة
   والحدود والتظليل)، فبيتولّد من السيرفر (`backend/board_export.py`)
   بدل نسخ الـHTML الظاهر على الشاشة. */
window.dailyFileDay = () => DAY;
window.exportDocxUrl = () => `/api/board/${DAY}/export.docx`;

const nameOf = list => p => `${p.role ? p.role + "/ " : ""}${p.name}`;

/* عرض الصفحة بالاسم المختصر: الضابط باسمه المختصر المسجل، والباقي بأول اسمين.
   الاسم المركب بيتعد اسم واحد: «عبد الله»، «أبو العلا»، «جاد الكريم»،
   «بهاء الدين»، «خلف الله». قوائم الاختيار في النماذج بتفضل بالاسم الكامل. */
const COMPOUND_HEADS = new Set(["عبد", "ابو", "أبو", "ابي", "أبي", "جاد"]);
const COMPOUND_TAILS = new Set(["الدين", "الله", "الاسلام", "الإسلام"]);

function nameUnits(name) {
  const words = String(name || "").replace(/ـ/g, "").trim().split(/\s+/).filter(Boolean);
  const units = [];
  for (let i = 0; i < words.length; i++) {
    if (COMPOUND_TAILS.has(words[i]) && units.length) units[units.length - 1] += ` ${words[i]}`;
    else if (COMPOUND_HEADS.has(words[i]) && i + 1 < words.length) units.push(`${words[i]} ${words[++i]}`);
    else units.push(words[i]);
  }
  return units;
}

const shortNameOf = p => String(p.short_name || "").trim() || nameUnits(p.name).slice(0, 2).join(" ");
const shortLabel = p => `${p.role ? p.role + "/ " : ""}${shortNameOf(p)}`;
const fullNameTitle = p => `title="${esc(nameOf()(p))}"`;

/* ---------- العرض ---------- */
const taqseeraMark = person => person?.taqseera
  ? ` <b class="taqseera-mark" title="تقصيرة" aria-label="تقصيرة">+ ت</b>` : "";
/* هدف متغطّي بضابطين بالتقسيم الزمني: «حتى 4م» / «من 4م» بعد الاسم وقبل + ت */
const chips = (list, cls) => list.map(p =>
  `<span class="chip ${cls}" ${fullNameTitle(p)}>${esc(shortLabel(p))}${p.period_label ? " " + esc(p.period_label) : ""}${taqseeraMark(p)}</span>`).join(" ");
const conChips = cons => (cons || []).map(c =>
  `<span class="chip w">${esc(c.class || "مجند")}${c.count ? " ×" + c.count : ""}</span>`).join(" ");

const SERVICE_HEAD = ["الخدمة", "القائم بها", "المجندون", "التسليح", "الانتظام", "الجهة", "الإجراء"];

/* الأهداف قايمة مغلقة بترتيب ثابت (مشرف الأهداف + سبعة أهداف)، عكس باقي
   الأقسام — مفيش «+ إضافة» حر ولا حذف. عمودين بس بيتغيّروا:
     قائد الهدف العام     محسوب من منصب الضابط الثابت، بيتغيّر من صفحة
                          بيانات الضابط مش من هنا
     الضابط المعيّن اليوم  تكليف يومي عادي — نفس الشخص أو حد تاني بيغطّي
   مفيش أفراد ولا مجندين ولا تفاصيل خدمة تانية جوّه الهدف. */
const TARGET_HEAD = ["الهدف", "قائد الهدف العام", "الضابط المعيّن اليوم", "الإجراء"];

function targetSlotRow(row) {
  const commander = row.commander?.length
    ? chips(row.commander, "h")
    : `<span class="muted">لم يُحدَّد بعد من صفحة بيانات الضابط</span>`;
  // الضابط المربوط بالسيستم أولًا؛ نص الورقة المستوردة بس لو مفيش ضابط مربوط
  const assigned = row.officers.length ? chips(row.officers, "m")
    : row.source_manning ? `<span class="source-roster-text">${esc(row.source_manning)}</span>`
    : `<span class="muted">لم يُعيَّن أحد</span>`;
  return `<tr class="${row.vacant ? "vacant" : ""}">
    <td class="name">${esc(row.label)}</td>
    <td class="wrap">${commander}</td>
    <td class="wrap">${assigned}</td>
    <td class="col-actions"><div class="actions">
      <button class="mini${row.vacant ? " ok" : ""}" data-action="openTargetAssign"
        data-id="${esc(row.name)}" data-extra="${dataAttr({officers: row.officers, periods: row.periods || []})}"
      >${row.vacant ? "تعيين" : "تعديل"}</button>
    </div></td></tr>`;
}

/* الكتل الثابتة الثلاثة (ضابط عظيم الإدارة/الأمن/المعسكر الفرعي) — نفس
   فكرة الأهداف بالظبط بس من غير عمود قائد ثابت: اسم القسم نفسه ثابت
   وواحد على الصفّين، فالعمود المتغيّر هو الفترة (صباحية/ليلية) بس. */
const SLOT_HEAD = ["الخدمة", "القائم بها", "الإجراء"];
const SUBCAMP_SECTION = "ضابط عظيم وأمن المعسكر الفرعي";   // الكتلة الوحيدة اللي بتقبل تقسيم الفترة بالوقت

function slotRow(row, sectionName) {
  // الضابط المربوط بالسيستم أولًا؛ نص الورقة المستوردة بس لو مفيش ضابط مربوط
  const assigned = row.officers.length ? chips(row.officers, "m")
    : row.source_manning ? `<span class="source-roster-text">${esc(row.source_manning)}</span>`
    : `<span class="muted">لم يُعيَّن أحد</span>`;
  return `<tr class="${row.vacant ? "vacant" : ""}">
    <td class="name">${esc(row.shift)}</td>
    <td class="wrap">${assigned}</td>
    <td class="col-actions"><div class="actions">
      <button class="mini${row.vacant ? " ok" : ""}" data-action="openSlotAssign"
        data-id="${esc(sectionName)}"
        data-extra="${dataAttr({shift: row.shift, officers: row.officers, periods: row.periods || []})}"
      >${row.vacant ? "تعيين" : "تعديل"}</button>
    </div></td></tr>`;
}

function serviceRow(row) {
  if (row.placeholder) {
    return `<tr class="vacant"><td class="name">${esc(row.shift)}</td>
      <td colspan="5"><span class="muted">شاغرة — تحتاج إلى تكليف</span></td>
      <td class="col-actions"><div class="actions"><button class="mini" data-action="openEntry"
        data-extra="${dataAttr({shift: row.shift})}" aria-label="إضافة">${icon("plus")}</button></div></td></tr>`;
  }
  // دور الرئاسة يفضل ظاهر حتى لو لسه شاغر؛ الاسم المستورد fallback للصفوف القديمة فقط.
  const command = (label, people, cls, required) => !required ? ""
    : `<span class="command-role"><b>${esc(label)}:</b> ${people.length
      ? chips(people, cls) : `<span class="muted">شاغر — لم يُعيَّن أحد</span>`}</span>`;
  const linked = [
    command("رئاسة ضابط", row.officers || [], "m", row.officer_command_required),
    command("رئاسة فرد", row.personnel || [], "h", row.personnel_command_required),
  ].filter(Boolean).join(" ");
  const who = linked
    ? (row.source_manning ? `<span title="${esc("من الورقة المستوردة: " + row.source_manning)}">${linked}</span>` : linked)
    : row.source_manning ? `<span class="source-roster-text">${esc(row.source_manning)}</span>`
    : `<span class='muted'>—</span>`;
  const selected = row.id === SELECTED_ROW_ID;
  return `<tr class="service-row${row.vacant ? " vacant" : ""}${selected ? " is-selected" : ""}"
    data-service-id="${esc(row.id)}" tabindex="-1" aria-selected="${selected}">
    <td class="name service-name-cell">
      <span class="service-label">${esc(row.label)}</span>
      <div class="service-rail" aria-label="ترتيب الخدمة">
        <button type="button" class="mini btn-xs move" data-action="moveEntry"
          data-id="${esc(row.id)}" data-extra="${dataAttr({direction: "up"})}"
          title="حرّك إلى أعلى" aria-label="تحريك لأعلى">${icon("chevron-up")}</button>
        <button type="button" class="mini btn-xs move" data-action="moveEntry"
          data-id="${esc(row.id)}" data-extra="${dataAttr({direction: "down"})}"
          title="حرّك إلى أسفل" aria-label="تحريك لأسفل">${icon("chevron-down")}</button>
      </div>
    </td>
    <td class="wrap">${who}</td>
    <td>${conChips(row.conscripts)}${row.conscript_count ? ` <span class="chip w">${countLabel(row.conscript_count, "مجند")}</span>` : ""}
      ${!row.conscripts.length && !row.conscript_count ? "<span class='muted'>—</span>" : ""}</td>
    <td>${esc(row.weapon) || "<span class='muted'>—</span>"}</td>
    <td>${esc(row.time) || "<span class='muted'>—</span>"}</td>
    <td>${esc(row.party) || "<span class='muted'>—</span>"}</td>
    <td class="col-actions"><div class="actions service-actions">
      <button class="mini icon-action" data-action="openEntry" data-id="${esc(row.id)}"
        title="تعديل الخدمة" aria-label="تعديل الخدمة">${icon("edit")}</button>
      <button class="mini icon-action duplicate-action" data-action="duplicateEntry"
        data-id="${esc(row.id)}" title="تكرار الخدمة دون الأشخاص"
        aria-label="تكرار الخدمة دون الأشخاص">${icon("copy")}</button>
      <button type="button" class="mini icon-action danger" data-action="deleteEntry"
        data-id="${esc(row.id)}" data-extra="${dataAttr({name: row.label})}"
        title="حذف الخدمة" aria-label="حذف الخدمة">${icon("trash")}</button>
    </div></td></tr>`;
}

/* الأقسام المحسوبة — كل واحد بأعمدته بتاعته زي الوورد */
const OFFICER_VIEWS = {
  "عمل بالإدارة": [["الضابط", "العمل"], r =>
    `<tr><td class="name" ${fullNameTitle(r)}>${esc(shortLabel(r))}${taqseeraMark(r)}</td><td class="wrap">${esc(r.text) || "<span class='muted'>—</span>"}</td></tr>`],
  "الصافي": [["الضابط"], r =>
    `<tr><td class="name" ${fullNameTitle(r)}>${esc(shortLabel(r))}${taqseeraMark(r)}</td></tr>`],
  "الراحات": [["الضابط", "النوع", "من", "إلى", "العودة"], r =>
    `<tr><td class="name" ${fullNameTitle(r)}>${esc(shortLabel(r))}</td>
     <td><span class="chip ${r.type === "شهرية" ? "m" : r.type === "نصف شهرية" ? "h" : "w"}">${esc(r.type)}</span></td>
     <td>${fmtShort(r.start)}</td><td>${fmtShort(r.end)}</td>
     <td>${fmtShort(r.return_date)}</td></tr>`],
  "التقصيرات": [["الضابط", "العمل قبل التقصيرة"], r =>
    `<tr><td class="name" ${fullNameTitle(r)}>${esc(shortLabel(r))}</td><td class="wrap">${esc(r.note)}</td></tr>`],
  "الخوارج": [["الضابط", "السبب", "التفاصيل"], r =>
    `<tr><td class="name" ${fullNameTitle(r)}>${esc(shortLabel(r))}</td>
     <td><span class="chip taq">${esc(r.reason)}</span></td>
     <td class="wrap">${esc(outsiderDetail(r))}</td></tr>`],
};

const OUTSIDER_HEAD = ["الضابط", "الحالة", "التفاصيل"];
const ADMIN_HEAD = ["الضابط", "العمل"];
const DEPT_ADMIN_HEAD = ["القسم", "رئيس القسم", "القائم بالعمل اليوم", "الإجراء"];

function adminDeptRow(dept) {
  const head = dept.head ? chips([dept.head], "h") : `<span class="muted">شاغر</span>`;
  const members = dept.members?.length
    ? `<small class="board-dept-members">أعضاء: ${dept.members.map(m => esc(shortLabel(m))).join("، ")}</small>`
    : "";
  let covering = "";
  if (dept.coverage_source === "split") {
    covering = (dept.coverings || []).map(item => departmentCovering(item, dept)).join("<br>");
  } else if (dept.covering) {
    const tag = dept.coverage_source === "deputy"
      ? `<small class="board-dept-role">بالنيابة</small>`
      : `<small class="board-dept-role">رئيس القسم</small>`;
    covering = departmentCovering((dept.coverings || [])[0], dept, tag);
  } else if (dept.deputy && dept.deputy_available === false) {
    const why = dept.deputy_absent_reason ? ` (${esc(dept.deputy_absent_reason)})` : "";
    covering = `<span class="chip err">بدون تغطية</span><small class="board-dept-role">البديل المختار ${esc(shortLabel(dept.deputy))} غير متواجد${why}</small>`;
  } else {
    const why = dept.head_absent_reason ? ` <small class="board-dept-role">(${esc(dept.head_absent_reason)})</small>` : "";
    covering = `<span class="chip err">بدون تغطية</span>${why}`;
  }
  return `<tr class="${dept.missing_coverage ? "vacant has-missing-coverage" : ""}">
    <td class="name"><strong>${esc(dept.name)}</strong>${members}</td>
    <td class="wrap">${head}</td>
    <td class="wrap">${covering}</td>
    <td class="col-actions"><div class="actions">
      <button class="mini${dept.missing_coverage ? " ok" : ""}" data-action="openDepartmentDeputyAssign"
        data-id="${esc(dept.id)}" data-extra="${dataAttr({name: dept.name, mode: dept.mode,
          coverage_source: dept.coverage_source, periods: dept.periods,
          officers: dept.coverings?.map(item => item.officer).filter(Boolean) || []})}">
        تغيير المسؤول</button>
    </div></td></tr>`;
}

function departmentCovering(item, dept, roleTag = "") {
  if (!item?.officer) return `<span class="chip err">بدون تغطية</span>`;
  const officer = item.officer;
  const label = item.period_label ? `<small class="board-dept-role">${esc(item.period_label)}</small>` : roleTag;
  if (!item.available) return `${chips([officer], "m")}${label}<small class="board-dept-role">غير متواجد</small>`;
  const disabled = item.has_service ? " disabled" : "";
  const title = item.has_service ? "الضابط معيّن لخدمة، فلا يمكن اعتباره متفرغًا للقسم" : "";
  const service = item.has_service ? `<small class="board-dept-role">عليه خدمة؛ تظهر الخدمة ومتابعة القسم في عمل بالإدارة</small>` : "";
  return `<div class="board-dept-covering">${chips([officer], "m")}${label}
    <label class="board-dept-dedicated" title="${esc(title)}">
      <input type="checkbox" data-dept-dedicated data-dept-id="${esc(dept.id)}"
        data-officer-id="${esc(officer.id)}" ${item.dedicated ? "checked" : ""}${disabled}>
      <span>متفرغ للقسم</span></label>${service}</div>`;
}

function adminRow(row) {
  if (row.fixedSection) {
    const assigned = row.officers?.length ? chips(row.officers, "m") : `<span class="muted">لم يُعيَّن أحد</span>`;
    return `<tr class="${row.vacant ? "vacant" : ""}">
      <td class="name">${esc(row.shift)} — ${esc(row.fixedLabel)}</td>
      <td class="wrap">${assigned}
        <button class="mini${row.vacant ? " ok" : ""}" data-action="openSlotAssign"
          data-id="${esc(row.fixedSection)}" data-extra="${dataAttr({shift: row.shift, officers: row.officers || []})}">
          ${row.vacant ? "تعيين" : "تعديل"}</button>
      </td></tr>`;
  }
  const added = row.added ? ` <span class="chip w" title="أُضيف من يومية الضباط (إضافة للعمل بالإدارة) وبيفضل في مكان خدمته">من الخدمة</span>` : "";
  return `<tr><td class="name" ${fullNameTitle(row)}>${esc(shortLabel(row))}${taqseeraMark(row)}</td><td class="wrap">${esc(row.text) || "—"}${added}</td></tr>`;
}

function outsiderRow(row) {
  const chipClass = row.source_group === "rest"
    ? (row.status_type === "شهرية" ? "m" : row.status_type === "نصف شهرية" ? "h" : "w")
    : row.source_group === "course" ? "cat2"
    : row.source_group === "taqseera" ? "h" : "taq";
  return `<tr><td class="name" ${fullNameTitle(row)}>${esc(shortLabel(row))}</td>
    <td><span class="chip ${chipClass}">${esc(row.status_type || "خارج")}</span></td>
    <td class="wrap">${esc(row.detail) || "—"}</td></tr>`;
}

/* ترتيب «الخوارج» مقصود وثابت: أنواع الراحة الأساسية، ثم أنواع الإجازات
   الفعلية الموجودة في البيانات، ثم كل فرقة باسمها، وبعدها الحالات الخاصة
   والتقصيرات. الاسم الديناميكي مهم عشان «إجازة خاصة — إجازة عيد» أو أي
   نوع يتضاف بعدين ياخد مجموعته تلقائيًا من غير تعديل الواجهة. */
const REST_GROUP_ORDER = new Map([
  ["أسبوعية", {label: "الراحات الأسبوعية", order: 0}],
  ["نصف شهرية", {label: "الراحات النصف شهرية", order: 1}],
  ["شهرية", {label: "الراحات الشهرية", order: 2}],
]);

const STATUS_KIND_ORDER = ["دورة", "مرضي", "مأمورية", "انتداب", "طارئة", "غياب"];

function outsiderGroupMeta(row) {
  if (row.source_group === "rest") {
    const type = (row.status_type || row.type || "إجازة").trim();
    const fixed = REST_GROUP_ORDER.get(type);
    if (fixed) return {key: `rest:${type}`, label: fixed.label, kind: "rest", order: fixed.order};
    return {key: `leave:${type}`, label: type, kind: "leave", order: 3};
  }
  if (row.source_group === "course") {
    const name = (row.course?.name || "فرقة غير محددة").trim();
    return {key: `course:${name}`, label: `فرقة: ${name}`, kind: "course", order: 4};
  }
  const status = (row.status_type || "حالة خاصة").trim();
  const known = STATUS_KIND_ORDER.indexOf(status);
  return {key: `status:${status}`, label: status, kind: "status", order: 5 + (known < 0 ? STATUS_KIND_ORDER.length : known) / 100};
}

function outsiderGroups(rows) {
  const groups = new Map();
  for (const row of rows) {
    const meta = outsiderGroupMeta(row);
    if (!groups.has(meta.key)) groups.set(meta.key, {...meta, rows: []});
    groups.get(meta.key).rows.push(row);
  }
  // كل نوع في مجموعة واحدة؛ الفرز ثابت وبيحافظ على ترتيب الأشخاص جوّه المجموعة.
  return [...groups.values()].sort((a, b) =>
    a.order - b.order || a.label.localeCompare(b.label, "ar"));
}

function outsiderGroupsView(rows) {
  return `<div class="outsider-groups">${outsiderGroups(rows).map(group => `
    <section class="outsider-group outsider-group-${group.kind}">
      <div class="outsider-group-head">
        <strong>${esc(group.label)}</strong>
        <span class="outsider-group-count">${group.rows.length}</span>
      </div>
      ${cardTable(OUTSIDER_HEAD, group.rows.map(outsiderRow))}
    </section>`).join("")}</div>`;
}

/* تفاصيل صف الخوارج: الفرقة من الالتحاق المسجّل (مع الملاحظة اليدوية لو
   مش مكرراها — صفوف الأرشيف كاتبة الفرقة كاملة في الملاحظة)، أو مدى الحالة
   الممتدة، أو الملاحظة لوحدها. نفس قاعدة `duty.course_with_note`. */
function outsiderDetail(row) {
  const note = (row.note || "").trim();
  const course = row.course;
  if (course?.text) {
    if (note && note.includes(course.name || course.text)) return note;
    return note ? `${course.text} — ${note}` : course.text;
  }
  const period = row.status_period;
  if (period?.custom) {
    return period.details || `من ${fmtShort(period.start)}`;
  }
  // مأمورية/انتداب: الاسم والتفاصيل والمدى تظهر كل يوم بيغطيه السجل
  if (period?.title && period.label) return note ? `${period.label} — ${note}` : period.label;
  if (period) {
    const span = period.end
      ? `من ${fmtShort(period.start)} حتى ${fmtShort(period.end)}`
      : `من يوم ${fmtShort(period.start)}`;
    return [span, note].filter(Boolean).join(" — ");
  }
  return note || row.reason || "";
}

function presentationSections(sections) {
  const byName = new Map(sections.map(section => [section.name, section]));
  const admin = byName.get("عمل بالإدارة") || {name: "عمل بالإدارة", type: "admin", rows: []};
  const adminRows = [...(admin.rows || [])];
  const outsiderRows = [];
  for (const name of ["الراحات", "الخوارج"]) {
    const source = byName.get(name);
    for (const row of source?.rows || []) {
      const sourceGroup = name === "الراحات" ? "rest"
        : (row.course || row.reason === "فرقة") ? "course" : "status";
      const statusType = name === "الراحات" ? (row.type || "راحة")
        : (row.reason || "خارج");
      const detail = name === "الراحات"
        ? `${row.type || "راحة"}${row.start || row.end ? ` (${fmtShort(row.start)} — ${fmtShort(row.end)})` : ""}`
        : outsiderDetail(row);
      outsiderRows.push({...row, source_group: sourceGroup, status_type: statusType, detail});
    }
  }
  return sections.filter(section => !["عمل بالإدارة", "الراحات", "التقصيرات", "الخوارج"].includes(section.name))
    .concat([{name: "عمل بالإدارة", type: "admin", rows: adminRows, departments: admin.departments || []},
             {name: "الخوارج", type: "outsiders", rows: outsiderRows}]);
}

const cardTable = (head, rows) => `<div class="mtable-wrap">${mtable(head, rows)}</div>`;

function sectionCard(sec) {
  const count = sec.rows.length;
  let body;
  if (sec.type === "officers") {
    const [head, render] = OFFICER_VIEWS[sec.name];
    body = count ? cardTable(head, sec.rows.map(render)) : emptyState({compact: true, title: "لا يوجد أحد في هذا القسم"});
  } else if (sec.type === "admin") {
    const depts = sec.departments || [];
    const officerPart = count ? cardTable(ADMIN_HEAD, sec.rows.map(adminRow)) : "";
    const deptPart = depts.length ? `<div class="board-dept-sub">
      <div class="board-dept-subhead">
        <strong>إدارة الأقسام</strong>
        <span class="mcount">${depts.length}</span>
      </div>
      ${cardTable(DEPT_ADMIN_HEAD, depts.map(adminDeptRow))}
    </div>` : "";
    body = (officerPart || deptPart)
      ? `${officerPart}${deptPart}`
      : emptyState({compact: true, title: "لا يوجد أحد في هذا القسم"});
  } else if (sec.type === "outsiders") {
    body = count ? outsiderGroupsView(sec.rows) : emptyState({compact: true, title: "لا يوجد أحد في هذا القسم"});
  } else if (sec.type === "targets") {
    body = cardTable(TARGET_HEAD, sec.rows.map(targetSlotRow));
  } else if (sec.type === "slots") {
    // الصفّين الثابتين (صباحية/ليلية بالاسم الرسمي) بأسلوب الأهداف —
    // تعيين سريع بس. أي دور تاني ضافه المشغّل بإيده لنفس القسم (`+
    // إضافة» تحت) بيتحط في جدول خدمات عادي تحتهم، عشان يفضل جوّه قسمه
    // الصح مش مضطر يتكتب في قسم تاني (زي الخدمات الطارئة) من غير مكان
    // يتحط فيه هنا.
    const fixed = sec.rows.filter(r => r.slot);
    const extra = sec.rows.filter(r => !r.slot);
    body = cardTable(SLOT_HEAD, fixed.map(r => slotRow(r, sec.name)))
      + (extra.length ? cardTable(SERVICE_HEAD, extra.map(serviceRow)) : "");
  } else {
    body = sec.rows.length ? cardTable(SERVICE_HEAD, sec.rows.map(serviceRow))
      : emptyState({compact: true, title: "لا توجد خدمات في هذا القسم", hint: "استخدم زر «إضافة» في رأس القسم."});
  }
  // الأهداف قايمة مقفولة بس — مفيش «+ إضافة» حر ليها زي الأقسام المحسوبة.
  // الكتل الثابتة عندها الصفّين الثابتين + إمكانية إضافة دور تاني حر.
  const addBtn = ["officers", "targets", "admin", "outsiders"].includes(sec.type) ? "" :
    `<button class="mini on-dark" data-action="openEntry"
      data-extra="${dataAttr({section: sec.name})}">${icon("plus")} إضافة</button>`;
  const seededNote = sec.type === "targets" && sec.seeded_from
    ? `<small class="target-default-note">مبدئيًا من تأكيد يوم ${fmt(sec.seeded_from)}</small>`
    : "";
  return `<section class="mcard" id="${sectionAnchor(sec.name)}" data-kind="${esc(sec.type || "services")}">
    <h3>${esc(sec.name)}${seededNote}<span class="mcount">${count}</span>${addBtn}</h3>
    ${body}</section>`;
}

const SECTION_IDS = new Map();
function sectionAnchor(name) {
  if (!SECTION_IDS.has(name)) SECTION_IDS.set(name, `board-sec-${SECTION_IDS.size + 1}`);
  return SECTION_IDS.get(name);
}

/* تنبيهات مش موانع: الأرشيف فيه ضباط على خدمتين في نفس الفترة فعلًا،
   فالفحص بيلفت النظر ومابيمنعش الحفظ. */
const LEVEL_ORDER = ["critical", "warning", "info"];
const LEVEL_LABEL = {critical: "تحذير حرج", warning: "تحذير", info: "معلومة"};
const LEVEL_CLS = {critical: "err", warning: "taq", info: "w"};

function warningsCard(list, notes = [], notesEditable = true) {
  list = list || [];
  const groups = LEVEL_ORDER.map(lv => ({lv, items: list.filter(w => (w.level || "info") === lv)}))
    .filter(g => g.items.length);
  const body = groups.map(g => `
    <div class="warn-group">
      <div class="warn-group-head"><span class="chip ${LEVEL_CLS[g.lv]}">${LEVEL_LABEL[g.lv]}</span>
        <span class="muted">${g.items.length}</span></div>
      <ul class="alert-list warn-list">${g.items.map(w => `
        <li><span class="w-ico">${icon("alert")}</span>
          <span class="chip taq">${esc(w.kind)}</span> ${esc(w.text)}</li>`).join("")}</ul>
    </div>`).join("");
  const folded = warningsFolded();
  const chips = `<span class="chip w">ملاحظات <b>${notes.length}</b></span>`
    + groups.map(g => `<span class="chip ${LEVEL_CLS[g.lv]}">${LEVEL_LABEL[g.lv]} <b>${g.items.length}</b></span>`).join("");
  const noteItems = notes.length ? `<ul class="board-note-list">${notes.map(note => `
    <li class="board-note-item">
      <p>${esc(note.text)}</p>
      <div class="board-note-meta"><span>${esc(note.by || "")}</span>
        ${notesEditable ? `<span class="board-note-actions">
          <button type="button" class="mini" data-action="editBoardNote" data-id="${esc(note.id)}">تعديل</button>
          <button type="button" class="mini danger" data-action="deleteBoardNote" data-id="${esc(note.id)}">حذف</button>
        </span>` : ""}</div>
    </li>`).join("")}</ul>` : `<p class="muted board-note-empty">لا توجد ملاحظات لهذا اليوم.</p>`;
  const noteForm = notesEditable ? `<form id="boardNoteForm" class="board-note-form">
    <label for="boardNoteText">${NOTE_EDIT_ID ? "تعديل الملاحظة" : "إضافة ملاحظة"}</label>
    <textarea id="boardNoteText" maxlength="500" rows="2" required
      placeholder="اكتب ملاحظة للمراجعة الداخلية فقط"></textarea>
    <div class="actions"><button type="submit" class="mini primary">${NOTE_EDIT_ID ? "حفظ التعديل" : "حفظ الملاحظة"}</button>
      ${NOTE_EDIT_ID ? `<button type="button" class="mini" data-action="cancelBoardNoteEdit">إلغاء</button>` : ""}
      <small class="muted">تظهر هنا فقط ولا تُطبع في التصدير.</small></div>
  </form>` : "";
  return `<div class="alert-card warn-card${folded ? " is-folded" : ""}">
    <button type="button" class="warn-toggle" data-action="toggleWarnings"
      aria-expanded="${!folded}" aria-label="${folded ? "إظهار" : "إخفاء"} مراجعة اليوم">
      <span class="alert-ico">${icon("alert","ico-lg")}</span>
      <strong>مراجعة اليوم</strong>
      <span class="warn-chips">${chips}</span>
      <span class="muted warn-hint">${folded ? "اضغط للعرض" : "للفت النظر لا للمنع"}</span>
      <span class="warn-chevron" aria-hidden="true">${icon("chevron-down")}</span></button>
    ${folded ? "" : `<div class="warn-body">
      <div class="warn-group board-note-group"><div class="warn-group-head"><span class="chip w">ملاحظات اليوم</span>
        <span class="muted">${notes.length}</span></div>${noteItems}${noteForm}</div>
      ${body}</div>`}</div>`;
}

/* طي «مراجعة اليوم» — الاختيار بيتحفظ في المتصفح ويفضل بين الأيام. */
function warningsFolded() {
  try { return localStorage.getItem("board.warningsFolded") === "1"; } catch { return false; }
}
ACTIONS.toggleWarnings = () => {
  try { localStorage.setItem("board.warningsFolded", warningsFolded() ? "0" : "1"); } catch {}
  render();
};

ACTIONS.editBoardNote = id => {
  const note = (BOARD?.board_notes || []).find(item => item.id === id);
  if (!note || !BOARD.board_notes_editable) return;
  NOTE_EDIT_ID = id;
  if (warningsFolded()) {
    try { localStorage.setItem("board.warningsFolded", "0"); } catch {}
  }
  render();
  const field = $("#boardNoteText");
  field.value = note.text;
  field.focus();
};
ACTIONS.cancelBoardNoteEdit = () => { NOTE_EDIT_ID = null; render(); };

ACTIONS.deleteBoardNote = async id => {
  const note = (BOARD?.board_notes || []).find(item => item.id === id);
  if (!note || !BOARD.board_notes_editable) return;
  if (!(await confirmDialog({title: "حذف الملاحظة", body: "هل تريد حذف هذه الملاحظة من اليوم؟",
    confirmLabel: "حذف الملاحظة"}))) return;
  const day = DAY;
  const out = await api(`/api/board/${day}/notes/${encodeURIComponent(id)}`,
    jsonReq("DELETE", {revision: BOARD.revision}));
  if (!out || DAY !== day) return;
  if (NOTE_EDIT_ID === id) NOTE_EDIT_ID = null;
  await loadDay(day); showToast("تم حذف الملاحظة");
};

document.addEventListener("submit", async event => {
  if (event.target.id !== "boardNoteForm") return;
  event.preventDefault();
  const field = event.target.querySelector("#boardNoteText");
  const text = field.value.trim();
  if (!text) { field.focus(); return; }
  const day = DAY, editId = NOTE_EDIT_ID;
  const endpoint = `/api/board/${day}/notes${editId ? `/${encodeURIComponent(editId)}` : ""}`;
  const out = await api(endpoint, jsonReq(editId ? "PATCH" : "POST", {text, revision: BOARD.revision}));
  if (!out || DAY !== day) return;
  NOTE_EDIT_ID = null;
  await loadDay(day); showToast(editId ? "تم تعديل الملاحظة" : "تم حفظ الملاحظة");
});

/* التقسيمة زي الوورد بالظبط: عمود يمين للخدمات (أساسية/طارئة/عمل
   بالإدارة + أي قسم مخصّص المشغّل ضافه بإيده — نفس نوع «services»)،
   وعمود شمال للأهداف والمحسوبات والكتل الثابتة الثلاثة. */
const RIGHT_COLUMN_SECTIONS = ["الخدمات أساسية", "الخدمات الطارئة", "عمل بالإدارة", "الصافي"];

function splitColumns(sections) {
  const rightNames = ["الخدمات أساسية", "الأهداف", "ضابط عظيم وأمن المعسكر الفرعي",
    "ضابط عظيم الإدارة", "ضابط الأمن بالإدارة", "عمل بالإدارة", "الصافي"];
  const leftNames = ["الخدمات الطارئة", "خدمات سجن قوات الأمن", "الخوارج"];
  const known = new Set([...rightNames, ...leftNames]);
  // الأقسام اللي المشغّل ضافها بإيده (خدمات ماتش، انتشار، تفتيشات…) كانت بتختفي
  // من الصفحة لأنها مش في القايمتين — بتظهر دلوقتي بعد «الخدمات الطارئة» مباشرة
  const custom = sections.filter(section => !known.has(section.name) && section.type === "services");
  const left = leftNames.map(name => sections.find(section => section.name === name)).filter(Boolean);
  const at = left.findIndex(section => section.name === "الخدمات الطارئة") + 1;
  left.splice(at, 0, ...custom);
  return [rightNames.map(name => sections.find(section => section.name === name)).filter(Boolean), left];
}

/* راحات وإجازات غدًا: أي ضابط راحته أو إجازته (أي نوع) بتبدأ بكرة، مع عمله النهاردة،
   عشان يتكلّف بديل. بتظهر لكل يوم تلقائيًا (مش بس بعد زرار «غدًا»). */
function restsTomorrowCard(list) {
  if (!list?.length) return "";
  const rows = list.map(item => `<li><span class="a-name">${esc(item.role)} / ${esc(item.name)}</span>
      <span class="a-mid">${esc(item.type || "راحة")} تبدأ غدًا (${esc(fmt(item.rest_start))})</span>
      <span class="a-rest">يعمل اليوم: ${esc(item.service || "بدون خدمة مسجلة")}</span></li>`).join("");
  return `<div class="alert-card rests-tomorrow-card" id="restsTomorrow">
    <div class="alert-head"><span class="alert-ico">${icon("arrow-end", "ico-lg")}</span><strong>راحات وإجازات غدًا</strong>
      <span class="muted">عدد الضباط الذين تبدأ راحتهم أو إجازتهم غدًا: ${list.length} — يحتاجون إلى تكليف بديل على خدمتهم</span></div>
    <ul class="alert-list">${rows}</ul></div>`;
}

function render() {
  const wrap = $("#matchBoard");
  if (!BOARD) { wrap.innerHTML = skeleton("cards", 4); return }
  if (SELECTED_ROW_ID && !findRow(SELECTED_ROW_ID)) SELECTED_ROW_ID = null;
  const [right, left] = splitColumns(presentationSections(BOARD.sections));
  const indexLink = sec => `<a href="#${sectionAnchor(sec.name)}" data-action="jumpSection"
      data-id="${sectionAnchor(sec.name)}">${esc(sec.name)} <b>${sec.rows.length}</b></a>`;
  wrap.innerHTML = `
    <div class="ledger-board">
      <div class="ledger-head">
        <h2>اليومية التفصيلية</h2>
        <div class="ledger-sub">${dayName(BOARD.date)} الموافق ${fmt(BOARD.date)}</div>
      </div>
      ${warningsCard(BOARD.warnings, BOARD.board_notes, BOARD.board_notes_editable)}
      ${restsTomorrowCard(BOARD.rests_tomorrow)}
      <nav class="ledger-index" aria-label="أقسام اليومية">
        <div class="ledger-index-group">${right.map(indexLink).join("")}</div>
        <div class="ledger-index-group">${left.map(indexLink).join("")}</div>
      </nav>
      <div class="match-grid">
        <div class="match-col">${right.map(sectionCard).join("")}</div>
        <div class="match-col">${left.map(sectionCard).join("")}</div>
      </div>
    </div>`;
}

ACTIONS.jumpSection = (id, _extra, _el, event) => {
  event?.preventDefault?.();
  document.getElementById(id)?.scrollIntoView({block: "start", behavior:
    matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
};

/* ---------- نموذج الخانة ---------- */
function findRow(id) {
  for (const s of BOARD.sections) {
    const hit = s.rows.find(r => r.id === id);
    if (hit) return hit;
  }
  return null;
}

function selectService(id, {scroll = false, focus = false} = {}) {
  if (!id || !findRow(id)) return;
  SELECTED_ROW_ID = id;
  $$(`#matchBoard tr[data-service-id]`).forEach(row => {
    const selected = row.dataset.serviceId === id;
    row.classList.toggle("is-selected", selected);
    row.setAttribute("aria-selected", String(selected));
  });
  const row = $$("#matchBoard tr[data-service-id]")
    .find(item => item.dataset.serviceId === id);
  if (scroll) row?.scrollIntoView({block: "nearest", behavior: "smooth"});
  if (focus) row?.focus({preventScroll: true});
}

$("#matchBoard").addEventListener("click", e => {
  const row = e.target.closest("tr[data-service-id]");
  if (row) selectService(row.dataset.serviceId);
});

function conRow(c) {
  return `<div class="req-row">
    <input class="con-class" placeholder="الفئة (قتالية/فض/حفظ نظام/رياضي)" value="${esc(c.class || "")}">
    <input class="con-count" type="number" min="0" max="9999" step="1" placeholder="العدد" value="${c.count || ""}">
    <button type="button" class="mini bad" data-action="removeConRow">حذف</button>
  </div>`;
}
function fillMulti(el, people, chosen) {
  el.innerHTML = people.map(p =>
    `<option value="${esc(p.id)}" ${chosen.includes(p.id) ? "selected" : ""}>${esc(nameOf()(p))}</option>`).join("");
}
const readMulti = el => [...el.selectedOptions].map(o => o.value);

/* حقل البحث المتعدد لا يعتبر النص المكتوب اختيارًا إلا بعد الضغط على الاسم
   من قائمة النتائج. قبل كده كان ممكن المشغّل يكتب اسم فرد ويضغط حفظ، فيظهر
   تنبيه نجاح بينما `personnel_ids` تفضل فاضية. الاسم المطابق بالكامل نثبته
   تلقائيًا؛ وأي نص جزئي نوقف الحفظ عنده برسالة واضحة بدل فقد الاختيار. */
function commandIds(toggle, select, singular) {
  if (!toggle.checked) return [];
  const chosen = readMulti(select);
  if (chosen.length) return chosen;
  const input = select._comboInput || select;
  const typed = String(input.value || "").trim();
  if (typed) {
    const exact = [...select.options].filter(option => normAr(option.textContent) === normAr(typed));
    if (exact.length === 1) {
      exact[0].selected = true;
      if (typeof _msSync === "function") _msSync(select);
      return [exact[0].value];
    }
  }
  if (typed) {
    _showFieldError(input, `اختر اسم ${singular} من قائمة النتائج قبل الحفظ`);
    input.focus({preventScroll: false});
    return null;
  }
  // الرئاسة ممكن تتأكد وهي شاغرة، ويتعيّن الاسم لاحقًا.
  return [];
}

function renderShiftToggle() {
  $("#enShift").innerHTML = SHIFTS().map(shift => `<label>
    <input type="radio" name="enShift" value="${esc(shift)}">
    <span>${esc(shift)}</span>
  </label>`).join("");
}

function selectedShift() {
  return $("#enShift input:checked")?.value || "";
}

function selectShift(value) {
  const shifts = SHIFTS();
  const selected = shifts.includes(value) ? value : (shifts[0] || "");
  $$("#enShift input").forEach(input => { input.checked = input.value === selected; });
}

function syncShiftOptions(preferredShift) {
  const isTarget = $("#enKind").value === "حراسات";
  // الأهداف هدف ثابت طول اليوم فمالهاش فترة
  $("#enShiftWrap").classList.toggle("hidden", isTarget);
  if (isTarget) {
    $$("#enShift input").forEach(input => { input.checked = false; });
    return;
  }
  selectShift(preferredShift ?? selectedShift());
}

function hideSectionHistory() {
  SECTION_HISTORY = null;
  const panel = $("#enSectionHistory");
  panel.classList.add("hidden");
  panel.innerHTML = "";
}

function sectionHasDedicatedUi(name) {
  const section = (BOARD?.sections || []).find(item => item.name === name);
  return section && ["targets", "slots", "officers"].includes(section.type);
}

function historyConscriptCount(row) {
  return Number(row.conscript_count) || (row.conscripts || [])
    .reduce((total, item) => total + (Number(item.count) || 0), 0);
}

function renderSectionHistory(history, expanded) {
  const panel = $("#enSectionHistory");
  const rows = history.rows || [];
  if (!history.source_day || !rows.length) { hideSectionHistory(); return }
  SECTION_HISTORY = history;
  const searchable = rows.length > 6;
  panel.innerHTML = `<button type="button" class="section-history-head section-history-toggle"
        aria-expanded="${expanded}" aria-controls="sectionHistoryDetails">
      <span class="section-history-icon" aria-hidden="true">↺</span>
      <span class="section-history-summary">
        <b>إضافة من خدمات سابقة</b>
        <small>آخر خدمات «${esc(history.section)}» يوم ${fmt(history.source_day)} — ${countLabel(rows.length, "خدمة")}</small>
      </span>
      <span class="section-history-cta">${expanded ? "إخفاء" : "عرض"}</span>
      <span class="section-history-chevron" aria-hidden="true">▾</span>
    </button>
    <div class="section-history-details${expanded ? "" : " hidden"}" id="sectionHistoryDetails">
      <div class="section-history-toolbar">
        <label class="section-history-all"><input type="checkbox" id="sectionHistoryAll" checked> <span>تحديد الكل</span></label>
        <button type="button" class="mini" id="sectionHistoryNone">إلغاء الكل</button>
        <strong class="section-history-count" id="sectionHistoryCount" role="status" aria-live="polite"></strong>
        ${searchable ? `<input type="search" class="section-history-filter" id="sectionHistoryFilter"
          placeholder="ابحث في الخدمات…" aria-label="ابحث في الخدمات السابقة" autocomplete="off">` : ""}
      </div>
      <div class="section-history-list">${rows.map(row => `<label class="section-history-service" data-name="${esc(row.name)}">
          <input type="checkbox" class="section-history-choice" value="${esc(row.id)}" checked>
          <span class="section-history-body"><b>${esc(row.name)}</b>
            <span class="section-history-meta">
              <span>${esc(row.shift || "بدون فترة")}</span>
              <span>${esc(row.kind || "بدون تصنيف")}</span>
              <span>مجندون: ${historyConscriptCount(row)}</span>
              ${row.weapon ? `<span>${esc(row.weapon)}</span>` : ""}
            </span>
          </span>
        </label>`).join("")}
        <p class="section-history-empty hidden">لا توجد خدمة بهذا الاسم.</p>
      </div>
      <div class="section-history-actions">
        <button type="button" class="primary" id="copySectionHistory"></button>
      </div>
    </div>`;
  panel.classList.remove("hidden");
  panel.querySelectorAll(".section-history-choice").forEach(input =>
    input.addEventListener("change", syncSectionCopyCount));
  panel.querySelector(".section-history-toggle").onclick = toggleSectionHistory;
  $("#sectionHistoryAll").onchange = event => setSectionHistoryChecked(event.target.checked);
  $("#sectionHistoryNone").onclick = () => setSectionHistoryChecked(false);
  $("#sectionHistoryFilter")?.addEventListener("input", filterSectionHistory);
  $("#copySectionHistory").onclick = copySelectedSectionHistory;
  syncSectionCopyCount();
}

function sectionHistoryRows() {
  return $$("#enSectionHistory .section-history-service");
}

// «تحديد الكل» و«إلغاء الكل» بيشتغلوا على الخدمات الظاهرة (بعد الفلتر) بس.
function setSectionHistoryChecked(value) {
  sectionHistoryRows().filter(row => !row.hidden)
    .forEach(row => { row.querySelector("input").checked = value; });
  syncSectionCopyCount();
}

function filterSectionHistory() {
  const term = ($("#sectionHistoryFilter")?.value || "").trim().toLowerCase();
  let shown = 0;
  sectionHistoryRows().forEach(row => {
    const match = !term || (row.dataset.name || "").toLowerCase().includes(term);
    row.hidden = !match;
    if (match) shown += 1;
  });
  $("#enSectionHistory .section-history-empty").classList.toggle("hidden", shown > 0);
  syncSectionCopyCount();
}

function toggleSectionHistory() {
  const details = $("#enSectionHistory .section-history-details");
  const button = $("#enSectionHistory .section-history-toggle");
  const expanded = details.classList.contains("hidden");
  details.classList.toggle("hidden", !expanded);
  button.querySelector(".section-history-cta").textContent = expanded ? "إخفاء" : "عرض";
  button.setAttribute("aria-expanded", String(expanded));
}

function syncSectionCopyCount() {
  const button = $("#copySectionHistory");
  if (!button) return;
  const all = $$("#enSectionHistory .section-history-choice");
  const count = all.filter(input => input.checked).length;
  const visible = sectionHistoryRows().filter(row => !row.hidden).map(row => row.querySelector("input"));
  const visibleChecked = visible.filter(input => input.checked).length;
  button.textContent = count ? `إضافة الخدمات المختارة (${count})` : "اختر خدمة للإضافة";
  button.disabled = count === 0;
  $("#sectionHistoryCount").textContent = `${count} من ${all.length} مختارة`;
  const master = $("#sectionHistoryAll");
  master.checked = visible.length > 0 && visibleChecked === visible.length;
  master.indeterminate = visibleChecked > 0 && visibleChecked < visible.length;
}

function queueSectionHistory(expanded) {
  clearTimeout(SECTION_HISTORY_TIMER);
  const seq = ++SECTION_HISTORY_SEQ;
  hideSectionHistory();
  const section = $("#enSection").value.trim();
  if ($("#enId").value || !section || sectionHasDedicatedUi(section)) return;
  SECTION_HISTORY_TIMER = setTimeout(async () => {
    const out = await api(`/api/board/${DAY}/section-history?section=${encodeURIComponent(section)}`);
    if (seq !== SECTION_HISTORY_SEQ || $("#enId").value
        || $("#enSection").value.trim() !== section) return;
    if (out?.rows?.length) renderSectionHistory(out, expanded);
  }, 180);
}

async function copySelectedSectionHistory() {
  if (!SECTION_HISTORY) return;
  const ids = $$("#enSectionHistory .section-history-choice:checked").map(input => input.value);
  if (!ids.length) { showToast("اختر خدمة واحدة على الأقل", true); return }
  const button = $("#copySectionHistory");
  button.disabled = true;
  const out = await api(`/api/board/${DAY}/section-copy`, jsonReq("POST", {
    section: $("#enSection").value.trim(),
    source_day: SECTION_HISTORY.source_day,
    ids,
  }));
  if (!out) { button.disabled = false; return }
  closeModal("entryModal", true);
  showToast(`تمت إضافة ${countLabel(out.added, "خدمة")}، والخدمات التي تم تجاوزها: ${countLabel(out.skipped, "خدمة")}`);
  loadDay(DAY);
}

function openEntry(rowId, preset, duplicate = false) {
  const row = rowId ? findRow(rowId) : null;
  const editingId = duplicate ? "" : rowId || "";
  ENTRY_AFTER_ID = duplicate ? rowId : null;
  $("#enId").value = editingId;
  $("#entryTitle").textContent = duplicate ? "تكرار خدمة" : row ? "تعديل خانة" : "إضافة خانة";

  $("#enName").value = row?.name || "";
  fillSelect($("#enKind"), KINDS().map(x => [x, x]));
  $("#enKind").value = row?.kind || KINDS()[0] || "";
  // القايمة جاية من كل الأيام، والقسم الحالي بيتضاف لها وقت التعديل لو كان
  // هدفًا/كتلة ثابتة قديمة مستبعدة من الاقتراحات العامة. الـcombobox العام
  // بيفتح كل الاختيارات مهما كانت القيمة الحالية ويسمح باسم جديد كمان.
  const currentSection = row?.section || preset?.section || "";
  const sectionOptions = [...(BOARD.section_names || META.service_sections || [])];
  if (currentSection && !sectionOptions.includes(currentSection)) sectionOptions.push(currentSection);
  fillSelect($("#enSection"), sectionOptions.map(x => [x, x]));
  $("#enSection").value = currentSection || sectionOptions[1] || sectionOptions[0] || "";
  renderShiftToggle();
  syncShiftOptions(row?.shift ?? preset?.shift ?? SHIFTS()[0] ?? "");
  // الاختيار بيقتصر على اللي كانوا على القوة في يوم اللوحة المفتوح بس —
  // مش كل ضابط/فرد اتسجّل في السيستم يومًا. لو الخانة بتتعدّل ولسه فيها
  // شخص اتشال من القوة بعد كده، بيتضاف لقايمة الاختيار برضه (بدل ما
  // يختفي من غير ما ننبّه حد) عشان الحفظ ما يمسحوش من الخانة بالغلط.
  const roster = BOARD.roster || {officers: [], personnel: []};
  const withCurrent = (list, current) => {
    const extra = (current || []).filter(c => !list.some(p => p.id === c.id));
    return [...list, ...extra];
  };
  const currentOfficers = duplicate ? [] : row?.officers || [];
  const currentPersonnel = duplicate ? [] : row?.personnel || [];
  fillMulti($("#enOfficers"), withCurrent(roster.officers, currentOfficers),
            currentOfficers.map(o => o.id));
  fillMulti($("#enPersonnel"), withCurrent(roster.personnel, currentPersonnel),
            currentPersonnel.map(p => p.id));
  // الاختيار مقفول وراه checkbox — الخانة تنفع تفضل من غير ضابط أو فرد،
  // فالمربّعين دول بيبانوا بس لو الخانة فعلًا فيها رئاسة (تعديل) أو
  // المستخدم فعّلها بنفسه (إضافة).
  $("#enHasOfficers").checked = !!(row?.officer_command_required || row?.officers?.length);
  $("#enHasPersonnel").checked = !!(row?.personnel_command_required || row?.personnel?.length);
  syncCommandWraps();
  $("#conRows").innerHTML = (row?.conscripts || []).map(conRow).join("");
  $("#enConCount").value = row?.conscript_count || "";
  $("#enWeapon").value = row?.weapon || "";
  setTimeInputValue($("#enTime"), row?.time || "");
  const legacyTime = $("#enTimeLegacy");
  legacyTime.textContent = row?.time ? `النص القديم: ${row.time} — اختَر وقتًا جديدًا لتطبيعه.` : "";
  legacyTime.classList.toggle("hidden", !row?.time || !!$("#enTime").dataset.hhmm);
  $("#enParty").value = row?.party || "";
  $("#enMissionTransport").checked = !!row?.mission_transport;
  syncMissionTransportPick();
  $("#enNote").value = row?.note || "";
  // الإضافة بتفتح الأفراد والمجندين (أول حاجة بتتملى)، والتعديل بيفتح الأفراد
  // بس والباقي مطوي بملخصه — وأي قسم فيه خطأ بيتفتح لوحده وقت الحفظ.
  openEntrySections(row && !duplicate ? ["people"] : ["people", "conscripts"]);
  openModal("entryModal");
  queueSectionHistory(false);
}

function openEntrySections(keys) {
  $$("#entryForm [data-entry-sec]").forEach(sec => { sec.open = keys.includes(sec.dataset.entrySec); });
  syncEntrySummaries();
}
function revealEntrySection(key) {
  const sec = $(`#entryForm [data-entry-sec="${key}"]`);
  if (sec) sec.open = true;
}
function syncEntrySummaries() {
  const set = (key, text) => { const el = $(`#entryForm [data-entry-sum="${key}"]`); if (el) el.textContent = text; };
  const officers = $("#enHasOfficers").checked ? readMulti($("#enOfficers")).length : null;
  const personnel = $("#enHasPersonnel").checked ? readMulti($("#enPersonnel")).length : null;
  const people = [officers === null ? "" : `ضباط: ${officers || "شاغرة"}`, personnel === null ? "" : `أفراد: ${personnel || "شاغرة"}`].filter(Boolean);
  set("people", people.join(" · ") || "بدون رئاسة");
  const classes = $$("#conRows .req-row").filter(r => r.querySelector(".con-class")?.value.trim() || r.querySelector(".con-count")?.value);
  const conCount = parseInt($("#enConCount").value) || 0;
  set("conscripts", [classes.length ? countLabel(classes.length, "فئة") : "", conCount ? `العدد ${conCount}` : ""].filter(Boolean).join(" · ") || "لا يوجد");
  set("details", [$("#enWeapon").value.trim(), $("#enTime").value.trim(), $("#enParty").value.trim()].filter(Boolean).join(" · ") || "لم تُحدد");
  const note = $("#enNote").value.trim();
  set("notes", note ? (note.length > 40 ? `${note.slice(0, 40)}…` : note) : "لا توجد");
}
$("#entryForm").addEventListener("input", syncEntrySummaries);
$("#entryForm").addEventListener("change", syncEntrySummaries);
$("#entryForm").addEventListener("click", event => { if (event.target.closest("[data-action='removeConRow'], #addConRow")) requestAnimationFrame(syncEntrySummaries); });

function syncCommandWraps() {
  const officersOn = $("#enHasOfficers").checked, personnelOn = $("#enHasPersonnel").checked;
  $("#enOfficersWrap").classList.toggle("hidden", !officersOn);
  $("#enPersonnelWrap").classList.toggle("hidden", !personnelOn);
  $("#enHasOfficersPick").classList.toggle("is-on", officersOn);
  $("#enHasPersonnelPick").classList.toggle("is-on", personnelOn);
}
$("#enHasOfficers").addEventListener("change", syncCommandWraps);
$("#enHasPersonnel").addEventListener("change", syncCommandWraps);
function syncMissionTransportPick() {
  const allowed = ["داخلية", "خارجية"].includes($("#enKind").value);
  const input = $("#enMissionTransport");
  if (!allowed) input.checked = false;
  input.disabled = !allowed;
  $("#enMissionTransportPick").classList.toggle("is-on", input.checked);
  $("#enMissionTransportPick").classList.toggle("is-disabled", !allowed);
}
$("#enMissionTransport").addEventListener("change", syncMissionTransportPick);
$("#enTime").addEventListener("change", () => $("#enTimeLegacy").classList.toggle("hidden", !!$("#enTime").dataset.hhmm || !$("#enTime").value));

ACTIONS.openEntry = (id, extra) => openEntry(id || null, extra);
ACTIONS.duplicateEntry = id => openEntry(id, {section: findRow(id)?.section}, true);

async function deleteService(id, name) {
  if (!(await confirmDialog({
    title: "حذف الخدمة من اليومية",
    body: `ستُحذف خدمة «${name}» من يومية ${fmt(DAY)} نهائيًا ولا يمكن التراجع عن ذلك.`,
    confirmLabel: "حذف الخدمة",
    danger: true,
  }))) return;
  if (await api(`/api/assignments/${DAY}/${encodeURIComponent(id)}`, {method: "DELETE"})) {
    showToast("تم الحذف"); loadDay(DAY);
  }
}
ACTIONS.deleteEntry = (id, extra) => deleteService(id, extra.name);

async function moveService(id, direction) {
  if (MOVING_ROW) return;
  MOVING_ROW = true;
  SELECTED_ROW_ID = id;
  const out = await api(`/api/assignments/${DAY}/${encodeURIComponent(id)}/move`,
                        jsonReq("POST", {direction}));
  MOVING_ROW = false;
  if (!out) return;
  BOARD = out;
  render();
  renderConfirmBadge();
  requestAnimationFrame(() => selectService(id, {scroll: true, focus: true}));
}
ACTIONS.moveEntry = (id, extra) => moveService(id, extra.direction);
ACTIONS.removeConRow = (id, extra, el) => el.closest(".req-row").remove();

$("#addConRow").onclick = () => $("#conRows").insertAdjacentHTML("beforeend", conRow({}));
$("#enKind").addEventListener("change", () => { syncShiftOptions(); syncMissionTransportPick(); });
$("#enSection").addEventListener("input", () => queueSectionHistory(true));
$("#enSection").addEventListener("change", () => queueSectionHistory(true));

// خانة شاغرة مطابقة لخانة شاغرة موجودة (اسم/قسم/تصنيف/فترة) غالبًا ضغطة
// حفظ اتكررت — السيرفر بيرجّع 409 `possible_duplicate`، فنسأل مرة واحدة
// ونعيد الطلب بـ`allow_duplicate` لو التكرار مقصود فعلًا.
async function addService(body) {
  let twin = null;
  const out = await api(`/api/assignments/${DAY}`, {...jsonReq("POST", body), onError: b => {
    if (b && b.code === "possible_duplicate") { twin = b; return true; }
    return false;
  }});
  if (out || !twin) return out;
  if (!(await confirmDialog({
    title: "خانة مكررة؟",
    body: `توجد بالفعل خانة شاغرة «${body.name}» بنفس القسم والتصنيف والفترة في يومية ${fmt(DAY)}. هل تريد إضافة خانة أخرى مطابقة؟`,
    confirmLabel: "إضافة على أي حال",
  }))) return null;
  return api(`/api/assignments/${DAY}`, jsonReq("POST", {...body, allow_duplicate: true}));
}

$("#entryForm").onsubmit = async e => {
  e.preventDefault();
  const officerIds = commandIds($("#enHasOfficers"), $("#enOfficers"), "الضابط");
  if (officerIds === null) { revealEntrySection("people"); return; }
  const personnelIds = commandIds($("#enHasPersonnel"), $("#enPersonnel"), "الفرد");
  if (personnelIds === null) { revealEntrySection("people"); return; }
  const conscripts = $$("#conRows .req-row").map(r => ({
    class: r.querySelector(".con-class").value.trim(),
    count: parseInt(r.querySelector(".con-count").value) || 0,
  })).filter(c => c.class || c.count);
  const body = {
    name: $("#enName").value.trim(),
    kind: $("#enKind").value,
    section: $("#enSection").value.trim(),
    shift: selectedShift(),
    officer_ids: officerIds,
    personnel_ids: personnelIds,
    officer_command_required: $("#enHasOfficers").checked,
    personnel_command_required: $("#enHasPersonnel").checked,
    conscripts,
    conscript_count: parseInt($("#enConCount").value) || 0,
    weapon: $("#enWeapon").value.trim(),
    time: $("#enTime").dataset.hhmm || $("#enTime").value.trim(),
    party: $("#enParty").value.trim(),
    mission_transport: $("#enMissionTransport").checked,
    note: $("#enNote").value.trim(),
  };
  const id = $("#enId").value;
  if (!id && ENTRY_AFTER_ID) body.after_id = ENTRY_AFTER_ID;
  const out = id
    ? await api(`/api/assignments/${DAY}/${encodeURIComponent(id)}`, jsonReq("PATCH", body))
    : await addService(body);
  if (!out) return;
  SELECTED_ROW_ID = out.id;
  closeModal("entryModal", true); showToast(id ? "تم حفظ التعديلات" : "تمت الإضافة");
  loadDay(DAY);
};

/* ---------- تعيين ضابط بهدف/فترة كتلة ثابتة ----------
   الأهداف والكتل الثابتة قوائم مقفولة — التعديل الوحيد هو مين معيّن،
   فمودال منفصل صغير بدل مودال الخانة العام (مالوش تصنيف ولا قوام).
   المودال والفورم متشاركين بين الاتنين، والفرق بس نقطة الحفظ
   (`#tgEndpoint`) وظهور ملاحظة قائد الهدف. */
function _openAssignModal(endpoint, title, extra, showCommanderNote, allowSplit = showCommanderNote) {
  const roster = BOARD.roster || {officers: []};
  const current = (extra.officers || []).filter(c => !roster.officers.some(p => p.id === c.id));
  $("#tgEndpoint").value = endpoint;
  $("#targetModalTitle").textContent = title;
  $("#tgCommanderNote").classList.toggle("hidden", !showCommanderNote);
  const choices = [...roster.officers, ...current];
  fillMulti($("#tgOfficers"), choices, (extra.officers || []).map(o => o.id));
  // تقسيم التغطية بالوقت للأهداف والمعسكر الفرعي بس (مش ضابط عظيم/أمن الإدارة)
  $("#tgSplitWrap").classList.toggle("hidden", !allowSplit);
  $("#tgDepartmentMode").classList.add("hidden");
  $("#tgSplit").closest("label").classList.remove("hidden");
  $("#tgOfficers").closest("label").classList.remove("hidden");
  const [first, second] = extra.periods || [];
  const pick = (el, chosen) => {
    el.innerHTML = choices.map(p =>
      `<option value="${esc(p.id)}" ${p.id === chosen ? "selected" : ""}>${esc(nameOf()(p))}</option>`).join("");
    if (!chosen) el.selectedIndex = -1;
  };
  pick($("#tgFirst"), first?.officer_id);
  pick($("#tgSecond"), second?.officer_id);
  setTimeInputValue($("#tgSplitAt"), first?.until || "");
  $("#tgFirstLabel").value = first?.label || "";
  $("#tgSecondLabel").value = second?.label || "";
  const textMode = !!(first?.label || second?.label);
  $("#tgSplitByTime").checked = !textMode;
  $("#tgSplitByText").checked = textMode;
  $("#tgSplit").checked = !!(first && second);
  syncSplitFields();
  openModal("targetModal");
}

function syncSplitFields() {
  const on = $("#tgSplit").checked;
  const textMode = $("#tgSplitByText").checked;
  $("#tgSplitMode").classList.toggle("hidden", !on);
  $("#tgSplitFields").classList.toggle("hidden", !on);
  $("#tgSplitTimeField").classList.toggle("hidden", textMode);
  $("#tgSplitTextFirstField").classList.toggle("hidden", !textMode);
  $("#tgSplitTextSecondField").classList.toggle("hidden", !textMode);
  $("#tgOfficers").closest("label").classList.toggle("hidden", on);
}
$("#tgSplit").addEventListener("change", syncSplitFields);
$("#tgSplitMode").querySelectorAll("input").forEach(input => input.addEventListener("change", syncSplitFields));

// «لحين …» للضابط الأول اختياري؛ لو كُتب الحدث فيه اقترح «عقب …» للثاني مرة
// واحدة (الأول يفضل زي ما اتكتب). الضروري هو «عقب …» بس.
$("#tgFirstLabel").addEventListener("change", () => {
  const first = $("#tgFirstLabel").value.trim();
  const second = $("#tgSecondLabel").value.trim();
  const event = first.replace(/^لحين\s+/, "").trim();
  if (!event || second) return;
  $("#tgSecondLabel").value = `عقب ${event}`;
});

function openTargetAssign(name, extra) {
  _openAssignModal(`/api/board/${DAY}/target/${encodeURIComponent(name)}`,
                   `تعيين هدف «${name}»`, extra, true);
}
ACTIONS.openTargetAssign = (name, extra) => openTargetAssign(name, extra);

function openSlotAssign(section, extra) {
  _openAssignModal(
    `/api/board/${DAY}/slot/${encodeURIComponent(section)}/${encodeURIComponent(extra.shift)}`,
    `تعيين «${section}» (${extra.shift})`, extra, false, section === SUBCAMP_SECTION);
}
ACTIONS.openSlotAssign = (section, extra) => openSlotAssign(section, extra);

function openDepartmentDeputyAssign(deptId, extra) {
  const currentOfficers = extra.coverage_source === "deputy" || extra.mode === "split"
    ? (extra.officers || []) : [];
  _openAssignModal(
    `/api/board/${DAY}/department/${encodeURIComponent(deptId)}/coverage`,
    `تغطية «${extra.name || ""}»`, {...extra, officers: currentOfficers}, false, true);
  $("#tgDepartmentMode").classList.remove("hidden");
  $("#tgSplit").closest("label").classList.add("hidden");
  const mode = extra.mode === "split" ? "split" :
    extra.coverage_source === "deputy" ? "deputy" : "default";
  $("#tgDepartmentMode").querySelector(`[value="${mode}"]`).checked = true;
  syncDepartmentMode();
}
ACTIONS.openDepartmentDeputyAssign = (deptId, extra) => openDepartmentDeputyAssign(deptId, extra);

function syncDepartmentMode() {
  if ($("#tgDepartmentMode").classList.contains("hidden")) return;
  const mode = $("#tgDepartmentMode").querySelector("input:checked")?.value || "default";
  $("#tgSplitWrap").classList.toggle("hidden", mode !== "split");
  $("#tgSplit").checked = mode === "split";
  syncSplitFields();
  $("#tgOfficers").closest("label").classList.toggle("hidden", mode !== "deputy");
}
$("#tgDepartmentMode").querySelectorAll("input").forEach(input => input.addEventListener("change", syncDepartmentMode));

document.addEventListener("change", async event => {
  const input = event.target.closest("[data-dept-dedicated]");
  if (!input) return;
  const out = await api(`/api/board/${DAY}/department/${encodeURIComponent(input.dataset.deptId)}/dedicated`,
    jsonReq("PATCH", {officer_id: input.dataset.officerId, dedicated: input.checked}));
  if (!out) { input.checked = !input.checked; return; }
  BOARD = out; render(); showToast("تم تحديث تفرغ ضابط القسم");
});

$("#targetForm").onsubmit = async e => {
  e.preventDefault();
  const endpoint = $("#tgEndpoint").value;
  const body = {officer_ids: readMulti($("#tgOfficers"))};
  const isDepartment = endpoint.includes("/department/");
  if (isDepartment) {
    body.mode = $("#tgDepartmentMode").querySelector("input:checked")?.value || "default";
    if (body.mode === "deputy" && body.officer_ids.length !== 1) {
      showToast("اختر ضابطًا واحدًا يتولى القسم بدلًا من الرئيس", true); return;
    }
    if (body.mode === "default") body.officer_ids = [];
  }
  if (!$("#tgSplitWrap").classList.contains("hidden")) {
    if ($("#tgSplit").checked) {
      const first = $("#tgFirst").value, second = $("#tgSecond").value;
      if (!first || !second || first === second) { showToast("اختر ضابطين مختلفين للتقسيم", true); return; }
      if ($("#tgSplitByText").checked) {
        const firstLabel = $("#tgFirstLabel").value.trim();
        const secondLabel = $("#tgSecondLabel").value.trim();
        if (!secondLabel) { showToast("اكتب وصف «عقب …» للضابط الثاني", true); return; }
        body.periods = [{officer_id: first, label: firstLabel},
                        {officer_id: second, label: secondLabel}];
      } else {
        const at = $("#tgSplitAt").dataset.hhmm;
        if (!at) { showToast("اختر وقت التقسيم من لوحة الساعة", true); return; }
        body.periods = [{officer_id: first, until: at}, {officer_id: second, from: at}];
      }
      body.officer_ids = [first, second];
    } else {
      body.periods = [];   // إلغاء أي تقسيم قديم صراحةً
    }
  }
  const out = await api($("#tgEndpoint").value, jsonReq("PUT", body));
  if (!out) return;
  BOARD = out; closeModal("targetModal", true); showToast("تم الحفظ"); render();
};

/* ---------- حفظ ↔ تأكيد ----------
   الحفظ بيكتب في اليومية على طول وبيظهر في كل العروض (يومية الضباط، دفتر
   ٤٣، اعداد الخدمات) — بس مابيسجّلش حاجة. التأكيد هو اللي بيعتمد الوضع
   الحالي ويسجّل الفرق عن آخر تأكيد في سجل التغييرات بلحظة الضغط. */
/* ---------- حالة التأكيد ----------
   الحفظ بيكتب في اليومية فورًا، لكن سجل التغييرات بيتسجّل بس عند «تأكيد
   اليومية». الحالة دي كانت شارة صغيرة في آخر الشريط، فالتعديلات كانت
   بتضيع من السجل بسهولة؛ بقت شريط واضح فوق اللوحة، وزرار التأكيد بيبقى
   الإجراء الأساسي طول ما فيه حاجة ما اتأكدتش، والخروج من الصفحة بيسأل. */
let SESSION_EDITS = false;   // تعديلات اتعملت في الجلسة دي على اليوم المعروض
document.addEventListener("api:mutated", e => {
  const url = e.detail?.url || "";
  if (url.includes("/confirm")) SESSION_EDITS = false;
  else if (!url.includes("/day-status/")) SESSION_EDITS = true;
});
const needsConfirm = () => {
  const c = BOARD?.confirm;
  return !!c && (c.pending || (!c.confirmed && c.count > 0));
};
const hhmm = at => (at || "").split("T")[1]?.slice(0, 5) || "";

function renderConfirmBadge() {
  const c = BOARD?.confirm;
  const bar = $("#confirmBar");
  if (!bar) return;
  if (!c || (!c.confirmed && !c.count)) { bar.innerHTML = ""; return }
  if (!c.confirmed) {
    bar.innerHTML = `<div class="confirm-bar warn">${icon("alert")}
      <span><b>لم تُؤكَّد يومية ${dayName(DAY)} ${fmt(DAY)} بعد</b> — التغييرات لا تُسجَّل في سجل التغييرات قبل التأكيد.</span>
      <button type="button" class="primary" data-confirm-day>${icon("check")} تأكيد اليومية</button></div>`;
  } else if (c.pending) {
    bar.innerHTML = `<div class="confirm-bar warn">${icon("alert")}
      <span><b>توجد تعديلات بعد آخر تأكيد</b> (الساعة ${esc(hhmm(c.at))}).</span>
      <button type="button" class="primary" data-confirm-day>${icon("check")} تأكيد التعديلات</button></div>`;
  } else {
    bar.innerHTML = `<div class="confirm-bar ok">${icon("check")}
      <span>اليومية مؤكدة الساعة ${esc(hhmm(c.at))}${c.by ? ` — ${esc(c.by)}` : ""}</span></div>`;
  }
}
document.addEventListener("click", e => {
  if (e.target.closest("[data-confirm-day]")) confirmCurrentDay();
});
window.addEventListener("beforeunload", e => {
  if (SESSION_EDITS && needsConfirm()) { e.preventDefault(); e.returnValue = ""; }
});
/* الانتقال ليوم تاني وفيه تعديلات ما اتأكدتش بيسأل الأول */
async function switchDay(day) {
  if (day !== DAY && SESSION_EDITS && needsConfirm()) {
    const go = await confirmDialog({
      title: "اليومية غير مؤكدة",
      body: `عدّلت يومية ${fmt(DAY)} ولم تؤكّدها بعد؛ لن تُسجَّل التعديلات في سجل التغييرات قبل التأكيد.`,
      confirmLabel: "الانتقال دون تأكيد",
    });
    if (!go) { $("#dutyDate").value = DAY; return false; }
    SESSION_EDITS = false;
  }
  await loadDay(day);
  return true;
}

async function confirmCurrentDay() {
  const c = BOARD?.confirm;
  const extra = c?.confirmed && !c.pending
    ? " لم تُجرَ تغييرات منذ آخر تأكيد، وسيُسجَّل هذا الإجراء بوصفه إعادة تأكيد."
    : "";
  const uncovered = (BOARD?.sections || [])
    .flatMap(section => section.departments || [])
    .filter(dept => dept.missing_coverage)
    .map(dept => dept.name);
  const coverageWarning = uncovered.length
    ? ` تنبيه: الأقسام التالية بدون تغطية: ${uncovered.join("، ")}. يمكن تأكيد اليومية مع بقائها كذلك.`
    : "";
  if (!(await confirmDialog({
    title: "تأكيد اليومية",
    body: `هل تريد تأكيد يومية ${dayLabel(DAY)}؟ سيتم تسجيل التغييرات الحالية في سجل التغييرات.${extra}${coverageWarning}`,
    confirmLabel: "تأكيد اليومية",
  }))) return;
  const out = await api(`/api/board/${DAY}/confirm`, jsonReq("POST", {}));
  if (!out) return;
  showToast(out.first ? "تم تأكيد اليومية لأول مرة"
            : out.changes ? `تم تأكيد اليومية — سُجِّل ${countLabel(out.changes, "تغيير")}`
            : "تم تأكيد اليومية — دون تغييرات");
  loadDay(DAY);
}

async function confirmAllUnconfirmed() {
  const list = await api("/api/board/unconfirmed");
  if (!list || !list.count) { showToast("كل اليوميات المسجلة مؤكدة بالفعل"); return; }
  const days = list.days.map(x => x.day);
  const uncoveredDays = list.days.filter(x => x.missing_departments?.length);
  const coverageWarning = uncoveredDays.length
    ? ` تنبيه: ${countLabel(uncoveredDays.length, "يومية")} بها أقسام بدون تغطية، وستُؤكَّد كما هي.`
    : "";
  if (!(await confirmDialog({
    title: "تأكيد اليوميات غير المؤكدة",
    body: "سيتم تأكيد " + countLabel(days.length, "يومية") + " مسجلة. هذا الإجراء يثبت اللقطات الحالية في سجل التغييرات، ويمكن أن يشمل أيامًا سابقة." + coverageWarning,
    confirmLabel: "تأكيد الكل",
  }))) return;
  const out = await api("/api/board/confirm-unconfirmed", jsonReq("POST", {days}));
  if (!out) return;
  SESSION_EDITS = false;
  showToast("تم تأكيد " + countLabel(out.count || 0, "يومية"));
  await loadDay(DAY);
}

async function loadDailyFilesStatus() {
  const out = await api(`/api/day-files/${DAY}`); if (!out) return;
  const stamp = out.last_generated ? new Date(out.last_generated).toLocaleTimeString("ar-EG", {hour:"2-digit", minute:"2-digit"}) : "—";
  const node = $("#dailyFilesStatus"); if (node) node.textContent = `آخر تحديث للملفات: ${stamp} · ${(out.files || []).length} ملفات`;
}

$("#btnRefreshFiles").onclick = async () => {
  if (!(await confirmDialog({title: "تحديث الملفات", body: `تحديث ملفات يومية ${dayLabel(DAY)}؟`, confirmLabel: "تحديث الملفات"}))) return;
  const out = await api(`/api/day-files/${DAY}/refresh`, {...jsonReq("POST", {}), timeoutMs: 120000, loadingLabel: "تحديث الملفات"});
  if (!out) return;
  const failed = Object.entries(out.results || {}).filter(([, value]) => !value.ok);
  const good = Object.values(out.results || {}).filter(value => value.ok).length;
  showToast(failed.length ? `تم تحديث ${good} ملفات؛ فشل: ${failed.map(([kind, value]) => `${kind}: ${value.error}`).join("، ")}` : `تم تحديث ${good} ملفات` , !!failed.length);
  loadDailyFilesStatus();
};
$("#btnConfirmAll").onclick = confirmAllUnconfirmed;

/* ---------- تنقّل الأيام ---------- */
async function loadDay(day) {
  const b = await api(`/api/board/${day}`); if (!b) { UI.regionError("#matchBoard", {message:"تعذر تحميل اليومية التفصيلية.", retry:()=>loadDay(day)}); return; }
  UI.regionReady("#matchBoard");
  if (DAY && day !== DAY) { SELECTED_ROW_ID = null; NOTE_EDIT_ID = null; }
  BOARD = b; DAY = day; $("#dutyDate").value = day; setPageDay(day); render();
  renderRestStrip($("#restStrip"), day);
  renderConfirmBadge();
  loadDayStatus();
  loadDailyFilesStatus();
}
const shiftDay = n => switchDay(addDays(DAY || curDate(), n));
$("#dayPrev").onclick = () => shiftDay(-1);
$("#dayNext").onclick = () => shiftDay(1);
$("#dayToday").onclick = () => switchDay(curDate());
$("#dutyDate").onchange = () => switchDay($("#dutyDate").value);
$("#btnShortcuts").onclick = () => openModal("shortcutsModal");

/* اختصارات اللوحة بتشتغل على الصف المختار، وبالحروف الفيزيائية (`code`)
   عشان مكان المفتاح يفضل ثابت حتى لو لوحة المفاتيح عربي. */
function selectableRows() {
  const seen = new Set();
  return $$("#matchBoard tr[data-service-id]").filter(row => {
    if (seen.has(row.dataset.serviceId)) return false;
    seen.add(row.dataset.serviceId);
    return true;
  });
}

function stepSelection(delta) {
  const rows = selectableRows();
  if (!rows.length) return;
  let index = rows.findIndex(row => row.dataset.serviceId === SELECTED_ROW_ID);
  if (index < 0) index = delta > 0 ? -1 : rows.length;
  index = Math.max(0, Math.min(rows.length - 1, index + delta));
  selectService(rows[index].dataset.serviceId, {scroll: true, focus: true});
}

function focusIsInteractive(target) {
  return target?.isContentEditable || !!target?.closest?.(
    'button, a[href], input, select, textarea, [contenteditable], [role="menuitem"], [role="menu"], ' +
    '[role="option"], [role="tab"], [role="combobox"]'
  );
}

function shortcutPopupOpen() {
  return !rowMenuPop.classList.contains("hidden")
    || !comboPop.classList.contains("hidden")
    || !datePopover.classList.contains("hidden");
}

document.addEventListener("keydown", e => {
  const entryOpen = !$("#entryModal").classList.contains("hidden");
  if (entryOpen && e.ctrlKey && e.key === "Enter") {
    e.preventDefault();
    $("#entryForm").requestSubmit();
    return;
  }
  if ($$(".modal:not(.hidden)").length || focusIsInteractive(e.target)
      || shortcutPopupOpen() || e.defaultPrevented) return;

  const moveCombo = (e.ctrlKey && e.altKey && !e.shiftKey)
    || (e.altKey && e.shiftKey && !e.ctrlKey);
  if (moveCombo && (e.code === "ArrowUp" || e.code === "ArrowDown")) {
    e.preventDefault();
    if (SELECTED_ROW_ID) moveService(SELECTED_ROW_ID, e.code === "ArrowUp" ? "up" : "down");
    return;
  }
  if (e.ctrlKey || e.altKey || e.metaKey) return;

  if (e.code === "ArrowUp" || e.code === "ArrowDown") {
    e.preventDefault();
    stepSelection(e.code === "ArrowUp" ? -1 : 1);
  } else if (e.code === "Enter" || e.code === "KeyE") {
    if (!SELECTED_ROW_ID) return;
    e.preventDefault(); openEntry(SELECTED_ROW_ID);
  } else if (e.code === "KeyD") {
    if (!SELECTED_ROW_ID) return;
    e.preventDefault(); openEntry(SELECTED_ROW_ID, {section: findRow(SELECTED_ROW_ID)?.section}, true);
  } else if (e.code === "Delete") {
    if (!SELECTED_ROW_ID) return;
    e.preventDefault(); deleteService(SELECTED_ROW_ID, findRow(SELECTED_ROW_ID)?.label || "الخدمة");
  } else if (e.code === "KeyN") {
    e.preventDefault();
    openEntry(null, {section: findRow(SELECTED_ROW_ID)?.section || "الخدمات الطارئة"});
  } else if (e.code === "PageUp" || e.code === "PageDown") {
    e.preventDefault(); shiftDay(e.code === "PageUp" ? -1 : 1);
  } else if (e.code === "ArrowRight" || e.code === "ArrowLeft") {
    // الواجهة عربية (RTL): «السابق» على اليمين و«التالي» على اليسار
    e.preventDefault(); shiftDay(e.code === "ArrowRight" ? -1 : 1);
  } else if (e.code === "KeyT") {
    e.preventDefault(); switchDay(curDate());
  } else if (e.shiftKey && e.code === "Slash") {
    e.preventDefault(); openModal("shortcutsModal");
  }
});

/* إغلاق اليوم: أي يوم فات بيتقفل لوحده الساعة ١٢ بالليل، والقفل بالإيد
   لليوم الحالي بس (قفل بدري). يوم مقفول بيرفض أي تعديل من الباك إند
   (409) — الزراير هنا واجهة، الحارس الحقيقي في السيرفر.
   الفتح الاستثنائي صالح النهاردة بس وبعدين اليوم بيرجع يتقفل تلقائي. */
async function loadDayStatus() {
  const day = DAY;
  const s = await api(`/api/day-status/${day}`);
  if (!s || day !== DAY) return;
  if (BOARD && BOARD.board_notes_editable === s.closed) {
    BOARD.board_notes_editable = !s.closed;
    NOTE_EDIT_ID = null;
    render();
  }
  const badge = $("#dayLockBadge");
  const dayAction=$("#boardDayAction");
  dayAction.innerHTML="";
  if (s.closed) {
    const why = s.auto ? "أُغلق تلقائيًا الساعة 12 ليلًا"
                       : `أُغلق يدويًا${s.closed_by ? " — " + s.closed_by : ""}`;
    badge.innerHTML = `<span class="chip err" title="${esc(why)}">${icon("lock")} مغلق</span>`;
    dayAction.innerHTML=`<button class="action-menu-item" id="btnReopenDay">فتح استثنائي</button>`;
    $("#btnReopenDay").onclick = reopenDay;
  } else if (s.reopened) {
    badge.innerHTML = `<span class="chip taq"
        title="الفتح الاستثنائي صالح لليوم فقط — سيُغلق اليوم تلقائيًا الساعة 12">
        ${icon("unlock")} مفتوح استثنائيًا اليوم</span>`;
  } else if (s.stage === "not_open") {
    badge.innerHTML = `<span class="chip w" title="يوم قادم — لم يحن دوره بعد، ويُسمح بالتجهيز المسبق">
        ${icon("clock")} لم يُفتح بعد</span>`;
    dayAction.innerHTML=`<button class="action-menu-item" id="btnCloseDay" title="إغلاق اليوم مسبقًا قبل حلول دوره">إغلاق اليوم مبكرًا</button>`;
    $("#btnCloseDay").onclick = closeDay;
  } else {
    badge.innerHTML = `<span class="chip on" title="اليوم — مفتوح للتعديل"><span class="status-dot ok" aria-hidden="true"></span> مفتوح</span>`;
    dayAction.innerHTML=`<button class="action-menu-item" id="btnCloseDay"
      title="يُغلق اليوم تلقائيًا الساعة 12 ليلًا — هذا الزر للإغلاق المبكر">إغلاق اليوم مبكرًا</button>`;
    $("#btnCloseDay").onclick = closeDay;
  }
}
async function closeDay() {
  if (!(await confirmDialog({
    title: "إغلاق اليومية مبكرًا",
    body: `سيُغلق يوم ${dayLabel(DAY)}، وسيتطلب أي تعديل لاحق فتحًا استثنائيًا.`,
    confirmLabel: "إغلاق اليوم",
    danger: true,
  }))) return;
  if (!(await api(`/api/day-status/${DAY}/close`, jsonReq("POST", {})))) return;
  showToast("أُغلق اليوم"); loadDayStatus();
}
async function reopenDay() {
  const reason = await reasonDialog({
    title: "فتح اليومية استثنائيًا",
    body: `سيُفتح يوم ${dayLabel(DAY)} للتعديل حتى نهاية اليوم الحالي فقط، وسيُسجَّل السبب في سجل التغييرات.`,
    label: "سبب الفتح الاستثنائي",
    confirmLabel: "فتح اليوم",
  });
  if (!reason) return;
  if (!(await api(`/api/day-status/${DAY}/reopen`, jsonReq("POST", {reason})))) return;
  showToast("فُتح اليوم — حتى نهاية اليوم"); loadDayStatus();
}

/* تنبيه تسليم واستلام: مين هيبدأ راحته بكرة (تقصيرته النهاردة) وكان
   بيشتغل إيه، عشان يتكلّف بديل — من غير ما ننسخ التكليفات تلقائي. */
$("#dayTomorrow").onclick = async () => {
  const today = curDate(), tmr = addDays(today, 1);
  if (!(await switchDay(tmr))) return;
  // الكارت القديم بيتشال الأول — الضغط مرتين كان بيكدّس نسخ متطابقة فوق بعض
  $$("#matchBoard .handover-card").forEach(el => el.remove());
  const boot = await api("/api/bootstrap/dashboard");
  const leaving = (boot?.alerts || []).filter(a => a.taqseera_date === today);
  if (!leaving.length) return;
  const todayBoard = await api(`/api/board/${today}`);
  const rows = leaving.map(a => {
    let service = "بدون خدمة مسجلة اليوم";
    for (const sec of todayBoard?.sections || []) {
      const hit = sec.rows.find(r => (r.officers || []).some(o => o.id === a.id));
      if (hit) { service = hit.label; break }
    }
    return `<li><span class="a-name">${esc(a.role)} / ${esc(a.name)}</span>
      <span class="a-mid">في راحة (${esc(a.type)}) اعتبارًا من غدٍ</span>
      <span class="a-rest">كان يعمل: ${esc(service)}</span></li>`;
  });
  $("#matchBoard").insertAdjacentHTML("afterbegin", `<div class="alert-card handover-card">
    <div class="alert-head"><span class="alert-ico">${icon("arrow-end","ico-lg")}</span><strong>تسليم واستلام غدًا</strong>
      <span class="muted">عدد الضباط الذين ستبدأ راحتهم غدًا: ${leaving.length} — يحتاجون إلى تكليف بديل على خدمتهم</span></div>
    <ul class="alert-list">${rows.join("")}</ul></div>`);
};

async function load() {
  const d = await bootstrap();
  if (!d) { UI.regionError("#matchBoard", {message:"تعذر تهيئة اليومية التفصيلية.", retry:load}); return; }
  const days = d.days || [];
  loadDay(workDay());
}
load();
