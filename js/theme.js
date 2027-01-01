// Talky — applied before the first paint (synchronous, tiny): the saved theme, interface language and font
// are set on <html> before anything is drawn, so a dark-theme or English user does not see the Persian light
// default flash first. The application script applies them again in full once it runs.
try {
  const get = k => { const v = localStorage.getItem("talky.set." + k); return v == null ? null : JSON.parse(v); };
  const theme = get("theme");
  if (theme === "dark" || (theme !== "light" && matchMedia("(prefers-color-scheme: dark)").matches)) document.documentElement.dataset.theme = "dark";
  const ui = localStorage.getItem("talky.ui") || "fa";
  document.documentElement.lang = ui;
  document.documentElement.dir = ui === "fa" ? "rtl" : "ltr";
  const font = get("font");
  if (font) document.documentElement.dataset.font = font;
  if (get("lite")) document.documentElement.classList.add("lite-mode");  // the mascot and the calligraphy hold still
} catch {}
