/* The tray menu page. The app sends the menu's state with `talky-tray` events
     { recording, starting, flowBar, ui, version, toggleKey, theme }
   and every choice goes back with the `tray_action` command ({ action, value }), which also closes the menu. */
(() => {
  "use strict";
  const S = {
    fa: { open: "باز کردن تاکی", record: "شروع ضبط صدا", stop: "توقف ضبط", starting: "در حال آماده‌سازی…", flow: "نوار شناور", flowSub: "هنگام ضبط نمایش داده می‌شود", lang: "زبان", file: "پیاده‌سازی فایل صوتی…", folder: "پوشهٔ ضبط‌ها", quit: "خروج کامل از تاکی", lock: "قفل کردن تاکی", ready: "آماده", rec: "در حال ضبط", local: "۱۰۰٪ محلی", update: "بررسی به‌روزرسانی…" },
    en: { open: "Open Talky", record: "Start recording", stop: "Stop recording", starting: "Getting ready…", flow: "Floating bar", flowSub: "Shown while recording", lang: "Language", file: "Transcribe an audio file…", folder: "Recordings folder", quit: "Quit Talky", lock: "Lock Talky", ready: "Ready", rec: "Recording", local: "100% local", update: "Check for updates…" },
    ru: { open: "Открыть Talky", record: "Начать запись", stop: "Остановить запись", starting: "Подготовка…", flow: "Плавающая панель", flowSub: "Показывается при записи", lang: "Язык", file: "Распознать аудиофайл…", folder: "Папка записей", quit: "Выйти из Talky", lock: "Заблокировать Talky", ready: "Готов", rec: "Запись", local: "100% локально", update: "Проверить обновления…" },
  };
  const $ = id => document.getElementById(id);
  let state = { recording: false, starting: false, flowBar: true, ui: "fa", version: "", toggleKey: "", theme: "system" };
  const invoke = window.__TAURI__ && window.__TAURI__.core && window.__TAURI__.core.invoke;

  function render() {
    const t = S[state.ui] || S.fa;
    document.documentElement.lang = state.ui;
    document.documentElement.dir = state.ui === "fa" ? "rtl" : "ltr";
    const dark = state.theme === "dark" || (state.theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
    if (dark) document.documentElement.dataset.theme = "dark"; else delete document.documentElement.dataset.theme;
    $("mVersion").textContent = `${t.local} · v${state.version}`;
    $("mLock").hidden = !state.hasPin;
    $("mStatusTxt").textContent = state.recording ? t.rec : state.starting ? t.starting : t.ready;
    $("mStatus").classList.toggle("rec", state.recording || state.starting);
    $("tShow").textContent = t.open;
    $("tRecord").textContent = state.recording || state.starting ? t.stop : t.record;
    $("mKey").textContent = pretty(state.toggleKey);
    $("tFlow").textContent = t.flow; $("tFlowSub").textContent = t.flowSub;
    $("swFlow").checked = !!state.flowBar;
    $("tLang").textContent = t.lang;
    document.querySelectorAll("#langSeg .lang-pill").forEach(b => b.classList.toggle("active", b.dataset.lang === state.ui));
    $("tFile").textContent = t.file; $("tFolder").textContent = t.folder; $("tUpdate").textContent = t.update; $("tQuit").textContent = t.quit; $("tLock").textContent = t.lock;
    document.title = `talky-tray:${state.ui}:${state.recording ? "rec" : "idle"}`;
  }
  // "Ctrl+Alt+R" → "Ctrl + Alt + R" (the window's notation)
  function pretty(key) {
    return (key || "").replace(/\+/g, " + ").replace(/Control/g, "Ctrl").replace(/CommandOrControl/g, "Ctrl");
  }

  function act(action, value) {
    if (!invoke) return;
    try { invoke("tray_action", { action, value: value === undefined ? null : value }); } catch {}
  }
  document.querySelectorAll("[data-act]").forEach(el => el.addEventListener("click", () => act(el.dataset.act)));
  $("swFlow").addEventListener("change", () => act("flow_bar", $("swFlow").checked));
  document.querySelectorAll("#langSeg .lang-pill").forEach(b => b.addEventListener("click", () => {
    state.ui = b.dataset.lang; render();  // at once, in the new language
    act("ui", b.dataset.lang);
  }));
  document.addEventListener("keydown", ev => { if (ev.key === "Escape") act("close"); });

  if (window.__TAURI__ && window.__TAURI__.event) {
    window.__TAURI__.event.listen("talky-tray", ev => {
      const p = ev.payload || {};
      if (p.theme === undefined && p.ui === undefined && p.version === undefined) return;  // not our payload
      state = Object.assign({}, state, p);
      render();
    }).then(() => {
      render();
      // the window is sized to the card and shown once the card has been painted: nothing empty flashes
      requestAnimationFrame(() => requestAnimationFrame(() => act("ready", Math.ceil(document.documentElement.scrollHeight))));
    });
  }
  render();
  // a test harness can drive the page without the app
  window.__tray = p => { state = Object.assign({}, state, p); render(); };
})();
