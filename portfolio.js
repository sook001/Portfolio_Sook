const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const pear = document.querySelector("[data-pear]");
if (pear) {
  const box = document.querySelector("[data-dialog]");
  const out = document.querySelector("[data-dialog-text]");
  const count = document.querySelector("[data-dialog-count]");
  const setFace = (f) => { pear.src = `Image/ui/pear-${f}.webp`; };
  ["idle", "shy", "blink", "smile"].forEach((f) => { new Image().src = `Image/ui/pear-${f}.webp`; });

  // Pear-chan talks line by line; click (or Enter) to read the next one
  const lines = [
    { face: "smile", text: "สวัสดี! เราชื่อแปรจัง มาสคอตที่ Sook ออกแบบเอง ภาพเราในเว็บนี้ Sook วาดเองทั้งหมดเลย" },
    { face: "idle", text: "Sook เป็นนักศึกษา ปวส. IT ที่อยากทำงานสายเกม ถนัดออกแบบตัวละครกับทำแอนิเมชัน" },
    { face: "shy", text: "เรื่องโค้ดขอตอบตามจริงนะ ยังเป็นระดับพื้นฐาน และใช้ AI ช่วยทำเว็บ แต่ตั้งใจฝึกต่อเรื่อย ๆ" },
    { face: "smile", text: "อยากดูอะไรก่อนดี? กดเมนูด้านบน หรือเลื่อนลงไปดูคลังผลงานได้เลย!" },
  ];
  let line = 0, face = "smile", typing;
  const show = (i) => {
    line = i; face = lines[i].face; setFace(face);
    count.textContent = `${i + 1} / ${lines.length}`;
    clearInterval(typing);
    const text = lines[i].text;
    if (reduce) { out.textContent = text; return; }
    let n = 0; out.textContent = "";
    typing = setInterval(() => { out.textContent = text.slice(0, ++n); if (n >= text.length) clearInterval(typing); }, 26);
  };
  const advance = () => {
    // first click finishes the line being typed, the next one moves on
    if (out.textContent !== lines[line].text) { clearInterval(typing); out.textContent = lines[line].text; return; }
    show((line + 1) % lines.length);
  };
  box.addEventListener("click", advance);
  box.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); advance(); } });
  show(0);

  if (!reduce) setInterval(() => {
    if (!pear.src.endsWith("pear-idle.webp")) return;
    setFace("blink"); setTimeout(() => setFace("idle"), 160);
  }, 3800);

  // Glitch the name once in a while
  const g = document.querySelector("[data-glitch]");
  if (!reduce) setInterval(() => { g.classList.add("is-on"); setTimeout(() => g.classList.remove("is-on"), 700); }, 5000);

  // Easter egg: poke Pear-chan 5 times to level up
  let pokes = 0, lv = 1;
  const lvEl = document.querySelector("[data-lv]"), toast = document.querySelector("[data-toast]");
  pear.addEventListener("click", () => {
    if (++pokes % 5) { setFace("shy"); setTimeout(() => setFace(face), 500); return; }
    lv = Math.min(lv * 3 + 6, 999); lvEl.textContent = `LV.${lv}`;
    toast.textContent = lv === 999 ? "LV.999 · MAX!" : `LEVEL UP! LV.${lv}`;
    toast.classList.add("is-on"); setTimeout(() => toast.classList.remove("is-on"), 1400);
  });
}

// Lightbox: artwork, video or a live demo page
const lb = document.querySelector("[data-lb]"), media = lb.querySelector("[data-lb-media]");
const lbTitle = lb.querySelector("[data-lb-title]"), lbCap = lb.querySelector("[data-lb-cap]"), lbOpen = lb.querySelector("[data-lb-open]");
const openLb = (el) => {
  media.innerHTML = "";
  const d = el.dataset;
  let node;
  if (d.demo) node = Object.assign(document.createElement("iframe"), { src: d.demo, title: d.title, loading: "lazy" });
  else if (d.video) node = Object.assign(document.createElement("video"), { src: d.video, controls: true, autoplay: true, playsInline: true });
  else node = Object.assign(document.createElement("img"), { src: d.img, alt: d.title });
  media.append(node);
  lbTitle.textContent = d.title || "";
  lbCap.textContent = d.caption || "";
  lbOpen.hidden = !d.demo; if (d.demo) lbOpen.href = d.demo;
  lb.showModal();
};
document.querySelectorAll(".shot, [data-demo]").forEach((el) => el.addEventListener("click", () => openLb(el)));
lb.querySelector("[data-lb-close]").addEventListener("click", () => lb.close());
lb.addEventListener("click", (e) => { if (e.target === lb) lb.close(); });
lb.addEventListener("close", () => { if (!lb.open) media.innerHTML = ""; });

// Gallery filters, with a count on each button
const filterBtns = document.querySelectorAll("[data-filter]");
const items = document.querySelectorAll("[data-kind]");
filterBtns.forEach((btn) => {
  const f = btn.dataset.filter;
  const n = f === "all" ? items.length : [...items].filter((i) => i.dataset.kind.split(" ").includes(f)).length;
  btn.insertAdjacentHTML("beforeend", `<span>${n}</span>`);
  btn.addEventListener("click", () => {
    filterBtns.forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
    items.forEach((i) => { i.hidden = f !== "all" && !i.dataset.kind.split(" ").includes(f); });
  });
});

// Copy e-mail
document.querySelectorAll("[data-copy]").forEach((b) => b.addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(b.dataset.copy); document.querySelector("[data-copied]").textContent = "คัดลอกอีเมลแล้ว ✓"; }
  catch { location.href = `mailto:${b.dataset.copy}`; }
}));
