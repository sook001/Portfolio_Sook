// ===================================================
// attendance.js : ระบบเช็คชื่อประจำวันของชมรม
// - เลือกวันที่ แล้วกดสถานะของแต่ละคนได้ทันที (มา / สาย / ลา / ขาด)
// - กดปุ่มเดิมซ้ำเพื่อยกเลิกการเช็ค
// - สรุปจำนวนของวันนั้น และสรุปการเข้าร่วมของแต่ละคนทุกวันที่มีการเช็ค
// ข้อมูลตั้งต้นโหลดจาก attendance.json แล้วเก็บต่อใน localStorage
// รูปแบบข้อมูล: { "2026-12-21": { "<id สมาชิก>": { "status": "มา", "time": "17:04" } } }
// ใช้ตัวแปร members และฟังก์ชัน escapeHtml / initial / showToast จาก app.js
// ===================================================

const ATT_KEY = 'itRepairClubAttendance';            // ชื่อคีย์ใน localStorage
const ATT_STATUSES = ['มา', 'สาย', 'ลา', 'ขาด'];      // สถานะที่เลือกได้
const ATT_CLASS = { 'มา': 'present', 'สาย': 'late', 'ลา': 'leave', 'ขาด': 'absent' };

let attendance = {};          // ข้อมูลเช็คชื่อทุกวัน
let attDate = todayStr();     // วันที่กำลังเช็ค (YYYY-MM-DD)
let attFilter = '';           // ตัวกรอง: '' = ทั้งหมด, 'none' = ยังไม่เช็ค หรือชื่อสถานะ

// ----- วันที่ -----

// วันนี้ตามเวลาเครื่อง ในรูปแบบ YYYY-MM-DD
function todayStr() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

// เลื่อนวันที่ไปข้างหน้า/ถอยหลัง n วัน
function shiftDate(dateStr, n) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const date = new Date(y, m - 1, d + n);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

// แสดงวันที่แบบไทยพร้อมชื่อวัน เช่น วันจันทร์ที่ 21 ธันวาคม 2569
function thaiDayLabel(dateStr) {
  const [y, m, d] = dateStr.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString('th-TH', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
}

// เวลาปัจจุบัน HH:MM
function nowTime() {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

// ----- โหลด / บันทึก -----

// โหลดข้อมูลเช็คชื่อ: localStorage ก่อน ถ้าไม่มีให้อ่าน attendance.json (ข้อมูลตัวอย่าง)
async function loadAttendance() {
  try {
    const saved = localStorage.getItem(ATT_KEY);
    if (saved) { attendance = JSON.parse(saved) || {}; return; }
  } catch (e) {}
  try {
    const res = await fetch('attendance.json');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    attendance = await res.json();
  } catch (e) {
    attendance = window.DEFAULT_ATTENDANCE ? JSON.parse(JSON.stringify(window.DEFAULT_ATTENDANCE)) : {};
  }
  saveAttendance();
}

// บันทึกข้อมูลเช็คชื่อลง localStorage
function saveAttendance() {
  try { localStorage.setItem(ATT_KEY, JSON.stringify(attendance)); } catch (e) {}
}

// สมาชิกที่ต้องเช็คชื่อ = สมาชิกที่สถานะ "ใช้งาน"
function rollMembers() {
  return members.filter(m => m.status === 'ใช้งาน');
}

// ข้อมูลเช็คชื่อของวันที่เลือก
function dayRecord() {
  return attendance[attDate] || {};
}

// ----- เปลี่ยนสถานะ -----

// ตั้งสถานะให้สมาชิก 1 คน (ถ้ากดสถานะเดิมซ้ำ = ยกเลิก)
function setAttendance(memberId, status) {
  const day = { ...dayRecord() };
  if (day[memberId] && day[memberId].status === status) {
    delete day[memberId];
  } else {
    day[memberId] = { status, time: nowTime() };
  }
  if (Object.keys(day).length) attendance[attDate] = day;
  else delete attendance[attDate];
  saveAttendance();
  renderAttendance();
}

// ตั้งสถานะให้ทุกคนที่ยังไม่ได้เช็ค
function markRemaining(status) {
  const day = { ...dayRecord() };
  const rest = rollMembers().filter(m => !day[m.id]);
  if (rest.length === 0) {
    showToast('ทุกคนถูกเช็คชื่อแล้ว', 'warning');
    return;
  }
  rest.forEach(m => { day[m.id] = { status, time: nowTime() }; });
  attendance[attDate] = day;
  saveAttendance();
  renderAttendance();
  showToast(`บันทึก "${status}" ให้อีก ${rest.length} คน`, 'success');
}

// ----- วาดหน้าจอ -----

// วาดหน้าเช็คชื่อทั้งหมด
function renderAttendance() {
  const roll = rollMembers();
  const day = dayRecord();

  // หัวข้อวันที่
  document.getElementById('attDate').value = attDate;
  document.getElementById('attDateLabel').textContent = thaiDayLabel(attDate);
  document.getElementById('attToday').classList.toggle('d-none', attDate === todayStr());

  // สรุปของวันนี้
  const counts = { 'มา': 0, 'สาย': 0, 'ลา': 0, 'ขาด': 0 };
  roll.forEach(m => { if (day[m.id]) counts[day[m.id].status]++; });
  const unchecked = roll.length - Object.values(counts).reduce((a, b) => a + b, 0);
  document.getElementById('attSummary').innerHTML = [
    ...ATT_STATUSES.map(s => `<div class="att-box ${ATT_CLASS[s]}"><b>${counts[s]}</b><span>${s}</span></div>`),
    `<div class="att-box none"><b>${unchecked}</b><span>ยังไม่เช็ค</span></div>`
  ].join('');

  // แถบความคืบหน้า (สัดส่วนแต่ละสถานะ)
  document.getElementById('attProgress').innerHTML = roll.length
    ? ATT_STATUSES.map(s => `<i class="${ATT_CLASS[s]}" style="width:${counts[s] / roll.length * 100}%"></i>`).join('')
    : '';
  document.getElementById('attProgressText').textContent =
    `เช็คแล้ว ${roll.length - unchecked} จาก ${roll.length} คน`;

  // รายชื่อ (ค้นหา + ตัวกรอง)
  const keyword = document.getElementById('attSearch').value.trim().toLowerCase();
  const list = roll.filter(m => {
    const rec = day[m.id];
    const matchKeyword = !keyword || m.fullName.toLowerCase().includes(keyword) || m.studentId.toLowerCase().includes(keyword);
    const matchFilter = !attFilter || (attFilter === 'none' ? !rec : rec && rec.status === attFilter);
    return matchKeyword && matchFilter;
  });

  const box = document.getElementById('attList');
  if (list.length === 0) {
    box.innerHTML = '<div class="empty att-empty"><i class="bi bi-calendar-x d-block mb-2"></i>ไม่พบรายชื่อ</div>';
  } else {
    box.innerHTML = list.map(m => {
      const rec = day[m.id];
      const cls = rec ? ATT_CLASS[rec.status] : 'none';
      const sub = rec ? `เช็คเมื่อ ${escapeHtml(rec.time)} น.` : 'ยังไม่เช็ค';
      return `
        <div class="att-row ${cls}">
          <div class="avatar">${initial(m.fullName)}</div>
          <div class="info">
            <div class="name">${escapeHtml(m.fullName)}</div>
            <div class="sub">${escapeHtml(m.studentId)} · ${sub}</div>
          </div>
          <div class="att-btns" role="group" aria-label="สถานะของ ${escapeHtml(m.fullName)}">
            ${ATT_STATUSES.map(s => `<button type="button" class="att-btn ${ATT_CLASS[s]}" data-member="${escapeHtml(m.id)}" data-set="${s}" aria-pressed="${rec && rec.status === s}">${s}</button>`).join('')}
          </div>
        </div>`;
    }).join('');
  }

  renderAttendanceStats();
}

// สรุปการเข้าร่วมของแต่ละคน จากทุกวันที่มีการเช็คชื่อ
function renderAttendanceStats() {
  const days = Object.keys(attendance).sort();
  document.getElementById('attStatsDays').textContent =
    days.length ? `จาก ${days.length} วัน (${thaiShort(days[0])} – ${thaiShort(days[days.length - 1])})` : 'ยังไม่มีข้อมูล';

  const rows = rollMembers().map(m => {
    const c = { 'มา': 0, 'สาย': 0, 'ลา': 0, 'ขาด': 0 };
    days.forEach(d => { const r = attendance[d][m.id]; if (r) c[r.status]++; });
    const total = c['มา'] + c['สาย'] + c['ลา'] + c['ขาด'];
    const rate = total ? Math.round((c['มา'] + c['สาย']) / total * 100) : null;
    return { m, c, total, rate };
  }).sort((a, b) => (b.rate ?? -1) - (a.rate ?? -1));

  document.getElementById('attStats').innerHTML = rows.map(({ m, c, total, rate }) => `
    <div class="stat-row">
      <div class="stat-name">
        <b>${escapeHtml(m.fullName)}</b>
        <small>มา ${c['มา']} · สาย ${c['สาย']} · ลา ${c['ลา']} · ขาด ${c['ขาด']}</small>
      </div>
      <div class="stat-bar"><i class="${rate === null ? '' : rate >= 80 ? 'good' : rate >= 60 ? 'mid' : 'low'}" style="width:${rate ?? 0}%"></i></div>
      <div class="stat-rate">${rate === null ? '–' : rate + '%'}<small>${total ? `${c['มา'] + c['สาย']}/${total} ครั้ง` : ''}</small></div>
    </div>`).join('') || '<div class="empty">ยังไม่มีสมาชิกที่ใช้งาน</div>';
}

// วันที่แบบสั้น เช่น 21 ธ.ค.
function thaiShort(dateStr) {
  const [y, m, d] = dateStr.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString('th-TH', { day: 'numeric', month: 'short' });
}

// app.js เรียกฟังก์ชันนี้ทุกครั้งที่ข้อมูลสมาชิกเปลี่ยน
function refreshAttendance() {
  if (document.getElementById('attList')) renderAttendance();
}

// ----- Import / Export ข้อมูลเช็คชื่อ -----

// ตรวจว่าเป็นข้อมูลเช็คชื่อหรือไม่ (object ที่ key เป็นวันที่)
function isAttendanceData(data) {
  if (!data || typeof data !== 'object' || Array.isArray(data)) return false;
  const keys = Object.keys(data);
  return keys.length > 0 && keys.every(k => /^\d{4}-\d{2}-\d{2}$/.test(k) &&
    Object.values(data[k]).every(r => r && ATT_STATUSES.includes(r.status)));
}

// นำเข้าข้อมูลเช็คชื่อ (เขียนทับทั้งหมด)
function importAttendance(data) {
  attendance = data;
  saveAttendance();
  renderAttendance();
  showToast(`Import ข้อมูลเช็คชื่อสำเร็จ ${Object.keys(data).length} วัน`, 'success');
}

// Export ข้อมูลเช็คชื่อเป็น attendance.json
function exportAttendance() {
  const blob = new Blob([JSON.stringify(attendance, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'attendance.json';
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  showToast('Export ข้อมูลเช็คชื่อสำเร็จ', 'success');
}

// ----- สลับหน้า สมาชิก / เช็คชื่อ -----

// แสดงหน้าตามชื่อ ('members' หรือ 'attendance')
function showView(name) {
  const isAtt = name === 'attendance';
  if (isAtt && typeof exitSelectMode === 'function' && selectMode) exitSelectMode();
  document.getElementById('viewMembers').classList.toggle('d-none', isAtt);
  document.getElementById('viewAttendance').classList.toggle('d-none', !isAtt);
  document.getElementById('btnAddFab').classList.toggle('d-none', isAtt);
  document.querySelectorAll('.view-tab').forEach(t => t.setAttribute('aria-selected', String(t.dataset.view === name)));
  if (isAtt) renderAttendance();
}

// ----- ผูก Event -----

document.querySelectorAll('.view-tab').forEach(tab => tab.addEventListener('click', () => {
  history.replaceState(null, '', tab.dataset.view === 'attendance' ? '#attendance' : '#members');
  showView(tab.dataset.view);
}));
window.addEventListener('hashchange', () => showView(location.hash === '#attendance' ? 'attendance' : 'members'));

// กดปุ่มสถานะในรายชื่อ
document.getElementById('attList').addEventListener('click', (e) => {
  const btn = e.target.closest('[data-set]');
  if (btn) setAttendance(btn.dataset.member, btn.dataset.set);
});

// เปลี่ยนวันที่
document.getElementById('attDate').addEventListener('change', (e) => {
  if (e.target.value) { attDate = e.target.value; renderAttendance(); }
});
document.getElementById('attPrev').addEventListener('click', () => { attDate = shiftDate(attDate, -1); renderAttendance(); });
document.getElementById('attNext').addEventListener('click', () => { attDate = shiftDate(attDate, 1); renderAttendance(); });
document.getElementById('attToday').addEventListener('click', () => { attDate = todayStr(); renderAttendance(); });

// ค้นหาและตัวกรอง
document.getElementById('attSearch').addEventListener('input', renderAttendance);
document.getElementById('attChips').addEventListener('click', (e) => {
  const chip = e.target.closest('.chip');
  if (!chip) return;
  document.querySelectorAll('#attChips .chip').forEach(c => c.classList.toggle('active', c === chip));
  attFilter = chip.dataset.value;
  renderAttendance();
});

// ปุ่มเช็คที่เหลือทั้งหมด
document.getElementById('attRestPresent').addEventListener('click', () => markRemaining('มา'));
document.getElementById('attRestAbsent').addEventListener('click', () => markRemaining('ขาด'));
document.getElementById('btnExportAtt').addEventListener('click', exportAttendance);

// ----- เริ่มต้น -----
(async function initAttendance() {
  await loadAttendance();
  showView(location.hash === '#attendance' ? 'attendance' : 'members');
})();
