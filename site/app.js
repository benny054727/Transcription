"use strict";
const $ = id => document.getElementById(id);
const CHUNK = 2 * 1024 * 1024;
const MISSED = "[דיבור לא ברור]";
const sleep = ms => new Promise(r => setTimeout(r, ms));

/* ---- calls are stored on this device only ---- */
const db = new Promise((resolve, reject) => {
  const open = indexedDB.open("tamlul", 1);
  open.onupgradeneeded = () => open.result.createObjectStore("calls", { keyPath: "id" });
  open.onsuccess = () => resolve(open.result);
  open.onerror = () => reject(open.error);
});
const calls = async (mode, act) => {
  const tx = (await db).transaction("calls", mode), request = act(tx.objectStore("calls"));
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve(request.result);
    tx.onerror = tx.onabort = () => reject(tx.error);
  });
};
const save = call => calls("readwrite", s => s.put(call));

/* ---- server ---- */
class HttpError extends Error { constructor(status) { super("HTTP " + status); this.status = status; } }
async function api(path, options = {}) {
  const response = await fetch("/api/" + path, { ...options, headers: { Authorization: "Bearer " + localStorage.key_ } });
  if (!response.ok) throw new HttpError(response.status);
  return response.json();
}
/* Phone connections drop, so network and server failures are retried. */
async function steady(path, options) {
  for (let attempt = 0; ; attempt++) {
    try { return await api(path, options); }
    catch (e) {
      if ((e.status && e.status < 500) || attempt >= 6) throw e;
      await sleep(1000 * 2 ** attempt);
    }
  }
}

/* ---- screens ---- */
let current = null; // the call on screen
function show(view, title = "תמלול שיחות") {
  for (const v of document.querySelectorAll(".view")) v.hidden = v.id !== view;
  $("heading").textContent = title;
  $("back").hidden = !["work", "call"].includes(view);
  $("remove").hidden = $("back").hidden;
  if (view !== "call") { $("audio").pause(); stopAt = null; }
  scrollTo(0, 0);
}
function signOut() { localStorage.removeItem("key_"); current = null; show("login"); }

const clock = s => {
  s = Math.floor(s);
  const two = n => String(n).padStart(2, "0");
  return (s >= 3600 ? Math.floor(s / 3600) + ":" : "") + two(Math.floor(s / 60) % 60) + ":" + two(s % 60);
};

async function home() {
  current = null;
  const all = (await calls("readonly", s => s.getAll())).sort((a, b) => b.created - a.created);
  $("list").replaceChildren(...all.map(call => {
    const li = document.createElement("li"), button = document.createElement("button"), name = document.createElement("b"), small = document.createElement("small");
    name.textContent = call.title;
    const date = new Date(call.created).toLocaleDateString("he-IL", { day: "numeric", month: "long", year: "numeric" });
    small.textContent = date + " · " + (call.transcript ? "מוכן" : call.error ? "לא הושלם" : "בתהליך");
    button.append(name, small);
    button.onclick = () => openCall(call.id);
    li.append(button);
    return li;
  }));
  $("list-title").hidden = !all.length;
  show("home");
}

async function openCall(id) {
  const call = await calls("readonly", s => s.get(id));
  if (!call) return home();
  current = call;
  if (call.transcript) { history.pushState(0, ""); return read(call); }
  history.pushState(0, "");
  work(call);
}

/* ---- login ---- */
$("login").onsubmit = async e => {
  e.preventDefault();
  $("login-error").textContent = "";
  localStorage.key_ = [...new TextEncoder().encode($("password").value)].map(b => b.toString(16).padStart(2, "0")).join("");
  try { await api("me"); $("password").value = ""; home(); }
  catch (error) {
    localStorage.removeItem("key_");
    $("login-error").textContent = error.status === 401 ? "הסיסמה לא נכונה." : "אין חיבור לאתר. בדוק את האינטרנט ונסה שוב.";
  }
};

/* ---- new recording ---- */
$("file").onchange = async () => {
  const file = $("file").files[0];
  if (!file) return;
  $("home-error").textContent = "";
  try {
    if (!file.size) throw new Error("הקובץ ריק. בחר הקלטה אחרת.");
    if (file.size > CHUNK * 250) throw new Error("הקובץ גדול מ-500MB. בחר הקלטה קטנה יותר.");
    const call = {
      id: crypto.randomUUID(), title: file.name.replace(/\.[^.]+$/, ""), created: Date.now(),
      speakers: +document.querySelector("#speakers input:checked").value,
      audio: new Blob([await file.arrayBuffer()], { type: file.type }),
    };
    try { await save(call); } catch { throw new Error("אין מספיק מקום פנוי בטלפון לשמירת ההקלטה."); }
    navigator.storage?.persist?.();
    openCall(call.id);
  } catch (error) { $("home-error").textContent = error.message; }
  finally { $("file").value = ""; }
};

/* ---- upload and progress; safe to leave and come back ---- */
const running = new Set();
const STEPS = ["uploading", "preparing", "speakers", "words"];
function paint(call, stage, progress, note) {
  if (current?.id !== call.id) return;
  const at = STEPS.indexOf(stage === "waiting" ? "preparing" : stage);
  document.querySelectorAll("#steps li").forEach((li, i) => { li.className = i < at ? "past" : i === at ? "now" : ""; });
  if (progress) $("progress").value = progress; else $("progress").removeAttribute("value");
  $("work-note").textContent = note;
}
async function work(call) {
  show("work");
  $("work-name").textContent = call.title;
  $("work-error").textContent = call.error || "";
  $("retry").hidden = !call.error;
  $("progress").hidden = !!call.error;
  if (call.error) { $("work-note").textContent = ""; document.querySelectorAll("#steps li").forEach(li => li.className = ""); return; }
  if (running.has(call.id)) return;
  running.add(call.id);
  let lock;
  try {
    if (!call.started) {
      lock = await navigator.wakeLock?.request("screen").catch(() => null);
      const note = "אל תסגור את הדף עד שההעלאה מסתיימת.";
      const chunks = Math.ceil(call.audio.size / CHUNK);
      paint(call, "uploading", 0, note);
      const { job } = await steady(`jobs?speakers=${call.speakers}&chunks=${chunks}`, { method: "POST" });
      call.job = job;
      for (let i = 0; i < chunks; i++) {
        await steady(`jobs/${job}/${i}`, { method: "PUT", body: call.audio.slice(i * CHUNK, (i + 1) * CHUNK) });
        paint(call, "uploading", (i + 1) / chunks, note);
      }
      await steady(`jobs/${job}/start`, { method: "POST" });
      call.started = true;
      if (!await update(call)) return;
      lock?.release();
    }
    for (;;) {
      const state = await steady("jobs/" + call.job);
      if (state.stage === "error") throw new Error(state.message);
      if (state.stage === "done") {
        if (!state.transcript.lines.length) throw new Error("לא נמצא דיבור בהקלטה.");
        call.transcript = state.transcript;
        if (!await update(call)) return;
        api("jobs/" + call.job, { method: "DELETE" }).catch(() => {}); // otherwise removed within two days
        if (current?.id === call.id) { current = call; read(call); }
        else if (!current && !$("home").hidden) home();
        return;
      }
      paint(call, state.stage, state.progress, "אפשר לסגור ולחזור אחר כך. התמלול ממשיך לבד.");
      await sleep(3000);
    }
  } catch (error) {
    if (error.status === 401) return signOut();
    // Once started, a lost connection is no failure: the job continues and is picked up on return.
    const offline = call.started && error instanceof TypeError;
    call.error = offline ? "" : error.status === 404 ? "התמלול כבר לא נמצא בשרת. אפשר לנסות שוב." : error instanceof HttpError || error instanceof TypeError ? "ההעלאה נכשלה. בדוק את האינטרנט ונסה שוב." : error.message;
    if (call.error && !await update(call)) return;
    if (current?.id !== call.id) return;
    $("work-note").textContent = "";
    $("progress").hidden = true;
    $("retry").hidden = false;
    $("work-error").textContent = call.error || "אין חיבור לאינטרנט. התמלול ממשיך בשרת.";
  } finally { running.delete(call.id); lock?.release(); }
}
/* Saves unless the call was deleted meanwhile. */
async function update(call) {
  if (!await calls("readonly", s => s.get(call.id))) { if (call.job) api("jobs/" + call.job, { method: "DELETE" }).catch(() => {}); return false; }
  await save(call);
  return true;
}
$("retry").onclick = async () => {
  const call = current;
  if (call.error) {
    if (call.job) api("jobs/" + call.job, { method: "DELETE" }).catch(() => {});
    delete call.error; delete call.started; delete call.job;
    await save(call);
  }
  work(call);
};

/* ---- reading and correcting ---- */
const audio = $("audio");
let stopAt = null, url = null, boxes = [], saving;
const textOf = l => l.text !== undefined ? l.text : l.missed ? MISSED : l.words.map(w => w[0]).join(" ");
function edited() {
  const call = current;
  $("saved").textContent = "";
  clearTimeout(saving);
  saving = setTimeout(() => save(call).then(() => { $("saved").textContent = "נשמר"; }, () => { $("saved").textContent = "השמירה נכשלה"; }), 400);
}
function read(call) {
  const { speakers, lines } = call.transcript;
  show("call", call.title);
  $("saved").textContent = "";
  if (url) URL.revokeObjectURL(url);
  audio.src = url = URL.createObjectURL(call.audio);
  const look = () => boxes.forEach((box, i) => {
    box.className = "say s" + lines[i].speaker % 4;
    box.querySelector(".who").textContent = speakers[lines[i].speaker];
  });
  $("names").replaceChildren(...speakers.map((name, i) => {
    const label = document.createElement("label"), input = document.createElement("input");
    label.textContent = "שם דובר " + (i + 1);
    input.value = name;
    input.oninput = () => { speakers[i] = input.value.trim() || "דובר " + (i + 1); look(); edited(); };
    label.append(input);
    return label;
  }));
  boxes = lines.map(l => {
    const box = document.createElement("article"), top = document.createElement("div"), who = document.createElement("button"), time = document.createElement("button"), text = document.createElement("p");
    who.className = "who";
    who.onclick = () => { l.speaker = (l.speaker + 1) % speakers.length; look(); edited(); };
    time.className = "time";
    time.textContent = "▶ " + clock(l.start);
    time.setAttribute("aria-label", "השמעה מ-" + clock(l.start));
    time.onclick = () => { audio.currentTime = Math.max(0, l.start - 0.2); stopAt = l.end + 0.3; audio.play(); };
    text.contentEditable = "true";
    text.setAttribute("role", "textbox");
    text.setAttribute("aria-label", "טקסט המשפט");
    const words = l.text !== undefined ? [[l.text, 1]] : l.missed ? [[MISSED, 0]] : l.words;
    words.forEach(([word, sure], i) => {
      if (i) text.append(" ");
      if (sure < 0.5) { const m = document.createElement("mark"); m.textContent = word; text.append(m); } else text.append(word);
    });
    text.oninput = () => { l.text = text.textContent.replace(/\s+/g, " ").trim(); edited(); };
    top.append(who, time);
    box.append(top, text);
    return box;
  });
  $("lines").replaceChildren(...boxes);
  look();
}
audio.ontimeupdate = () => {
  const t = audio.currentTime;
  if (stopAt !== null && t >= stopAt) { audio.pause(); stopAt = null; }
  current?.transcript?.lines.forEach((l, i) => boxes[i]?.classList.toggle("on", !audio.paused && t >= l.start - 0.2 && t <= l.end));
};
const rows = () => current.transcript.lines.filter(textOf).map(l => [`${current.transcript.speakers[l.speaker]} (${clock(l.start)}): `, textOf(l)]);
$("word").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(docx(current.title, rows()), { type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" }));
  a.download = current.title + ".docx";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
};
$("copy").onclick = () => navigator.clipboard.writeText(rows().map(r => r.join("")).join("\n\n")).then(() => { $("saved").textContent = "הועתק"; }, () => { $("saved").textContent = "ההעתקה נחסמה"; });

/* ---- navigation ---- */
$("back").onclick = () => history.back();
onpopstate = () => { if (localStorage.key_) home(); };
$("remove").onclick = async () => {
  const call = current;
  if (!confirm("למחוק את ההקלטה והתמלול מהטלפון? אי אפשר לשחזר.")) return;
  clearTimeout(saving);
  await calls("readwrite", s => s.delete(call.id));
  if (call.job) api("jobs/" + call.job, { method: "DELETE" }).catch(() => {});
  history.back();
};
localStorage.key_ ? home() : show("login");
