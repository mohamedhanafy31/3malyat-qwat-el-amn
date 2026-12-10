/* إدارة الأقسام والمناصب — قيادة الإدارة + دليل الأقسام المؤرخ. */
let DEPTS = null;
let DEPTS_DAY = "";
let DRAFT = [];
let PROPOSALS_DISMISSED = false;
let DEPT_BUCKET = "active";

$("#exportDepartments").onclick = () => {
  const params = new URLSearchParams({day: DEPTS_DAY || curDate()});
  previewExport(`/api/departments/export.docx?${params}`, "الأقسام والمناصب");
};

// معرّفة في force.js وboard.js بس — الصفحة دي بتستخدمها لتعديل أعضاء القسم ومجموعات القيادة
const readMulti = el => [...el.selectedOptions].map(o => o.value);

const officerOptionLabel = o => `${o.role ? o.role + "/ " : ""}${o.name}${o.post ? " — " + o.post : ""}`;

function cloneDraft(items, proposed = false) {
  return (items || []).map(item => ({
    id: item.id || "",
    name: item.name || "",
    head_id: item.head_id || "",
    head: item.head || null,
    member_ids: [...(item.member_ids || [])],
    members: [...(item.members || [])],
    retired: !!item.retired,
    created_on: item.created_on || "",
    _proposed: proposed,
  }));
}

function normKey(value) {
  return String(value || "").trim().replace(/\s+/g, " ")
    .replace(/[أإآ]/g, "ا").replace(/ة/g, "ه");
}

function renderLeadership() {
  const box = $("#leadershipSlots");
  if (!box || !DEPTS) return;
  const officers = DEPTS.officers || [];
  const cmd = DEPTS.command || {};
  const groups = DEPTS.command_groups || {};
  const byId = new Map(officers.map(o => [o.id, o]));
  const historical = DEPTS_DAY < (META.today || curDate());

  box.innerHTML = `
    <div class="cmd-slots">${COMMAND_ROLES().map(role => {
      const cur = cmd[role] || "";
      return `<label class="cmd-slot"><span class="cmd-role">${esc(role)}</span>
        <select data-cmd-role="${esc(role)}" aria-label="${esc(role)}" ${historical ? "disabled" : ""}>
          <option value="">— غير محدد —</option>
          ${officers.map(o => `<option value="${esc(o.id)}" ${o.id === cur ? "selected" : ""}>${esc(o.role)} / ${esc(o.name)}</option>`).join("")}
        </select></label>`;
    }).join("")}</div>
    <div class="cmd-slots">${GROUP_ROLES().map(role => {
      const ids = groups[role] || [];
      const names = ids.map(oid => {
        const p = byId.get(oid);
        return p ? `${esc(p.role)} / ${esc(p.name)}` : "";
      }).filter(Boolean).join("، ");
      return `<label class="cmd-slot"><span class="cmd-role">${esc(role)}${names ? ` <small class="cmd-role-count">(${ids.length})</small>` : ""}</span>
        <div class="cmd-group-pick">
          <select data-group-role="${esc(role)}" multiple size="3" aria-label="${esc(role)}" ${historical ? "disabled" : ""}>
            ${officers.map(o => `<option value="${esc(o.id)}" ${ids.includes(o.id) ? "selected" : ""}>${esc(o.role)} / ${esc(o.name)}</option>`).join("")}
          </select>
          <button type="button" class="mini ok" data-save-group="${esc(role)}" ${historical ? "disabled" : ""}>حفظ</button>
        </div>
        ${names ? `<span class="cmd-now">${names}</span>` : ""}</label>`;
    }).join("")}</div>`;

  upgradeSelects(box);
  box.querySelectorAll("[data-cmd-role]").forEach(sel => {
    sel.onchange = async () => {
      const out = await api("/api/command", jsonReq("PATCH", {
        [sel.dataset.cmdRole]: sel.value || null,
        day: DEPTS_DAY,
        revision: DEPTS.revision,
      }));
      if (!out) { renderLeadership(); return; }
      showToast("تم تحديث القيادة");
      await loadDepartments(DEPTS_DAY);
    };
  });
  box.querySelectorAll("[data-save-group]").forEach(btn => {
    btn.onclick = async () => {
      const role = btn.dataset.saveGroup;
      const sel = box.querySelector(`[data-group-role="${CSS.escape(role)}"]`);
      const out = await api("/api/command-groups", jsonReq("PATCH", {
        [role]: readMulti(sel),
        day: DEPTS_DAY,
        revision: DEPTS.revision,
      }));
      if (!out) return;
      showToast("تم تحديث القيادة");
      await loadDepartments(DEPTS_DAY);
    };
  });
}

function headOptions(selectedId) {
  return [`<option value="">— شاغر (بدون رئيس) —</option>`,
    ...(DEPTS.officers || []).map(o =>
      `<option value="${esc(o.id)}" ${o.id === selectedId ? "selected" : ""}>${esc(officerOptionLabel(o))}</option>`)
  ].join("");
}

function memberOptions(selectedIds) {
  const chosen = new Set(selectedIds || []);
  return (DEPTS.officers || []).map(o =>
    `<option value="${esc(o.id)}" ${chosen.has(o.id) ? "selected" : ""}>${esc(officerOptionLabel(o))}</option>`
  ).join("");
}

function deptRowHtml(item, idx, historical) {
  const retired = !!item.retired;
  return `<tr data-idx="${idx}" class="${retired ? "is-retired" : ""}">
    <td class="dept-name-cell" data-label="اسم القسم">
      <input type="text" class="select dept-name-input" maxlength="80"
        value="${esc(item.name)}" placeholder="اسم القسم (مثل: قسم التعيينات)"
        aria-label="اسم القسم ${idx + 1}" ${historical || retired ? "disabled" : ""}>
    </td>
    <td class="dept-head-cell" data-label="رئيس القسم">
      ${retired ? `<span class="dept-archived-person">${item.head ? esc(officerOptionLabel(item.head)) : "—"}</span>`
        : `<select class="select select-officer dept-head-select" aria-label="رئيس ${esc(item.name || "القسم")}" ${historical ? "disabled" : ""}>
        ${headOptions(item.head_id)}</select>`}
    </td>
    <td class="dept-members-cell" data-label="أعضاء القسم">
      ${retired ? `<span class="dept-archived-person">${(item.members || []).length
        ? item.members.map(officerOptionLabel).map(esc).join("، ") : "—"}</span>`
        : `<select class="select dept-members-select" multiple size="3" aria-label="أعضاء ${esc(item.name || "القسم")}" ${historical ? "disabled" : ""}>
        ${memberOptions(item.member_ids)}</select>`}
    </td>
    <td class="dept-state-cell" data-label="الحالة"><span class="chip done">ثابت</span></td>
    <td class="col-actions" data-label="الإجراء">
      <div class="actions">
        ${retired
          ? `<button type="button" class="mini ok" data-readd-row="${idx}" ${historical ? "disabled" : ""}>إضافة كقسم جديد</button>`
          : `<button type="button" class="mini danger" data-remove-row="${idx}" ${historical ? "disabled" : ""}>حذف</button>`}
        ${item.id ? `<button type="button" class="mini" data-show-report="${esc(item.id)}">سجل الرئاسة</button>` : ""}
      </div>
    </td>
  </tr>`;
}

function draftMatchesSaved() {
  const saved = DEPTS?.departments || [];
  if (DRAFT.length !== saved.length) return false;
  return DRAFT.every((item, i) => {
    const s = saved[i];
    return (item.id || "") === (s.id || "")
      && item.name.trim() === (s.name || "").trim()
      && (item.head_id || "") === (s.head_id || "")
      && !!item.retired === !!s.retired
      && JSON.stringify([...item.member_ids].sort()) === JSON.stringify([...(s.member_ids || [])].sort());
  });
}

function syncDepartmentStates() {
  if (!DEPTS) return;
  const historical = DEPTS_DAY < (META.today || curDate());
  const nameCounts = {};
  DRAFT.forEach(item => {
    if (!item.retired && item.name.trim()) {
      const k = normKey(item.name);
      nameCounts[k] = (nameCounts[k] || 0) + 1;
    }
  });

  let hasError = DRAFT.some(item => !item.retired && (
    !item.name.trim() || nameCounts[normKey(item.name)] > 1
    || !!(item.head_id && item.member_ids.includes(item.head_id))));
  const savedById = new Map((DEPTS.departments || []).map(d => [d.id, d]));

  $$("#departmentRows tr[data-idx]").forEach(row => {
    const idx = Number(row.dataset.idx);
    const item = DRAFT[idx];
    if (!item) return;
    const state = row.querySelector(".dept-state-cell");
    const name = item.name.trim();
    const dupName = !item.retired && name && nameCounts[normKey(name)] > 1;
    const selfMember = item.head_id && item.member_ids.includes(item.head_id);
    const rowErr = !name || dupName || selfMember;
    if (rowErr) hasError = true;

    const prev = item.id ? savedById.get(item.id) : null;
    const rowChanged = !prev
      || prev.name !== name
      || (prev.head_id || "") !== (item.head_id || "")
      || !!prev.retired !== !!item.retired
      || JSON.stringify([...(prev.member_ids || [])].sort()) !== JSON.stringify([...item.member_ids].sort());

    row.classList.toggle("has-error", rowErr);
    row.classList.toggle("is-changed", !rowErr && rowChanged);

    if (!name) {
      state.innerHTML = `<span class="chip err">ناقص</span><small>اسم القسم مطلوب</small>`;
    } else if (dupName) {
      state.innerHTML = `<span class="chip err">مكرر</span><small>اسم قسم نشط مكرر</small>`;
    } else if (selfMember) {
      state.innerHTML = `<span class="chip err">تعارض</span><small>الرئيس لا يُضاف كعضو</small>`;
    } else if (item.retired) {
      state.innerHTML = `<span class="chip">في الأرشيف</span>`;
    } else if (item._proposed) {
      state.innerHTML = `<span class="chip soon">مقترح</span><small>غير محفوظ بعد</small>`;
    } else if (!prev) {
      state.innerHTML = `<span class="chip soon">جديد</span>`;
    } else if (rowChanged) {
      state.innerHTML = `<span class="chip soon">معدّل</span>`;
    } else {
      state.innerHTML = `<span class="chip done">ثابت</span>`;
    }
  });

  const dirty = !draftMatchesSaved() && DRAFT.length > 0 || (DEPTS.departments.length > 0 && DRAFT.length === 0);
  $("#saveDepartments").disabled = historical || hasError || !dirty;
  const activeCount = DRAFT.filter(d => !d.retired).length;
  const archiveCount = DRAFT.length - activeCount;
  $("#activeDepartmentCount").textContent = activeCount;
  $("#archivedDepartmentCount").textContent = archiveCount;
  $("#departmentsSummary").innerHTML = historical
    ? `<span class="chip w">عرض تاريخي</span> هذا اليوم للقراءة فقط.`
    : hasError ? `<span class="target-commanders-error">صحّح الصفوف المعلّمة قبل الحفظ.</span>`
    : `${activeCount} قسم نشط` + (dirty ? ` — <b>تغييرات في انتظار الحفظ</b>` : "");
}

function renderDepartments() {
  const historical = DEPTS_DAY < (META.today || curDate());
  const showBanner = !DEPTS.has_saved_catalog && (DEPTS.proposals || []).length > 0 && !PROPOSALS_DISMISSED && !DRAFT.length && !historical;
  $("#departmentsProposalBanner").classList.toggle("hidden", !showBanner);
  $("#addDepartmentBtn").disabled = historical;

  const tbody = $("#departmentRows");
  const visible = DRAFT.map((item, idx) => ({item, idx}))
    .filter(({item}) => DEPT_BUCKET === "archive" ? item.retired : !item.retired);
  const tableWrap = $("#departmentsTableWrap");
  const emptyBox = $("#departmentsEmptyState");
  if (!visible.length) {
    tableWrap?.classList.add("hidden");
    emptyBox?.classList.remove("hidden");
    if (emptyBox) {
      emptyBox.innerHTML = emptyState({
        compact: true,
        title: DEPT_BUCKET === "archive" ? "الأرشيف فارغ" : "لا توجد أقسام حالية في هذا التاريخ",
        hint: DEPT_BUCKET === "archive" ? "ستظهر هنا الأقسام التي حُذفت من الكشف الحالي مع بقاء سجلها السابق."
          : historical ? "لم يكن هناك قسم مسجّل في هذا التاريخ." : "اضغط «إضافة قسم» لإنشاء أول قسم.",
      });
    }
    tbody.innerHTML = "";
  } else {
    emptyBox?.classList.add("hidden");
    tableWrap?.classList.remove("hidden");
    tbody.innerHTML = visible.map(({item, idx}) => deptRowHtml(item, idx, historical)).join("");
    upgradeSelects(tbody);
  }
  syncDepartmentStates();
}

async function loadDepartments(day) {
  const data = await api(`/api/departments/${encodeURIComponent(day)}`);
  if (!data) return false;
  DEPTS = data;
  DEPTS_DAY = day;
  $("#departmentsDay").value = day;
  DRAFT = cloneDraft(data.departments || [], false);
  PROPOSALS_DISMISSED = false;
  renderLeadership();
  renderDepartments();
  renderReportOptions();
  return true;
}

$("#acceptProposalsBtn").onclick = () => {
  if (!DEPTS) return;
  DRAFT = cloneDraft(DEPTS.proposals || [], true);
  PROPOSALS_DISMISSED = true;
  renderDepartments();
};

$("#dismissProposalsBtn").onclick = () => {
  PROPOSALS_DISMISSED = true;
  renderDepartments();
};

$("#addDepartmentBtn").onclick = () => {
  DEPT_BUCKET = "active";
  syncBucketTabs();
  DRAFT.push({id: "", name: "", head_id: "", member_ids: [], retired: false, _proposed: false});
  PROPOSALS_DISMISSED = true;
  renderDepartments();
  const inputs = $$("#departmentRows .dept-name-input");
  inputs[inputs.length - 1]?.focus();
};

$("#departmentRows").addEventListener("input", event => {
  const row = event.target.closest("tr[data-idx]");
  if (!row || !event.target.matches(".dept-name-input")) return;
  DRAFT[Number(row.dataset.idx)].name = event.target.value;
  syncDepartmentStates();
});

$("#departmentRows").addEventListener("change", event => {
  const row = event.target.closest("tr[data-idx]");
  if (!row) return;
  const idx = Number(row.dataset.idx);
  // حقل البحث اللي بيحل محل <select> بياخد نفس الـclass، وبيطلّع change خاص بيه
  // أول ما تخرج منه وقيمته نص الاسم («مقدم/ فلان») مش المعرّف — فنتجاهله
  // ونسمع بس لحدث الـ<select> نفسه اللي بيتبعت بعد اختيار الخيار.
  if (event.target.tagName !== "SELECT") return;
  if (event.target.matches(".dept-head-select")) {
    DRAFT[idx].head_id = event.target.value || "";
    syncDepartmentStates();
  } else if (event.target.matches(".dept-members-select")) {
    DRAFT[idx].member_ids = readMulti(event.target);
    syncDepartmentStates();
  }
});

$("#departmentRows").addEventListener("click", async event => {
  const reportBtn = event.target.closest("[data-show-report]");
  if (reportBtn) {
    $("#reportDepartment").value = reportBtn.dataset.showReport;
    selectReportDepartment();
    $("#departmentReportTitle").scrollIntoView({behavior: "smooth", block: "start"});
    return;
  }
  const readdBtn = event.target.closest("[data-readd-row]");
  if (readdBtn) {
    const old = DRAFT[Number(readdBtn.dataset.readdRow)];
    DRAFT.push({id: "", name: old.name, head_id: "", member_ids: [], retired: false, _proposed: false});
    DEPT_BUCKET = "active";
    syncBucketTabs();
    renderDepartments();
    showToast("أُضيف قسم جديد بالاسم السابق؛ حدد رئيسه ثم احفظ الأقسام.");
    return;
  }
  const removeBtn = event.target.closest("[data-remove-row]");
  if (removeBtn) {
    const idx = Number(removeBtn.dataset.removeRow);
    const item = DRAFT[idx];
    if (item.id) {
      const ok = await confirmDialog({title: "حذف القسم من الكشف الحالي",
        body: `سيُنقل «${item.name}» إلى الأرشيف بدءًا من ${DEPTS_DAY}. ستظل أيامه السابقة وسجل رئاسته محفوظة. أكّد ثم اضغط «حفظ الأقسام».`,
        confirmLabel: "نقل إلى الأرشيف", danger: true});
      if (!ok) return;
      item.retired = true;
    } else {
      DRAFT.splice(idx, 1);
    }
    renderDepartments();
  }
});

function syncBucketTabs() {
  $$("[data-dept-bucket]").forEach(btn => {
    const selected = btn.dataset.deptBucket === DEPT_BUCKET;
    btn.classList.toggle("active", selected);
    btn.setAttribute("aria-selected", String(selected));
  });
}

$$("[data-dept-bucket]").forEach(btn => {
  btn.onclick = () => {
    DEPT_BUCKET = btn.dataset.deptBucket;
    syncBucketTabs();
    renderDepartments();
  };
});

function renderReportOptions() {
  const select = $("#reportDepartment");
  const prior = select.value;
  const items = (DEPTS?.departments || []).filter(d => d.id);
  select.innerHTML = `<option value="">— اختر قسمًا —</option>` + items.map(item =>
    `<option value="${esc(item.id)}">${esc(item.name)}${item.retired ? " (الأرشيف)" : ""}</option>`).join("");
  if (items.some(item => item.id === prior)) select.value = prior;
  else select.value = "";
  $("#reportTo").max = META.today || curDate();
}

function selectReportDepartment() {
  const item = (DEPTS?.departments || []).find(d => d.id === $("#reportDepartment").value);
  if (!item) return;
  $("#reportFrom").value = item.created_on || DEPTS_DAY;
  $("#reportTo").value = META.today || curDate();
  $("#departmentReportSummary").textContent = `سجل «${item.name}» من تاريخ إنشائه؛ يمكنك تغيير الفترة ثم عرض التشغيل.`;
  $("#departmentReportTableWrap").classList.add("hidden");
}

$("#reportDepartment").onchange = selectReportDepartment;
$("#loadDepartmentReport").onclick = async () => {
  const id = $("#reportDepartment").value;
  const from = $("#reportFrom").value;
  const to = $("#reportTo").value;
  if (!id || !from || !to || from > to) {
    showToast("اختر قسمًا وفترة أيام صحيحة.", true);
    return;
  }
  const params = new URLSearchParams({from, to});
  const result = await api(`/api/departments/${encodeURIComponent(id)}/leadership-report?${params}`);
  if (!result) return;
  const rows = result.rows || [];
  const heads = rows.filter(r => r.coverage_source === "head").length;
  const deputies = rows.filter(r => r.coverage_source === "deputy").length;
  const split = rows.filter(r => r.coverage_source === "split").length;
  const missing = rows.filter(r => r.missing_coverage).length;
  $("#departmentReportSummary").textContent = rows.length
    ? `${rows.length} يوم تشغيل: الرئيس ${heads}، البديل ${deputies}، تقسيم ${split}، بدون تغطية ${missing}.`
    : "لا توجد أيام تشغيل لهذا القسم داخل الفترة المختارة.";
  $("#departmentReportRows").innerHTML = rows.map(r => {
    const status = r.coverage_source === "head" ? "الرئيس" : r.coverage_source === "deputy" ? "بالنيابة"
      : r.coverage_source === "split" ? "تقسيم اليوم" : "بدون تغطية";
    const covering = r.coverage_source === "split"
      ? (r.coverings || []).map(item => item.officer
        ? `${item.officer.role} / ${item.officer.name} ${item.period_label || ""}${item.available ? "" : " (غير متواجد)"}`
        : `بدون تغطية ${item.period_label || ""}`).map(esc).join("<br>")
      : r.covering ? esc(r.covering.role + " / " + r.covering.name) : "—";
    return `<tr class="${r.missing_coverage ? "has-missing-coverage" : ""}">
      <td class="num" dir="ltr">${esc(r.day)}</td>
      <td>${r.head ? esc(r.head.role + " / " + r.head.name) : "—"}</td>
      <td>${covering}</td>
      <td>${esc(status)}</td></tr>`;
  }).join("");
  $("#departmentReportTableWrap").classList.toggle("hidden", !rows.length);
};

$("#departmentsDay").addEventListener("change", async event => {
  const next = event.target.value;
  if (!next) return;
  const dirty = !$("#saveDepartments").disabled && DEPTS_DAY;
  if (dirty && !(await confirmDialog({
    title: "تغييرات لم تُحفظ",
    body: "هناك تعديلات على الأقسام لم تُحفظ. هل تريد تركها والانتقال لتاريخ آخر؟",
    confirmLabel: "ترك التعديلات",
    danger: true,
  }))) {
    event.target.value = DEPTS_DAY;
    return;
  }
  await loadDepartments(next);
});

$("#reloadDepartments").onclick = () => loadDepartments(DEPTS_DAY);

$("#saveDepartments").onclick = async () => {
  const payload = DRAFT.map(item => ({
    id: item.id || undefined,
    name: item.name.trim(),
    head_id: item.head_id || null,
    member_ids: item.member_ids || [],
    retired: !!item.retired,
  }));
  const out = await api(`/api/departments/${encodeURIComponent(DEPTS_DAY)}`,
    jsonReq("PUT", {departments: payload, revision: DEPTS.revision}));
  if (!out) return;
  DEPTS = out;
  DRAFT = cloneDraft(out.departments || [], false);
  renderLeadership();
  renderDepartments();
  renderReportOptions();
  showToast(out.changed ? "تم حفظ الأقسام والمناصب" : "لا توجد تغييرات للحفظ");
};

(async () => {
  const boot = await bootstrap();
  if (!boot) return;
  await loadDepartments(META.today || curDate());
})();
