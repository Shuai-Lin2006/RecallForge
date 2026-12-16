"use strict";
const el = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;"})[c]);
const exam = DATA.questions.filter(q => q.slot === "exam");
const drills = DATA.questions.filter(q => q.slot === "drill");
const available = {
  lecture: true, drill: !!drills.length, exam: !!exam.length,
  cards: !!DATA.cards.length, errors: !!(DATA.questions.length || DATA.cards.length)
};
for (const btn of document.querySelectorAll("[data-tab], [data-jump]")) {
  btn.hidden = !available[btn.dataset.tab || btn.dataset.jump];
}
// The visible steps depend on which materials were requested.
for (const selector of [".tab-btn", ".g-step"]) {
  let n = 0;
  for (const btn of document.querySelectorAll(selector)) {
    if (btn.hidden) continue;
    const label = (btn.querySelector("b") || btn).firstChild;
    label.textContent = label.textContent.replace(/^[①②③④⑤]/, "①②③④⑤"[n++]);
  }
}
const advance = document.querySelector("#tab-lecture [data-jump]");
if (advance && !drills.length) {
  const next = exam.length ? "exam" : "cards";
  advance.dataset.jump = next;
  advance.hidden = !available[next];
  advance.textContent = next === "exam" ? "进入限时模考 →" : "去回忆卡片自测 →";
}
const defaultTab = () => (DATA.topic_count ? "lecture" : (DATA.questions[0] ? DATA.questions[0].slot : "lecture"));
const fresh = () => ({
  tab: defaultTab(), deadline: null, done: false,
  answers: DATA.questions.map(() => ""), causes: {}, ratings: []
});
let state = fresh();
let persistent = true;
let snapshot = null;
let closed = false;
let release, timer;
function warn() {
  persistent = false;
  el("storage").textContent = "无法保存进度，仅本页有效。请及时导出。";
}
function save() {
  if (!persistent || closed) return;
  try {
    // Also protect against older pages and browsers without Web Locks.
    if (localStorage.getItem(storageKey) !== snapshot) {
      persistent = false;
      el("storage").textContent = "其他页面已更改进度。此页已停止保存，请先导出本页记录再刷新。";
      return;
    }
    const next = JSON.stringify(state);
    if (snapshot !== next) localStorage.setItem(storageKey, next);
    snapshot = next;
    el("storage").textContent = "作答保存在此浏览器，请勿在共享设备留存";
  } catch { warn(); }
}
el("reset").onclick = () => {
  if (!confirm("清除本课程的作答、模考计时、错题和自评记录？")) return;
  state = fresh();
  render();
};
el("hdr-course").textContent = DATA.course + " · RecallForge";
el("hdr-title").textContent = DATA.title;
el("hdr-sub").textContent = DATA.subtitle || "单文件离线复习工作台";
el("summary").textContent = exam.length + " 题 · " + DATA.points + " 分 · " + DATA.duration + " 分钟";
if (el("cnt-lecture")) el("cnt-lecture").textContent = (DATA.topic_count || 0) + "节";
if (el("cnt-drill")) el("cnt-drill").textContent = drills.length + "题";
if (el("cnt-exam")) el("cnt-exam").textContent = exam.length + "题";
if (el("cnt-cards")) el("cnt-cards").textContent = DATA.cards.length + "张";
if (el("toggle-guide")) {
  el("toggle-guide").onclick = () => {
    const steps = el("guide-steps");
    steps.hidden = !steps.hidden;
    el("toggle-guide").textContent = steps.hidden ? "展开引导" : "收起指引";
  };
}
function jumpTab(tab) {
  if (running() || !available[tab]) return;
  state.tab = tab;
  render();
  window.scrollTo({top: 0, behavior: "smooth"});
}
for (const btn of document.querySelectorAll("[data-jump]")) {
  btn.onclick = () => jumpTab(btn.dataset.jump);
}
for (const line of DATA.instructions) {
  const item = document.createElement("li");
  item.textContent = line;
  el("instructions").append(item);
}
el("instructions").hidden = !DATA.instructions.length;
const running = () => state.deadline !== null && !state.done;
function tick() {
  const seconds = state.done ? 0 : running()
    ? Math.max(0, Math.ceil((state.deadline - Date.now()) / 1000)) : DATA.duration * 60;
  el("timer-box").textContent = state.done ? "已交卷" :
    [Math.floor(seconds / 60), seconds % 60].map(n => String(n).padStart(2,"0")).join(":");
  if (running() && !seconds) finish();
}
function finish() {
  state.done = true;
  render();
}
el("start").onclick = () => {
  if (state.done || running()) return;
  state.deadline = Date.now() + 60000 * DATA.duration;
  render();
};
el("finish").onclick = () => { if (running() && confirm("交卷后作答锁定，显示参考答案。")) finish(); };
for (const button of document.querySelectorAll("[data-tab]")) {
  button.onclick = () => {
    jumpTab(button.dataset.tab);
  };
}

// A conservative self-check. Only tf grade applies verified outcomes to a profile.
function parseQty(text) {
  const norm = String(text).trim().replace(/−/g,"-").replace(/Ω/g,"Ω").replace(/µ/g,"μ");
  const m = norm.match(/^([+-]?(?:\d+\/\d+|(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?))\s*(%|km\/h|m\/s\^2|m\/s²|m\/s|mol\/L|min|h|([kmuμnMGc])?(V|A|Ω|ohm|W|s|Hz|F|H|J|N|Pa|m|g|mol|L|M|K|C|T|rad|eV))?$/);
  if (!m || m[1].length > 160) return null;
  const [n,d="1"] = m[1].split("/");
  const baseNum = Number(n) / Number(d);
  if (!Number.isFinite(baseNum)) return null;
  const rawUnit = m[2] || "";
  if (rawUnit === "%") return {val: baseNum * 0.01, unit: undefined};
  if (rawUnit === "km/h") return {val: baseNum / 3.6, unit: "m/s"};
  if (rawUnit === "m/s") return {val: baseNum, unit: "m/s"};
  if (rawUnit === "m/s^2" || rawUnit === "m/s²") return {val: baseNum, unit: "m/s^2"};
  if (rawUnit === "mol/L") return {val: baseNum, unit: "M"};
  if (rawUnit === "min") return {val: baseNum * 60, unit: "s"};
  if (rawUnit === "h") return {val: baseNum * 3600, unit: "s"};
  const scale = ({k:1e3,m:1e-3,u:1e-6,"μ":1e-6,n:1e-9,M:1e6,G:1e9,c:1e-2})[m[3]] ?? 1;
  const val = baseNum * scale;
  return Number.isFinite(val) ? {val, unit:m[4] === "ohm" ? "Ω" : m[4]} : null;
}
// Match the bounded Fraction comparisons in tf grade without rounding large counts.
function exactRatio(text, count) {
  if (text.length > 512) return null;
  const s = count ? text : text.replace(/−/g,"-").replace(/／/g,"/");
  const valid = count ? /^[0-9]+(?:[./][0-9]+)?$/ : /^-?[0-9]{1,14}(?:[./][0-9]{1,14})?$/;
  if (!valid.test(s)) return null;
  const [n, d="1"] = s.split("/");
  if (n.includes(".")) {
    const [whole, digits] = n.split(".");
    return [BigInt(whole+digits), 10n ** BigInt(digits.length)];
  }
  return BigInt(d) ? [BigInt(n), BigInt(d)] : null;
}
function isEquivalentAnswer(sub,q) {
  const s = sub.trim(), expected = String(q.expected).trim();
  if (!s) return false;
  if (q.count || q.verifier === "sympy_calculus") {
    const a = exactRatio(s,q.count), b = exactRatio(q.count ? expected : q.answer.trim(),q.count);
    return !!(a && b && a[0]*b[1] === b[0]*a[1]);
  }
  if (q.objective_kind === "exact_match") {
    const key = s.replace(/−/g,"-").replace(/\s+/g," ").toLowerCase();
    return q.accepted.includes(key);
  }
  if (q.objective_kind === "choice") return s.toUpperCase() === expected.toUpperCase();
  if (q.objective_kind === "multi_choice") {
    const valid = /^[A-F](?:\s*[,，、]?\s*[A-F])*$/i;
    const keys = v => v.toUpperCase().replace(/[,，、\s]/g,"").split("").sort().join("");
    return valid.test(s) && keys(s) === keys(expected);
  }
  if (q.verifier === "organic_chem" && q.accepted) return q.accepted.includes(s.toLowerCase());
  if (s === q.answer.trim() || (s === expected && q.verifier !== "code_test")) return true;
  if (q.objective_kind === "true_false") {
    const normal = v => /^(正确|对|是|true|t|yes|√)$/i.test(v) ? "T" :
      /^(错误|错|否|false|f|no|×)$/i.test(v) ? "F" : "";
    return !!normal(s) && normal(s) === normal(expected);
  }
  if (!["numeric_unit","stats_prob","scipy_stats"].includes(q.verifier)) return false;
  const a = parseQty(s), b = parseQty(expected);
  return !!a && !!b && a.unit === b.unit && (!q.probability || (a.val >= 0 && a.val <= 1)) &&
    Math.abs(a.val-b.val) <= Math.max(Math.abs(a.val),Math.abs(b.val))*q.rel_tol;
}
const labels = {
  sign_error:"符号错误", unit_mismatch:"单位换算", concept_confusion:"概念或方法",
  missing_rubric_point:"采分点遗漏", calculation_slip:"计算失误", review:"待复核"
};
function checkQ(i, persist=true) {
  const q = DATA.questions[i], value = state.answers[i];
  if (q.slot === "exam" && !state.done) return;
  el("rub-"+i).classList.add("show");
  let msg;
  if (q.status === "manual") {
    const missing = q.required_points.filter(pt => !value.includes(pt));
    msg = "请人工核对推理和评分细则。" + (missing.length ? "未检出原词 " + missing.join("、") : "");
  } else if (!value.trim()) {
    msg = "尚未作答";
  } else if (isEquivalentAnswer(value,q)) {
    msg = q.status === "key_checked" ? "与作者答案键一致，仍需核实题意" : "与参考值一致";
    if (state.causes[i] === "review") delete state.causes[i];
  } else {
    msg = "未匹配，请对照解析或用 tf grade 复核等价答案";
    state.causes[i] ||= "review";
  }
  el("res-"+i).textContent = msg;
  el("cause-"+i).value = state.causes[i] || "";
  if (persist) save();
}
function questions(slot,root) {
  root.replaceChildren();
  if (slot === "exam" && !running() && !state.done) {
    const cover = document.createElement("div");
    cover.className = "exam-cover";
    cover.innerHTML = `<h3>全真限时模拟卷（${exam.length} 题 · ${DATA.points} 分 · ${DATA.duration} 分钟）</h3>
      <p>点击下方按钮后开始连续计时，交卷或时间结束后自动解锁全套参考答案、分步评分细则与错因标记。刷新页面不会暂停计时。</p>`;
    const startBtn = document.createElement("button");
    startBtn.className = "btn";
    startBtn.textContent = "立即开始限时模考";
    startBtn.onclick = () => el("start").click();
    cover.append(startBtn);
    root.append(cover);
    return;
  }
  DATA.questions.forEach((q,i) => {
    if (q.slot !== slot) return;
    const card = document.createElement("article");
    card.className="card";
    const choice = q.options.length > 0;
    const locked = slot === "exam" && state.done;
    const ptsTag = q.points ? (" · " + q.points + " 分") : "";
    card.innerHTML = `
      <div class="q-head"><strong>第 ${q.number} 题${ptsTag}</strong>
      <span class="badge">${esc(slot === "exam" ? q.section : q.topic)}</span></div>
      <div class="prompt">${q.prompt_html || esc(q.prompt)}</div>${q.media_html}
      <div class="opt-list"></div>`;
    const list = card.querySelector(".opt-list");
    function update(value) {
      if (slot === "exam" && Date.now() >= state.deadline) { tick(); return; }
      state.answers[i] = value;
      if (state.causes[i] === "review") delete state.causes[i];
      if (slot === "drill") {
        el("rub-"+i).classList.remove("show");
        el("res-"+i).textContent = "";
        el("cause-"+i).value = state.causes[i] || "";
      }
      save();
    }
    if (choice) q.options.forEach((o,j) => {
      const label=document.createElement("label"), input=document.createElement("input");
      input.type = q.multi || q.objective_kind === "multi_choice" ? "checkbox" : "radio";
      input.name="opt-"+i; input.value=String.fromCharCode(65+j);
      input.checked=state.answers[i].split(",").includes(input.value);
      input.disabled=locked;
      input.onchange=() => update([...list.querySelectorAll("input:checked")].map(e=>e.value).join(","));
      const txt = document.createElement("span");
      txt.innerHTML = "<strong>" + input.value + ".</strong> " + ((q.options_html && q.options_html[j]) || esc(o));
      label.append(input, txt);
      list.append(label);
    });
    else {
      const input=document.createElement("textarea");
      input.id="ans-"+i; input.rows=q.status === "manual" ? 5 : 2;
      input.placeholder=slot === "exam" ? "写下答案，交卷后核对" : "写下你的答案（填完后点下方「核对答案」）"; input.value=state.answers[i]; input.disabled=locked;
      input.oninput=()=>update(input.value);
      list.append(input);
    }
    root.append(card);
    if (slot === "exam" && !locked) return;
    const actions=document.createElement("div");
    actions.className="btn-row";
    const btn=document.createElement("button");
    btn.textContent="核对答案"; btn.className="btn"; btn.onclick=()=>checkQ(i);
    const cause=document.createElement("select");
    cause.id="cause-"+i;
    cause.add(new Option("标记错因…",""));
    for (const [k,v] of Object.entries(labels)) cause.add(new Option(v,k));
    cause.value=state.causes[i]||"";
    cause.onchange=()=>{ state.causes[i]=cause.value; save(); };
    const result=document.createElement("span");
    result.id="res-"+i;
    actions.append(btn,cause,result);
    const rub=document.createElement("div");
    rub.id="rub-"+i; rub.className="rubric";
    const ansHtml = q.display_answer_html || esc(q.display_answer ?? q.answer);
    const stepsHtml = (q.steps_html && q.steps_html.length ? q.steps_html : q.steps.map(esc))
      .map(s => `<div class="rub-line">${s}</div>`).join("");
    const extraHtml = [
      q.rubric_note_html ? `<div class="rub-line"><strong>阅卷补充：</strong>${q.rubric_note_html}</div>` : (q.rubric_note ? `<div class="rub-line"><strong>阅卷补充：</strong>${esc(q.rubric_note)}</div>` : ""),
      q.required_points.length ? `<div class="rub-line"><strong>必备采分词：</strong>${esc(q.required_points.join("、"))}</div>` : "",
      q.trap_html ? `<div class="rub-line"><strong>易错点：</strong>${q.trap_html}</div>` : (q.trap ? `<div class="rub-line"><strong>易错点：</strong>${esc(q.trap)}</div>` : ""),
      q.sources.length ? `<div class="rub-src">来源：${esc(q.sources.join(" ｜ "))}</div>` : "",
    ].filter(Boolean).join("");
    rub.innerHTML = `<div class="rub-ans">参考答案：${ansHtml}</div>${stepsHtml}${extraHtml}`;
    card.append(actions,rub);
    if (locked) checkQ(i, false);
  });
  if (!root.childElementCount) {
    root.innerHTML = '<div class="card">本课程暂无专项练习，可直接进入「限时模考」或「回忆卡片」。</div>';
  }
  if (slot === "drill") {
    const nav = document.createElement("div");
    nav.className = "step-next-bar";
    const nxt = document.createElement("button");
    nxt.className = "btn";
    nxt.textContent = exam.length ? "进入限时模考 →" : "去回忆卡片自测 →";
    nxt.onclick = () => jumpTab(exam.length ? "exam" : "cards");
    nav.append(nxt);
    root.append(nav);
  }
}
function renderCards() {
  const cards=DATA.cards.filter(c=>state.done || c.slot !== "exam");
  const root=el("tab-cards");
  if (!cards.length) {
    root.innerHTML='<div class="card">暂无可刷卡片，模拟题卡片将在交卷后自动解锁。</div>';
    return;
  }
  const idx=state.ratings.length % cards.length, c=cards[idx];
  root.innerHTML='<p style="color:var(--muted);font-size:13.5px">第 '+(idx+1)+' / '+cards.length+' 张 · 标签：<strong>'+esc(c.tag || c.topic)+'</strong> · 已自评 '+state.ratings.length+
    ' 次</p><button class="flashcard" type="button"><div class="front">'+(c.front_html || esc(c.front))+'</div>'+
    c.media_html+'<div class="back">'+(c.back_html || esc(c.back))+'</div><small style="margin-top:14px;color:var(--muted)">点击卡片翻面查看答案与解析</small></button><div class="fsrs-bar"></div>';
  const face=root.querySelector(".flashcard");
  face.onclick = event => {
    if (!event.target.closest(".fig-box")) face.classList.toggle("flipped");
  };
  ["Again · 忘了","Hard · 吃力","Good · 记得","Easy · 轻松"].forEach((name,i)=>{
    const btn=document.createElement("button");
    btn.textContent=name; btn.className="r-"+name.split(" ")[0].toLowerCase();
    btn.onclick=()=>{
      const now = new Date(), offset = -now.getTimezoneOffset();
      const pad = n => String(Math.floor(Math.abs(n))).padStart(2,"0");
      const at = new Date(now.getTime()+offset*60000).toISOString().slice(0,-1) +
        (offset >= 0 ? "+" : "-") + pad(offset/60) + ":" + pad(offset%60);
      state.ratings.push({card:c.id,topic:c.topic,rating:i+1,at});
      save(); renderCards();
    };
    root.querySelector(".fsrs-bar").append(btn);
  });
  const nav = document.createElement("div");
  nav.className = "step-next-bar";
  const nxt = document.createElement("button");
  nxt.className = "btn";
  nxt.textContent = "刷完一轮？下一步：查看错题并导出记录 →";
  nxt.onclick = () => jumpTab("errors");
  nav.append(nxt);
  root.append(nav);
}
function downloadText(name, data, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([data], {type}));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function renderErrors() {
  const root=el("tab-errors"), wrong=[];
  root.replaceChildren();
  const btn=document.createElement("button");
  btn.className="btn"; btn.textContent="导出 review_session.json";
  btn.onclick=()=>{
    const answers = Object.fromEntries(DATA.questions.flatMap((q,i) =>
      state.answers[i].trim() && (q.slot !== "exam" || state.done)
        ? [[q.id, state.answers[i]]] : []));
    const data={format:"termfinale.review.v1", course:DATA.course, pack_sha256:DATA.pack_sha256,
      exported_at:new Date().toISOString(), answers, fsrs_reviews:state.ratings, wrong_items:wrong};
    downloadText("review_session.json", JSON.stringify(data), "application/json");
  };
  const notice = document.createElement("p");
  notice.textContent = "导出包含已填的练习、交卷后的模考作答、错题与自评。请妥善保管文件。用 tf grade 判分，tf sync 仅导入自评。";
  root.append(btn, notice);
  DATA.questions.forEach((q,i)=>{
    if (!state.causes[i] || (q.slot==="exam" && !state.done)) return;
    const cause=state.causes[i], submitted=state.answers[i];
    wrong.push({id:q.id,topic:q.topic,prompt:q.prompt,expected:q.answer,submitted,cause});
    const item=document.createElement("div");
    item.className="card";
    item.innerHTML='<div class="q-head"><span class="badge crimson">'+esc(labels[cause])+'</span><span class="badge">'+esc(q.topic)+'</span></div><div class="prompt">'+(q.prompt_html || esc(q.prompt))+'</div>'+q.media_html;
    const detail = document.createElement("div");
    detail.className = "rubric show";
    const optsHtml = (q.options_html && q.options_html.length ? q.options_html : q.options.map(esc))
      .map((o, n) => `<div class="rub-line"><strong>${String.fromCharCode(65+n)}.</strong> ${o}</div>`).join("");
    const stepsHtml = (q.steps_html && q.steps_html.length ? q.steps_html : q.steps.map(esc))
      .map(s => `<div class="rub-line">${s}</div>`).join("");
    detail.innerHTML = `${optsHtml}<div class="rub-line"><strong>你的作答：</strong>${esc(submitted || "（未填）")}</div>`
      + `<div class="rub-ans">参考答案：${q.display_answer_html || esc(q.display_answer ?? q.answer)}</div>`
      + stepsHtml
      + (q.trap_html ? `<div class="rub-line"><strong>易错点：</strong>${q.trap_html}</div>` : "")
      + (q.sources.length ? `<div class="rub-src">来源：${esc(q.sources.join(" ｜ "))}</div>` : "");
    item.append(detail);
    root.append(item);
  });
  if (el("cnt-errors")) el("cnt-errors").textContent = wrong.length + "题";
  if (!wrong.length) root.append(Object.assign(document.createElement("div"), {className: "card", textContent: "暂无待复核错题。做专项练习或模考后标记错因，这里会自动汇总。"}));
}
function render() {
  if (!available[state.tab]) state.tab=defaultTab();
  if (running()) state.tab="exam";
  el("guide-banner").hidden = running() || !available.errors;
  el("reset").hidden = !available.errors;
  for (const b of document.querySelectorAll("[data-tab]")) {
    const active = b.dataset.tab===state.tab;
    b.disabled=running()&&!active;
    b.classList.toggle("active",active);
    el("tab-"+b.dataset.tab).classList.toggle("active",active);
  }
  el("start").hidden=running()||state.done;
  el("finish").hidden=!running();
  if (drills.length) questions("drill",el("tab-drill"));
  if (exam.length) questions("exam",el("paper"));
  if (state.tab === "cards") renderCards();
  if (state.tab === "errors") renderErrors();
  else el("cnt-errors").textContent = Object.values(state.causes).filter(Boolean).length + "题";
  save();
  tick();
}
function startSession() {
  if (closed) return;
  try {
    snapshot = localStorage.getItem(storageKey);
    if (snapshot !== null) {
      const old = JSON.parse(snapshot);
      if (!(old && ["lecture","drill","exam","cards","errors"].includes(old.tab) &&
        Array.isArray(old.answers) && old.answers.length === DATA.questions.length &&
        old.answers.every(s => typeof s === "string") && Array.isArray(old.ratings) &&
        old.causes && typeof old.causes === "object" && !Array.isArray(old.causes) &&
        typeof old.done === "boolean" && (old.deadline === null || Number.isFinite(old.deadline)))) {
        throw new Error("Unrecognized local progress");
      }
      state = old;
    }
  } catch {
    if (snapshot === null) {
      warn();
    } else {
      // Never replace unreadable progress with fresh answers on the first render.
      persistent = false;
      const target = el("storage");
      target.textContent = "旧进度无法读取，已保留原记录。本页新作答仅临时有效，请及时导出。";
      const backup = document.createElement("button");
      backup.textContent = "下载旧记录备份";
      backup.onclick = () => downloadText("termfinale-recovery.txt", snapshot, "text/plain");
      target.append(backup);
    }
  }
  if (window.matchMedia("(max-width: 720px)").matches) el("toggle-guide").click();
  render();
  el("busy").hidden = true;
  el("workbench").hidden = false;
  timer = setInterval(tick, 500);
}
window.addEventListener("pagehide", () => {
  closed = true;
  clearInterval(timer);
  if (release) release();
});
window.addEventListener("pageshow", event => {
  if (event.persisted) location.reload();
});

async function openSession() {
  let acquired = false;
  let started = false;
  let busyTimer = null;
  const boot = () => {
    if (busyTimer) { clearTimeout(busyTimer); busyTimer = null; }
    if (!started) { started = true; startSession(); }
  };
  try {
    if (navigator.locks) {
      busyTimer = setTimeout(() => { if (!started && !closed) el("busy").hidden = false; }, 180);
      await navigator.locks.request(storageKey, () => {
        if (closed) return;
        acquired = true;
        boot();
        return new Promise(resolve => { release = resolve; });
      });
      return;
    }
  } catch (error) {
    if (acquired) {
      el("busy").hidden = true;
      console.error(error);
      return;
    }
    // Some local file origins cannot acquire locks.
  }
  boot();
}
openSession();

// Keep figures in the document for offline and no-script reading.
const viewer = el("figure-view");
if (viewer && typeof viewer.showModal === "function") {
  const pane = el("figure-scroll");
  let zoom = 1;
  function resizeFigure(delta) {
    zoom = Math.min(6, Math.max(1, zoom + delta));
    pane.firstElementChild.style.width = zoom * 100 + "%";
    el("figure-scale").textContent = zoom * 100 + "%";
    el("figure-minus").disabled = zoom === 1;
    el("figure-plus").disabled = zoom === 6;
  }
  function prepareFigures(root) {
    for (const figure of root.querySelectorAll(".fig-box:not([tabindex])")) {
      if (viewer.contains(figure) || figure.closest("button")) continue;
      figure.tabIndex = 0;
      figure.setAttribute("role", "button");
      figure.title = "点击或按回车放大查看";
    }
  }
  prepareFigures(document);
  new MutationObserver(changes => {
    for (const change of changes) for (const node of change.addedNodes) {
      if (node.nodeType === 1 && !viewer.contains(node)) prepareFigures(node.parentElement || node);
    }
  }).observe(document.body, {childList:true, subtree:true});
  function showFigure(e) {
    const figure = e.target.closest(".fig-box");
    if (!figure || viewer.open || (e.type === "keydown" && !["Enter"," "].includes(e.key))) return;
    e.preventDefault();
    const copy = figure.cloneNode(true);
    copy.removeAttribute("tabindex");
    copy.removeAttribute("role");
    copy.removeAttribute("title");
    pane.replaceChildren(copy);
    viewer.showModal();
    resizeFigure(-6);
    pane.scrollTop = pane.scrollLeft = 0;
  }
  document.addEventListener("click", showFigure);
  document.addEventListener("keydown", showFigure);
  el("figure-minus").onclick = () => resizeFigure(-0.5);
  el("figure-plus").onclick = () => resizeFigure(0.5);
  el("figure-close").onclick = () => viewer.close();
  viewer.onclose = () => pane.replaceChildren();
}
