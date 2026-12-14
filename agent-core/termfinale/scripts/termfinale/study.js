"use strict";
const el = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;"})[c]);
const exam = DATA.questions.filter(q => q.slot === "exam");
const fresh = () => ({
  tab: DATA.questions[0].slot, deadline: null, done: false,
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
el("hdr-sub").textContent = DATA.subtitle || "离线自测";
el("summary").textContent = exam.length + " 题 · " + DATA.points + " 分 · " + DATA.duration + " 分钟";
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
    if (running()) return;
    state.tab = button.dataset.tab;
    render();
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
    root.textContent = "开始后连续计时，交卷或时间结束后显示解析。刷新页面不会暂停计时。";
    return;
  }
  DATA.questions.forEach((q,i) => {
    if (q.slot !== slot) return;
    const card = document.createElement("article");
    card.className="card";
    const choice = q.options.length > 0;
    const locked = slot === "exam" && state.done;
    card.innerHTML = `
      <div class="q-head"><strong>第 ${q.number} 题 · ${q.points} 分</strong>
      <span class="badge">${esc(slot === "exam" ? q.section : q.topic)}</span></div>
      <div class="prompt">${esc(q.prompt)}</div>${q.media_html}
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
      label.append(input,input.value+". "+o);
      list.append(label);
    });
    else {
      const input=document.createElement("textarea");
      input.id="ans-"+i; input.rows=q.status === "manual" ? 5 : 2;
      input.placeholder="写下你的答案"; input.value=state.answers[i]; input.disabled=locked;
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
    rub.textContent=["参考答案　"+(q.display_answer ?? q.answer), ...q.steps, q.rubric_note,
        ...q.required_points.map(p=>"采分词　"+p), q.trap && "易错点　"+q.trap,
        ...q.sources.map(src=>"来源　"+src)].filter(Boolean).join("\n");
    card.append(actions,rub);
    if (locked) checkQ(i, false);
  });
  if (!root.childElementCount) root.textContent="本课程暂无专项练习。";
}
function renderCards() {
  const cards=DATA.cards.filter(c=>state.done || c.slot !== "exam");
  const root=el("tab-cards");
  if (!cards.length) { root.textContent="暂无卡片，模拟题在交卷后解锁。"; return; }
  const idx=state.ratings.length % cards.length, c=cards[idx];
  root.innerHTML='<p>第 '+(idx+1)+' / '+cards.length+' 张 · 已自评 '+state.ratings.length+
    ' 次</p><button class="flashcard" style="width:100%"><div class="front">'+esc(c.front)+'</div>'+
    c.media_html+'<div class="back">'+esc(c.back)+'</div><small>点击翻面</small></button><div class="fsrs-bar"></div>';
  const face=root.querySelector(".flashcard");
  face.onclick=()=>face.classList.toggle("flipped");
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
    item.innerHTML=esc(labels[cause])+" · "+esc(q.prompt)+q.media_html;
    const detail = document.createElement("div");
    detail.className = "prompt";
    detail.textContent = [...q.options.map((option, n) => String.fromCharCode(65+n)+". "+option),
      "作答　"+submitted, "参考答案　"+(q.display_answer ?? q.answer), ...q.steps, q.rubric_note,
      q.trap && "易错点　"+q.trap, ...q.sources.map(src=>"来源　"+src)].filter(Boolean).join("\n");
    item.append(detail);
    root.append(item);
  });
  if (!wrong.length) root.append("　暂无待复核记录。");
}
function render() {
  if (running()) state.tab="exam";
  for (const b of document.querySelectorAll("[data-tab]")) {
    const active = b.dataset.tab===state.tab;
    b.disabled=running()&&!active;
    b.classList.toggle("active",active);
    el("tab-"+b.dataset.tab).classList.toggle("active",active);
  }
  el("start").hidden=running()||state.done;
  el("finish").hidden=!running();
  questions("drill",el("tab-drill"));
  questions("exam",el("paper"));
  renderCards();
  renderErrors();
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
  try {
    if (navigator.locks) {
      el("busy").hidden = false;
      await navigator.locks.request(storageKey, () => {
        if (closed) return;
        acquired = true;
        startSession();
        return new Promise(resolve => { release = resolve; });
      });
      return;
    }
  } catch (error) {
    if (acquired) throw error;
    // Some local file origins cannot acquire locks.
  }
  startSession();
}
openSession();
