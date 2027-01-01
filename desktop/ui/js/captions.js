(async () => {
  const { invoke } = window.__TAURI__.core, listen = window.__TAURI__.event.listen;
  const win = window.__TAURI__.window.getCurrentWindow();
  const text = document.getElementById("text"), dot = document.getElementById("dot");
  let words = [], open = [], tail = [], font = 22, hideTimer = null, level = 0;
  const isBreak = w => w.text === "\n" || w.text === "\n\n";
  const plain = groups => { let out = "", first = true; for (const g of groups) for (const w of g) { if (isBreak(w)) { out += w.text; first = true; continue; } if (!first && !w.join) out += " "; out += w.text; first = false; } return out; };
  const paint = () => {
    const done = plain([words]), part = plain([open, tail]).trim();
    text.replaceChildren();
    const last = document.createElement("span"); last.textContent = done.slice(-400); text.appendChild(last);
    if (part) { const p = document.createElement("span"); p.className = "partial"; p.textContent = (done && !done.endsWith(" ") ? " " : "") + part; text.appendChild(p); }
    text.scrollTop = text.scrollHeight;
  };
  const idle = () => { if (hideTimer) return; hideTimer = setTimeout(() => { words = []; open = []; tail = []; paint(); hideTimer = null; }, 6000); };
  await listen("talky", ev => {
    const m = ev.payload;
    switch (m.kind) {
      case "events": {
        if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; }
        if (m.reset) { words = []; open = []; tail = []; }
        for (const e of m.events || []) {
          if (e.type === "commit") { words.push(...e.words); open = []; tail = []; }
          else if (e.type === "replace") { words = e.words.slice(); open = []; tail = []; }
          else if (e.type === "partial") { open = e.open.slice(); tail = e.tail.slice(); }
        }
        paint(); break;
      }
      case "level": level = Math.min(1, m.level * 4); dot.style.transform = `scale(${1 + level * 1.2})`; break;
      case "stopped": open = []; tail = []; paint(); idle(); break;
      case "recording-state": if (!m.recording) idle(); break;
    }
  });
  const setFont = async f => { font = Math.max(14, Math.min(48, f)); text.style.fontSize = font + "px"; await invoke("set_settings", { patch: { captionSize: font } }); };
  document.getElementById("bigger").addEventListener("click", () => setFont(font + 2));
  document.getElementById("smaller").addEventListener("click", () => setFont(font - 2));
  document.getElementById("close").addEventListener("click", async () => { await invoke("captions_close"); });
  let resizeTimer = null;
  const moved = () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => invoke("captions_remember"), 300); };
  try { await win.onMoved(moved); await win.onResized(moved); } catch {}
  document.querySelectorAll("[data-resize]").forEach(el => el.addEventListener("mousedown", ev => { ev.preventDefault(); win.startResizeDragging(el.dataset.resize).catch(() => {}); }));
  try { const g = await invoke("captions_geometry"); font = g.font || 22; text.style.fontSize = font + "px"; if (g.size) await win.setSize(new window.__TAURI__.dpi.LogicalSize(g.size[0], g.size[1])); } catch {}
  const lang = await invoke("captions_lang").catch(() => "fa");
  document.documentElement.lang = lang; document.getElementById("hint").textContent = lang === "fa" ? "متن گفتار شما اینجا نمایش داده می‌شود" : lang === "ru" ? "Здесь появится текст вашей речи" : "Your speech appears here";
})();
