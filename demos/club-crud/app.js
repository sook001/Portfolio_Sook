// ===================================================
// ระบบจัดการรายชื่อสมาชิกชมรมซ่อมคอม IT (CRUD) + เช็คชื่อประจำวัน
// ข้อมูลตั้งต้นโหลดจาก members.json แล้วเก็บต่อใน localStorage
// (เว็บเบราว์เซอร์เขียนไฟล์ลงเครื่องเองไม่ได้ จึงใช้ Export เพื่อดาวน์โหลด members.json ล่าสุด)
// ระบบเช็คชื่ออยู่ในไฟล์ attendance.js
// ===================================================

const STORAGE_KEY = 'itRepairClubMembers'; // ชื่อคีย์ใน localStorage
let members = [];                    // ข้อมูลสมาชิกทั้งหมด
let deleteTargetIds = [];            // id ของสมาชิกที่กำลังจะลบ (คนเดียวหรือหลายคน)
let selectMode = false;              // อยู่ในโหมดเลือกหลายคนหรือไม่
const selectedIds = new Set();       // id ที่ถูกเลือกไว้
let visibleMembers = [];             // รายชื่อที่แสดงอยู่ตอนนี้ (หลังค้นหา/กรอง)

// ----- อ้างอิง Modal ของ Bootstrap -----
const memberModal = new bootstrap.Modal(document.getElementById('memberModal'));
const viewModal = new bootstrap.Modal(document.getElementById('viewModal'));
const deleteModal = new bootstrap.Modal(document.getElementById('deleteModal'));

// ===================================================
// โหลด / บันทึกข้อมูล
// ===================================================

// โหลดข้อมูล: ใช้ localStorage ก่อน ถ้าไม่มีให้อ่านจาก members.json
async function loadData() {
  let saved = null;
  try { saved = localStorage.getItem(STORAGE_KEY); } catch (e) {}
  if (saved) {
    try {
      members = JSON.parse(saved);
      return;
    } catch (e) {
      localStorage.removeItem(STORAGE_KEY); // ข้อมูลเสีย ให้ลบทิ้งแล้วโหลดใหม่
    }
  }
  try {
    const res = await fetch('members.json');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    members = await res.json();
    saveData();
  } catch (e) {
    // สำรอง: ใช้ข้อมูลตัวอย่างที่ฝังไว้ในหน้า (ถ้ามี)
    if (window.DEFAULT_MEMBERS) { members = window.DEFAULT_MEMBERS.slice(); saveData(); return; }
    members = [];
    showToast('โหลด members.json ไม่สำเร็จ (ให้เปิดด้วย Live Server หรือใช้ Import JSON)', 'danger');
  }
}

// บันทึกข้อมูลลง localStorage
function saveData() {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(members)); } catch (e) {}
  // แจ้งหน้าเช็คชื่อให้วาดรายชื่อใหม่ (เช่น เพิ่ม/ลบสมาชิก หรือเปลี่ยนสถานะ)
  if (typeof refreshAttendance === 'function') refreshAttendance();
}

// ===================================================
// ตรวจสอบข้อมูล
// ===================================================

// ตรวจว่ารหัสนักศึกษาซ้ำหรือไม่ (excludeId = id ของคนที่กำลังแก้ไข ไม่นับตัวเอง)
// คืนค่า true ถ้าใช้ได้ (ไม่ซ้ำ)
function validateStudentId(studentId, excludeId = null) {
  const sid = studentId.trim();
  return !members.some(m => m.studentId === sid && m.id !== excludeId);
}

// อ่านค่าจากฟอร์มเป็น object
function getFormData() {
  return {
    studentId: document.getElementById('studentId').value.trim(),
    fullName: document.getElementById('fullName').value.trim(),
    faculty: document.getElementById('faculty').value.trim(),
    phone: document.getElementById('phone').value.trim(),
    email: document.getElementById('email').value.trim(),
    position: document.getElementById('position').value,
    status: document.getElementById('status').value,
    joinedDate: document.getElementById('joinedDate').value
  };
}

// ตรวจฟอร์ม: กรอกครบ + รหัสไม่ซ้ำ
function validateForm(excludeId) {
  const form = document.getElementById('memberForm');
  const sidInput = document.getElementById('studentId');
  const feedback = document.getElementById('studentIdFeedback');

  // ล้างสถานะผิดพลาดของรหัสเดิมก่อน
  sidInput.setCustomValidity('');
  feedback.textContent = 'กรุณากรอกรหัสนักศึกษา';

  // ตรวจรหัสซ้ำ
  if (sidInput.value.trim() && !validateStudentId(sidInput.value, excludeId)) {
    sidInput.setCustomValidity('duplicate');
    feedback.textContent = 'รหัสนักศึกษานี้มีอยู่ในระบบแล้ว';
  }

  form.classList.add('was-validated');
  return form.checkValidity();
}

// ===================================================
// Create / Update / Delete
// ===================================================

// เพิ่มสมาชิกใหม่ (คืนค่า true ถ้าสำเร็จ)
function addMember(data) {
  const member = { id: String(Date.now()), ...data };
  members.push(member);
  saveData();
  applyFilter();
  showToast('เพิ่มสมาชิก "' + member.fullName + '" สำเร็จ', 'success');
  return true;
}

// แก้ไขสมาชิกตาม id (คืนค่า true ถ้าสำเร็จ)
function updateMember(id, data) {
  const index = members.findIndex(m => m.id === id);
  if (index === -1) {
    showToast('ไม่พบสมาชิกที่ต้องการแก้ไข', 'danger');
    return false;
  }
  members[index] = { id, ...data };
  saveData();
  applyFilter();
  showToast('บันทึกการแก้ไข "' + data.fullName + '" สำเร็จ', 'success');
  return true;
}

// ลบสมาชิกตาม id (คืนค่า true ถ้าสำเร็จ)
function deleteMember(id) {
  const member = members.find(m => m.id === id);
  if (!member) {
    showToast('ไม่พบสมาชิกที่ต้องการลบ', 'danger');
    return false;
  }
  members = members.filter(m => m.id !== id);
  saveData();
  applyFilter();
  showToast('ลบสมาชิก "' + member.fullName + '" สำเร็จ', 'success');
  return true;
}

// ลบสมาชิกหลายคนพร้อมกัน (คืนค่า true ถ้าสำเร็จ)
function deleteMembers(ids) {
  const removeSet = new Set(ids);
  members = members.filter(m => !removeSet.has(m.id));
  saveData();
  exitSelectMode();
  showToast(`ลบสมาชิก ${ids.length} คน สำเร็จ`, 'success');
  return true;
}

// ===================================================
// แสดงผล
// ===================================================

// ป้องกันข้อความแทรกโค้ด HTML
function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = text ?? '';
  return div.innerHTML;
}

// แปลงวันที่ YYYY-MM-DD เป็นวันที่แบบไทย
function formatThaiDate(dateStr) {
  if (!dateStr) return '-';
  const d = new Date(dateStr + 'T00:00:00');
  if (isNaN(d)) return dateStr;
  return d.toLocaleDateString('th-TH', { year: 'numeric', month: 'long', day: 'numeric' });
}

// ป้ายตำแหน่ง (ไล่ระดับสีเขียว)
function positionBadge(position) {
  const cls = { 'ประธาน': 'tag-president', 'รองประธาน': 'tag-vice', 'สมาชิก': 'tag-member' }[position] || 'tag-member';
  return `<span class="tag ${cls}">${escapeHtml(position)}</span>`;
}

// ป้ายสถานะ
function statusBadge(status) {
  const cls = status === 'ใช้งาน' ? 'tag-active' : 'tag-inactive';
  return `<span class="tag ${cls}">${escapeHtml(status)}</span>`;
}

// ตัวอักษรแรกของชื่อ ใช้เป็นรูปโปรไฟล์วงกลม
function initial(name) {
  return escapeHtml((name || '?').trim().charAt(0));
}

// ปุ่ม ดู / แก้ไข / ลบ แบบไอคอนกลม
function actionButtons(id) {
  const safeId = escapeHtml(id);
  return `
    <button class="btn-icon btn-view" data-action="view" data-id="${safeId}" title="ดู" aria-label="ดู"><i class="bi bi-eye"></i></button>
    <button class="btn-icon btn-edit" data-action="edit" data-id="${safeId}" title="แก้ไข" aria-label="แก้ไข"><i class="bi bi-pencil"></i></button>
    <button class="btn-icon btn-del" data-action="delete" data-id="${safeId}" title="ลบ" aria-label="ลบ"><i class="bi bi-trash"></i></button>`;
}

// วาดตาราง (จอใหญ่) และการ์ด (มือถือ) จากข้อมูลที่ส่งเข้ามา
function renderTable(data) {
  visibleMembers = data;
  const tbody = document.getElementById('memberTableBody');
  const cards = document.getElementById('memberCards');
  document.getElementById('countText').textContent = `แสดง ${data.length} จาก ${members.length} คน`;

  if (data.length === 0) {
    const empty = '<div class="empty"><i class="bi bi-person-x d-block mb-2"></i>ไม่พบข้อมูลสมาชิก</div>';
    tbody.innerHTML = `<tr><td colspan="8">${empty}</td></tr>`;
    cards.innerHTML = empty;
    return;
  }

  // ตาราง
  // ช่องติ๊กเลือก (แสดงเฉพาะโหมดเลือกหลายคน)
  const check = (m, cls = '') => selectMode
    ? `<input type="checkbox" class="form-check-input ${cls}" data-select="${escapeHtml(m.id)}" ${selectedIds.has(m.id) ? 'checked' : ''} aria-label="เลือก ${escapeHtml(m.fullName)}">`
    : '';

  tbody.innerHTML = data.map((m, i) => `
    <tr class="${selectedIds.has(m.id) ? 'selected' : ''}">
      ${selectMode ? `<td>${check(m)}</td>` : ''}
      <td>${i + 1}</td>
      <td>${escapeHtml(m.studentId)}</td>
      <td class="fw-semibold">${escapeHtml(m.fullName)}</td>
      <td>${escapeHtml(m.faculty)}</td>
      <td>${positionBadge(m.position)}</td>
      <td>${statusBadge(m.status)}</td>
      <td class="text-center text-nowrap">${actionButtons(m.id)}</td>
    </tr>
  `).join('');

  // การ์ด (กดที่การ์ดเพื่อดูรายละเอียด)
  cards.innerHTML = data.map(m => `
    <div class="member-card ${selectedIds.has(m.id) ? 'selected' : ''}" data-action="${selectMode ? 'toggle' : 'view'}" data-id="${escapeHtml(m.id)}" role="button">
      ${check(m, 'card-check')}
      <div class="avatar">${initial(m.fullName)}</div>
      <div class="info">
        <div class="name">${escapeHtml(m.fullName)}</div>
        <div class="sub">${escapeHtml(m.studentId)} · ${escapeHtml(m.faculty)}</div>
        <div class="mt-1">${positionBadge(m.position)} ${statusBadge(m.status)}</div>
      </div>
      <div class="actions ${selectMode ? 'd-none' : ''}">
        <button class="btn-icon btn-edit" data-action="edit" data-id="${escapeHtml(m.id)}" aria-label="แก้ไข"><i class="bi bi-pencil"></i></button>
        <button class="btn-icon btn-del" data-action="delete" data-id="${escapeHtml(m.id)}" aria-label="ลบ"><i class="bi bi-trash"></i></button>
      </div>
    </div>
  `).join('');
  updateSelectionUI();
}

// ===================================================
// โหมดเลือกหลายคน
// ===================================================

// เปิดโหมดเลือก
function enterSelectMode() {
  selectMode = true;
  selectedIds.clear();
  applyFilter();
}

// ปิดโหมดเลือก และล้างที่เลือกไว้
function exitSelectMode() {
  selectMode = false;
  selectedIds.clear();
  applyFilter();
}

// เลือก/ยกเลิกเลือกสมาชิก 1 คน
function toggleSelect(id) {
  if (selectedIds.has(id)) selectedIds.delete(id);
  else selectedIds.add(id);
  renderTable(visibleMembers);
}

// เลือกทั้งหมดที่แสดงอยู่ (ถ้าเลือกครบแล้วจะยกเลิกทั้งหมด)
function toggleSelectAll() {
  const allSelected = visibleMembers.length > 0 && visibleMembers.every(m => selectedIds.has(m.id));
  visibleMembers.forEach(m => allSelected ? selectedIds.delete(m.id) : selectedIds.add(m.id));
  renderTable(visibleMembers);
}

// อัปเดตปุ่ม แถบด้านล่าง และหัวตารางตามสถานะการเลือก
function updateSelectionUI() {
  const n = selectedIds.size;
  const allSelected = visibleMembers.length > 0 && visibleMembers.every(m => selectedIds.has(m.id));
  document.getElementById('bulkBar').classList.toggle('d-none', !selectMode);
  document.getElementById('btnAddFab').classList.toggle('invisible', selectMode);
  document.querySelector('th.select-col').classList.toggle('d-none', !selectMode);
  document.getElementById('btnSelectMode').classList.toggle('active', selectMode);
  document.getElementById('selectedText').textContent = `เลือกแล้ว ${n} คน`;
  document.getElementById('btnBulkDelete').disabled = n === 0;
  document.getElementById('btnBulkDelete').innerHTML = `<i class="bi bi-trash me-1"></i>ลบ ${n || ''}`.trim();
  document.getElementById('selectAllLabel').textContent = allSelected ? 'ไม่เลือกเลย' : 'เลือกทั้งหมด';
  document.getElementById('btnSelectAll').setAttribute('aria-label', allSelected ? 'ไม่เลือกเลย' : 'เลือกทั้งหมด');
  document.getElementById('selectAllTable').checked = allSelected;
}

// กรองข้อมูลตามคำค้นหาและตำแหน่ง แล้ววาดตารางใหม่
function applyFilter() {
  const keyword = document.getElementById('searchInput').value.trim().toLowerCase();
  const position = document.getElementById('positionFilter').value;
  const status = document.getElementById('statusFilter').value;

  const result = members.filter(m => {
    const matchKeyword = !keyword ||
      (m.fullName || '').toLowerCase().includes(keyword) ||
      (m.studentId || '').toLowerCase().includes(keyword);
    const matchPosition = !position || m.position === position;
    const matchStatus = !status || m.status === status;
    return matchKeyword && matchPosition && matchStatus;
  });

  updateStatusCounts();
  renderTable(result);
}

// แสดงจำนวนคนในแต่ละสถานะบนปุ่มหมวดหมู่ เช่น ใช้งาน (18)
function updateStatusCounts() {
  document.querySelectorAll('#statusChips .count').forEach(el => {
    const value = el.dataset.count;
    const n = value ? members.filter(m => m.status === value).length : members.length;
    el.textContent = `(${n})`;
  });
}

// แสดงข้อความแจ้งเตือนมุมขวาบน (type: success | danger | warning)
function showToast(message, type = 'success') {
  const container = document.getElementById('toastContainer');
  const el = document.createElement('div');
  el.className = `toast align-items-center text-bg-${type} border-0`;
  el.innerHTML = `
    <div class="d-flex">
      <div class="toast-body">${escapeHtml(message)}</div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
    </div>`;
  container.appendChild(el);
  const toast = new bootstrap.Toast(el, { delay: 3000 });
  toast.show();
  el.addEventListener('hidden.bs.toast', () => el.remove());
}

// ===================================================
// เปิด Modal ต่างๆ
// ===================================================

// เปิดฟอร์ม (member = null คือเพิ่มใหม่, มีค่าคือแก้ไข)
function openForm(member = null) {
  const form = document.getElementById('memberForm');
  form.reset();
  form.classList.remove('was-validated');
  document.getElementById('studentId').setCustomValidity('');

  document.getElementById('memberModalTitle').textContent = member ? 'แก้ไขข้อมูลสมาชิก' : 'เพิ่มสมาชิก';
  document.getElementById('memberId').value = member ? member.id : '';

  // ใส่ข้อมูลเดิมลงฟอร์มเมื่อแก้ไข
  if (member) {
    ['studentId', 'fullName', 'faculty', 'phone', 'email', 'position', 'status', 'joinedDate']
      .forEach(key => document.getElementById(key).value = member[key] || '');
  }
  memberModal.show();
}

// แสดงรายละเอียดสมาชิกใน Modal
function openView(member) {
  const rows = [
    ['รหัสนักศึกษา', escapeHtml(member.studentId)],
    ['คณะ/สาขา', escapeHtml(member.faculty)],
    ['เบอร์โทร', escapeHtml(member.phone)],
    ['อีเมล', escapeHtml(member.email)],
    ['วันที่สมัคร', escapeHtml(formatThaiDate(member.joinedDate))]
  ];
  document.getElementById('viewModalBody').innerHTML = `
    <div class="detail-head">
      <div class="avatar">${initial(member.fullName)}</div>
      <h5 class="fw-bold mb-2">${escapeHtml(member.fullName)}</h5>
      ${positionBadge(member.position)} ${statusBadge(member.status)}
    </div>
    <div class="detail-list">
      ${rows.map(([label, value]) => `<div class="detail-row"><span>${label}</span><span>${value}</span></div>`).join('')}
    </div>`;
  viewModal.show();
}

// เปิดหน้าต่างยืนยันการลบ
function openDelete(member) {
  deleteTargetIds = [member.id];
  document.getElementById('deleteName').textContent = member.fullName;
  document.getElementById('deleteList').textContent = '';
  deleteModal.show();
}

// เปิดหน้าต่างยืนยันการลบหลายคน (แสดงรายชื่อให้ตรวจก่อน)
function openBulkDelete() {
  const list = members.filter(m => selectedIds.has(m.id));
  if (list.length === 0) return;
  deleteTargetIds = list.map(m => m.id);
  document.getElementById('deleteName').textContent = `สมาชิก ${list.length} คน`;
  const names = list.slice(0, 5).map(m => m.fullName).join(', ');
  document.getElementById('deleteList').textContent = list.length > 5 ? `${names} และอีก ${list.length - 5} คน` : names;
  deleteModal.show();
}

// ===================================================
// Import / Export JSON
// ===================================================

// ตรวจว่าข้อมูลที่ Import มีโครงสร้างถูกต้อง
function isValidMemberList(data) {
  const fields = ['studentId', 'fullName', 'faculty', 'phone', 'email', 'position', 'status', 'joinedDate'];
  if (!Array.isArray(data)) return false;
  const ids = new Set();
  for (const m of data) {
    if (typeof m !== 'object' || m === null) return false;
    if (!fields.every(f => typeof m[f] === 'string' && m[f].trim() !== '')) return false;
    if (ids.has(m.studentId)) return false; // รหัสซ้ำในไฟล์
    ids.add(m.studentId);
  }
  return true;
}

// Import: อ่านไฟล์ด้วย FileReader แล้ว JSON.parse
function importJSON(file) {
  const reader = new FileReader();
  reader.onload = async (e) => {
    try {
      const data = JSON.parse(e.target.result);
      // ถ้าเป็นไฟล์เช็คชื่อ (attendance.json) ให้ส่งต่อไปที่ระบบเช็คชื่อ
      if (typeof isAttendanceData === 'function' && isAttendanceData(data)) {
        importAttendance(data);
        return;
      }
      if (!isValidMemberList(data)) {
        throw new Error('รูปแบบข้อมูลไม่ถูกต้อง หรือมีรหัสนักศึกษาซ้ำ');
      }
      // ถ้าไม่มี id ให้สร้างให้
      let list = data.map((m, i) => ({ ...m, id: m.id ? String(m.id) : String(Date.now() + i) }));
      members = list;
      saveData();
      applyFilter();
      showToast(`Import สำเร็จ ${members.length} รายการ`, 'success');
    } catch (err) {
      showToast('Import ไม่สำเร็จ: ' + err.message, 'danger');
    }
  };
  reader.onerror = () => showToast('Import ไม่สำเร็จ: อ่านไฟล์ไม่ได้', 'danger');
  reader.readAsText(file);
}

// Export: สร้าง Blob จาก JSON แล้วดาวน์โหลดเป็น members.json
function exportJSON() {
  const blob = new Blob([JSON.stringify(members, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'members.json';
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  showToast('Export สำเร็จ', 'success');
}

// ===================================================
// ผูก Event ต่างๆ
// ===================================================

// ค้นหาและกรอง
document.getElementById('searchInput').addEventListener('input', applyFilter);
document.getElementById('positionFilter').addEventListener('change', applyFilter);

// ปุ่มเพิ่มสมาชิก
document.getElementById('btnAdd').addEventListener('click', () => openForm());
document.getElementById('btnAddFab').addEventListener('click', () => openForm());

// ปุ่ม ดู / แก้ไข / ลบ ในตารางและการ์ด
function handleAction(e) {
  // ติ๊กช่องเลือก
  const box = e.target.closest('[data-select]');
  if (box) { toggleSelect(box.dataset.select); return; }
  const btn = e.target.closest('[data-action]');
  if (!btn) return;
  const member = members.find(m => m.id === btn.dataset.id);
  if (!member) return;
  if (btn.dataset.action === 'toggle') { toggleSelect(member.id); return; }
  if (btn.dataset.action === 'view') openView(member);
  if (btn.dataset.action === 'edit') openForm(member);
  if (btn.dataset.action === 'delete') openDelete(member);
}
document.getElementById('memberTableBody').addEventListener('click', handleAction);
document.getElementById('memberCards').addEventListener('click', handleAction);

// ชิปกรองตำแหน่ง: เปลี่ยนค่าใน select แล้วกรองใหม่
document.getElementById('positionChips').addEventListener('click', (e) => {
  const chip = e.target.closest('.chip');
  if (!chip) return;
  document.querySelectorAll('#positionChips .chip').forEach(c => c.classList.toggle('active', c === chip));
  document.getElementById('positionFilter').value = chip.dataset.value;
  applyFilter();
});

// ชิปหมวดหมู่สถานะ: ใช้งาน / พ้นสภาพ
document.getElementById('statusChips').addEventListener('click', (e) => {
  const chip = e.target.closest('.chip');
  if (!chip) return;
  document.querySelectorAll('#statusChips .chip').forEach(c => c.classList.toggle('active', c === chip));
  document.getElementById('statusFilter').value = chip.dataset.value;
  applyFilter();
});

// ล้างข้อความรหัสซ้ำเมื่อพิมพ์ใหม่
document.getElementById('studentId').addEventListener('input', (e) => {
  e.target.setCustomValidity('');
});

// บันทึกฟอร์ม (เพิ่ม หรือ แก้ไข)
document.getElementById('memberForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const id = document.getElementById('memberId').value || null;
  if (!validateForm(id)) {
    const dup = document.getElementById('studentId').validity.customError;
    showToast(dup ? 'บันทึกไม่สำเร็จ: รหัสนักศึกษาซ้ำ' : 'บันทึกไม่สำเร็จ: กรุณากรอกข้อมูลให้ครบถ้วน', 'danger');
    return;
  }
  const data = getFormData();
  const ok = id ? updateMember(id, data) : addMember(data);
  if (ok) memberModal.hide(); // ถ้าไม่สำเร็จ ให้ฟอร์มเปิดค้างไว้แก้ไขต่อได้
});

// ยืนยันการลบ
document.getElementById('btnConfirmDelete').addEventListener('click', async (e) => {
  if (deleteTargetIds.length === 1 && !selectMode) {
    deleteMember(deleteTargetIds[0]);
  } else if (deleteTargetIds.length > 0) {
    deleteMembers(deleteTargetIds);
  }
  deleteTargetIds = [];
  deleteModal.hide();
});

// เลือกไฟล์ Import
document.getElementById('importFile').addEventListener('change', (e) => {
  const file = e.target.files[0];
  if (file) importJSON(file);
  e.target.value = ''; // ล้างค่า เพื่อให้เลือกไฟล์เดิมซ้ำได้
});

// ปุ่มโหมดเลือกหลายคน
document.getElementById('btnSelectMode').addEventListener('click', () => selectMode ? exitSelectMode() : enterSelectMode());
document.getElementById('btnCancelSelect').addEventListener('click', exitSelectMode);
document.getElementById('btnSelectAll').addEventListener('click', toggleSelectAll);
document.getElementById('selectAllTable').addEventListener('click', (e) => { e.preventDefault(); toggleSelectAll(); });
document.getElementById('btnBulkDelete').addEventListener('click', openBulkDelete);

// ปุ่ม Export
document.getElementById('btnExport').addEventListener('click', exportJSON);

// ===================================================
// เริ่มต้นระบบ
// ===================================================
(async function init() {
  await loadData();
  applyFilter();
  if (typeof refreshAttendance === 'function') refreshAttendance();
})();
