// Talky desktop — the window's logic, bound to the final studio design (index.html / css/desktop.css): the
// shell with its own title bar, the sidebar rail with four views, the recording deck, the transcript card,
// the models and the bento settings. Shared modules (transcript model/renderer/player, i18n helpers, styles)
// are byte-identical copies of the web app's (desktop/sync.js); everything else talks to the Rust backend
// through Tauri commands and the `talky` event channel.
import { Transcript, TranscriptView, WordPlayer, RTL } from "../shared/transcript.js";
import { setUI, getUI, isRTL, esc } from "../shared/i18n.js";

const { invoke } = window.__TAURI__.core;
const listen = window.__TAURI__.event.listen;
const dialog = window.__TAURI__.dialog;
/** the window itself (minimize / maximize / close / dragging); absent in tests that do not mock it */
const currentWindow = () => window.__TAURI__.window?.getCurrentWindow?.() || null;

// ---- texts (fa / en / ru); the first-run greeting stays "Hello" in every language ----
const S = {
  fa: {
    record: "شروع ضبط", stop: "توقف ضبط", cancelStart: "لغو", starting: "آماده‌سازی…", idle: "آماده", loading: "در حال بارگذاری مدل…",
    detected: "زبان: {lang} ({p}٪)", switching: "تعویض به {lang}…", unmodelled: "زبان {lang} ({p}٪) مدل ندارد؛ ادامه با {other}",
    noinstall: "مدل زبان {lang} نصب نیست؛ ادامه با {other}",
    finalizing: "پردازش نهایی با دقت بالاتر", done: "پایان · {w} · {t} ثانیه", recording: "در حال ضبط…",
    emptyTitle: "برای شروع صحبت، روی گوی بزنید", emptyDesc: "متن همین‌جا ظاهر می‌شود. روی هر کلمه بزنید تا همان لحظهٔ صدا پخش شود.",
    placeholder: "متن گفتار اینجا نمایش داده می‌شود…", insert: "درج در برنامه", copy: "کپی", save: "ذخیره", edit: "ویرایش", doneEdit: "پایان ویرایش",
    clear: "پاک‌کردن", file: "پیاده‌سازی فایل", models: "مدل‌ها", settings: "تنظیمات",
    studio: "استودیو", copied: "کپی شد", inserted: "درج شد", cleared: "پاک شد",
    nothing: "متنی برای درج نیست", saved: "ذخیره شد", modelsTitle: "مدل‌های گفتار", modelsSub: "مدیریت بسته‌های تشخیص گفتارِ آفلاین. هر بسته فقط وقتی شما بخواهید دانلود می‌شود و پیش از ذخیره اعتبارسنجی می‌شود.",
    storage: "فضای مصرف‌شدهٔ مدل‌ها", download: "دانلود", remove: "حذف", downloading: "در حال دانلود…", verify: "تأییدشده",
    checking: "در حال بررسی…", unverified: "بدون هش مرجع", corrupted: "ناسالم", auxTitle: "فایل‌های کمکی (تشخیص زبان، نقطه‌گذاری، VAD)", purge: "حذف همهٔ مدل‌ها",
    source: "منبع: Hugging Face، سپس GitHub Pages (رسمی TinyASR)", settingsTitle: "تنظیمات", settingsSub: "همه‌چیز فقط روی همین دستگاه ذخیره می‌شود.",
    studioTitle: "استودیو صدا", studioSub: "تمام پردازش‌ها به‌صورت کاملاً محلی روی دستگاه شما انجام می‌شود.",
    fileTitle: "پیاده‌سازی فایل", fileSub: "تبدیل فایل صوتی یا ویدیویی دستگاه شما به متن تعاملی، کاملاً آفلاین.",
    langLabel: "زبان گفتار", langAuto: "تشخیص خودکار (tinylid)", langHint: "در هر ضبط یک زبان تشخیص داده می‌شود.",
    confirmYes: "تأیید", undo: "واگرد", nothingHeard: "چیزی شنیده نشد", unitSecShort: "ثانیه", pinTooShort: "کد PIN دست‌کم چهار رقم دارد", pinWrong: "کد PIN فعلی درست نیست", openFailed: "باز کردن پوشه ممکن نشد", replace: "جایگزینی", studioReplaced: "متن در استودیو جایگزین شد", confirmReplaceStudio: "استودیو همین حالا یک متن دارد ({n} کلمه). با این متن جایگزین شود؟", followOn: "اسکرول خودکار روشن است", followOff: "اسکرول خودکار خاموش است",
    mic: "میکروفون", micHint: "ورودی صدا برای ضبط؛ با Stereo Mix صدای در حال پخش روی کامپیوتر پیاده‌سازی می‌شود.", micDefault: "پیش‌فرض سیستم", micRefresh: "تازه‌سازی", noMic: "هیچ ورودی صدایی پیدا نشد", updAuto: "بررسی خودکار به‌روزرسانی", updAutoHint: "روزی یک‌بار وجود نسخهٔ جدید در GitHub بررسی می‌شود", updManual: "بررسی دستی به‌روزرسانی", updManualHint: "همین حالا از GitHub پرسیده می‌شود نسخهٔ جدیدتری هست یا نه", updNow: "بررسی کن", updChecking: "در حال بررسی…", updNone: "آخرین نسخه در حال اجراست", updFound: "نسخهٔ {v} منتشر شده است", updReady: "نسخهٔ {v} آماده است", updInstall: "راه‌اندازی مجدد و به‌روزرسانی", updGet: "دریافت از صفحهٔ انتشار", updUpdateNow: "همین حالا به‌روزرسانی کن", updCheckAgain: "دوباره بررسی کن", updErr: "بررسی به‌روزرسانی ناموفق بود", updDownloading: "در حال دریافت به‌روزرسانی…", updVersion: "نسخه", updNoRelease: "نسخهٔ جدیدی پیدا نشد",
    finalPass: "دقت بالاتر (beam 4)", finalPassHint: "کمی کندتر؛ متن نهایی را با زمینهٔ کامل دوباره رمزگشایی می‌کند.",
    holdKey: "میان‌بر «نگه‌دار برای ضبط»", holdKeyHint: "سراسری، در همهٔ برنامه‌ها؛ رها کردن کلید ضبط را پایان می‌دهد.",
    toggleKey: "میان‌بر «شروع/توقف»", toggleKeyHint: "سراسری؛ هر بار زدن، ضبط را شروع یا متوقف می‌کند.",
    pressKeys: "کلیدها را بزنید…", disable: "خاموش: Backspace", insertMode: "روش درج متن", insertModeHint: "«کپی به کلیپ‌بورد»: متن در کلیپ‌بورد گذاشته و در برنامهٔ فعال چسبانده می‌شود (محتوای قبلی کلیپ‌بورد بعداً برگردانده می‌شود).",
    paste: "کپی به کلیپ‌بورد", type: "تایپ مستقیم", autoInsert: "درج خودکار در برنامهٔ قبلی",
    keepAudio: "نگه‌داشتن صدای ضبط (برای پخش کلمه)", closeToTray: "ماندن در نوار سیستم", closeToTrayHint: "بستن پنجره، برنامه را در نوار سیستم نگه می‌دارد",
    theme: "تم", system: "سیستم", light: "روشن", dark: "تیره", threads: "رشته‌های پردازش", auto: "خودکار",
    uiLang: "زبان رابط", flowBar: "نوار ضبط شناور", flowBarHint: "هنگام ضبط، یک نوار کوچک در پایین صفحه وضعیت را نشان می‌دهد و تمرکز صفحه‌کلید را نمی‌گیرد.",
    grpLang: "زبان و دقت", grpKeys: "میان‌برها", grpBehav: "رفتار و ظاهر", grpSys: "موتور و به‌روزرسانی",
    heroIdle1: "برای شروع صحبت روی گوی بزنید", heroIdle2: "برای پخش لحظهٔ هر کلمه، روی آن کلیک کنید",
    heroRec1: "در حال شنیدن…", heroRec2: "راحت صحبت کنید — برای پایان دوباره کلیک کنید",
    heroStarting1: "آماده‌سازی…", heroStarting2: "برای لغو دوباره کلیک کنید",
    metaReady: "آماده دریافت متن", metaWords: "{n} · برای پخش روی کلمه بزنید", hold: "نگه‌داشتن", toggle: "شروع/توقف", off: "خاموش",
    folder: "پوشه", footLocal: "۱۰۰٪ محلی", footHint: "۱۰۰٪ لوکال — هیچ صدا یا متنی ارسال نمی‌شود",
    minimize: "کوچک‌کردن", maximize: "بزرگ‌کردن", restore: "بازگرداندن", closeWin: "بستن",
    dropTitle: "فایل صوتی یا ویدیویی را اینجا رها کنید یا برای انتخاب کلیک کنید", dropSub: "فایل‌های صوتی و ویدیویی این دستگاه، کاملاً آفلاین پردازش می‌شوند",
    notWav: "فقط فایل WAV پذیرفته می‌شود", installed: "نصب‌شده", available: "قابل دریافت", nLangs: "{n} زبان",
    verLine: "Talky {v} · {platform} · موتور {e}",
    play: "پخش", pausePlay: "توقف موقت", langCount: "{n} زبان",
    obHelloSub: "به تاکی خوش آمدید", obTitle: "به تاکی خوش آمدید", obSub: "گفتار به نوشتار کاملاً روی دستگاه شما",
    ob1t: "ضبط و پیاده‌سازی زنده", ob1d: "ضبط را بزنید یا میان‌بر سراسری را نگه دارید؛ متن هم‌زمان با گفتار نوشته می‌شود.",
    ob2t: "مدل‌ها را یک‌بار دانلود کنید", ob2d: "بستهٔ هر زبان حدود ۳۰ تا ۴۰ مگابایت است و فقط با تصمیم شما، از منابع رسمی TinyASR دانلود و اعتبارسنجی می‌شود؛ بعدش آفلاین کار می‌کند.",
    ob3t: "متن را هر جا بخواهید بفرستید", ob3d: "روی هر کلمه بزنید تا صدا پخش شود؛ متن را ویرایش، کپی، ذخیره یا مستقیم در برنامهٔ دیگر درج کنید.",
    obStep1: "گفتار شما فقط روی همین دستگاه پردازش می‌شود؛ هیچ صدا یا متنی ارسال نمی‌شود.",
    obStep2: "مدل هر زبان را خودتان دانلود می‌کنید؛ تا دانلود نکنید، چیزی دریافت نمی‌شود.",
    obStep3: "متن را می‌توانید مستقیم در برنامهٔ دیگر درج کنید.",
    obInstall: "دانلود", obStart: "شروع", obBack: "بازگشت", obReady: "آماده: مدل {name} نصب شد", obNotReady: "هنوز مدلی نصب نشده؛ بدون مدل، ضبط کار نمی‌کند",
    wzHelloSub: "زبان و ظاهر دلخواهت را انتخاب کن", wzLight: "حالت روشن", wzDark: "حالت تیره", wzS2Title: "آماده‌سازی صدا و مدل آفلاین", wzS2Sub: "مدل زبان را داخل دستگاه خودت دانلود کن؛ صدای شما هرگز ارسال نمی‌شود.",
    wzMicTitle: "تست سریع میکروفون", wzMicSub: "قبل از شروع مطمئن شو صدایت دریافت می‌شود.", wzMicStart: "تست", wzMicStop: "پایان تست", wzMicOk: "صدای شما دریافت می‌شود ✓", wzMicNone: "صدایی دریافت نشد؛ میکروفون یا منبع صدا را در تنظیمات بررسی کن",
    wzS3Title: "اولین تجربه‌ی ۳ ثانیه‌ای", wzS3Sub: "یک‌بار امتحانش کن تا مطمئن شوری همه‌چیز آماده است.", wzTryTitle: "امتحان نوار شناور", wzTrySub: "دکمه را بزن، یک جمله بگو و نوار شناور را ببین.", wzTry: "امتحان", wzTryStop: "پایان ضبط", wzTryListening: "در حال گوش دادن…",
    wzDoneTitle: "همه‌چیز آماده است!", wzDoneSub: "با میان‌بر سراسری از هر برنامه‌ای ضبط کن؛ متن در همان کادر تایپ می‌شود.", wzNext: "ادامه", wzOpenModels: "باز کردن مدل‌ها",
    obInstalled: "نصب‌شده", openRec: "پوشهٔ ضبط‌ها",
    errStart: "خطا در شروع ضبط", confirmPurge: "همهٔ مدل‌های دانلودشده حذف شوند؟", confirmRemove: "مدل {name} حذف شود؟",
    sec: "{t} ثانیه", trayHint: "برای خروج، از منوی آیکون نوار سیستم «Quit» را بزنید.",
    files: "فایل صوتی (WAV)", fileBusy: "در حال پیاده‌سازی فایل…",
    needModel: "مدل «{file}» نصب نیست؛ از بخش «مدل‌ها» دانلود کنید.", noticeInstall: "مدل زبان {lang} هنوز نصب نشده است", noticeNone: "برای شروع، یک مدل زبان دانلود کنید",
    pause: "توقف موقت", paused: "متوقف‌شده", resume: "ادامه", cancel: "لغو", retry: "تلاش دوباره", failed: "ناموفق", queued: "در صف", verifying: "در حال بررسی…", pausing: "در حال توقف…", cancelling: "در حال لغو…",
    dlAgain: "دانلود دوباره", progress: "{mb} از {total} مگابایت", speed: "{s} بر ثانیه", eta: "{t} باقی‌مانده", etaMin: "{n} دقیقه",
    words: "{n} کلمه",
  },
  en: {
    record: "Start recording", stop: "Stop recording", cancelStart: "Cancel", starting: "Getting ready…", idle: "Ready", loading: "Loading the model…",
    detected: "Language: {lang} ({p}%)", switching: "Switching to {lang}…", unmodelled: "{lang} ({p}%) has no model; staying on {other}",
    noinstall: "The {lang} model is not installed; staying on {other}",
    finalizing: "Final pass (beam 4)", done: "Done · {w} · {t} s", recording: "Recording…",
    emptyTitle: "Tap the orb and start speaking", emptyDesc: "Your words appear here. Click any word to hear that moment.",
    placeholder: "Your transcript appears here…", insert: "Insert into app", copy: "Copy", save: "Save", edit: "Edit", doneEdit: "Finish editing",
    clear: "Clear", file: "Transcribe file", models: "Models", settings: "Settings",
    studio: "Studio", copied: "Copied", inserted: "Inserted", cleared: "Cleared",
    nothing: "Nothing to insert yet", saved: "Saved", modelsTitle: "Speech models", modelsSub: "Manage the offline recognition packs. Each pack downloads only when you ask for it and is verified before it is stored.",
    storage: "Local model storage", download: "Download", remove: "Remove", downloading: "Downloading…", verify: "Verified",
    checking: "Checking…", unverified: "No reference hash", corrupted: "Damaged", auxTitle: "Auxiliary files (language ID, punctuation, VAD)", purge: "Remove all models",
    source: "Sources: Hugging Face, then GitHub Pages (official TinyASR)", settingsTitle: "Settings", settingsSub: "All preferences stay safely on this device.",
    studioTitle: "Voice Studio", studioSub: "Everything runs locally on your device.",
    fileTitle: "Transcribe File", fileSub: "Turn an audio or video file from this device into clickable text, 100% offline.",
    langLabel: "Spoken language", langAuto: "Auto-detect (tinylid)", langHint: "One language is recognised per recording.",
    confirmYes: "Confirm", undo: "Undo", nothingHeard: "Nothing was heard", unitSecShort: "s", pinTooShort: "A PIN has at least four digits", pinWrong: "The current PIN is not right", openFailed: "The folder could not be opened", replace: "Replace", studioReplaced: "The Studio now shows this text", confirmReplaceStudio: "The Studio already has a text ({n} words). Replace it with this one?", followOn: "Auto-scroll is on", followOff: "Auto-scroll is off",
    mic: "Microphone", micHint: "The audio input recordings use; with Stereo Mix, what the computer is playing is transcribed.", micDefault: "System default", micRefresh: "Refresh", noMic: "No audio input was found", updAuto: "Check for updates automatically", updAutoHint: "Once a day, GitHub is asked whether a newer version exists", updManual: "Check for updates now", updManualHint: "GitHub is asked right away whether a newer version exists", updNow: "Check now", updChecking: "Checking…", updNone: "You have the latest version", updFound: "Version {v} is available", updReady: "Version {v} is ready", updInstall: "Restart to update", updGet: "Get it from the release page", updUpdateNow: "Update now", updCheckAgain: "Check again", updErr: "The update check failed", updDownloading: "Downloading the update…", updVersion: "Version", updNoRelease: "No new version was found",
    finalPass: "Higher-accuracy (beam 4)", finalPassHint: "Slightly slower; re-decodes the final text with full context.",
    holdKey: "Hold-to-record", holdKeyHint: "Global shortcut in every app; releasing the key ends the recording.",
    toggleKey: "Start/stop toggle", toggleKeyHint: "Global; each press starts or stops a recording.",
    pressKeys: "Press keys…", disable: "Off: Backspace", insertMode: "Text insertion", insertModeHint: "\"Copy to clipboard\" puts the text on the clipboard and pastes it into the active app (your previous clipboard content is restored afterwards).",
    paste: "Copy to clipboard", type: "Type directly", autoInsert: "Auto-insert into previous app",
    keepAudio: "Keep audio for word playback", closeToTray: "Keep Talky in system tray", closeToTrayHint: "Closing the window keeps Talky in the tray",
    theme: "Theme", system: "System", light: "Light", dark: "Dark", threads: "Engine threads", auto: "Automatic",
    uiLang: "Interface language", flowBar: "Floating Flow Bar", flowBarHint: "Glass bar without stealing focus.",
    grpLang: "Language & Accuracy", grpKeys: "Shortcuts", grpBehav: "Behavior & Appearance", grpSys: "Engine & Updates",
    heroIdle1: "Tap the orb to speak", heroIdle2: "Click any word to play that moment",
    heroRec1: "Listening…", heroRec2: "Speak naturally — click again to finish",
    heroStarting1: "Getting ready…", heroStarting2: "Click again to cancel",
    metaReady: "Ready for transcript", metaWords: "{n} · click a word to play", hold: "Hold", toggle: "Toggle", off: "Off",
    folder: "Folder", footLocal: "100% local", footHint: "100% local — no audio or text ever leaves this device",
    minimize: "Minimize", maximize: "Maximize", restore: "Restore", closeWin: "Close",
    dropTitle: "Drop an audio or video file here, or click to choose one", dropSub: "Audio and video files from this device, decoded 100% offline",
    notWav: "Only WAV files can be transcribed", installed: "Installed", available: "Available", nLangs: "{n} languages",
    verLine: "Talky {v} · {platform} · engine {e}",
    play: "Play", pausePlay: "Pause",
    obHelloSub: "Welcome to Talky", obTitle: "Welcome to Talky", obSub: "Speech to text, entirely on your device",
    ob1t: "Record and read live", ob1d: "Press record or hold the global shortcut; words appear as you speak.",
    ob2t: "Download models once", ob2d: "Each language pack is 30–40 MB and is downloaded from the official TinyASR sources only when you decide; then it works offline.",
    ob3t: "Send the text anywhere", ob3d: "Click a word to hear it; edit, copy, save or insert the text straight into another app.",
    obStep1: "Your speech is processed on this device only; no audio or text is ever sent anywhere.",
    obStep2: "You download each language model yourself; nothing is fetched until you do.",
    obStep3: "The text can be inserted straight into another app.",
    obInstall: "Download", obStart: "Start", obBack: "Back", obReady: "Ready: the {name} model is installed", obNotReady: "No model installed yet; recording needs one",
    wzHelloSub: "Choose your language and appearance", wzLight: "Light", wzDark: "Dark", wzS2Title: "Set up your voice and the offline model", wzS2Sub: "Download the language model onto your device; your voice is never sent anywhere.",
    wzMicTitle: "Quick microphone test", wzMicSub: "Make sure your voice is received before you start.", wzMicStart: "Test", wzMicStop: "Stop test", wzMicOk: "Your voice is received ✓", wzMicNone: "No sound was received; check the microphone or the input in Settings",
    wzS3Title: "Your first 3-second experience", wzS3Sub: "Try it once to be sure everything is ready.", wzTryTitle: "Try the floating bar", wzTrySub: "Press the button, say a sentence and watch the bar.", wzTry: "Try", wzTryStop: "Stop", wzTryListening: "Listening…",
    wzDoneTitle: "Everything is ready!", wzDoneSub: "Record from any app with the global shortcut; the text is typed right where you are.", wzNext: "Next", wzOpenModels: "Open Models",
    obInstalled: "Installed", openRec: "Recordings folder",
    errStart: "Could not start recording", confirmPurge: "Remove all downloaded models?", confirmRemove: "Remove the {name} model?",
    sec: "{t} s", trayHint: "To quit, use Quit in the tray icon menu.",
    files: "Audio file (WAV)", fileBusy: "Transcribing the file…",
    needModel: "The model \"{file}\" is not installed; download it from Models.", noticeInstall: "The {lang} model is not installed yet", noticeNone: "Download a language model to start",
    pause: "Pause", paused: "Paused", resume: "Resume", cancel: "Cancel", retry: "Retry", failed: "Failed", queued: "Queued", verifying: "Verifying…", pausing: "Pausing…", cancelling: "Cancelling…",
    dlAgain: "Download again", progress: "{mb} of {total} MB", speed: "{s}/s", eta: "{t} left", etaMin: "{n} min",
    words: "{n} words",
  },
  ru: {
    record: "Начать запись", stop: "Остановить запись", cancelStart: "Отмена", starting: "Подготовка…", idle: "Готово", loading: "Загрузка модели…",
    detected: "Язык: {lang} ({p}%)", switching: "Переключение на {lang}…", unmodelled: "Для языка {lang} ({p}%) нет модели; продолжаю на {other}",
    noinstall: "Модель языка {lang} не установлена; продолжаю на {other}",
    finalizing: "Финальная обработка (beam 4)", done: "Готово · {w} · {t} с", recording: "Запись…",
    emptyTitle: "Нажмите на шар и начните говорить", emptyDesc: "Ваши слова появятся здесь. Нажмите на слово, чтобы услышать этот момент.",
    placeholder: "Здесь появится текст…", insert: "Вставить в приложение", copy: "Копировать", save: "Сохранить", edit: "Изменить", doneEdit: "Готово",
    clear: "Очистить", file: "Распознать файл", models: "Модели", settings: "Настройки",
    studio: "Студия", copied: "Скопировано", inserted: "Вставлено", cleared: "Очищено",
    nothing: "Пока нечего вставлять", saved: "Сохранено", modelsTitle: "Модели речи", modelsSub: "Управление офлайн-пакетами распознавания. Каждый пакет загружается только по вашему запросу и проверяется перед сохранением.",
    storage: "Место, занятое моделями", download: "Скачать", remove: "Удалить", downloading: "Загрузка…", verify: "Проверено",
    checking: "Проверка…", unverified: "Нет эталонного хеша", corrupted: "Повреждён", auxTitle: "Вспомогательные файлы (определение языка, пунктуация, VAD)", purge: "Удалить все модели",
    source: "Источники: Hugging Face, затем GitHub Pages (официальный TinyASR)", settingsTitle: "Настройки", settingsSub: "Все настройки хранятся только на этом устройстве.",
    studioTitle: "Голосовая студия", studioSub: "Всё обрабатывается локально на вашем устройстве.",
    fileTitle: "Распознавание файла", fileSub: "Превратите аудио- или видеофайл с этого устройства в интерактивный текст — полностью офлайн.",
    langLabel: "Язык речи", langAuto: "Автоопределение (tinylid)", langHint: "На каждую запись распознаётся один язык.",
    confirmYes: "Подтвердить", undo: "Отменить", nothingHeard: "Ничего не расслышано", unitSecShort: "с", pinTooShort: "PIN-код состоит минимум из четырёх цифр", pinWrong: "Текущий PIN-код неверен", openFailed: "Не удалось открыть папку", replace: "Заменить", studioReplaced: "В студии теперь этот текст", confirmReplaceStudio: "В студии уже есть текст ({n} слов). Заменить его этим?", followOn: "Автопрокрутка включена", followOff: "Автопрокрутка выключена",
    mic: "Микрофон", micHint: "Аудиовход для записи; со Stereo Mix распознаётся звук, который воспроизводит компьютер.", micDefault: "Системный по умолчанию", micRefresh: "Обновить", noMic: "Аудиовход не найден", updAuto: "Проверять обновления автоматически", updAutoHint: "Раз в день GitHub проверяется на наличие новой версии", updManual: "Проверить обновления сейчас", updManualHint: "GitHub сразу спрашивается, есть ли более новая версия", updNow: "Проверить", updChecking: "Проверка…", updNone: "У вас последняя версия", updFound: "Доступна версия {v}", updReady: "Версия {v} готова", updInstall: "Перезапустить и обновить", updGet: "Скачать со страницы releases", updUpdateNow: "Обновить сейчас", updCheckAgain: "Проверить ещё раз", updErr: "Не удалось проверить обновления", updDownloading: "Загрузка обновления…", updVersion: "Версия", updNoRelease: "Новая версия не найдена",
    finalPass: "Выше точность (beam 4)", finalPassHint: "Чуть медленнее; повторно распознаёт итоговый текст с полным контекстом.",
    holdKey: "Удерживать для записи", holdKeyHint: "Глобальная горячая клавиша в любом приложении; отпускание клавиши завершает запись.",
    toggleKey: "Старт/стоп", toggleKeyHint: "Глобальная; каждое нажатие начинает или останавливает запись.",
    pressKeys: "Нажмите клавиши…", disable: "Выкл.: Backspace", insertMode: "Вставка текста", insertModeHint: "«Копировать в буфер обмена»: текст помещается в буфер обмена и вставляется в активное приложение (прежнее содержимое буфера потом возвращается).",
    paste: "Копировать в буфер обмена", type: "Печатать напрямую", autoInsert: "Автовставка в предыдущее приложение",
    keepAudio: "Сохранять аудио для воспроизведения слов", closeToTray: "Держать Talky в системном трее", closeToTrayHint: "Закрытие окна сворачивает Talky в трей",
    theme: "Тема", system: "Системная", light: "Светлая", dark: "Тёмная", threads: "Потоки движка", auto: "Автоматически",
    uiLang: "Язык интерфейса", flowBar: "Плавающая панель Flow Bar", flowBarHint: "Стеклянная панель, не забирающая фокус.",
    grpLang: "Язык и точность", grpKeys: "Горячие клавиши", grpBehav: "Поведение и внешний вид", grpSys: "Движок и обновления",
    heroIdle1: "Нажмите на шар, чтобы говорить", heroIdle2: "Нажмите на любое слово, чтобы услышать этот момент",
    heroRec1: "Слушаю…", heroRec2: "Говорите свободно — нажмите ещё раз, чтобы закончить",
    heroStarting1: "Подготовка…", heroStarting2: "Нажмите ещё раз, чтобы отменить",
    metaReady: "Готово к распознаванию", metaWords: "{n} · нажмите на слово для воспроизведения", hold: "Удерживать", toggle: "Старт/стоп", off: "Выкл.",
    folder: "Папка", footLocal: "100% локально", footHint: "100% локально — ни звук, ни текст не покидают это устройство",
    minimize: "Свернуть", maximize: "Развернуть", restore: "Восстановить", closeWin: "Закрыть",
    dropTitle: "Перетащите сюда аудио- или видеофайл или нажмите, чтобы выбрать", dropSub: "Аудио- и видеофайлы с этого устройства обрабатываются на 100% офлайн",
    notWav: "Распознаются только WAV-файлы", installed: "Установлено", available: "Доступно", nLangs: "Языков: {n}",
    verLine: "Talky {v} · {platform} · движок {e}",
    play: "Воспроизвести", pausePlay: "Пауза",
    obHelloSub: "Добро пожаловать в Talky", obTitle: "Добро пожаловать в Talky", obSub: "Речь в текст полностью на вашем устройстве",
    ob1t: "Записывайте и читайте сразу", ob1d: "Нажмите запись или удерживайте глобальную горячую клавишу; слова появляются по мере речи.",
    ob2t: "Скачайте модели один раз", ob2d: "Каждый языковой пакет весит 30–40 МБ и скачивается с официальных источников TinyASR только по вашему решению; после этого работает офлайн.",
    ob3t: "Отправляйте текст куда угодно", ob3d: "Нажмите на слово, чтобы услышать его; редактируйте, копируйте, сохраняйте или вставляйте текст прямо в другое приложение.",
    obStep1: "Ваша речь обрабатывается только на этом устройстве; ни звук, ни текст никуда не отправляются.",
    obStep2: "Каждую языковую модель вы скачиваете сами; пока вы этого не сделаете, ничего не загружается.",
    obStep3: "Текст можно вставить прямо в другое приложение.",
    obInstall: "Скачать", obStart: "Начать", obBack: "Назад", obReady: "Готово: модель {name} установлена", obNotReady: "Модель ещё не установлена; для записи нужна модель",
    wzHelloSub: "Выберите язык и оформление", wzLight: "Светлая", wzDark: "Тёмная", wzS2Title: "Настройка голоса и офлайн-модели", wzS2Sub: "Скачайте языковую модель на устройство; ваш голос никуда не отправляется.",
    wzMicTitle: "Быстрая проверка микрофона", wzMicSub: "Убедитесь, что голос слышен, прежде чем начать.", wzMicStart: "Проверить", wzMicStop: "Остановить", wzMicOk: "Голос слышен ✓", wzMicNone: "Звук не получен; проверьте микрофон или вход в настройках",
    wzS3Title: "Первые 3 секунды", wzS3Sub: "Попробуйте один раз, чтобы убедиться, что всё готово.", wzTryTitle: "Попробуйте плавающую панель", wzTrySub: "Нажмите кнопку, скажите фразу и посмотрите на панель.", wzTry: "Попробовать", wzTryStop: "Остановить", wzTryListening: "Слушаю…",
    wzDoneTitle: "Всё готово!", wzDoneSub: "Записывайте из любого приложения глобальным сочетанием клавиш; текст печатается там, где вы работаете.", wzNext: "Далее", wzOpenModels: "Открыть модели",
    obInstalled: "Установлено", openRec: "Папка записей",
    errStart: "Не удалось начать запись", confirmPurge: "Удалить все скачанные модели?", confirmRemove: "Удалить модель {name}?",
    sec: "{t} с", trayHint: "Чтобы выйти, выберите Quit в меню значка в трее.",
    files: "Аудиофайл (WAV)", fileBusy: "Распознавание файла…",
    needModel: "Модель «{file}» не установлена; скачайте её в разделе «Модели».", noticeInstall: "Модель языка {lang} ещё не установлена", noticeNone: "Скачайте языковую модель, чтобы начать",
    pause: "Пауза", paused: "Приостановлено", resume: "Продолжить", cancel: "Отмена", retry: "Повторить", failed: "Ошибка", queued: "В очереди", verifying: "Проверка…", pausing: "Останавливаем…", cancelling: "Отменяем…",
    dlAgain: "Скачать заново", progress: "{mb} из {total} МБ", speed: "{s}/с", eta: "осталось {t}", etaMin: "{n} мин",
    words: "{n} слов",
  },
};
Object.assign(S.fa, {
  file: "باز کردن صوت", fileTitle: "باز کردن صوت",
  voices: "ویس‌ها", voicesTitle: "ویس‌های ضبط‌شده", voicesSub: "ویس‌هایی که از تاکی روی همین دستگاه ذخیره شده‌اند؛ پخش، تبدیل به متن یا حذف آن‌ها.",
  noVoices: "هنوز ویسی ذخیره نشده است.\nبا «نگه‌داشتن صدای ضبط» در تنظیمات، ضبط‌ها اینجا جمع می‌شوند.", voiceCount: "{n} ویس",
  selAll: "انتخاب همه", selNone: "حذف انتخاب", delSel: "حذف انتخاب‌شده‌ها", delOne: "حذف", toText: "تبدیل به متن", open: "باز کردن پوشه", change: "تغییر مسیر",
  confirmDelVoices: "{n} ویس برای همیشه حذف شود؟",
  dlLang: "دانلود زبان…", langInstalled: "زبان‌های نصب‌شده",
  wz1Title: "به تاکی خوش آمدی", wz1Sub: "زبان را انتخاب کن؛ همه‌چیز ۱۰۰٪ آفلاین روی همین دستگاه اجرا می‌شود.",
  wz2Title: "تست سریع میکروفون", wz2Sub: "قبل از شروع، یک‌بار صدایت را امتحان کن.", wzMicHint: "دکمهٔ «تست» را بزن و چند کلمه بگو.",
  wz3Title: "همه‌چیز آماده است!", wz3Sub: "برای اولین ضبط یک مدل زبان لازم است؛ آن را از بخش «مدل‌ها» دانلود کن.",
  wzSkip: "رد کردن", wzBack: "بازگشت", wzNext: "ادامه", wzFinish: "ورود به تاکی",
  runWizard: "اجرای دوبارهٔ راهنمای شروع", runWizardHint: "خوش‌آمدگویی، انتخاب زبان و تست میکروفون", runWizardBtn: "اجرا",
  texts: "متن‌ها", textsTitle: "متن‌های ذخیره‌شده", textsSub: "متنی که با «ذخیره» از استودیو ذخیره کرده‌اید و زیرنویس‌های ساخته‌شده؛ جستجو، بازکردن، بارگذاری در استودیو یا حذف.",
  noTexts: "هنوز متنی ذخیره نشده است.\nبا دکمهٔ «ذخیره» در استودیو، متن همین‌جا ذخیره می‌شود.", textCount: "{n} متن", confirmDelTexts: "{n} متن برای همیشه حذف شود؟",
  searchVoices: "جستجو در ویس‌ها…", searchTexts: "جستجو در متن‌ها…", starredOnly: "فقط ستاره‌دارها", star: "ستاره", label: "برچسب", labelHint: "برچسب (Enter برای ذخیره)", toStudio: "در استودیو",
  noMatch: "چیزی پیدا نشد.", savedIn: "در پوشهٔ متن‌ها ذخیره شد", showTexts: "مشاهده",
  subs: "زیرنویس", subsTitle: "زیرنویس ویدیو", subsSub: "صدای ویدیو آفلاین به زیرنویس تبدیل می‌شود؛ هم‌زمان روی ویدیو دیده می‌شود و به‌صورت SRT ذخیره می‌شود.",
  subDropTitle: "یک ویدیو انتخاب کنید یا آن را اینجا بیندازید", subDropSub: "MP4، MOV، MKV و WebM؛ صدای آن روی همین دستگاه به متن تبدیل می‌شود.", subMake: "ساخت زیرنویس", subAnother: "ویدیوی دیگر",
  subSaveSrt: "ذخیرهٔ SRT", subCues: "{n} زیرنویس", subDecoding: "در حال خواندن ویدیو…", subNoVideo: "ابتدا یک ویدیو انتخاب کنید",
  subSeek: "جابه‌جایی در ویدیو", subVolume: "بلندی صدا", subMute: "بی‌صدا", subUnmute: "با صدا", subSpeed: "سرعت پخش", subFullscreen: "تمام‌صفحه", subExitFull: "خروج از تمام‌صفحه",
  subMini: "پخش‌کنندهٔ کوچک", subMiniBack: "بازگشت به زیرنویس", subMiniClose: "بستن پخش‌کنندهٔ کوچک",
  subMore: "کارهای بیشتر", subCuePlay: "پخش از {t}", subMergeNext: "ادغام با زیرنویس بعدی", subMergePrev: "ادغام با زیرنویس قبلی", subPlayHere: "پخش از اینجا",
  subCueStart: "شروع", subCueEnd: "پایان", subBadTime: "زمان‌ها را به شکل 00:00:05,000 یا 0:05 بنویسید و پایان را بعد از شروع بگذارید", subNoText: "متن زیرنویس را بنویسید", subDeleted: "زیرنویس حذف شد",
  dropQTitle: "با این فایل‌ها چه کار شود؟", dropQSub: "می‌توانید چند مورد را انتخاب کنید؛ همهٔ کارها روی همین دستگاه انجام می‌شوند.", actText: "تبدیل به متن", actVoices: "افزودن به ویس‌ها", actSubs: "ساخت زیرنویس (ویدیو)",
  dropDo: "انجام بده", dropNone: "حداقل یک مورد را انتخاب کنید", fileAllExt: "فایل صوتی یا ویدیویی", notMedia: "فقط فایل صوتی یا ویدیویی پذیرفته می‌شود", importing: "در حال افزودن به ویس‌ها…", imported: "به ویس‌ها افزوده شد",
  grpMic: "میکروفون و ضبط", grpInsert: "درج متن", grpCmds: "دستورهای صوتی", grpTexts: "پوشهٔ متن‌ها", grpHelp: "راهنما",
  minLen: "حداقل طول ضبطِ ذخیره‌شده", minLenHint: "ضبط‌های کوتاه‌تر ذخیره نمی‌شوند؛ ۰ یعنی همه.", unitMin: "دقیقه", unitSec: "ثانیه",
  autoDelete: "حذف خودکار ویس‌های قدیمی", autoDeleteHint: "ویس‌های قدیمی‌تر از این مدت از پوشهٔ ویس‌ها پاک می‌شوند.", daysOff: "هرگز", daysN: "{n} روز",
  textsDir: "پوشهٔ متن‌ها", textsDirHint: "متن‌های دکمهٔ «ذخیره» و زیرنویس‌های SRT اینجا نوشته می‌شوند.",
  insertLive: "تایپ زنده", insertLiveHint: "«تایپ زنده»: حین صحبت، متن در همان برنامه‌ای که در آن کار می‌کنید تایپ می‌شود و هر اصلاحی که در متن این برنامه انجام شود در آنجا هم اعمال می‌شود؛ در پایان، متن هر دو یکسان است. اگر ضبط از این پنجره شروع شود، پنجره تا پایان ضبط کنار می‌رود تا کلیدها به برنامهٔ شما برسد (نوار شناور، وضعیت ضبط را نشان می‌دهد) و بعد از پایان ضبط برمی‌گردد.",
  insertChars: "کاراکتر به کاراکتر", insertCharsHint: "متن نویس‌شده را حرف‌به‌حرف با مکث کوتاه تایپ می‌کند؛ برای برنامه‌هایی که تایپ سریع را نمی‌پذیرند.",
  exportAs: "ذخیره به‌صورت…", fmtTxt: "متن ساده (TXT)", fmtMd: "Markdown", fmtDocx: "Word (DOCX)", fmtJson: "JSON با زمان‌بندی کلمات", fmtSrt: "زیرنویس SRT", fmtVtt: "زیرنویس VTT", copyTimed: "کپی با زمان‌بندی",
  allLangs: "همهٔ زبان‌ها",
  smartInsert: "سوییچ هوشمند", smartInsertHint: "اگر روش انتخابی در برنامهٔ فعال کار نکرد، روش‌های دیگر به‌ترتیب امتحان می‌شوند تا متن گم نشود.",
  insertFallback: "متن با روش «{used}» درج شد (روش «{chosen}» کار نکرد).",
  numbers: "اعداد", numbersHint: "اعداد گفتاری در متن چگونه نوشته شوند.", numAuto: "همان‌طور که شنیده می‌شود", numDigits: "رقم (۴)", numWords: "حروف (چهار)",
  spoken: "عبارت‌های شما", spokenHint: "هر عبارت را همان‌طور که می‌گویید بنویسید و روبرویش آنچه باید نوشته شود؛ چند جایگزین را با | جدا کنید.",
  spokenSay: "وقتی می‌گویید…", spokenWrite: "این را بنویس…", spokenAdd: "افزودن عبارت", spokenRemove: "حذف عبارت",
  cmdQuestion: "علامت سوال", cmdExclamation: "علامت تعجب", cmdColon: "دو نقطه", fontInter: "Inter", fontDefault: "پیش‌فرض",
  voiceCmds: "دستورهای صوتی", voiceCmdsHint: "با گفتنِ «خط جدید»، «ویرگول»، «نقطه»، «پاک کن» یا «بعدی» متن ویرایش می‌شود. برای تغییر هر عبارت، چند مورد را با | جدا کنید.",
  cmdNewline: "خط جدید", cmdComma: "ویرگول", cmdPeriod: "نقطه", cmdClear: "پاک کردن", cmdNext: "بعدی", resetCmds: "بازنشانی عبارت‌ها", liveTyping: "در حال تایپ در برنامهٔ فعال",
  lockTitle: "تاکی قفل است", lockSub: "برای ادامه، PIN خود را وارد کنید.", lockPin: "PIN", lockUnlock: "باز کردن", lockWrong: "PIN درست نیست", lockHint: "۴ رقم یا بیشتر",
  lockNow: "قفل کردن", locked: "قفل شد",
  grpPrivacy: "حریم خصوصی و قفل", pinLabel: "قفل با PIN", pinHint: "وقتی قفل روشن است، تا PIN وارد نشود ضبط و درج متن انجام نمی‌شود.", pinSet: "تعیین PIN", pinChange: "تغییر PIN", pinRemove: "حذف قفل", pinCurrent: "PIN فعلی", pinNew: "PIN جدید", pinDone: "قفل PIN روشن شد", pinRemoved: "قفل برداشته شد",
  grpUsage: "آمار استفاده", usageHint: "فقط روی همین دستگاه نگه داشته می‌شود.", usageToday: "امروز", usageTotal: "در مجموع {min} دقیقهٔ گفتار، {words} کلمه در {days} روز", usageWords: "کلمه", usageMinutes: "دقیقهٔ گفتار", usageDays: "روز استفاده", usageNone: "هنوز چیزی ثبت نشده است.",
  captions: "زیرنویس زنده روی صفحه", captionsHint: "حین ضبط، متن گفتار در یک پنجرهٔ کوچک همیشه-روشن نمایش داده می‌شود؛ می‌توانید جابه‌جایش کنید و اندازه‌اش را تغییر دهید.", captionsShow: "نمایش زیرنویس",
  skipSilence: "رد شدن سکوت", skipSilenceHint: "ضبط با اولین کلمه شروع می‌شود و مکث‌های طولانی در متن و فایل ذخیره نمی‌شوند.", timeMarks: "علامت زمان", timeMarksHint: "هر جا صحبت چند ثانیه قطع شود، ساعت آن لحظه در متن نوشته می‌شود (برای جلسه‌های طولانی).",
  highContrast: "کنتراست بالا", uiScale: "اندازهٔ رابط", sizeName: "{n}٪",
  grpAppearance: "ظاهر", grpRec: "ضبط", grpVoices: "پوشهٔ ویس‌ها", grpSys: "سیستم و به‌روزرسانی",
  font: "فونت رابط", fontHint: "فونت متن‌های برنامه", fontVazir: "وزیرمتن (پیش‌فرض)", fontEstedad: "استعداد", fontShabnam: "شبنم", fontSystem: "فونت سیستم",
  keepOff: "ذخیره نکن", keepLong: "فقط ویس‌های بیشتر از ۱ دقیقه", keepAll: "همهٔ ویس‌ها", keepAudioHint: "ویس‌های ذخیره‌شده در بخش «ویس‌ها» دیده می‌شوند.",
  sound: "صدای کوتاه هنگام شروع و پایان ضبط", soundHint: "یک بوق کوتاه که می‌فهماند ضبط شروع یا تمام شده.",
  pauseMusic: "توقف موزیک حین ضبط", pauseMusicHint: "اگر در هر برنامه‌ای موزیک در حال پخش باشد، با شروع ضبط متوقف می‌شود و وقتی ضبط تمام شد دوباره پخش می‌شود. چیزی در حال پخش نبود، چیزی تغییر نمی‌کند (فقط ویندوز).",
  micTest: "تست میکروفون", micTestStop: "پایان تست", micTesting: "در حال گوش دادن… چند کلمه بگو",
  recDir: "مسیر پوشهٔ ویس‌ها", recDirHint: "ضبط‌ها در این پوشه ذخیره می‌شوند.",
  autostart: "اجرای تاکی با استارت‌آپ ویندوز", autostartHint: "وقتی ویندوز بالا می‌آید، تاکی هم باز می‌شود.",
  autostartHidden: "باز شدن فقط در نوار کنار ساعت", autostartHiddenHint: "در استارت‌آپ فقط آیکون تاکی در نوار سیستم می‌آید؛ پنجره تا وقتی روی آن کلیک نکنی باز نمی‌شود.",
  updLatest: "شما آخرین نسخه را دارید", updInstall: "به‌روزرسانی", updInstalling: "نسخهٔ جدید در حال نصب است؛ تاکی چند لحظهٔ دیگر دوباره باز می‌شود…", updDownloadStart: "در حال دانلود به‌روزرسانی…",
  searchLang: "جستجوی زبان…",
  railFold: "جمع‌کردن منوی کناری", railUnfold: "بازکردن منوی کناری", updNone: "به‌روزترین نسخه نصب است",
});
Object.assign(S.en, {
  file: "Open audio", fileTitle: "Open audio",
  voices: "Voices", voicesTitle: "Your recordings", voicesSub: "The recordings Talky kept on this device: play them, turn them into text again, or delete them.",
  noVoices: "No recording has been kept yet.\nWith \"Keep the recording\" on in Settings, your recordings gather here.", voiceCount: "{n} voices",
  selAll: "Select all", selNone: "Select none", delSel: "Delete selected", delOne: "Delete", toText: "To text", open: "Open folder", change: "Change folder",
  confirmDelVoices: "Delete {n} recordings for good?",
  dlLang: "Download a language…", langInstalled: "Installed languages",
  wz1Title: "Welcome to Talky", wz1Sub: "Pick your language — everything runs 100% offline on this device.",
  wz2Title: "Quick microphone test", wz2Sub: "Try your voice once before you start.", wzMicHint: "Press Test and say a few words.",
  wz3Title: "You’re all set!", wz3Sub: "Your first recording needs a language model; download it from Models.",
  wzSkip: "Skip", wzBack: "Back", wzNext: "Next", wzFinish: "Open Talky",
  runWizard: "Run the setup wizard again", runWizardHint: "Welcome, language and a microphone test", runWizardBtn: "Run",
  texts: "Texts", textsTitle: "Saved texts", textsSub: "The texts you saved from the Studio and the subtitles you made: search, open, load into the Studio or delete them.",
  noTexts: "No text has been saved yet.\nThe Studio's Save button saves the text here.", textCount: "{n} texts", confirmDelTexts: "Delete {n} texts for good?",
  searchVoices: "Search voices…", searchTexts: "Search texts…", starredOnly: "Starred only", star: "Star", label: "Label", labelHint: "Label (Enter to save)", toStudio: "To Studio",
  noMatch: "Nothing found.", savedIn: "Saved to the Texts folder", showTexts: "View",
  subs: "Subtitles", subsTitle: "Video subtitles", subsSub: "The video's speech becomes subtitles offline: they show on the video as it plays and save as an SRT file.",
  subDropTitle: "Choose a video or drop it here", subDropSub: "MP4, MOV, MKV and WebM; its speech is transcribed on this device.", subMake: "Make subtitles", subAnother: "Another video",
  subSaveSrt: "Save SRT", subCues: "{n} cues", subDecoding: "Reading the video…", subNoVideo: "Choose a video first",
  subSeek: "Seek", subVolume: "Volume", subMute: "Mute", subUnmute: "Unmute", subSpeed: "Playback speed", subFullscreen: "Fullscreen", subExitFull: "Exit fullscreen",
  subMini: "Mini player", subMiniBack: "Back to subtitles", subMiniClose: "Close the mini player",
  subMore: "More actions", subCuePlay: "Play from {t}", subMergeNext: "Merge with next", subMergePrev: "Merge with previous", subPlayHere: "Play from here",
  subCueStart: "Start", subCueEnd: "End", subBadTime: "Write the times as 00:00:05,000 or 0:05, with the end after the start", subNoText: "Give the cue some text", subDeleted: "Cue deleted",
  dropQTitle: "What should happen to these files?", dropQSub: "You can choose more than one; everything runs on this device.", actText: "Transcribe to text", actVoices: "Add to Voices", actSubs: "Make subtitles (video)",
  dropDo: "Do it", dropNone: "Choose at least one", fileAllExt: "Audio or video file", notMedia: "Only audio and video files are accepted", importing: "Adding to Voices…", imported: "Added to Voices",
  grpMic: "Microphone & recording", grpInsert: "Text insertion", grpCmds: "Voice commands", grpTexts: "Texts folder", grpHelp: "Help",
  minLen: "Minimum length of a kept recording", minLenHint: "Shorter recordings are not kept; 0 keeps every one.", unitMin: "minutes", unitSec: "seconds",
  autoDelete: "Delete old recordings automatically", autoDeleteHint: "Recordings older than this are removed from the Voices folder.", daysOff: "Never", daysN: "{n} days",
  textsDir: "Texts folder", textsDirHint: "The Save button's texts and the SRT subtitles are written here.",
  insertLive: "Live typing", insertLiveHint: "With \"live typing\" the text is typed into the app you are working in while you speak, and every correction made to the text here is made there too, so both are the same at the end. A recording started from this window hides it while you speak, so that the keys reach your app (the floating bar shows the recording), and brings it back when the recording ends.",
  insertChars: "Character by character", insertCharsHint: "Types the finished text letter by letter with a short pause, for apps that drop fast input.",
  exportAs: "Save as…", fmtTxt: "Plain text (TXT)", fmtMd: "Markdown", fmtDocx: "Word (DOCX)", fmtJson: "JSON with word timings", fmtSrt: "SRT subtitles", fmtVtt: "VTT subtitles", copyTimed: "Copy with time stamps",
  allLangs: "All languages",
  smartInsert: "Smart switch", smartInsertHint: "If the chosen method does not work in the active app, the other methods are tried in turn, so the text is never lost.",
  insertFallback: "The text was inserted with \"{used}\" (\"{chosen}\" did not work).",
  numbers: "Numbers", numbersHint: "How numbers you say are written in the text.", numAuto: "As recognised", numDigits: "Digits (4)", numWords: "Words (four)",
  spoken: "Your phrases", spokenHint: "Write each phrase as you say it and what should be typed instead; separate alternatives with |.",
  spokenSay: "When I say…", spokenWrite: "Type this…", spokenAdd: "Add a phrase", spokenRemove: "Remove the phrase",
  cmdQuestion: "Question mark", cmdExclamation: "Exclamation mark", cmdColon: "Colon", fontInter: "Inter", fontDefault: "default",
  voiceCmds: "Voice commands", voiceCmdsHint: "Say \"new line\", \"comma\", \"period\", \"clear\" or \"next\" to edit the text. To change a phrase, list alternatives separated by |.",
  cmdNewline: "New line", cmdComma: "Comma", cmdPeriod: "Period", cmdClear: "Clear", cmdNext: "Next", resetCmds: "Reset phrases", liveTyping: "Typing into the active app",
  lockTitle: "Talky is locked", lockSub: "Enter your PIN to continue.", lockPin: "PIN", lockUnlock: "Unlock", lockWrong: "That PIN is not right", lockHint: "Four digits or more",
  lockNow: "Lock", locked: "Locked",
  grpPrivacy: "Privacy & lock", pinLabel: "Lock with a PIN", pinHint: "While locked, nothing is recorded or typed in until the PIN is entered.", pinSet: "Set a PIN", pinChange: "Change the PIN", pinRemove: "Remove the lock", pinCurrent: "Current PIN", pinNew: "New PIN", pinDone: "The PIN lock is on", pinRemoved: "The lock was removed",
  grpUsage: "Usage statistics", usageHint: "Kept on this device only.", usageToday: "today", usageTotal: "In all: {min} min of speech, {words} words over {days} days", usageWords: "words", usageMinutes: "minutes of speech", usageDays: "days used", usageNone: "Nothing recorded yet.",
  captions: "Live captions on screen", captionsHint: "While recording, the words also show in a small always-on-top window you can move and resize.", captionsShow: "Show captions",
  skipSilence: "Skip silence", skipSilenceHint: "Recording starts at the first word; long pauses are left out of the text and the kept file.", timeMarks: "Time marks", timeMarksHint: "Where the speech pauses for a few seconds, the clock of that moment is written into the text (for long sessions).",
  highContrast: "High contrast", uiScale: "Interface size", sizeName: "{n}%",
  grpAppearance: "Appearance", grpRec: "Recording", grpVoices: "Voices folder", grpSys: "System & updates",
  font: "Interface font", fontHint: "The font of the app's texts", fontVazir: "Vazirmatn (default)", fontEstedad: "Estedad", fontShabnam: "Shabnam", fontSystem: "System font",
  keepOff: "Keep nothing", keepLong: "Only recordings longer than 1 minute", keepAll: "Every recording", keepAudioHint: "Kept recordings are listed under Voices.",
  sound: "A short sound when a recording starts and ends", soundHint: "A small beep that tells you the recording started or finished.",
  pauseMusic: "Pause music while recording", pauseMusicHint: "Music playing in any app is paused when a recording starts and plays again when the recording ends. If nothing is playing, nothing changes (Windows only).",
  micTest: "Test microphone", micTestStop: "Stop test", micTesting: "Listening… say a few words",
  recDir: "Recordings folder", recDirHint: "Your recordings are stored in this folder.",
  autostart: "Start Talky with Windows", autostartHint: "Talky opens when you sign in to Windows.",
  autostartHidden: "Start in the system tray only", autostartHiddenHint: "At sign-in only Talky's tray icon appears; the window stays closed until you click it.",
  updLatest: "You have the latest version", updInstall: "Update", updInstalling: "The new version is being installed; Talky reopens in a moment…", updDownloadStart: "Downloading the update…",
  searchLang: "Search languages…",
  railFold: "Fold the sidebar", railUnfold: "Unfold the sidebar", updNone: "The latest version is installed",
});
Object.assign(S.ru, {
  file: "Открыть аудио", fileTitle: "Открыть аудио",
  voices: "Записи", voicesTitle: "Ваши записи", voicesSub: "Записи, которые Talky сохранил на этом устройстве: слушайте, снова превращайте в текст или удаляйте.",
  noVoices: "Записей пока нет.\nВключите «Сохранять аудио» в настройках, и записи будут собираться здесь.", voiceCount: "Записей: {n}",
  selAll: "Выбрать все", selNone: "Снять выбор", delSel: "Удалить выбранные", delOne: "Удалить", toText: "В текст", open: "Открыть папку", change: "Сменить папку",
  confirmDelVoices: "Удалить {nText} безвозвратно?",
  dlLang: "Скачать язык…", langInstalled: "Установленные языки",
  wz1Title: "Добро пожаловать в Talky", wz1Sub: "Выберите язык — всё работает на 100% офлайн на этом устройстве.",
  wz2Title: "Проверка микрофона", wz2Sub: "Проверьте голос перед началом работы.", wzMicHint: "Нажмите «Проверить» и скажите несколько слов.",
  wz3Title: "Всё готово!", wz3Sub: "Для первой записи нужна языковая модель; скачайте её в разделе «Модели».",
  wzSkip: "Пропустить", wzBack: "Назад", wzNext: "Далее", wzFinish: "Открыть Talky",
  runWizard: "Запустить мастер настройки снова", runWizardHint: "Приветствие, выбор языка и проверка микрофона", runWizardBtn: "Запустить",
  texts: "Тексты", textsTitle: "Сохранённые тексты", textsSub: "Тексты, сохранённые из студии, и созданные субтитры: поиск, открытие, загрузка в студию или удаление.",
  noTexts: "Текстов пока нет.\nКнопка «Сохранить» в студии сохранит текст сюда.", textCount: "Текстов: {n}", confirmDelTexts: "Удалить {nText} безвозвратно?",
  searchVoices: "Поиск по записям…", searchTexts: "Поиск по текстам…", starredOnly: "Только избранные", star: "Звезда", label: "Метка", labelHint: "Метка (Enter — сохранить)", toStudio: "В студию",
  noMatch: "Ничего не найдено.", savedIn: "Сохранено в папку текстов", showTexts: "Открыть",
  subs: "Субтитры", subsTitle: "Субтитры к видео", subsSub: "Речь видео превращается в субтитры офлайн: они показываются на видео при воспроизведении и сохраняются в SRT.",
  subDropTitle: "Выберите видео или перетащите его сюда", subDropSub: "MP4, MOV, MKV и WebM; речь расшифровывается на этом устройстве.", subMake: "Создать субтитры", subAnother: "Другое видео",
  subSaveSrt: "Сохранить SRT", subCues: "Субтитров: {n}", subDecoding: "Чтение видео…", subNoVideo: "Сначала выберите видео",
  subSeek: "Перемотка", subVolume: "Громкость", subMute: "Без звука", subUnmute: "Включить звук", subSpeed: "Скорость воспроизведения", subFullscreen: "Во весь экран", subExitFull: "Выйти из полноэкранного режима",
  subMini: "Мини-плеер", subMiniBack: "Вернуться к субтитрам", subMiniClose: "Закрыть мини-плеер",
  subMore: "Ещё действия", subCuePlay: "Воспроизвести с {t}", subMergeNext: "Объединить со следующей", subMergePrev: "Объединить с предыдущей", subPlayHere: "Воспроизвести отсюда",
  subCueStart: "Начало", subCueEnd: "Конец", subBadTime: "Введите время в виде 00:00:05,000 или 0:05; конец — позже начала", subNoText: "Введите текст субтитра", subDeleted: "Субтитра удалён",
  dropQTitle: "Что сделать с этими файлами?", dropQSub: "Можно выбрать несколько действий; всё выполняется на этом устройстве.", actText: "Расшифровать в текст", actVoices: "Добавить в записи", actSubs: "Создать субтитры (видео)",
  dropDo: "Выполнить", dropNone: "Выберите хотя бы одно действие", fileAllExt: "Аудио- или видеофайл", notMedia: "Принимаются только аудио- и видеофайлы", importing: "Добавление в записи…", imported: "Добавлено в записи",
  grpMic: "Микрофон и запись", grpInsert: "Вставка текста", grpCmds: "Голосовые команды", grpTexts: "Папка текстов", grpHelp: "Справка",
  minLen: "Минимальная длина сохраняемой записи", minLenHint: "Более короткие записи не сохраняются; 0 — сохранять все.", unitMin: "минут", unitSec: "секунд",
  autoDelete: "Удалять старые записи автоматически", autoDeleteHint: "Записи старше этого срока удаляются из папки записей.", daysOff: "Никогда", daysN: "{n} дн.",
  textsDir: "Папка текстов", textsDirHint: "Тексты кнопки «Сохранить» и субтитры SRT записываются сюда.",
  insertLive: "Живой ввод", insertLiveHint: "В режиме «живой ввод» текст вводится в приложение, в котором вы работаете, пока вы говорите, и каждое исправление текста здесь повторяется там, поэтому в конце оба текста совпадают. Если запись начата из этого окна, оно скрывается, пока вы говорите, чтобы клавиши попадали в ваше приложение (плавающая панель показывает запись), и возвращается после окончания записи.",
  insertChars: "Посимвольно", insertCharsHint: "Печатает готовый текст по одному знаку с короткой паузой — для программ, которые теряют быстрый ввод.",
  exportAs: "Сохранить как…", fmtTxt: "Обычный текст (TXT)", fmtMd: "Markdown", fmtDocx: "Word (DOCX)", fmtJson: "JSON с временем слов", fmtSrt: "Субтитры SRT", fmtVtt: "Субтитры VTT", copyTimed: "Копировать с отметками времени",
  allLangs: "Все языки",
  smartInsert: "Умное переключение", smartInsertHint: "Если выбранный способ не сработал в активной программе, по очереди пробуются остальные, чтобы текст не потерялся.",
  insertFallback: "Текст вставлен способом «{used}» («{chosen}» не сработал).",
  numbers: "Числа", numbersHint: "Как записывать произнесённые числа.", numAuto: "Как распознано", numDigits: "Цифрами (4)", numWords: "Словами (четыре)",
  spoken: "Ваши фразы", spokenHint: "Напишите фразу так, как вы её говорите, и то, что должно быть напечатано; варианты разделяйте знаком |.",
  spokenSay: "Когда я говорю…", spokenWrite: "Напечатать это…", spokenAdd: "Добавить фразу", spokenRemove: "Удалить фразу",
  cmdQuestion: "Вопросительный знак", cmdExclamation: "Восклицательный знак", cmdColon: "Двоеточие", fontInter: "Inter", fontDefault: "по умолчанию",
  voiceCmds: "Голосовые команды", voiceCmdsHint: "Говорите «новая строка», «запятая», «точка», «очистить» или «дальше», чтобы редактировать текст. Чтобы заменить фразу, перечислите варианты через |.",
  cmdNewline: "Новая строка", cmdComma: "Запятая", cmdPeriod: "Точка", cmdClear: "Очистить", cmdNext: "Дальше", resetCmds: "Сбросить фразы", liveTyping: "Ввод в активное приложение",
  lockTitle: "Talky заблокирован", lockSub: "Введите PIN-код, чтобы продолжить.", lockPin: "PIN-код", lockUnlock: "Разблокировать", lockWrong: "Неверный PIN-код", lockHint: "Не менее четырёх цифр",
  lockNow: "Заблокировать", locked: "Заблокировано",
  grpPrivacy: "Конфиденциальность и блокировка", pinLabel: "Блокировка PIN-кодом", pinHint: "Пока включена блокировка, запись и ввод текста не выполняются, пока не введён PIN-код.", pinSet: "Задать PIN-код", pinChange: "Изменить PIN-код", pinRemove: "Снять блокировку", pinCurrent: "Текущий PIN-код", pinNew: "Новый PIN-код", pinDone: "Блокировка PIN-кодом включена", pinRemoved: "Блокировка снята",
  grpUsage: "Статистика использования", usageHint: "Хранится только на этом устройстве.", usageToday: "сегодня", usageTotal: "Всего: {min} мин речи, {words} слов за {days} дн.", usageWords: "слов", usageMinutes: "минут речи", usageDays: "дней использования", usageNone: "Пока ничего не записано.",
  captions: "Субтитры на экране", captionsHint: "Во время записи слова показываются и в маленьком окне поверх остальных; его можно двигать и менять размер.", captionsShow: "Показать субтитры",
  skipSilence: "Пропускать тишину", skipSilenceHint: "Запись начинается с первого слова; длинные паузы не попадают в текст и в сохранённый файл.", timeMarks: "Отметки времени", timeMarksHint: "Если речь прерывается на несколько секунд, в текст вставляется текущее время (для долгих сессий).",
  highContrast: "Высокая контрастность", uiScale: "Размер интерфейса", sizeName: "{n}%",
  grpAppearance: "Оформление", grpRec: "Запись", grpVoices: "Папка записей", grpSys: "Система и обновления",
  font: "Шрифт интерфейса", fontHint: "Шрифт текстов приложения", fontVazir: "Вазирматн (по умолчанию)", fontEstedad: "Estedad", fontShabnam: "Shabnam", fontSystem: "Системный шрифт",
  keepOff: "Не сохранять", keepLong: "Только записи длиннее 1 минуты", keepAll: "Все записи", keepAudioHint: "Сохранённые записи показываются в разделе «Записи».",
  sound: "Короткий звук в начале и в конце записи", soundHint: "Небольшой сигнал о том, что запись началась или закончилась.",
  pauseMusic: "Ставить музыку на паузу во время записи", pauseMusicHint: "Музыка, играющая в любом приложении, ставится на паузу, когда начинается запись, и снова играет, когда запись заканчивается. Если ничего не играет, ничего не меняется (только Windows).",
  micTest: "Проверить микрофон", micTestStop: "Остановить", micTesting: "Слушаю… скажите несколько слов",
  recDir: "Папка записей", recDirHint: "Записи сохраняются в эту папку.",
  autostart: "Запускать Talky вместе с Windows", autostartHint: "Talky открывается при входе в Windows.",
  autostartHidden: "Запускать только в системном трее", autostartHiddenHint: "При входе в систему появляется только значок Talky в трее; окно закрыто, пока вы его не откроете.",
  updLatest: "У вас последняя версия", updInstall: "Обновить", updInstalling: "Устанавливается новая версия; Talky сейчас откроется снова…", updDownloadStart: "Загрузка обновления…",
  searchLang: "Поиск языка…",
  railFold: "Свернуть боковую панель", railUnfold: "Развернуть боковую панель", updNone: "Установлена последняя версия",
});
let T = S.fa;
const t = (k, args = {}) => (T[k] ?? k).replace(/\{(\w+)\}/g, (_, n) => args[n] ?? "");
/** A number with a Russian noun in its right form (1 текст, 2 текста, 5 текстов); other languages keep the number. */
const counted = (n, one, few, many) => {
  if (getUI() !== "ru") return fmt(n);
  const a = n % 10, b = n % 100;
  return `${fmt(n)} ${a === 1 && b !== 11 ? one : a >= 2 && a <= 4 && (b < 12 || b > 14) ? few : many}`;
};
const fmt = n => getUI() === "fa" ? String(n).replace(/\d/g, d => "۰۱۲۳۴۵۶۷۸۹"[d]) : String(n);
/** "12 words" in the interface language, with the right plural form */
function wordsLabel(n) {
  const k = getUI();
  if (k === "en") return n === 1 ? "1 word" : `${n} words`;
  if (k === "ru") {
    const form = n % 10 === 1 && n % 100 !== 11 ? "слово" : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? "слова" : "слов";
    return `${n} ${form}`;
  }
  return t("words", { n: fmt(n) });
}
const mb = b => fmt((b / 1e6).toFixed(1));
/** "3 languages" in the interface language */
function langsLabel(n) { return getUI() === "en" ? (n === 1 ? "1 language" : `${n} languages`) : t("nLangs", { n: fmt(n) }); }
const fmtTime = s => { s = Math.max(0, Math.floor(s || 0)); return `${fmt(Math.floor(s / 60))}:${String(s % 60).padStart(2, "0")}`; };
/** a shortcut as people read it: "Ctrl + ⇧ + Q" */
const KEY_NAMES = { Shift: "⇧", Control: "Ctrl", Ctrl: "Ctrl", Alt: "Alt", AltGraph: "AltGr", Meta: "Win", OS: "Win", Space: "Space", Backspace: "⌫", Enter: "⏎", Tab: "Tab", CapsLock: "Caps", ArrowUp: "↑", ArrowDown: "↓", ArrowLeft: "←", ArrowRight: "→", PageUp: "PgUp", PageDown: "PgDn", Insert: "Ins", Delete: "Del" };
const pretty = s => !s ? "" : s.split("+").map(k => KEY_NAMES[k] || (/^Key([A-Z])$/.test(k) ? k.slice(3) : /^Digit(\d)$/.test(k) ? k.slice(5) : /^Numpad(\d)$/.test(k) ? `Num ${k.slice(6)}` : k)).join(" + ");
const PLATFORM = { windows: "Windows", linux: "Linux", macos: "macOS" };

const $ = id => document.getElementById(id);
const transcript = new Transcript();
const view = new TranscriptView($("transcript"), { onWordClick: (pi, w) => player.play(pi, w) });
const player = new WordPlayer($("player"), view, { onState: (state, pi, word) => onPlayState(state, pi, word) });
view.setModel(transcript);

let st = null, recording = false, starting = false, recId = 0, editing = false, fileBusy = false, highlight = null, viewName = "studio";
/** what the transcript card's meta line says beside the word count: the language and length of the last recording */
let lastMeta = { lang: "", dur: 0 };
/** the downloads, keyed by pack file: { state, current, bytes, total, error, samples } */
const dl = new Map();
const langName = code => st?.langs.find(l => l.code === code)?.name || code || "";
const packOf = code => st?.packs.find(p => p.langs.includes(code));
const hasText = () => transcript.paras.some(p => p.words.length || p.edited);
/** anything drawn in the transcript, words still open included: the empty state and the placeholder give way to it */
const showsText = () => transcript.paras.some(p => p.words.length || p.open.length || p.tail.length || p.edited);

window.addEventListener("error", ev => toast(String(ev.message || ev.error || "error"), true));
window.addEventListener("unhandledrejection", ev => toast(String(ev.reason?.message || ev.reason || "error"), true));
// a question with two answers, in the app's own look: `await askConfirm(text)` is true on Confirm
let confirmDone = null;
function askConfirm(text, yesLabel = T.confirmYes) {
  return new Promise(resolve => {
    const dlg = $("confirmDlg"), yes = $("confirmYes"), no = $("confirmNo");
    $("confirmText").textContent = text; yes.textContent = yesLabel; no.textContent = T.cancel;
    dlg.classList.add("open"); dlg.setAttribute("aria-hidden", "false");
    confirmDone = ok => { confirmDone = null; dlg.classList.remove("open"); dlg.setAttribute("aria-hidden", "true"); resolve(ok); };
    no.focus();
  });
}
/** The few reasons a PIN is refused, in the interface's language (the backend reports them in English). */
function pinError(e) {
  const m = String(e && e.message ? e.message : e);
  if (m.includes("at least four digits")) return T.pinTooShort;
  if (m.includes("not right")) return T.pinWrong;
  return m;
}
let textDone = null;
/** Asks for one line of text (a PIN): resolves with it, or with null when cancelled. `secret` hides the text. */
function askText(title, label, value = "", secret = false) {
  return new Promise(resolve => {
    const dlg = $("confirmDlg"), card = dlg.querySelector(".dlg-card"), input = $("askInput");
    $("confirmText").textContent = title; $("askLabel").textContent = label; input.value = value; input.type = secret ? "password" : "text";
    dlg.classList.add("asking"); dlg.classList.add("open"); dlg.setAttribute("aria-hidden", "false");
    $("confirmYes").textContent = T.confirmYes; $("confirmNo").textContent = T.cancel;
    let done = false;
    const close = ok => { if (done) return; done = true; textDone = null; dlg.classList.remove("open", "asking"); dlg.setAttribute("aria-hidden", "true"); resolve(ok ? input.value : null); };
    textDone = close; confirmDone = close;
    setTimeout(() => { input.focus(); input.select(); }, 30);
  });
}
$("confirmDlg").addEventListener("submit", ev => { ev.preventDefault(); textDone?.(true); });
$("confirmYes").addEventListener("click", () => { if (textDone) textDone(true); else confirmDone?.(true); });
$("confirmNo").addEventListener("click", () => { if (textDone) textDone(false); else confirmDone?.(false); });
$("confirmDlg").addEventListener("click", ev => { if (ev.target === $("confirmDlg")) { if (textDone) textDone(false); else confirmDone?.(false); } });

function toast(msg, err = false, undoFn = null, actionLabel = null) {
  const el = $("toast"), ub = $("toastUndo");
  $("toastText").textContent = msg; el.classList.toggle("err", err);
  // an action button (Undo for a cleared text, View for a saved one); it stays a little longer than a plain notice
  ub.hidden = !undoFn; ub.textContent = actionLabel || T.undo; ub.onclick = undoFn ? () => { clearTimeout(toast.h); el.classList.remove("show"); undoFn(); } : null;
  el.classList.add("show");
  clearTimeout(toast.h); toast.h = setTimeout(() => el.classList.remove("show"), undoFn ? 8000 : err ? 5000 : 2200);
}
/** the status chip: '' ready (mint) · 'live' recording (peach) · 'busy' working (sky) · 'err' (peach text); `text` may follow the interface language */
let pill = null;
function setPill(kind, text) {
  pill = { kind, text };
  const p = $("pill"); p.className = "status-chip" + (kind === "live" ? " rec" : kind === "busy" ? " proc" : kind === "err" ? " err" : "");
  $("pillText").textContent = typeof text === "function" ? text() : text;
}

// ---- the views: the sidebar's four entries; the wizard is the only dialog ----
const VIEWS = { studio: ["studioTitle", "studioSub"], file: ["fileTitle", "fileSub"], voices: ["voicesTitle", "voicesSub"], texts: ["textsTitle", "textsSub"], subs: ["subsTitle", "subsSub"], models: ["modelsTitle", "modelsSub"], settings: ["settingsTitle", "settingsSub"] };
function showView(name) {
  viewName = VIEWS[name] ? name : "studio";
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.id === `view-${viewName}`));
  document.querySelectorAll(".nav-item").forEach(n => n.classList.toggle("active", n.dataset.view === viewName));
  paintStageTitle();
  if (viewName === "settings") renderSettings();
  if (viewName === "voices") refreshVoices();
  if (viewName === "texts") refreshTexts();
  if (viewName === "settings") paintUsage();
  renderModels();
  syncMiniPlayer();  // the Subtitles view's video follows the user to the other views in the mini player
}
// the rail folds down to the icons of its sections; the choice is kept. Folded, the names are not shown:
// every icon then says its section's name on hover and to screen readers, in the interface language (report 119)
const NAV_SECTIONS = { navStudio: "studio", navFile: "file", navVoices: "voices", navTexts: "texts", navSubs: "subs", navModels: "models", navSettings: "settings" };
function paintRail() {
  const folded = !!st?.settings.railCollapsed;
  $("shell").classList.toggle("rail-collapsed", folded);
  $("railToggle").title = folded ? T.railUnfold : T.railFold; $("railToggle").setAttribute("aria-label", $("railToggle").title);
  for (const [id, k] of Object.entries(NAV_SECTIONS)) { const el = $(id); if (!el) continue; el.title = T[k]; el.setAttribute("aria-label", T[k]); }
}
$("railToggle").addEventListener("click", () => save({ railCollapsed: !st?.settings.railCollapsed }));
function paintStageTitle() { $("stageTitle").textContent = T[VIEWS[viewName][0]]; $("stageSub").textContent = T[VIEWS[viewName][1]]; }
document.querySelectorAll(".nav-item").forEach(b => b.addEventListener("click", () => showView(b.dataset.view)));

// ---- the first-run wizard is the only dialog ----
let wzOpener = null;
function wizardOpen() { return $("wizardOverlay").classList.contains("open"); }
function openWizard() {
  if (wizardOpen()) return;
  wzOpener = document.activeElement;
  wzPage(0);
  $("wizardOverlay").classList.add("open"); $("wizardOverlay").setAttribute("aria-hidden", "false");
  requestAnimationFrame(() => { if (wizardOpen()) $("wzCard").focus(); });
}
function closeWizard() {
  $("wizardOverlay").classList.remove("open"); $("wizardOverlay").setAttribute("aria-hidden", "true");
  if (obMicTesting) invoke("mic_test_stop").catch(() => {});
  if (wzOpener?.focus && wzOpener !== document.body) wzOpener.focus();
  wzOpener = null;
}
// the wizard is modal: Tab stays inside it
document.addEventListener("keydown", ev => {
  const m = $("wizardOverlay");
  if (!m.classList.contains("open") || ev.key !== "Tab") return;
  const items = [...m.querySelectorAll("button, select, input, [tabindex='0']")].filter(el => !el.disabled && !el.hidden && el.offsetParent !== null);
  if (!items.length) return;
  const first = items[0], last = items[items.length - 1];
  if (ev.shiftKey && document.activeElement === first) { ev.preventDefault(); last.focus(); }
  else if (!ev.shiftKey && document.activeElement === last) { ev.preventDefault(); first.focus(); }
  else if (!m.contains(document.activeElement)) { ev.preventDefault(); first.focus(); }
});

// ---- the offers: a model that is missing, an update that is ready ----
let noticeAction = null;
function showNotice(text, label, action, warn = false) {
  $("noticeText").textContent = text;
  const b = $("noticeBtn"); b.textContent = label || ""; b.style.display = label ? "" : "none";
  noticeAction = action || null; $("notice").classList.toggle("warn", warn); $("notice").classList.add("show");
}
function hideNotice() { $("notice").classList.remove("show"); noticeAction = null; }
$("noticeBtn").addEventListener("click", () => noticeAction?.());
$("noticeClose").addEventListener("click", hideNotice);

// ---- the window's own title bar: dragging on the bar, the caption buttons, the state of the maximize button ----
async function winCall(name, ...args) {
  try { await currentWindow()?.[name]?.(...args); } catch (e) { toast(String(e), true); }
}
$("winMin").addEventListener("click", () => winCall("minimize"));
$("winMax").addEventListener("click", () => winCall("toggleMaximize"));
$("winClose").addEventListener("click", () => winCall("close"));  // the backend hides the window to the tray when the setting says so
// as the system's own title bar: a press starts a drag, a double click maximizes or restores
$("titlebar").addEventListener("mousedown", ev => { if (ev.button === 0 && !ev.target.closest(".win-cap")) winCall(ev.detail === 2 ? "toggleMaximize" : "startDragging"); });
$("titlebar").addEventListener("dblclick", ev => { if (!ev.target.closest(".win-cap")) ev.preventDefault(); });
async function paintMax() {
  let max = false;
  try { max = !!(await currentWindow()?.isMaximized?.()); } catch {}
  $("icoMax").style.display = max ? "none" : ""; $("icoRestore").style.display = max ? "" : "none";
  $("winMax").title = max ? T.restore : T.maximize; $("winMax").setAttribute("aria-label", $("winMax").title);
}

// ---- texts of the whole window, in the interface language ----
function applyTexts() {
  T = S[getUI()] || S.fa;
  document.documentElement.lang = getUI(); document.documentElement.dir = isRTL() ? "rtl" : "ltr";
  for (const [id, k] of [["navStudioLbl", "studio"], ["navFileLbl", "file"], ["navVoicesLbl", "voices"], ["navModelsLbl", "models"], ["navSettingsLbl", "settings"], ["insertBtn", "insert"], ["copyBtn", "copy"], ["saveBtn", "save"], ["editBtn", editing ? "doneEdit" : "edit"], ["clearBtn", "clear"], ["purgeBtn", "purge"],
    ["openRecLbl", "folder"], ["holdLbl", "hold"], ["toggleLbl", "toggle"], ["storageLbl", "storage"], ["auxTitle", "auxTitle"], ["modelSrc", "source"], ["dropTitle", "dropTitle"], ["dropSub", "dropSub"],
    ["voiceAllBtn", "selAll"], ["voiceOpenBtn", "open"], ["voiceTxtBtn", "toText"], ["navTextsLbl", "texts"], ["navSubsLbl", "subs"], ["textAllBtn", "selAll"], ["textOpenBtn", "open"], ["subSaveBtn", "subSaveSrt"], ["subAnotherBtn", "subAnother"], ["subVttBtn", "fmtVtt"], ["subDropTitle", "subDropTitle"], ["subDropSub", "subDropSub"],
      ["lockUnlock", "lockUnlock"]]) { const el = $(id); if (el) el.textContent = T[k]; }
  $("exportBtn").textContent = T.exportAs; $("expTxt").textContent = T.fmtTxt; $("expMd").textContent = T.fmtMd; $("expDocx").textContent = T.fmtDocx; $("expJson").textContent = T.fmtJson; $("expSrt").textContent = T.fmtSrt; $("expVtt").textContent = T.fmtVtt; $("expCopy").textContent = T.copyTimed;
  $("lockPin").placeholder = T.lockPin; $("captionsBtn").title = T.captions; $("captionsBtn").setAttribute("aria-label", T.captions);
  for (const [id, k] of [["voiceSearch", "searchVoices"], ["textSearch", "searchTexts"]]) { const el = $(id); if (el) { el.placeholder = T[k]; el.setAttribute("aria-label", T[k]); } }
  for (const id of ["voiceStarred", "textStarred"]) { const el = $(id); if (el) { el.title = T.starredOnly; el.setAttribute("aria-label", T.starredOnly); el.setAttribute("aria-pressed", el.getAttribute("aria-pressed") || "false"); } }
  $("langSearch").placeholder = T.searchLang; $("langSearch").setAttribute("aria-label", T.searchLang);
  const ver = `v${st?.version ?? ""}`;
  $("brandChip").textContent = `${ver} · ${T.studio}`;
  $("winTitle").textContent = `Talky — ${ver}${st?.platform ? ` · ${PLATFORM[st.platform] || st.platform}` : ""}`;
  $("footLocal").textContent = T.footLocal; $("footLocal").title = T.footHint;
  $("openRecBtn").title = T.openRec;
  $("langBtn").title = T.langLabel; $("langBtn").setAttribute("aria-label", T.langLabel);
  $("railToggle").title = T.railFold;
  $("winMin").title = T.minimize; $("winClose").title = T.closeWin;
  $("emptyTitle").textContent = T.emptyTitle; $("emptyDesc").textContent = T.emptyDesc;
  $("transcript").dataset.placeholder = T.placeholder;
  $("holdKey").textContent = pretty(st?.settings?.holdKey) || T.off; $("toggleKey").textContent = pretty(st?.settings?.toggleKey) || T.off;
  $("holdBtn").classList.toggle("off", !st?.settings?.holdKey); $("toggleBtn").classList.toggle("off", !st?.settings?.toggleKey);
  $("audioPlay").setAttribute("aria-label", $("player").paused ? T.play : T.pausePlay);
  paintStageTitle(); paintHero(); paintMeta(); paintDrop(); paintRail(); paintVoiceTools(); paintFollow();
  paintPlayerTexts();
  if (pill) setPill(pill.kind, pill.text);
  wzTexts();
  if (viewName === "settings") renderSettings();
  if (viewName === "models") renderModels();
  paintMax();
}
function applyTheme() {
  const pref = st?.settings.theme || "system";
  const dark = pref === "dark" || (pref === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.documentElement.dataset.contrast = st?.settings.highContrast ? "high" : "normal";
  document.documentElement.style.zoom = String((st?.settings.uiScale || 100) / 100);
  drawWaveOnce();
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);
// the interface font (Settings → Appearance): Vazirmatn unless another one was chosen
// The fonts follow the language: the interface font is chosen per interface language (Persian: Vazirmatn;
// English: Inter; Russian: the system font, which has the Cyrillic letters), and each paragraph of the
// transcript uses the font of its own language (CSS `:lang()` on `.para`).
function defaultFont(ui) { return ui === "fa" ? "vazirmatn" : ui === "en" ? "inter" : "system"; }
function applyFont() {
  const f = st?.settings.font || "";
  document.documentElement.dataset.font = f && f !== "auto" ? f : defaultFont(getUI());
}

// ---- the studio: the deck, the orb, the wave, the transcript card ----
function paintHero() {
  const deck = $("heroDeck");
  deck.classList.toggle("is-rec", recording); deck.classList.toggle("is-starting", starting && !recording); deck.classList.toggle("has-text", showsText());
  $("orbIconMic").style.display = recording ? "none" : ""; $("orbIconStop").style.display = recording ? "" : "none";
  const k = recording ? "heroRec" : starting ? "heroStarting" : "heroIdle";
  $("heroTitle").textContent = T[`${k}1`]; $("heroSub").textContent = T[`${k}2`];
  $("recordBtn").setAttribute("aria-label", recording ? T.stop : starting ? T.cancelStart : T.record);
}
function paintMeta() {
  const n = transcript.wordCount();
  const tail = lastMeta.lang || lastMeta.dur ? ` · ${[lastMeta.lang ? langName(lastMeta.lang) : "", lastMeta.dur ? t("sec", { t: fmt(lastMeta.dur.toFixed(1)) }) : ""].filter(Boolean).join(" · ")}` : "";
  // while a recording runs there is nothing to play yet: the line only counts the words heard so far
  $("tMeta").textContent = !n ? T.metaReady : (recording || starting) ? wordsLabel(n) : t("metaWords", { n: wordsLabel(n) }) + tail;
}
/** the Studio's counter: shown only when there is something to count (a bubble reading 0 on the folded rail's icon would be noise); its tooltip says the words */
function updateCount() { const n = transcript.wordCount(), c = $("count"); c.textContent = fmt(n); c.classList.toggle("hidden", !n); c.title = n ? wordsLabel(n) : ""; paintMeta(); }
function updateEmpty() {
  const has = hasText(), shown = showsText();
  $("empty").classList.toggle("hidden", shown);
  $("transcript").classList.toggle("only-live", !shown);
  $("transcriptCard").classList.toggle("has-text", shown);
  for (const id of ["insertBtn", "copyBtn", "saveBtn", "exportBtn", "clearBtn"]) $(id).disabled = !has;
  $("editBtn").disabled = !has && !editing;
  paintHero();
}
async function toggleRec() {
  if (recording || starting) { await invoke("stop_recording"); return; }  // a start that is still preparing is cancelled
  starting = true; paintHero(); waveKick();
  try { await invoke("start_recording", { lang: null, tz: -new Date().getTimezoneOffset() }); }
  catch (e) { starting = false; toast(`${T.errStart}: ${e}`, true); paintHero(); }
}
$("recordBtn").addEventListener("click", toggleRec);
// the shortcut strip shows the real global shortcuts and acts as them: Hold records while pressed, Toggle toggles
$("toggleBtn").addEventListener("click", toggleRec);
let holdOn = false;
$("holdBtn").addEventListener("pointerdown", ev => { if (ev.button !== 0) return; ev.preventDefault(); holdOn = true; $("holdBtn").classList.add("holding"); starting = true; paintHero(); waveKick(); invoke("start_recording", { lang: null, tz: -new Date().getTimezoneOffset(), hold: true }).catch(e => { holdOn = false; starting = false; $("holdBtn").classList.remove("holding"); toast(`${T.errStart}: ${e}`, true); paintHero(); }); });
const holdEnd = () => { if (!holdOn) return; holdOn = false; $("holdBtn").classList.remove("holding"); if (recording || starting) invoke("stop_recording").catch(() => {}); };
$("holdBtn").addEventListener("pointerup", holdEnd); $("holdBtn").addEventListener("pointerleave", holdEnd); $("holdBtn").addEventListener("pointercancel", holdEnd);

// the wave follows the loudness the backend reports; it animates only while a recording is being prepared or runs
let levelRaw = 0, levelSmooth = 0, waveRaf = 0, wavePhase = 0, waveLast = 0;
function drawWave(now) {
  waveRaf = 0;
  const c = $("wave"), g = c.getContext("2d"), W = c.width, H = c.height, mid = H / 2;
  const active = recording || starting;
  wavePhase += active ? 0.11 : 0.025;
  const target = active ? Math.min(1, levelRaw * 6) : 0;
  levelSmooth += (target - levelSmooth) * (target > levelSmooth ? 0.5 : 0.1);
  g.clearRect(0, 0, W, H);
  const dark = document.documentElement.dataset.theme === "dark";
  const colors = recording ? ["#ff5d8f", "#8b73ff", "#2ccbef"] : starting ? ["#f2b46a", "#8b73ff", "#2ccbef"]
    : dark ? ["rgba(169,150,244,0.45)", "rgba(128,192,248,0.32)"] : ["rgba(158,139,242,0.45)", "rgba(128,192,248,0.38)"];
  const amp = active ? 4 + levelSmooth * H * 0.34 : 2.2;
  colors.forEach((col, idx) => {
    g.beginPath(); g.strokeStyle = col; g.lineWidth = idx === 0 ? 2.6 : 1.8; g.lineCap = "round";
    for (let x = 0; x <= W; x += 4) {
      const env = Math.sin((x / W) * Math.PI);
      const y = mid + Math.sin(x * (0.02 + idx * 0.008) + wavePhase * (1.2 + idx * 0.45)) * amp * env * (1 - idx * 0.18);
      if (x === 0) g.moveTo(x, y); else g.lineTo(x, y);
    }
    g.stroke();
  });
  if (active || levelSmooth > 0.02) waveRaf = requestAnimationFrame(drawWave); else waveLast = 0;
}
function waveKick() { if (!waveRaf) waveRaf = requestAnimationFrame(drawWave); }
function drawWaveOnce() { levelSmooth = 0; drawWave(performance.now()); }
function drawLevel(level) { levelRaw = Math.min(1, (level || 0)); waveKick(); }

// the audio strip: shown while a word's moment is played; the bar and the time follow the player
let audioRaf = 0;
function paintAudioBtn() {
  const playing = !$("player").paused;
  $("audioPlay").innerHTML = playing ? '<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16" rx="1.2"/><rect x="14" y="4" width="4" height="16" rx="1.2"/></svg>'
    : '<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><polygon points="5 3 19 12 5 21 5 3"/></svg>';
  $("audioPlay").setAttribute("aria-label", playing ? T.pausePlay : T.play);
}
function audioTick() {
  const a = $("player"), d = a.duration || 0;
  $("audioFill").style.width = `${d ? Math.min(100, a.currentTime / d * 100) : 0}%`;
  $("audioTime").textContent = fmtTime(a.currentTime);
  const w = player.now?.textContent || player.word?.text;  // the word being heard (its element), else the one that was clicked
  $("audioWordLbl").textContent = w && w.trim() ? w : "—";
  if (!a.paused) audioRaf = requestAnimationFrame(audioTick);
}
function onPlayState(state, pi, word) {
  cancelAnimationFrame(audioRaf);
  $("audioStrip").classList.toggle("show", state !== "idle" && pi >= 0);
  if (state === "playing") { $("audioWordLbl").textContent = word?.text || "—"; audioRaf = requestAnimationFrame(audioTick); }
  paintAudioBtn();
}
$("audioPlay").addEventListener("click", () => { const a = $("player"); if (a.paused) a.play().catch(() => {}); else a.pause(); });
$("player").addEventListener("play", paintAudioBtn); $("player").addEventListener("pause", paintAudioBtn); $("player").addEventListener("ended", paintAudioBtn);

// ---- the spoken language (the stage header): the installed languages, then "download a language"; the
//      selected language's model is offered, never downloaded on its own ----
const installedLangs = () => st.langs.filter(l => { const p = packOf(l.code); return p && p.stored && p.ok !== false; });
const langLabel = code => code === "auto" || !code ? T.langAuto : langName(code);
function renderLangs() {
  $("langBtn").textContent = langLabel(st.settings.lang);
  const fixed = st.settings.lang !== "auto";
  const pack = fixed ? packOf(st.settings.lang) : null;
  if (pack && !pack.stored) showNotice(t("noticeInstall", { lang: langName(st.settings.lang) }), T.download, () => downloadPack(pack.file), true);
  else if (!st.packs.some(p => p.stored) && !dl.size) showNotice(T.noticeNone, T.models, () => showView("models"), true);
  else if (!noticeAction?.isUpdate) hideNotice();
  if ($("langPop").classList.contains("open")) { renderLangList(); placePop($("langPop"), $("langBtn")); }
}
function renderLangList() {
  const q = $("langSearch").value.trim().toLowerCase();
  const items = [{ code: "auto" }, ...installedLangs()].filter(l => !q || langLabel(l.code).toLowerCase().includes(q));
  $("langList").innerHTML = items.map(l => `<button class="pop-item${l.code === st.settings.lang ? " sel" : ""}" type="button" role="option" data-lang="${esc(l.code)}" aria-selected="${l.code === st.settings.lang}"><span>${esc(langLabel(l.code))}</span>${l.code !== "auto" ? `<span class="pop-ext" dir="ltr">${esc(packOf(l.code).file)}</span>` : ""}</button>`).join("") +
    (q ? "" : `<button class="pop-item dl" type="button" role="option" data-lang="__dl"><span>${esc(T.dlLang)}</span></button>`);
}
$("langPop")._home = $("langWrap"); $("langPop")._trigger = $("langBtn");
function toggleLangPop(open) {
  const o = open ?? !$("langPop").classList.contains("open");
  if (!o) { closeLists(); return; }
  // the list is filled before it is placed: its height decides whether it opens downwards or upwards
  openPop($("langPop"), $("langBtn"), () => { $("langSearch").value = ""; renderLangList(); });
  $("langSearch").focus();
}
$("langBtn").addEventListener("click", ev => { ev.stopPropagation(); toggleLangPop(); });
$("langSearch").addEventListener("input", () => { renderLangList(); if ($("langPop").classList.contains("open")) placePop($("langPop"), $("langBtn")); });
$("langSearch").addEventListener("keydown", ev => {
  const items = [...$("langList").querySelectorAll(".pop-item")];
  const at = items.findIndex(x => x.classList.contains("active"));
  if (ev.key === "ArrowDown" || ev.key === "ArrowUp") { ev.preventDefault(); const k = ev.key === "ArrowDown" ? Math.min(items.length - 1, at + 1) : Math.max(0, at - 1); items.forEach(x => x.classList.remove("active")); items[k]?.classList.add("active"); items[k]?.scrollIntoView({ block: "nearest" }); }
  else if (ev.key === "Enter") { ev.preventDefault(); (items[at >= 0 ? at : 0])?.click(); }
  else if (ev.key === "Escape") toggleLangPop(false);
});
$("langList").addEventListener("click", async ev => {
  const it = ev.target.closest("[data-lang]"); if (!it) return;
  toggleLangPop(false);
  if (it.dataset.lang === "__dl") { showView("models"); return; }
  st.settings = await invoke("set_settings", { patch: { lang: it.dataset.lang } });
  renderLangs();
});
// a click elsewhere closes the open lists; a click inside an open one (its search box, its padding) keeps it
const inOpenPop = target => !!target?.closest?.(".popover.open");
document.addEventListener("click", ev => {
  if (!inOpenPop(ev.target) && !ev.target.closest?.("#langWrap")) toggleLangPop(false);
  if (!inOpenPop(ev.target) && !ev.target.closest?.(".psel")) closeLists();
});
// so does a scroll of what is behind a list, once that moves its trigger (a list is placed against the
// trigger's place in the window; a scroll elsewhere, or an engine's own when the list opens, leaves it), a
// resize of the window, or Escape — which closes the list only (the wizard behind it stays open)
window.addEventListener("scroll", ev => {
  if (inOpenPop(ev.target)) return;
  for (const pop of document.querySelectorAll(".popover.open")) {
    const tr = pop._trigger, r = tr?.getBoundingClientRect();
    if (!tr?.isConnected || !r || !pop._at || Math.abs(r.left - pop._at.x) > 0.5 || Math.abs(r.top - pop._at.y) > 0.5) closePop(pop);
  }
}, true);
window.addEventListener("resize", closeLists);
document.addEventListener("keydown", ev => { if (ev.key !== "Escape" || !document.querySelector(".popover.open")) return; ev.stopPropagation(); closeLists(); }, true);

// ---- backend messages ----
function paraFor(id, lang) {
  if (recId !== id) { transcript.newParagraph({ lang, modelFile: null, audio: null, durSec: 0 }); recId = id; }
  const p = transcript.live; if (lang && p.lang !== lang) p.lang = lang;
  return p;
}
async function attachAudio(pi, path, dur) {
  if (!path) return;
  try {
    const bytes = await invoke("read_wav", { path });
    const p = transcript.paras[pi]; if (!p) return;
    if (p.audio?.src) URL.revokeObjectURL(p.audio.src);
    p.audio = { src: URL.createObjectURL(new Blob([new Uint8Array(bytes)], { type: "audio/wav" })), dur };
    p.durSec = dur;
    view.rebuild();
  } catch (e) { toast(String(e), true); }
}
function onMsg(m) {
  switch (m.kind) {
    case "recording-state":
      if (m.recording && !recording) beep(true); else if (!m.recording && recording) beep(false);
      recording = !!m.recording; if (!m.recording) starting = false;
      paintHero(); waveKick(); break;
    case "loading": setPill("busy", () => T.loading); break;
    case "recording": if (!recording) { recording = true; starting = false; paintHero(); waveKick(); } setPill("live", () => T.recording); break;
    case "detected": setPill("live", () => t("detected", { lang: langName(m.lang), p: fmt(Math.round(m.p * 100)) })); break;
    case "switching": setPill("live", () => t("switching", { lang: langName(m.lang) })); break;
    case "unmodelled": setPill("err", () => t("unmodelled", { lang: langName(m.lang), p: fmt(Math.round(m.p * 100)), other: langName(m.other) })); break;
    case "noinstall": setPill("err", () => t("noinstall", { lang: langName(m.lang), other: langName(m.other) })); break;
    case "finalizing": setPill("busy", () => T.finalizing); break;
    case "mic-level": obMicLevel(m.level); break;
    case "events":
      paraFor(m.id, m.lang);
      transcript.apply(m.events || [], { reset: !!m.reset });
      view.sync(); updateCount(); updateEmpty(); followText();
      break;
    case "level": drawLevel(m.level); break;
    case "progress": onProgress(m); break;
    case "download-state": onDownloadState(m); break;
    case "stopped": {
      const pi = transcript.paras.length - 1;
      if (m.path && pi >= 0) attachAudio(pi, m.path, m.dur);
      const n = transcript.wordCount();
      setPill("", m.text ? () => t("done", { w: wordsLabel(n), t: fmt(m.dur.toFixed(1)) }) : () => T.idle);
      if (!m.text && m.dur > 0) toast(T.nothingHeard);  // the Flow Bar says it too; the window's user sees it here
      lastMeta = { lang: m.lang || "", dur: m.dur || 0 }; paintMeta();
      if (m.path) refreshVoices();  // a recording was kept: it joins the Voices view
      break;
    }
    case "file-done": {
      fileBusy = false; paintDrop(); subBusy = false; paintSubStatus();
      if (subRequest && subRequest.path === m.path) {
        const alsoText = subRequest.alsoText; subRequest = null; makeSubs(m);
        if (!alsoText) break;
      }
      transcript.newParagraph({ lang: m.lang, modelFile: null, audio: null, durSec: m.dur });
      transcript.apply([{ type: "commit", words: m.words }], {});
      view.rebuild(); updateCount(); updateEmpty();
      attachAudio(transcript.paras.length - 1, m.path, m.dur);
      setPill("", () => t("done", { w: wordsLabel(m.words.length), t: fmt(m.dur.toFixed(1)) }));
      lastMeta = { lang: m.lang || "", dur: m.dur || 0 }; paintMeta();
      showView("studio"); followText();
      break;
    }
    case "locked": paintLock(!!m.recording); break;
    case "update": onUpdate(m); break;
    case "insert-fallback": toast(t("insertFallback", { used: ({ paste: T.paste, type: T.type, chars: T.insertChars, live: T.insertLive })[m.text] || m.text, chosen: ({ paste: T.paste, type: T.type, chars: T.insertChars, live: T.insertLive })[m.other] || m.other })); break;
    case "need-model": onNeedModel(m); break;
    case "models": scheduleRefresh(); break;
    case "error": toast(String(m.text), true); setPill("err", String(m.text)); if (starting) { starting = false; paintHero(); } if (fileBusy) { fileBusy = false; paintDrop(); } if (subBusy) { subBusy = false; paintSubStatus(); } break;
  }
}

// ---- downloads: progress, speed, remaining time; pause / resume / cancel / retry ----
function transferFor(file) {
  if (!dl.has(file)) dl.set(file, { state: "queued", current: "", bytes: 0, total: 0, error: "", samples: [] });
  return dl.get(file);
}
function onProgress(m) {
  const pct = m.total ? Math.min(100, Math.round(100 * m.bytes / m.total)) : null;
  if (m.file === "final" || m.file === "file") { setPill("busy", () => `${m.file === "final" ? T.finalizing : T.fileBusy} ${pct ?? ""}%`); return; }
  if (m.file === "decode") { if (subBusy) { $("subStatus").textContent = `${T.subDecoding} ${pct ?? ""}%`; } else { setPill("busy", () => `${T.importing} ${pct ?? ""}%`); } return; }
  // the transfer is keyed by the pack file; the message names the file being fetched (an auxiliary file or the pack)
  let key = m.file;
  if (!dl.has(key)) {
    const running = [...dl.entries()].find(([, d]) => d.state === "downloading");
    key = running ? running[0] : m.file;
  }
  const d = transferFor(key);
  d.current = m.file; d.bytes = m.bytes; d.total = m.total;
  const now = performance.now();
  d.samples = d.samples.filter(x => now - x.t < 4000 && x.file === m.file);
  d.samples.push({ t: now, bytes: m.bytes, file: m.file });
  // the progress is painted a few times a second at most, and only the parts that change: rebuilding the
  // whole grid for every chunk replaced the Pause and Cancel buttons under the pointer, so a click was lost
  dlPaintFile = key;
  if (now - dlPaintAt > 200) { dlPaintAt = now; paintProgress(key); }
}
let dlPaintAt = 0, dlPaintFile = "";
function paintProgress(key) {
  const d = dl.get(key);
  if (!d) return;
  const pct = d.total ? Math.min(100, Math.round(100 * d.bytes / d.total)) : null;
  $("dlbar").classList.add("show");
  $("dlText").textContent = `${d.current && d.current !== key ? `${d.current} · ` : ""}${t("progress", { mb: mb(d.bytes), total: mb(d.total) })}`;
  $("dlPct").textContent = pct == null ? "" : `${fmt(pct)}%`; $("dlFill").style.width = `${pct ?? 5}%`;
  const card = $("modelGrid").querySelector(`[data-pack="${CSS.escape(key)}"]`);
  if (!card) { renderModels(); return; }
  const track = card.querySelector(".m-track"), prog = card.querySelector(".mprog"), badgeEl = card.querySelector(".m-head .m-badge");
  if (track) {
    const k = d.total ? Math.min(100, 100 * d.bytes / d.total) : 4;
    track.setAttribute("aria-valuenow", String(Math.round(k)));
    const fill = track.querySelector(".m-fill"); if (fill) fill.style.width = `${k}%`;
  }
  if (prog) prog.textContent = progressText(d);
  if (badgeEl && (d.state === "downloading" || d.state === "pausing")) badgeEl.textContent = `${T.downloading}${pct ? " " + fmt(pct) + "%" : ""}`;
}
function onDownloadState(m) {
  const d = transferFor(m.file);
  if ((d.state === "pausing" || d.state === "cancelling") && (m.state === "downloading" || m.state === "verifying")) return;  // still stopping
  d.state = m.state; d.error = m.text || "";
  if (m.state === "queued" || m.state === "downloading") { d.samples = []; if (m.state === "downloading") d.current = ""; }
  if (m.state === "done" || m.state === "cancelled") { dl.delete(m.file); $("dlbar").classList.remove("show"); }
  if (m.state === "failed") toast(`${m.file}: ${d.error}`, true);
  renderModels(); renderLangs(); scheduleRefresh();
}
function speedOf(d) {
  const s = d.samples;
  if (s.length < 2) return 0;
  const dt = (s[s.length - 1].t - s[0].t) / 1000;
  return dt > 0.15 ? Math.max(0, (s[s.length - 1].bytes - s[0].bytes) / dt) : 0;
}
const fmtSpeed = bps => (bps >= 1e6 ? `${(bps / 1e6).toFixed(1)} MB/s` : `${Math.round(bps / 1e3)} KB/s`).replace(/^[\d.]+/, m => fmt(m));
function fmtEta(sec) {
  if (!isFinite(sec) || sec < 0) return "";
  if (sec < 60) return t("eta", { t: `${fmt(Math.round(sec))} ${T.unitSecShort}` });
  return t("etaMin", { n: fmt(Math.round(sec / 60)) });
}
function progressText(d) {
  const pct = d.total ? Math.min(d.state === "downloading" ? 99 : 100, Math.round(100 * d.bytes / d.total)) : null;
  const speed = speedOf(d);
  const eta = speed > 0 && d.total > d.bytes ? ` · ${fmtEta((d.total - d.bytes) / speed)}` : "";
  const running = d.state === "downloading" || d.state === "queued";
  const spd = running && speed > 0 ? ` · ${fmtSpeed(speed)}` : "";
  return `${pct == null ? "" : fmt(pct) + "% · "}${t("progress", { mb: mb(d.bytes), total: mb(d.total) })}${spd}${eta}`;
}
function onNeedModel(m) {
  const pack = st?.packs.find(p => p.file === m.file);
  const target = pack ? pack.file : st?.packs.find(p => !p.stored)?.file;
  highlight = target || null;
  if (starting) { starting = false; paintHero(); }
  showView("models");
  if (highlight) $("modelGrid").querySelector(`[data-pack="${CSS.escape(highlight)}"]`)?.scrollIntoView({ block: "center" });
  toast(t("needModel", { file: pack ? packName(pack) : m.file }), true);
}
let refreshTimer = null;
function scheduleRefresh() {
  clearTimeout(refreshTimer); refreshTimer = setTimeout(() => refreshState(), 250);
}
async function refreshState() {
  st = await invoke("get_state");
  if (!st.mics) { try { st.mics = await invoke("mic_devices"); } catch { st.mics = []; } }  // the input devices for Settings → Microphone
  for (const d of st.downloads) {  // finished transfers are not shown any more
    if (d.state === "done" || d.state === "cancelled") { dl.delete(d.file); continue; }
    const x = transferFor(d.file); Object.assign(x, { state: d.state, current: d.current, error: d.error }); if (d.state !== "downloading") x.bytes = d.bytes, x.total = d.total;
  }
  for (const key of [...dl.keys()]) if (!st.downloads.some(d => d.file === key) && !["done", "cancelled"].includes(dl.get(key).state)) dl.delete(key);
  applyTexts(); renderLangs(); applyTheme(); applyFont();  // the texts first: the lists are built from them
  renderModels();
}
async function downloadPack(file) {
  try { await invoke("download_model", { file }); transferFor(file).state = "queued"; if (viewName === "models") renderModels(); }
  catch (e) { toast(String(e), true); }
}
function packName(p) { return getUI() === "fa" ? p.fa : p.en; }
async function removePack(file) {
  try { await invoke("delete_model", { file }); await refreshState(); } catch (e) { toast(String(e), true); }
}

// ---- the models view: what is stored, the language packs with their real state, the auxiliary files ----
function renderModels() {
  if (!st) return;
  if (gridHold) { gridDirty = true; return; }
  const total = st.aux.reduce((a, f) => a + f.bytes, 0) + st.packs.reduce((a, p) => a + p.bytes, 0);
  $("storageUsed").textContent = `${mb(total)} MB`;
  $("storageFill").style.width = `${Math.min(100, 100 * total / 2e9)}%`;
  $("storagePath").textContent = st.modelsDir; $("storagePath").title = st.modelsDir;
  const badge = (tone, text) => `<span class="m-badge ${tone}">${esc(text)}</span>`;
  const btn = (label, attrs, primary) => `<button class="t-btn${primary ? " mint" : ""}" ${Object.entries(attrs).map(([k, v]) => `data-${k}="${esc(v)}"`).join(" ")}>${esc(label)}</button>`;
  const bar = d => { const k = d.total ? Math.min(100, 100 * d.bytes / d.total) : 4; return `<div class="m-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(k)}"><div class="m-fill" style="width:${k}%"></div></div>`; };
  const card = (title, sub, inner, problem) => `<div class="m-card${problem ? " problem" : ""}${highlight && inner.data === highlight ? " highlight" : ""}" ${inner.data ? `data-pack="${esc(inner.data)}"` : ""}>
    <div class="m-head"><b title="${esc(title)}">${esc(title)}</b>${inner.badge}</div>
    <small class="m-sub">${esc(sub)}</small>${inner.file ? `<div class="m-file" dir="ltr">${esc(inner.file)}</div>` : ""}
    ${inner.body ? `<div class="m-actions">${inner.body}</div>` : ""}${problem ? `<div class="problem-text">${esc(problem)}</div>` : ""}</div>`;
  $("modelGrid").innerHTML = st.packs.map(p => {
    const d = dl.get(p.file);
    const name = packName(p), size = `${p.mb} MB`;
    const pct = d && d.total ? `${fmt(Math.min(d.state === "downloading" ? 99 : 100, Math.round(100 * d.bytes / d.total)))}%` : "";
    let badgeEl, body = "";
    if (d && (d.state === "downloading" || d.state === "verifying" || d.state === "pausing" || d.state === "cancelling")) {
      // "pausing" and "cancelling" are shown at once, before the download thread has stopped
      badgeEl = badge("dl", d.state === "verifying" ? T.verifying : `${T.downloading}${pct ? " " + pct : ""}`);
      const waiting = d.state === "pausing" || d.state === "cancelling";
      body = bar(d) + `<div class="mprog">${esc(waiting ? (d.state === "pausing" ? T.pausing : T.cancelling) : progressText(d))}</div>`;
      if (!waiting) body += (d.state === "downloading" ? btn(T.pause, { pause: p.file }) : "") + btn(T.cancel, { cancel: p.file });
    } else if (d && d.state === "paused") {
      badgeEl = badge("warn", `${T.paused}${pct ? " · " + pct : ""}`);
      body = bar(d) + `<div class="mprog">${esc(progressText(d))}</div>` + btn(T.resume, { resume: p.file }, true) + btn(T.cancel, { cancel: p.file });
    } else if (d && d.state === "failed") {
      badgeEl = badge("failed", T.failed);
      body = `<div class="problem-text" style="flex-basis:100%">${esc(d.error)}</div>` + btn(T.retry, { retry: p.file }, true) + btn(T.cancel, { cancel: p.file });
    } else if (d) {
      badgeEl = badge("muted", T.queued);
      body = btn(T.cancel, { cancel: p.file });
    } else if (p.stored && p.ok === false) {
      badgeEl = badge("failed", T.corrupted);
      body = btn(T.dlAgain, { dl: p.file }, true) + btn(T.remove, { rm: p.file });
    } else if (p.stored) {
      badgeEl = badge(p.ok === null ? "muted" : "ok", p.ok === null ? T.checking : T.verify);
      body = btn(T.remove, { rm: p.file });
    } else {
      badgeEl = badge("dl", T.available);
      body = btn(T.download, { dl: p.file }, true);
    }
    return card(name, `${langsLabel(new Set(p.langs.map(l => String(l).split("-")[0])).size)} · ${size}`, { data: p.file, file: p.file, badge: badgeEl, body }, d?.state === "failed" ? null : p.problem);
  }).join("");
  $("auxGrid").innerHTML = st.aux.map(f => card(f.name, `${f.mb} MB`, {
    badge: f.stored ? badge(f.ok === null ? "muted" : f.ok ? (f.pinned ? "ok" : "muted") : "failed", f.ok === null ? T.checking : f.ok ? (f.pinned ? T.verify : T.unverified) : T.corrupted) : badge("muted", T.available),
    body: "",
  }, f.ok === false ? f.problem : null)).join("");
}
// The grid's buttons work through one delegated listener, so a rebuilt grid keeps working; while the
// pointer is pressed on the grid nothing rebuilds it (a rebuild between the press and the release
// swallowed the click).
let gridHold = false, gridDirty = false;
function holdGrid(on) {
  gridHold = on;
  if (!on && gridDirty) { gridDirty = false; renderModels(); }
}
$("modelGrid").addEventListener("pointerdown", () => holdGrid(true));
window.addEventListener("pointerup", () => holdGrid(false));
window.addEventListener("pointercancel", () => holdGrid(false));
$("modelGrid").addEventListener("click", async e => {
  const b = e.target.closest("button[data-dl],button[data-rm],button[data-pause],button[data-cancel],button[data-resume],button[data-retry]");
  if (!b || b.disabled) return;
  const file = b.dataset.dl || b.dataset.rm || b.dataset.pause || b.dataset.cancel || b.dataset.resume || b.dataset.retry;
  const d = dl.get(file);
  if (b.dataset.pause) {
    transferFor(file).state = "pausing"; renderModels();  // seen at once; the download thread confirms with "paused"
    try { await invoke("pause_download", { file }); } catch (err) { toast(String(err), true); }
  } else if (b.dataset.cancel) {
    if (d && d.state !== "paused" && d.state !== "failed" && d.state !== "queued") { transferFor(file).state = "cancelling"; renderModels(); }
    try { await invoke("cancel_download", { file }); } catch (err) { toast(String(err), true); }
  } else if (b.dataset.resume || b.dataset.retry) {
    downloadPack(file);
  } else if (b.dataset.dl) {
    // "download again" of a damaged file: the stored file is removed first, then the download starts
    if (st.packs.find(p => p.file === file)?.ok === false) await removePack(file);
    downloadPack(file);
  } else if (b.dataset.rm) {
    const p = st.packs.find(x => x.file === file);
    if (p && !(await askConfirm(t("confirmRemove", { name: packName(p) })))) return;
    await removePack(file);
  }
});

// ---- the file view: a WAV file chosen in a dialog or dropped on the zone ----
function paintDrop() {
  $("dropzone").classList.toggle("busy", fileBusy);
  $("dropStatus").textContent = fileBusy ? T.fileBusy : "";
}
const MEDIA_EXT = ["wav", "mp3", "m4a", "aac", "ogg", "opus", "oga", "flac", "wma", "aiff", "ape", "mp4", "m4v", "mov", "mkv", "webm", "avi", "flv", "ts", "wmv", "mpg", "mpeg", "3gp"];
const VIDEO_EXT = ["mp4", "m4v", "mov", "mkv", "webm", "avi", "flv", "ts", "wmv", "mpg", "mpeg", "3gp"];
const MEDIA_RE = new RegExp(`\\.(${MEDIA_EXT.join("|")})$`, "i");
const VIDEO_RE = new RegExp(`\\.(${VIDEO_EXT.join("|")})$`, "i");
const mediaKind = p => VIDEO_RE.test(p) ? "video" : MEDIA_RE.test(p) ? "audio" : "other";
async function transcribeFile(path, opts = {}) {
  if (fileBusy) return;
  if (mediaKind(path) === "other") { toast(T.notMedia, true); return; }
  fileBusy = true; paintDrop(); setPill("busy", () => T.fileBusy);
  try { await invoke("transcribe_file", { path, keep: opts.keep ?? null }); }
  catch (e) { fileBusy = false; paintDrop(); toast(String(e), true); }
}
$("dropzone").addEventListener("click", async () => {
  if (fileBusy) return;
  try {
    const path = await dialog.open({ multiple: false, filters: [{ name: T.fileAllExt, extensions: MEDIA_EXT }] });
    if (path) await onDropped([path]);
  } catch (e) { toast(String(e), true); }
});
// ---- files dropped anywhere on the window (or chosen in a dialog): every audio and video file is accepted
//      and the user says what should happen to it — one choice or several ----
let dropDone = null;
function askDrop(files) {
  return new Promise(resolve => {
    const dlg = $("dropDlg");
    $("dropQTitle").textContent = T.dropQTitle; $("dropQSub").textContent = T.dropQSub;
    $("dropFiles").innerHTML = files.map(f => `<li title="${esc(f.path)}">${esc(baseName(f.path))}</li>`).join("");
    const hasVideo = files.some(f => f.kind === "video");
    const acts = [["text", T.actText], ["voices", T.actVoices], ["subs", T.actSubs]].filter(([k]) => k !== "subs" || hasVideo);
    $("dropActs").innerHTML = acts.map(([k, l], i) => `<label class="drop-act"><input type="checkbox" value="${k}" ${i === 0 ? "checked" : ""}><span>${esc(l)}</span></label>`).join("");
    $("dropOk").textContent = T.dropDo; $("dropCancel").textContent = T.cancel;
    dlg.classList.add("open"); dlg.setAttribute("aria-hidden", "false");
    const close = ok => {
      dlg.classList.remove("open"); dlg.setAttribute("aria-hidden", "true");
      const chosen = ok ? [...$("dropActs").querySelectorAll("input:checked")].map(i => i.value) : [];
      if (ok && !chosen.length) { toast(T.dropNone, true); dlg.classList.add("open"); dlg.setAttribute("aria-hidden", "false"); return; }
      dropDone = null; resolve(chosen);
    };
    dropDone = close;
    $("dropCancel").focus();
  });
}
$("dropOk").addEventListener("click", () => dropDone?.(true));
$("dropCancel").addEventListener("click", () => dropDone?.(false));
$("dropDlg").addEventListener("click", ev => { if (ev.target === $("dropDlg")) dropDone?.(false); });
$("dropDlg").addEventListener("keydown", ev => { if (ev.key === "Escape") dropDone?.(false); });
/** The dropped files, with the actions the user chose, one file at a time. */
async function onDropped(paths) {
  const files = paths.map(p => ({ path: p, kind: mediaKind(p) })).filter(f => f.kind !== "other");
  if (!files.length) { toast(T.notMedia, true); return; }
  const acts = await askDrop(files);
  for (const f of files) {
    if (acts.includes("subs") && f.kind === "video") {
      subRequest = { path: f.path, alsoText: acts.includes("text") };
      await openSubsVideo(f.path);
      await transcribeFile(f.path, { keep: false });
    } else if (acts.includes("text")) {
      await transcribeFile(f.path);
    }
    if (acts.includes("voices")) {
      toast(T.importing);
      try { await invoke("import_file", { path: f.path }); toast(T.imported, false, () => showView("voices"), T.showTexts); await refreshVoices(); } catch (e) { toast(String(e), true); }
    }
  }
}
window.talkyDrop = onDropped;  // the same road for the tests
$("dropzone").addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); $("dropzone").click(); } });

// ---- the Subtitles view: a video's speech becomes cues (shown on the video as it plays) and an SRT file.
//      The player is the app's own: controls over the video (play, seek with the buffered part, time, volume,
//      speed, mini player, fullscreen asked on the wrapper so the subtitles come along), the same video in a
//      mini player on the other views, and a menu on every cue (edit, delete, merge, play from here) ----
let subCues = [], subRequest = null, subBusy = false, subPath = "", subStem = "", subLang = null;
let subRate = 1, subPrevView = "studio", subMiniOff = false;  // the mini player follows the video to the other views until it is closed
let subEdit = -1;   // the cue being edited inline (-1: none)
let subMenu = -1;   // the cue the menu is open on (-1: closed); the focus goes back to where it was when it closes
let subMenuBack = null;
let subCtlTimer = 0, subCtlHover = false;   // the controls hide after a pause of the pointer while the video plays
const SUB_CTL_HIDE_MS = 2500, SUB_SEEK_STEP = 5, SUB_VOLUME_STEP = 0.05;
const fileSrc = p => window.__TAURI__.core.convertFileSrc?.(p) || p;
function srtTime(sec) {
  const ms = Math.max(0, Math.round(sec * 1000)), h = Math.floor(ms / 3600000), m = Math.floor(ms / 60000) % 60, s = Math.floor(ms / 1000) % 60, r = ms % 1000, p = (n, w = 2) => String(n).padStart(w, "0");
  return `${p(h)}:${p(m)}:${p(s)},${p(r, 3)}`;
}
/** "00:01:05,500", "1:05.5", "65" or "۰:۰۵" → seconds; NaN when it is not a time */
function parseCueTime(s) {
  s = String(s ?? "").trim().replace(/[۰-۹]/g, d => "۰۱۲۳۴۵۶۷۸۹".indexOf(d)).replace(/[٠-٩]/g, d => "٠١٢٣٤٥٦٧٨٩".indexOf(d)).replace(/[،٫]/g, ",");
  let m = /^(?:(\d{1,3}):)?(\d{1,2}):(\d{1,2}(?:[.,]\d{1,3})?)$/.exec(s), sec;
  if (m) sec = (+m[1] || 0) * 3600 + +m[2] * 60 + parseFloat(m[3].replace(",", "."));
  else if ((m = /^(\d{1,4})(?:[.,](\d{1,3}))?$/.exec(s))) sec = +m[1] + (m[2] ? +m[2] / 10 ** m[2].length : 0);
  else return NaN;
  return Math.round(sec * 1000) / 1000;
}
/** Groups timed words into cues of at most `maxChars` characters and `maxSecs` seconds (a pause starts a new cue). */
/** The words as subtitle lines. A sentence that ended with its full stop ends a line; inside a sentence
 *  the line grows up to the limits (characters, seconds, a pause of 1.2 s), and the last piece of such a
 *  sentence never keeps fewer than three words (it joins the piece before it); a short sentence of one or
 *  two words shares the line with the next one when that stays within the limits; a line-break mark ends
 *  a line. Text without any full stop keeps the plain limits. */
function buildCues(words, maxChars = 42, maxSecs = 6) {
  const cue = g => {
    let text = "";
    for (const w of g) text += (text && !w.join ? " " : "") + (w.text || "");
    return { start: +g[0].start || 0, end: Math.max(...g.map(w => +w.end || 0)), text, n: g.length };
  };
  const joinable = (c, w) => {
    const start = +w.start || 0, end = +w.end || 0;
    return c.text.length + 1 + (w.text || "").length <= maxChars && end - c.start <= maxSecs && start - c.end <= 1.2;
  };
  const add = (c, w) => { c.text += (w.join ? "" : " ") + (w.text || ""); c.end = Math.max(c.end, +w.end || 0); c.n++; };
  // the pieces of one sentence under the limits (`complete`: the sentence ended with its full stop)
  const pack = (g, complete) => {
    const pieces = []; let cur = null;
    for (const w of g) {
      if (cur && joinable(cur, w)) add(cur, w);
      else { if (cur) pieces.push(cur); cur = { start: +w.start || 0, end: +w.end || 0, text: w.text || "", n: 1 }; }
    }
    if (cur) pieces.push(cur);
    if (complete && pieces.length > 1 && pieces[pieces.length - 1].n < 3) { // an orphan of one or two words joins the piece before
      const last = pieces.pop();
      add(pieces[pieces.length - 1], { text: last.text, end: last.end });
      pieces[pieces.length - 1].n += last.n - 1;
    }
    return pieces;
  };
  // a sentence of one or two words waits for the next one: they share a line when it stays within the limits
  const cues = []; let group = [], broke = false, pending = null, complete = false;
  const flush = () => {
    if (pending) {
      const both = group.length ? cue([...pending, ...group]) : null;
      if (!broke && both && both.text.length <= maxChars && both.end - both.start <= maxSecs && (+group[0].start || 0) - (+pending[pending.length - 1].end || 0) <= 1.2) group = [...pending, ...group];
      else cues.push(cue(pending));
      pending = null;
    }
    if (group.length) {
      if (!broke && complete && group.length <= 2) pending = group;
      else for (const piece of pack(group, complete)) cues.push(piece);
    }
    if (pending && (broke || !complete)) { cues.push(cue(pending)); pending = null; }
    broke = false; complete = false; group = [];
  };
  for (const w of words || []) {
    const text = w.text || "";
    if (text === "\n" || text === "\n\n") { broke = true; flush(); continue; }
    if (!text.trim()) continue;
    group.push(w);
    if (/[.!?…]$/.test(text.trim()) && !w.join) { complete = true; flush(); }
  }
  flush();
  return cues;
}
const srtOf = cues => cues.map((c, i) => `${i + 1}\n${srtTime(c.start)} --> ${srtTime(c.end)}\n${c.text}\n`).join("\n");
window.talkySubs = { buildCues, srtOf, cues: () => subCues };  // the tests read the cues and the SRT
function paintSubStatus() { $("subStatus").textContent = subBusy ? T.subDecoding : ""; $("subDropzone").classList.toggle("busy", subBusy); }

// ---- the player ----
const subVideoEl = () => $("subVideo"), subWrapEl = () => $("subVideoWrap");
/** the player's clock: m:ss, or h:mm:ss from an hour on (plain digits, like the cue times and the SRT) */
function subClock(sec) {
  if (!(sec >= 0) || !isFinite(sec)) sec = 0;
  sec = Math.floor(sec); const h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60, s = sec % 60, p = n => String(n).padStart(2, "0");
  return h ? `${h}:${p(m)}:${p(s)}` : `${Math.floor(sec / 60)}:${p(s)}`;
}
const fsElement = () => document.fullscreenElement ?? document.webkitFullscreenElement ?? null;
function paintPlayerTexts() {
  for (const [id, k] of [["subSeek", "subSeek"], ["subVolRange", "subVolume"], ["subSpeedBtn", "subSpeed"], ["subSpeedPop", "subSpeed"], ["subMiniBtn", "subMini"], ["subMini", "subMini"], ["subMiniCloseBtn", "subMiniClose"]]) { const el = $(id); if (el) { el.setAttribute("aria-label", T[k]); el.title = T[k]; } }
  $("subMiniBackBtn").textContent = T.subMiniBack;
  for (const [act, k] of [["edit", "edit"], ["delete", "delOne"], ["merge-next", "subMergeNext"], ["merge-prev", "subMergePrev"], ["play", "subPlayHere"]]) { const b = $("subCueMenu").querySelector(`[data-act="${act}"] span`); if (b) b.textContent = T[k]; }
  paintPlayState(); paintMuteState(); paintRateState(); paintFsState(); paintSubs();
}
/** play / pause: the two buttons (the player's and the mini player's) say the same */
function paintPlayState() {
  const on = !subVideoEl().paused && !subVideoEl().ended, k = on ? "pause" : "play";
  subWrapEl().classList.toggle("playing", on); $("subMini").classList.toggle("playing", on);
  for (const id of ["subPlayBtn", "subMiniPlayBtn"]) { $(id).setAttribute("aria-label", T[k]); $(id).title = T[k]; }
  ctlWake();
}
function paintMuteState() {
  const v = subVideoEl(), muted = v.muted || v.volume === 0, k = muted ? "subUnmute" : "subMute";
  $("subMuteBtn").classList.toggle("muted", muted); $("subMuteBtn").setAttribute("aria-label", T[k]); $("subMuteBtn").title = T[k];
  if (+$("subVolRange").value !== v.volume) $("subVolRange").value = String(v.volume);
  $("subVolRange").style.setProperty("--vol", `${Math.round(v.volume * 100)}%`);   // the filled part of the volume bar
}
function paintRateState() {
  const r = subVideoEl().playbackRate || 1;
  $("subSpeedBtn").textContent = `${r}×`;
  $("subSpeedPop").querySelectorAll("[data-speed]").forEach(b => { const on = +b.dataset.speed === r; b.classList.toggle("sel", on); b.setAttribute("aria-selected", String(on)); });
}
function paintFsState() {
  const on = fsElement() === subWrapEl(), k = on ? "subExitFull" : "subFullscreen";
  subWrapEl().classList.toggle("is-fs", on); $("subFullBtn").classList.toggle("on", on);
  $("subFullBtn").setAttribute("aria-pressed", String(on)); $("subFullBtn").setAttribute("aria-label", T[k]); $("subFullBtn").title = T[k];
}
/** the seek bar (played and buffered parts), its handle and the time */
function paintSubProgress() {
  const v = subVideoEl(), d = v.duration, t = v.currentTime || 0, ok = isFinite(d) && d > 0;
  const pct = ok ? Math.min(100, Math.max(0, t / d * 100)) : 0;
  let buf = 0; try { if (ok && v.buffered?.length) buf = Math.min(100, v.buffered.end(v.buffered.length - 1) / d * 100); } catch {}
  $("subSeekFill").style.width = pct + "%"; $("subSeekThumb").style.left = pct + "%"; $("subSeekBuffer").style.width = buf + "%";
  $("subTime").textContent = `${subClock(t)} / ${subClock(ok ? d : 0)}`;
  const s = $("subSeek"); s.setAttribute("aria-valuemax", String(Math.round(ok ? d : 0))); s.setAttribute("aria-valuenow", String(Math.round(t))); s.setAttribute("aria-valuetext", $("subTime").textContent);
}
function paintOverlay(force = false) {
  const t0 = subVideoEl().currentTime || 0, cur = subCues.find(c => t0 >= c.start && t0 < c.end), txt = cur ? cur.text : "";
  if (!force && $("subOverlay").textContent === txt) return;
  $("subOverlay").textContent = txt;
  let now = -1; $("subCues").querySelectorAll(".sub-cue").forEach(el => { const on = +el.dataset.i === subCues.indexOf(cur); el.classList.toggle("now", on); if (on) now = +el.dataset.i; });
  if (now >= 0 && subEdit < 0) $("subCues").children[now]?.scrollIntoView({ block: "nearest" });  // not while an editor is open in the list
}
function subTogglePlay() { const v = subVideoEl(); if (v.paused || v.ended) v.play().catch(() => {}); else v.pause(); }
function playCue(i) {
  const c = subCues[i]; if (!c) return;
  subVideoEl().currentTime = c.start; subVideoEl().play().catch(() => {});
  paintSubProgress(); paintOverlay(true);
}
function seekBy(sec) { const v = subVideoEl(), d = isFinite(v.duration) ? v.duration : 0; v.currentTime = Math.max(0, Math.min(d || Infinity, (v.currentTime || 0) + sec)); paintSubProgress(); paintOverlay(true); }
function seekRatio(r) { const v = subVideoEl(), d = v.duration; if (!(isFinite(d) && d > 0)) return; v.currentTime = Math.max(0, Math.min(d, r * d)); paintSubProgress(); paintOverlay(true); }
function toggleMute() { subVideoEl().muted = !subVideoEl().muted; paintMuteState(); }
function subToggleFullscreen() {
  if (fsElement()) { try { (document.exitFullscreen || document.webkitExitFullscreen).call(document)?.catch?.(() => {}); } catch {} return; }
  const target = subVideoEl().parentElement === subWrapEl() ? subWrapEl() : $("subMini");   // the picture's own box: the player's, or the mini player's
  try { (target.requestFullscreen || target.webkitRequestFullscreen).call(target)?.catch?.(() => {}); } catch {}
}
/** the controls come back and their hide timer starts again; they hide only while the video plays, the pointer is not over them, no control is focused from the keyboard and the speed list is closed */
function ctlWake() {
  clearTimeout(subCtlTimer); subWrapEl().classList.remove("ctl-hidden");
  subCtlTimer = setTimeout(() => {
    const v = subVideoEl();
    if (v.paused || v.ended || subCtlHover || $("subSpeedPop").classList.contains("open")) return;
    if ([...subWrapEl().querySelectorAll("button, input, [role='slider']")].some(el => el.matches(":focus-visible"))) return;
    subWrapEl().classList.add("ctl-hidden");
  }, SUB_CTL_HIDE_MS);
}
const subWrap = subWrapEl(), subVideo = subVideoEl();
subWrap.addEventListener("pointermove", ctlWake);
subWrap.addEventListener("pointerdown", ctlWake);
$("subControls").addEventListener("pointerenter", () => { subCtlHover = true; });
$("subControls").addEventListener("pointerleave", () => { subCtlHover = false; ctlWake(); });
// the keys of the player while it (or one of its controls) has the focus: Space, the arrows, M and F; a focused button or the volume slider keep their own keys
subWrap.addEventListener("keydown", ev => {
  if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
  const k = ev.key, onButton = !!ev.target.closest?.("button"), onInput = ev.target.tagName === "INPUT";
  if (onButton && (k === " " || k === "Enter")) return;
  if (onInput && k !== " ") return;
  if (k === " ") { ev.preventDefault(); subTogglePlay(); }
  else if (k === "ArrowLeft") { ev.preventDefault(); seekBy(-SUB_SEEK_STEP); }
  else if (k === "ArrowRight") { ev.preventDefault(); seekBy(SUB_SEEK_STEP); }
  else if (k === "ArrowUp") { ev.preventDefault(); subVideo.volume = Math.min(1, subVideo.volume + SUB_VOLUME_STEP); subVideo.muted = false; paintMuteState(); }
  else if (k === "ArrowDown") { ev.preventDefault(); subVideo.volume = Math.max(0, subVideo.volume - SUB_VOLUME_STEP); paintMuteState(); }
  else if (k === "m" || k === "M") toggleMute();
  else if (k === "f" || k === "F") subToggleFullscreen();
  else if (k === "Escape") { if ($("subSpeedPop").classList.contains("open")) toggleSpeedPop(false); else if (fsElement()) subToggleFullscreen(); }
  else return;
  ctlWake();
});
for (const ev of ["play", "playing", "pause", "ended"]) subVideo.addEventListener(ev, paintPlayState);
for (const ev of ["timeupdate", "durationchange", "loadedmetadata", "progress", "seeked", "seeking"]) subVideo.addEventListener(ev, () => { paintSubProgress(); paintOverlay(); });
subVideo.addEventListener("volumechange", paintMuteState);
subVideo.addEventListener("ratechange", paintRateState);
// a click on the picture plays or pauses (a double click goes fullscreen, so the single click waits a moment)
let subClickTimer = 0;
subVideo.addEventListener("click", () => { clearTimeout(subClickTimer); subClickTimer = setTimeout(() => { if (subVideo.parentElement === subWrap) subWrap.focus({ preventScroll: true }); subTogglePlay(); }, 220); });
subVideo.addEventListener("dblclick", () => { clearTimeout(subClickTimer); subToggleFullscreen(); });
subWrap.addEventListener("contextmenu", ev => ev.preventDefault());  // the app's controls, never the WebView's menu
$("subPlayBtn").addEventListener("click", subTogglePlay);
$("subMiniPlayBtn").addEventListener("click", subTogglePlay);
$("subMuteBtn").addEventListener("click", toggleMute);
$("subVolRange").addEventListener("input", () => { subVideo.volume = +$("subVolRange").value; subVideo.muted = subVideo.volume === 0; paintMuteState(); });
$("subFullBtn").addEventListener("click", subToggleFullscreen);
document.addEventListener("fullscreenchange", () => { paintFsState(); ctlWake(); });
document.addEventListener("webkitfullscreenchange", () => { paintFsState(); ctlWake(); });
// the seek bar: a press or a drag moves the time (the bar runs left to right in every language, like the arrow keys)
const seekAt = ev => { const r = $("subSeek").getBoundingClientRect(); return r.width > 0 ? Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width)) : 0; };
$("subSeek").addEventListener("pointerdown", ev => {
  if (ev.button !== 0) return;
  ev.preventDefault(); $("subSeek").focus({ preventScroll: true }); $("subSeek").classList.add("dragging");
  try { $("subSeek").setPointerCapture(ev.pointerId); } catch {}
  seekRatio(seekAt(ev));
});
$("subSeek").addEventListener("pointermove", ev => { if ($("subSeek").classList.contains("dragging")) seekRatio(seekAt(ev)); });
const seekEnd = () => $("subSeek").classList.remove("dragging");
$("subSeek").addEventListener("pointerup", seekEnd); $("subSeek").addEventListener("pointercancel", seekEnd);
// the speed: the app's own list above the button; a click anywhere else, or Escape, closes it
function toggleSpeedPop(open) {
  const o = open ?? !$("subSpeedPop").classList.contains("open");
  $("subSpeedPop").classList.toggle("open", o); $("subSpeedBtn").setAttribute("aria-expanded", String(o));
  ctlWake();
}
$("subSpeedBtn").addEventListener("click", ev => { ev.stopPropagation(); toggleSpeedPop(); });
$("subSpeedPop").addEventListener("click", ev => {
  const b = ev.target.closest("[data-speed]"); if (!b) return;
  subRate = +b.dataset.speed; subVideo.playbackRate = subRate; paintRateState(); toggleSpeedPop(false);
});
document.addEventListener("click", ev => { if (!ev.target.closest?.(".sub-speed")) toggleSpeedPop(false); });

// ---- the mini player: on the other views the same <video> (and the subtitles over it) sits in a small box ----
function syncMiniPlayer() {
  if (viewName === "subs") subMiniOff = false;   // back with the subtitles, the video follows again
  const on = !!subPath && viewName !== "subs" && !subMiniOff, mini = $("subMini"), ovl = $("subOverlay");
  if (on && fsElement() && fsElement() !== $("subMini")) subToggleFullscreen();
  if (on) { if (subVideo.parentElement !== $("subMiniVideo")) $("subMiniVideo").append(subVideo, ovl); $("subMiniTitle").textContent = subStem; }
  else if (subVideo.parentElement !== subWrap) { subWrap.insertBefore(subVideo, subWrap.firstChild); subWrap.insertBefore(ovl, $("subControls")); }
  mini.classList.toggle("hidden", !on);
}
$("subMiniBtn").addEventListener("click", () => showView(subPrevView === "subs" ? "studio" : subPrevView));
$("subMiniBackBtn").addEventListener("click", () => showView("subs"));
$("subMiniCloseBtn").addEventListener("click", () => { subVideo.pause(); subMiniOff = true; syncMiniPlayer(); });

// ---- the cue list: one click plays from the cue; a right click, the "…" button or F2 opens what can be done to it ----
function cueRowHtml(c, i) {
  return `<div class="sub-cue" data-i="${i}"><button class="sub-cue-main" type="button" aria-label="${esc(t("subCuePlay", { t: subClock(c.start) }))}"><time>${srtTime(c.start).slice(0, 8)}</time><span>${esc(c.text)}</span></button>` +
    `<button class="sub-cue-more" type="button" data-more="${i}" aria-label="${esc(T.subMore)}" title="${esc(T.subMore)}" aria-haspopup="menu"><svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.7"/><circle cx="12" cy="12" r="1.7"/><circle cx="19" cy="12" r="1.7"/></svg></button></div>`;
}
function editRowHtml(d) {
  return `<div class="sub-cue editing" data-i="${subEdit}"><div class="sub-edit-times"><label><span>${esc(T.subCueStart)}</span><input class="sub-time-in" data-f="start" dir="ltr" spellcheck="false" value="${esc(d.start)}"></label><label><span>${esc(T.subCueEnd)}</span><input class="sub-time-in" data-f="end" dir="ltr" spellcheck="false" value="${esc(d.end)}"></label></div>` +
    `<textarea class="sub-edit-text" dir="auto" rows="2" spellcheck="false" aria-label="${esc(T.edit)}">${esc(d.text)}</textarea>` +
    `<div class="sub-edit-actions"><button class="t-btn mint" type="button" data-edit="save">${esc(T.save)}</button><button class="t-btn" type="button" data-edit="cancel">${esc(T.cancel)}</button></div></div>`;
}
/** what the open editor shows (kept when the list is drawn again, e.g. after the interface language changes) */
function readEditDraft() {
  const row = $("subCues").querySelector(".sub-cue.editing"); if (!row) return null;
  return { start: row.querySelector("[data-f=start]").value, end: row.querySelector("[data-f=end]").value, text: row.querySelector("textarea").value };
}
function paintSubs() {
  const draft = subEdit >= 0 ? readEditDraft() : null;
  if (subEdit >= subCues.length) subEdit = -1;
  $("subCueCount").textContent = t("subCues", { n: fmt(subCues.length) });
  $("subSaveBtn").disabled = !subCues.length;
  $("subVttBtn").disabled = !subCues.length;
  $("subCues").innerHTML = subCues.map((c, i) => i === subEdit ? editRowHtml(draft || { start: srtTime(c.start), end: srtTime(c.end), text: c.text }) : cueRowHtml(c, i)).join("");
  markMenuTarget();
}
function markMenuTarget() {
  $("subCues").querySelectorAll(".sub-cue.menu-target").forEach(el => el.classList.remove("menu-target"));
  if (subMenu >= 0) $("subCues").querySelector(`.sub-cue[data-i="${subMenu}"]`)?.classList.add("menu-target");
}
function showSubStage(on) { $("subStage").classList.toggle("hidden", !on); $("subDropzone").classList.toggle("hidden", on); }
async function openSubsVideo(path) {
  if (viewName !== "subs") subPrevView = viewName;   // where the mini player's button goes back to
  subMiniOff = false; closeCueMenu(false); subEdit = -1;
  subPath = path; subStem = baseName(path).replace(/\.[^.]+$/, "") || "subtitles";
  const v = subVideoEl(); v.src = fileSrc(path); v.playbackRate = subRate; subCues = []; paintSubs(); $("subOverlay").textContent = "";
  paintSubProgress(); paintRateState();
  showSubStage(true); showView("subs");
}
function makeSubs(m) {
  closeCueMenu(false); subEdit = -1; subLang = m.lang || null;
  subCues = buildCues(m.words); paintSubs(); paintOverlay(true);
  setPill("", () => t("done", { w: wordsLabel(m.words.length), t: fmt(m.dur.toFixed(1)) }));
  showView("subs");
}
$("subDropzone").addEventListener("click", async () => {
  if (subBusy) return;
  try {
    const path = await dialog.open({ multiple: false, filters: [{ name: T.subs, extensions: VIDEO_EXT }] });
    if (!path) return;
    await openSubsVideo(path);
    subRequest = { path, alsoText: false }; subBusy = true; paintSubStatus(); setPill("busy", () => T.fileBusy);
    try { await invoke("transcribe_file", { path, keep: false }); } catch (e) { subBusy = false; paintSubStatus(); toast(String(e), true); }
  } catch (e) { toast(String(e), true); }
});
$("subDropzone").addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); $("subDropzone").click(); } });

// the menu of a cue
function openCueMenu(i, at) {  // `at`: the pointer's place, or the element to open it under
  const m = $("subCueMenu"); if (!subCues[i]) return;
  subMenuBack = m.contains(document.activeElement) ? null : document.activeElement;
  subMenu = i; toggleSpeedPop(false);
  m.querySelector("[data-act=merge-next]").disabled = i >= subCues.length - 1;
  m.querySelector("[data-act=merge-prev]").disabled = i <= 0;
  m.classList.remove("hidden");
  const w = m.offsetWidth, h = m.offsetHeight, vw = innerWidth, vh = innerHeight;
  let left, top;
  if (at instanceof Element) { const r = at.getBoundingClientRect(); left = isRTL() ? r.right - w : r.left; top = r.bottom + 6; if (top + h > vh - 8) top = r.top - h - 6; }
  else { left = at.x; top = at.y; }
  m.style.left = `${Math.max(8, Math.min(left, vw - w - 8))}px`; m.style.top = `${Math.max(8, Math.min(top, vh - h - 8))}px`;
  markMenuTarget();
  m.querySelector("[data-act]:not(:disabled)")?.focus({ preventScroll: true });
}
function closeCueMenu(refocus = true) {
  if (subMenu < 0) return;
  const m = $("subCueMenu"), back = subMenuBack, hadFocus = m.contains(document.activeElement);
  subMenu = -1; subMenuBack = null; m.classList.add("hidden");
  $("subCues").querySelectorAll(".sub-cue.menu-target").forEach(el => el.classList.remove("menu-target"));
  if (refocus && hadFocus) { if (back?.isConnected && back !== document.body) back.focus({ preventScroll: true }); else $("subCues").querySelector(".sub-cue .sub-cue-main")?.focus({ preventScroll: true }); }
}
$("subCueMenu").addEventListener("click", ev => {
  const b = ev.target.closest("[data-act]"); if (!b || b.disabled) return;
  const i = subMenu;
  switch (b.dataset.act) {
    case "edit": closeCueMenu(false); startCueEdit(i); break;
    case "delete": deleteCue(i); break;
    case "merge-next": mergeCue(i, 1); break;
    case "merge-prev": mergeCue(i, -1); break;
    case "play": closeCueMenu(); playCue(i); break;
  }
});
$("subCueMenu").addEventListener("keydown", ev => {   // the arrow keys walk the menu
  const items = [...$("subCueMenu").querySelectorAll("[data-act]:not(:disabled)")], i = items.indexOf(document.activeElement);
  if (ev.key === "ArrowDown") { ev.preventDefault(); (items[i + 1] || items[0]).focus(); }
  else if (ev.key === "ArrowUp") { ev.preventDefault(); (items[i - 1] || items[items.length - 1]).focus(); }
});
// the menu closes on a press anywhere else, on Escape, and when anything scrolls
document.addEventListener("pointerdown", ev => { if (subMenu >= 0 && !ev.target.closest?.("#subCueMenu, [data-more]")) closeCueMenu(); }, true);  // not a press on the "…" button: it toggles
document.addEventListener("keydown", ev => { if (ev.key === "Escape" && subMenu >= 0) closeCueMenu(); });
document.addEventListener("scroll", () => closeCueMenu(), true);

// the list itself
$("subCues").addEventListener("contextmenu", ev => {
  if (ev.target.closest("input, textarea")) return;   // the editor keeps the system's Paste
  ev.preventDefault();   // never the WebView's own menu
  const c = ev.target.closest(".sub-cue"); if (!c || c.classList.contains("editing")) return;
  openCueMenu(+c.dataset.i, { x: ev.clientX, y: ev.clientY });
});
$("subCues").addEventListener("click", ev => {
  const more = ev.target.closest("[data-more]");
  if (more) { const i = +more.dataset.more; if (subMenu === i) closeCueMenu(); else openCueMenu(i, more); return; }
  const edit = ev.target.closest("[data-edit]");
  if (edit) { if (edit.dataset.edit === "save") saveCueEdit(); else cancelCueEdit(); return; }
  const main = ev.target.closest(".sub-cue-main"); if (main) playCue(+main.closest(".sub-cue").dataset.i);
});
$("subCues").addEventListener("dblclick", ev => { const main = ev.target.closest(".sub-cue-main"); if (main) startCueEdit(+main.closest(".sub-cue").dataset.i); });
$("subCues").addEventListener("input", ev => ev.target.classList.remove("bad"));   // a corrected time loses its mark
$("subCues").addEventListener("keydown", ev => {
  const row = ev.target.closest(".sub-cue"); if (!row) return;
  if (row.classList.contains("editing")) {
    if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); saveCueEdit(); }
    else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); cancelCueEdit(); }
    return;
  }
  if (ev.key === "F2" || ev.key === "ContextMenu") { ev.preventDefault(); const i = +row.dataset.i; if (ev.key === "F2") startCueEdit(i); else openCueMenu(i, row.querySelector(".sub-cue-main")); }
});
// the editor: the text and the two times of the cue
function startCueEdit(i) {
  const c = subCues[i]; if (!c) return;
  closeCueMenu(false); subEdit = i; paintSubs();
  const row = $("subCues").querySelector(".sub-cue.editing");
  row?.scrollIntoView({ block: "nearest" });
  const ta = row?.querySelector("textarea"); ta?.focus(); if (ta) ta.setSelectionRange(ta.value.length, ta.value.length);
}
function endCueEdit(focusIndex) {
  subEdit = -1; paintSubs(); paintOverlay(true);
  $("subCues").querySelector(`.sub-cue[data-i="${focusIndex}"] .sub-cue-main`)?.focus({ preventScroll: true });
}
function cancelCueEdit() { const i = subEdit; if (i < 0) return; endCueEdit(i); }
function saveCueEdit() {
  const row = $("subCues").querySelector(".sub-cue.editing"); if (!row) return;
  const d = readEditDraft(), start = parseCueTime(d.start), end = parseCueTime(d.end), text = d.text.trim();
  row.querySelector("[data-f=start]").classList.toggle("bad", !(start >= 0));
  row.querySelector("[data-f=end]").classList.toggle("bad", !(end > start));
  if (!(start >= 0) || !(end > start)) { toast(T.subBadTime, true); return; }
  if (!text) { toast(T.subNoText, true); row.querySelector("textarea").focus(); return; }
  const c = { ...subCues[subEdit], start, end, text };
  subCues[subEdit] = c; subCues.sort((a, b) => a.start - b.start);   // the list and the SRT stay in time order
  endCueEdit(subCues.indexOf(c));
}
function deleteCue(i) {
  const c = subCues[i]; if (!c) return;
  const before = subCues;
  subCues = subCues.filter((_, k) => k !== i);
  if (subEdit === i) subEdit = -1; else if (subEdit > i) subEdit--;
  closeCueMenu(); paintSubs(); paintOverlay(true);
  toast(T.subDeleted, false, () => { subCues = before; subEdit = -1; paintSubs(); paintOverlay(true); }, T.undo);
}
/** joins the cue with its next (`dir` = 1) or previous (-1) one: both texts, a time from the first start to the last end */
function mergeCue(i, dir) {
  const a = subCues[Math.min(i, i + dir)], b = subCues[Math.max(i, i + dir)];
  if (!a || !b) return;
  const at = Math.min(i, i + dir), merged = { start: Math.min(a.start, b.start), end: Math.max(a.end, b.end), text: `${a.text} ${b.text}`.trim(), n: (a.n || 1) + (b.n || 1) };
  const kept = subCues.filter((_, k) => k !== at && k !== at + 1); kept.splice(at, 0, merged);
  subCues = kept;
  if (subEdit === at || subEdit === at + 1) subEdit = -1; else if (subEdit > at + 1) subEdit -= 1;
  closeCueMenu(); paintSubs(); paintOverlay(true);
  $("subCues").querySelector(`.sub-cue[data-i="${at}"] .sub-cue-main`)?.focus({ preventScroll: true });
}

$("subVttBtn").textContent = T.fmtVtt;
$("subVttBtn").addEventListener("click", async () => {
  try { await saveText(vttOf(subCues), "vtt", subStem, subLang); toast(T.savedIn, false, () => showView("texts"), T.showTexts); } catch (e) { toast(String(e), true); }
});
$("subSaveBtn").addEventListener("click", async () => {
  if (!subCues.length) return;
  try { await saveText(srtOf(subCues), "srt", subStem, subLang); toast(T.savedIn, false, () => showView("texts"), T.showTexts); } catch (e) { toast(String(e), true); }
});
$("subAnotherBtn").addEventListener("click", () => {
  subPath = ""; subRequest = null; subMiniOff = false;
  closeCueMenu(false); subEdit = -1;
  subVideoEl().pause(); subVideoEl().removeAttribute("src"); subCues = []; paintSubs(); $("subOverlay").textContent = "";
  showSubStage(false); syncMiniPlayer();
});

// ---- the 3-step wizard (the supplied design): welcome and language, a quick microphone test, ready.
//      It opens on the first run only; Settings offers to run it again ----
let wzStep = 0, obMicTesting = false, obMicPeak = 0;
function replayWzHello() {  // the calligraphy writes again from its first stroke
  const svg = $("wzHelloSvg"); if (!svg) return;
  svg.classList.remove("is-playing"); void svg.getBoundingClientRect(); svg.classList.add("is-playing");
}
function wzTexts() {  // the wizard's strings, in the interface language
  if (!T.wz1Title) return;
  $("wzSkip").textContent = T.wzSkip; $("wzBack").textContent = T.wzBack;
  $("wzNext").textContent = wzStep === 2 ? T.wzFinish : T.wzNext;
  for (const k of [1, 2, 3]) { $(`wz${k}Title`).textContent = T[`wz${k}Title`]; $(`wz${k}Sub`).textContent = T[`wz${k}Sub`]; }
  $("obMicTest").textContent = obMicTesting ? T.wzMicStop : T.wzMicStart;
  $("wzMicRefresh").title = T.micRefresh; $("wzMicRefresh").setAttribute("aria-label", T.micRefresh);
  const sub = $("obMicSub");
  if (obMicTesting) sub.textContent = T.micTesting;
  else if (!sub.dataset.verdict) sub.textContent = T.wzMicHint;
  else sub.textContent = sub.dataset.verdict === "ok" ? T.wzMicOk : T.wzMicNone;
  document.querySelectorAll("[data-wz-lang]").forEach(x => x.classList.toggle("sel", x.dataset.wzLang === getUI()));
  if (st) fillWzMic();
  paintMicVerdict();
}
function fillWzMic() {
  closeLists();  // the picker is built anew: a list left open belonged to the old one
  const old = $("wzMicPick");
  old.outerHTML = psel("wzMicPick", st.settings.mic, micOptions(), "wzMicPick", true);
  wirePsel($("wzMicPick"), (k, v) => save({ mic: v }));
}
$("wzMicRefresh").addEventListener("click", refreshMics);
function wzPage(k) {
  wzStep = k;
  document.querySelectorAll("#wizardOverlay .wz-pane").forEach(p => p.classList.toggle("active", +p.dataset.wz === k));
  document.querySelectorAll("#wzDots .dot-pill").forEach((d, i) => { d.classList.toggle("active", i === k); d.classList.toggle("done", i < k); });
  $("wzBack").classList.toggle("hidden", k === 0);
  $("wzFooter").classList.toggle("solo", k === 0);
  wzTexts();
  if (k === 0) replayWzHello();
}
async function wzFinish() {
  try { st.settings = await invoke("set_settings", { patch: { onboarded: true } }); } catch (e) { toast(String(e), true); return; }
  closeWizard(); renderLangs();
}
document.querySelectorAll("[data-wz-lang]").forEach(b => b.addEventListener("click", () => save({ ui: b.dataset.wzLang })));
$("wzHelloReplay").addEventListener("click", replayWzHello);
$("wzBack").addEventListener("click", () => wzPage(Math.max(0, wzStep - 1)));
$("wzSkip").addEventListener("click", wzFinish);
$("wzNext").addEventListener("click", () => { if (wzStep < 2) wzPage(wzStep + 1); else wzFinish(); });
document.addEventListener("keydown", ev => { if (ev.key !== "Escape") return; if (confirmDone) { confirmDone(false); return; } if (wizardOpen()) wzFinish(); });
// ---- the quick microphone test (the backend reports the loudness): the level meters follow it — the
//      wizard's and the one in Settings, the same two lines (report 114) ----
const micOptions = () => [["", T.micDefault], ...(st?.mics || []).map(m => [m, m])];
const micMeters = () => [...document.querySelectorAll(".mic-level")];
/** the fill of each slot rises from its baseline with the loudness, a little less at the ends (a dome) */
function micMeterPaint(level) {
  for (const meter of micMeters()) {
    const n = meter.children.length;
    for (let i = 0; i < n; i++) meter.children[i].style.setProperty("--lv", Math.max(0.15, Math.min(1, level * 1.6 * (0.7 + 0.3 * Math.sin(Math.PI * (i + 0.5) / n)))).toFixed(3));
  }
}
/** the meters at rest in a tone — 'good' (a voice was heard), 'bad' (none was) or '' — holding the peak that was reached */
function micMeterRest(tone, peak = 0) {
  for (const m of micMeters()) m.className = `mic-level ${tone}`;
  if (peak) micMeterPaint(peak); else for (const m of micMeters()) for (const b of m.children) b.style.removeProperty("--lv");
}
function obMicToggle() {
  if (obMicTesting) { invoke("mic_test_stop").catch(() => {}); return; }
  obMicTesting = true; obMicPeak = 0; delete $("obMicSub").dataset.verdict;
  for (const m of micMeters()) m.className = "mic-level on";
  wzTexts();
  invoke("mic_test_start").catch(e => { obMicTesting = false; micMeterRest("bad"); $("obMicSub").textContent = String(e); $("obMicSub").dataset.verdict = "none"; wzTexts(); });
}
$("obMicTest").addEventListener("click", obMicToggle);
function obMicLevel(level) {
  if (level < 0) {  // the test ended: say whether a voice was heard
    obMicTesting = false;
    const heard = obMicPeak > 0.04;
    $("obMicSub").dataset.verdict = heard ? "ok" : "none";
    $("obMicSub").className = `wz-mic-verdict${heard ? " ok" : " warn"}`;
    micMeterRest(heard ? "good" : "bad", obMicPeak);
    wzTexts();
    return;
  }
  obMicPeak = Math.max(obMicPeak, level);
  for (const m of micMeters()) m.className = `mic-level on${obMicPeak > 0.04 ? " good" : ""}`;
  micMeterPaint(level);
}
/** what Settings says of the microphone test in words (the wizard has its own line under the meter) */
function micVerdict() {
  const v = $("obMicSub")?.dataset.verdict;
  const tone = obMicTesting ? "" : v === "ok" ? " ok" : v === "none" ? " bad" : "";
  const text = obMicTesting ? T.micTesting : v === "ok" ? T.wzMicOk : v === "none" ? T.wzMicNone : "";
  return { tone, text };
}
function paintMicVerdict() { const el = $("micVerdict"), v = micVerdict(); if (el) { el.className = `mic-verdict${v.tone}`; el.textContent = v.text; } }
// ---- the Voices view: the recordings kept on this device ----
let voices = [], voiceSel = new Set(), voiceNow = null, voiceUrl = null, voiceQuery = "", voiceStarred = false;
const voiceAudio = () => $("voiceAudio");
const baseName = p => p.replace(/\\/g, "/").split("/").pop();
const kb = b => b < 1024 ? `${b} B` : `${(b / 1024).toFixed(b < 10240 ? 1 : 0)} KB`;
let voiceLang = "", allVoices = [];
async function refreshVoices() {
  try { allVoices = await invoke("list_recordings", { q: voiceQuery || null }); } catch { allVoices = []; }
  voices = voiceLang ? allVoices.filter(v => v.lang === voiceLang) : allVoices;
  if (voiceStarred) voices = voices.filter(v => v.star);
  paintLangFilter($("voiceLangBox"), "voiceLang", voiceLang, allVoices, v => v.lang);
  voiceSel = new Set([...voiceSel].filter(p => voices.some(v => v.path === p)));
  if (voiceNow && !voices.some(v => v.path === voiceNow)) stopVoice();
  paintVoices();
}
const voiceDate = ms => { try { return new Date(ms).toLocaleString(getUI() === "fa" ? "fa-IR" : getUI() === "ru" ? "ru-RU" : "en-GB", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }); } catch { return ""; } };
function paintVoices() {
  if (!T.voices) return;
  $("voiceCount").textContent = fmt(voices.length); $("voiceCount").classList.toggle("hidden", !voices.length); $("voiceCount").title = t("voiceCount", { n: fmt(voices.length) });
  $("voicesPath").textContent = st?.recordingsDir || ""; $("voicesPath").title = st?.recordingsDir || "";
  paintVoiceTools();
  const list = $("voiceList");
  if (!voices.length) { list.innerHTML = `<div class="voice-empty">${esc(voiceQuery || voiceStarred ? T.noMatch : T.noVoices).replace(/\n/g, "<br>")}</div>`; return; }
  list.innerHTML = voices.map(v => `<div class="voice-item${voiceSel.has(v.path) ? " sel" : ""}${voiceNow === v.path ? " playing" : ""}" data-p="${esc(v.path)}">
      <input type="checkbox" data-sel="${esc(v.path)}" ${voiceSel.has(v.path) ? "checked" : ""} aria-label="${esc(v.name)}">
      <button class="voice-play" type="button" data-play="${esc(v.path)}" aria-label="${esc(voiceNow === v.path && !voiceAudio().paused ? T.pausePlay : T.play)}">${voiceNow === v.path && !voiceAudio().paused ? '<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16" rx="1.2"/><rect x="14" y="4" width="4" height="16" rx="1.2"/></svg>' : '<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20"/></svg>'}</button>
      <button class="star-btn" type="button" data-star="${esc(v.path)}" aria-pressed="${v.star ? "true" : "false"}" aria-label="${esc(T.star)}" title="${esc(T.star)}">${v.star ? "★" : "☆"}</button>
      <div class="voice-main"><span class="voice-name">${esc(v.name)}</span><span class="voice-meta"><bdi dir="ltr">${fmtTime(v.secs)}</bdi> · <bdi dir="ltr">${mb(v.bytes)} MB</bdi> · <bdi>${esc(voiceDate(v.modified))}</bdi>${v.label ? ` · <bdi>${esc(v.label)}</bdi>` : ""}</span></div>
      <input class="label-in" type="text" data-label="${esc(v.path)}" value="${esc(v.label)}" placeholder="${esc(T.label)}" aria-label="${esc(T.labelHint)}" title="${esc(T.labelHint)}">
      <button class="t-btn mint" type="button" data-txt="${esc(v.path)}">${esc(T.toText)}</button>
    </div>`).join("");
}
// The language filter of a list: shown when the items are in more than one language (a recording's and a
// saved text's language are remembered when they are made; older ones count as "unknown" only under "all")
function paintLangFilter(box, key, value, items, langOf) {
  if (!box) return;
  const langs = [...new Set(items.map(langOf).filter(Boolean))];
  if (langs.length < 2) { box.innerHTML = ""; box.hidden = true; return; }
  box.hidden = false;
  const opts = [["", T.allLangs], ...langs.sort().map(l => [l, langName(l)])];
  box.innerHTML = psel(key, opts.some(([v]) => v === value) ? value : "", opts);
  wirePsel(box.firstElementChild, (k, v) => {
    if (k === "voiceLang") { voiceLang = v; refreshVoices(); } else if (k === "textLang") { textLang = v; refreshTexts(); }
  });
}
function paintVoiceTools() {
  const all = voices.length && voiceSel.size === voices.length;
  $("voiceAllBtn").textContent = all ? T.selNone : T.selAll;
  $("voiceDelBtn").disabled = !voiceSel.size;
  $("voiceDelBtn").textContent = voiceSel.size ? `${T.delSel} (${fmt(voiceSel.size)})` : T.delSel;
}
function stopVoice() { voiceAudio().pause(); if (voiceUrl) URL.revokeObjectURL(voiceUrl); voiceUrl = null; voiceNow = null; $("voicePlayer").classList.remove("show"); paintVoices(); }
async function playVoice(path) {
  if (voiceNow === path) { if (voiceAudio().paused) voiceAudio().play().catch(() => {}); else voiceAudio().pause(); paintVoices(); return; }
  try {
    const bytes = await invoke("read_wav", { path });
    if (voiceUrl) URL.revokeObjectURL(voiceUrl);
    voiceUrl = URL.createObjectURL(new Blob([new Uint8Array(bytes)], { type: "audio/wav" }));
    voiceNow = path; voiceAudio().src = voiceUrl; voiceAudio().play().catch(() => {});
    $("voicePlayer").classList.add("show"); $("voiceNow").textContent = path.replace(/\\/g, "/").split("/").pop(); $("voiceTxtBtn").disabled = false;
    paintVoices();
  } catch (e) { toast(String(e), true); }
}
voiceAudio().addEventListener("timeupdate", () => { const a = voiceAudio(); $("voiceFill").style.width = `${a.duration ? 100 * a.currentTime / a.duration : 0}%`; $("voiceTime").textContent = fmtTime(a.currentTime) + (a.duration ? " / " + fmtTime(a.duration) : ""); });
voiceAudio().addEventListener("ended", () => { if (voiceUrl) URL.revokeObjectURL(voiceUrl); voiceUrl = null; voiceNow = null; paintVoices(); });
voiceAudio().addEventListener("play", () => paintVoices()); voiceAudio().addEventListener("pause", () => paintVoices());
$("voiceList").addEventListener("click", async ev => {
  const sel = ev.target.closest("[data-sel]"); if (sel) { sel.checked ? voiceSel.add(sel.dataset.sel) : voiceSel.delete(sel.dataset.sel); paintVoices(); return; }
  const play = ev.target.closest("[data-play]"); if (play) { playVoice(play.dataset.play); return; }
  const txt = ev.target.closest("[data-txt]"); if (txt) { await transcribeFile(txt.dataset.txt); if (viewName === "voices") showView("studio"); return; }
  const star = ev.target.closest("[data-star]"); if (star) { const v = voices.find(x => x.path === star.dataset.star); if (!v) return; v.star = !v.star; try { await invoke("lib_set", { path: v.path, patch: { star: v.star } }); } catch (e) { toast(String(e), true); } paintVoices(); return; }
});
$("voiceList").addEventListener("change", ev => { const label = ev.target.closest("[data-label]"); if (label) { const v = voices.find(x => x.path === label.dataset.label); if (!v) return; const val = label.value.trim(); if (val === v.label) return; invoke("lib_set", { path: v.path, patch: { label: val } }).then(() => { v.label = val; }).catch(e => toast(String(e), true)); } });
$("voiceList").addEventListener("keydown", ev => { if (ev.key === "Enter" && ev.target.closest("[data-label]")) ev.target.blur(); });
let voiceSearchT = null;
$("voiceSearch").addEventListener("input", () => { clearTimeout(voiceSearchT); voiceSearchT = setTimeout(() => { voiceQuery = $("voiceSearch").value.trim(); refreshVoices(); }, 200); });
$("voiceStarred").addEventListener("click", () => { voiceStarred = !voiceStarred; $("voiceStarred").setAttribute("aria-pressed", String(voiceStarred)); refreshVoices(); });
$("voiceAllBtn").addEventListener("click", () => { voiceSel = voiceSel.size === voices.length ? new Set() : new Set(voices.map(v => v.path)); paintVoices(); });
$("voiceDelBtn").addEventListener("click", async () => {
  if (!voiceSel.size || !(await askConfirm(t("confirmDelVoices", { n: fmt(voiceSel.size), nText: counted(voiceSel.size, "запись", "записи", "записей") })))) return;
  try { await invoke("delete_recordings", { paths: [...voiceSel] }); voiceSel = new Set(); await refreshVoices(); } catch (e) { toast(String(e), true); }
});
$("voiceOpenBtn").addEventListener("click", () => invoke("open_recordings").catch(e => toast(`${T.openFailed}: ${e}`, true)));
$("voicePlayBtn").addEventListener("click", () => { if (voiceNow) playVoice(voiceNow); });
$("voiceTxtBtn").addEventListener("click", async () => { if (voiceNow) { const p = voiceNow; await transcribeFile(p); showView("studio"); } });
// ---- the Texts view: the texts Save wrote and the SRT subtitles: search, star, label, open, load, delete ----
let texts = [], textSel = new Set(), textQuery = "", textStarred = false;
let textLang = "", allTexts = [];
async function refreshTexts() {
  try { allTexts = await invoke("list_texts", { q: textQuery || null }); } catch { allTexts = []; }
  texts = textLang ? allTexts.filter(t => t.lang === textLang) : allTexts;
  if (textStarred) texts = texts.filter(t => t.star);
  paintLangFilter($("textLangBox"), "textLang", textLang, allTexts, t => t.lang);
  textSel = new Set([...textSel].filter(p => texts.some(t => t.path === p)));
  paintTexts();
}
function paintTexts() {
  if (!T.texts) return;
  $("textCount").textContent = fmt(texts.length); $("textCount").classList.toggle("hidden", !texts.length); $("textCount").title = t("textCount", { n: fmt(texts.length) });
  $("textsPath").textContent = st?.textsDir || ""; $("textsPath").title = st?.textsDir || "";
  const all = texts.length && textSel.size === texts.length;
  $("textAllBtn").textContent = all ? T.selNone : T.selAll;
  $("textDelBtn").disabled = !textSel.size;
  $("textDelBtn").textContent = textSel.size ? `${T.delSel} (${fmt(textSel.size)})` : T.delSel;
  const list = $("textList");
  if (!texts.length) { list.innerHTML = `<div class="voice-empty">${esc(textQuery || textStarred ? T.noMatch : T.noTexts).replace(/\n/g, "<br>")}</div>`; return; }
  list.innerHTML = texts.map(t => `<div class="text-item${textSel.has(t.path) ? " sel" : ""}" data-p="${esc(t.path)}">
      <input type="checkbox" data-tsel="${esc(t.path)}" ${textSel.has(t.path) ? "checked" : ""} aria-label="${esc(t.name)}">
      <button class="star-btn" type="button" data-tstar="${esc(t.path)}" aria-pressed="${t.star ? "true" : "false"}" aria-label="${esc(T.star)}" title="${esc(T.star)}">${t.star ? "★" : "☆"}</button>
      <div class="text-main"><div class="text-name"><b>${esc(t.name)}</b><span class="text-kind ${esc(t.kind)}">${esc(t.kind.toUpperCase())}</span><span class="text-meta">${esc(kb(t.bytes))} · <bdi>${esc(voiceDate(t.modified))}</bdi>${t.label ? ` · <bdi>${esc(t.label)}</bdi>` : ""}</span></div><div class="text-preview">${esc(t.preview) || "&nbsp;"}</div></div>
      <div class="text-tools"><input class="label-in" type="text" data-tlabel="${esc(t.path)}" value="${esc(t.label)}" placeholder="${esc(T.label)}" aria-label="${esc(T.labelHint)}" title="${esc(T.labelHint)}"><button class="t-btn" type="button" data-topen="${esc(t.path)}">${esc(T.open)}</button><button class="t-btn mint" type="button" data-tload="${esc(t.path)}">${esc(T.toStudio)}</button></div>
    </div>`).join("");
}
$("textList").addEventListener("click", async ev => {
  const sel = ev.target.closest("[data-tsel]"); if (sel) { sel.checked ? textSel.add(sel.dataset.tsel) : textSel.delete(sel.dataset.tsel); paintTexts(); return; }
  const star = ev.target.closest("[data-tstar]"); if (star) { const t = texts.find(x => x.path === star.dataset.tstar); if (!t) return; t.star = !t.star; try { await invoke("lib_set", { path: t.path, patch: { star: t.star } }); } catch (e) { toast(String(e), true); } paintTexts(); return; }
  const open = ev.target.closest("[data-topen]"); if (open) { invoke("open_text", { path: open.dataset.topen }).catch(e => toast(`${T.openFailed}: ${e}`, true)); return; }
  const load = ev.target.closest("[data-tload]"); if (load) { await loadTextIntoStudio(load.dataset.tload); }
});
$("textList").addEventListener("change", ev => {
  const label = ev.target.closest("[data-tlabel]"); if (!label) return;
  const t = texts.find(x => x.path === label.dataset.tlabel); if (!t) return;
  const val = label.value.trim(); if (val === t.label) return;
  invoke("lib_set", { path: t.path, patch: { label: val } }).then(() => { t.label = val; paintTexts(); }).catch(e => toast(String(e), true));
});
$("textList").addEventListener("keydown", ev => { if (ev.key === "Enter" && ev.target.closest("[data-tlabel]")) ev.target.blur(); });
let textSearchT = null;
$("textSearch").addEventListener("input", () => { clearTimeout(textSearchT); textSearchT = setTimeout(() => { textQuery = $("textSearch").value.trim(); refreshTexts(); }, 200); });
$("textStarred").addEventListener("click", () => { textStarred = !textStarred; $("textStarred").setAttribute("aria-pressed", String(textStarred)); refreshTexts(); });
$("textAllBtn").addEventListener("click", () => { textSel = textSel.size === texts.length ? new Set() : new Set(texts.map(t => t.path)); paintTexts(); });
$("textDelBtn").addEventListener("click", async () => {
  if (!textSel.size || !(await askConfirm(t("confirmDelTexts", { n: fmt(textSel.size), nText: counted(textSel.size, "текст", "текста", "текстов") })))) return;
  try { await invoke("delete_texts", { paths: [...textSel] }); textSel = new Set(); await refreshTexts(); } catch (e) { toast(String(e), true); }
});
$("textOpenBtn").addEventListener("click", () => invoke("open_texts").catch(e => toast(`${T.openFailed}: ${e}`, true)));
/** A saved text comes back into the Studio as one paragraph of plain text (editable like any other). */
async function loadTextIntoStudio(path) {
  try {
    const text = await invoke("read_text", { path });
    if (!text.trim()) { toast(T.nothing, true); return; }
    // the text takes the Studio's place; a transcript already there is asked about first and can come back (Undo)
    if (hasText() && !(await askConfirm(t("confirmReplaceStudio", { n: wordsLabel(transcript.wordCount()) }), T.replace))) return;
    const prevParas = transcript.paras, prevRecId = recId, prevMeta = lastMeta;
    const replaced = hasText();
    transcript.clear();
    transcript.newParagraph({ lang: lastMeta.lang || "", modelFile: null, audio: null, durSec: 0, edited: true, text });
    view.rebuild(); recId = 0; player.stop(); updateCount(); updateEmpty(); lastMeta = { lang: lastMeta.lang || "", dur: 0 }; paintMeta();
    showView("studio"); followText(); setPill("", () => T.idle);
    if (replaced) toast(T.studioReplaced, false, () => {
      transcript.paras = prevParas; recId = prevRecId; lastMeta = prevMeta;
      view.rebuild(); updateCount(); updateEmpty(); paintMeta(); followText();
    });
  } catch (e) { toast(String(e), true); }
}
// a short sound (Web Audio, nothing is loaded) when a recording starts and ends
let beepCtx = null;
function beep(up) {
  if (!st?.settings.sound) return;
  try {
    beepCtx ||= new (window.AudioContext || window.webkitAudioContext)();
    const o = beepCtx.createOscillator(), g = beepCtx.createGain(); o.connect(g); g.connect(beepCtx.destination);
    const t0 = beepCtx.currentTime;
    o.type = "sine"; o.frequency.setValueAtTime(up ? 640 : 900, t0); o.frequency.exponentialRampToValueAtTime(up ? 960 : 560, t0 + 0.13);
    g.gain.setValueAtTime(0.0001, t0); g.gain.exponentialRampToValueAtTime(0.09, t0 + 0.012); g.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.17);
    o.start(t0); o.stop(t0 + 0.19);
  } catch {}
}

// ---- settings: bento cards; every row is a real setting of the backend ----
const ICONS = {
  globe: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>',
  mic: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/></svg>',
  spark: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3l1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2L12 3z"/></svg>',
  keyboard: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="6" width="20" height="12" rx="3"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8"/></svg>',
  bolt: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
  clipboard: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/></svg>',
  bar: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="8" width="18" height="8" rx="4"/><circle cx="8" cy="12" r="1.5" fill="currentColor"/></svg>',
  captions: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="2" y="4" width="20" height="16" rx="3"/><path d="M6.5 14H12M15 14h2.5M6.5 17h3.5M12.5 17h5"/></svg>',
  headset: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/></svg>',
  moon: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>',
  cpu: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/></svg>',
  refresh: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M21 12a9 9 0 1 1-2.6-6.4"/><path d="M21 3v6h-6"/></svg>',
  font: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 20h16M6 16l6-12 6 12M8.5 12h7"/></svg>',
  folder: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
  wave: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 10v4M7 6v12M11 3v18M15 8v8M19 5v14"/></svg>',
  clock: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
  lock: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="4" y="10" width="16" height="11" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>',
  power: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 3v9M18.4 6.6a9 9 0 1 1-12.8 0"/></svg>',
  bell: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 8a6 6 0 0 1 12 0v5l2 3H4l2-3z"/><path d="M10 19a2 2 0 0 0 4 0"/></svg>',
  music: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>',
  wand: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M5 19L19 5M14 5h5v5M4 9l1 1M9 4l1 1M4 15l1 1"/></svg>',
  cloud: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 16.6A4.5 4.5 0 0 0 17.5 8h-1.3A7 7 0 1 0 4 15.3"/><path d="M12 12v7M9 16.5l3 3 3-3"/></svg>',
};
const sRow = (icon, tone, label, hint, control, wide = false) => `<div class="s-row${wide ? " s-wide" : ""}"><div class="s-row-left"><div class="s-icon ${tone}">${ICONS[icon]}</div><div class="s-text"><span>${esc(label)}</span>${hint ? `<small>${esc(hint)}</small>` : ""}</div></div><div class="s-ctl">${control}</div></div>`;
const sCard = (title, rows) => `<div class="bento-card"><h3>${esc(title)}</h3>${rows}</div>`;
// a list in the app's own look, in place of a native select; `wide`: the picker fills its line (the microphone).
// The chosen name sits in its own span: a long one is shortened with an ellipsis, the full one is the tooltip
const psel = (key, val, opts, id = "", wide = false) => {
  val = val ?? "";
  // a saved value that is not among the options now (a microphone that is unplugged) is still shown by name
  if (!opts.some(o => o[0] === val)) opts = [[val, val], ...opts];
  const label = opts.find(o => o[0] === val)[1];
  return `<div class="psel${wide ? " psel-wide" : ""}"${id ? ` id="${id}"` : ""} data-psel="${esc(key)}"><button type="button" aria-haspopup="listbox" aria-expanded="false" title="${esc(label)}"><span class="psel-lbl">${esc(label)}</span></button><div class="popover psel-pop" popover="manual" role="listbox">${opts.map(([v, l]) => `<button class="pop-item${v === val ? " sel" : ""}" type="button" role="option" data-v="${esc(v)}" aria-selected="${v === val}"><span>${esc(l)}</span></button>`).join("")}</div></div>`;
};
// ---- every list opens above everything: unclipped by the scrolling card its picker sits in and covered by
//      nothing (report 109). In the top layer through the Popover API (`popover="manual"`) where the engine has
//      one — the list stays beside its button; an engine without it has the list moved to the window's root,
//      above every layer of the app, for as long as it is open. Fixed under its trigger, turned up when there
//      is no room below, kept inside the window; the interface size zooms the page, so the place of a list is
//      measured rather than assumed. Closed by closeLists(): a click elsewhere, a scroll that moves its
//      trigger, a resize, Escape ----
const popLayer = typeof HTMLElement.prototype.showPopover === "function";
function openPop(pop, trigger, fill = null) {
  let top = false;
  if (popLayer) { try { pop.showPopover(); } catch {} top = pop.matches(":popover-open"); }  // the top layer: above everything, whatever is painted later
  if (!top) document.body.appendChild(pop);  // an engine without the top layer: the window's root, above every layer of the app
  pop.classList.add("open"); trigger.setAttribute("aria-expanded", "true");
  if (fill) fill();  // what the list holds decides its height, and so whether it opens upwards
  placePop(pop, trigger);
}
function closePop(pop) {
  const back = pop.contains(document.activeElement) ? pop._trigger : null;
  pop.classList.remove("open");
  pop._trigger?.setAttribute("aria-expanded", "false");
  if (popLayer && pop.matches(":popover-open")) { try { pop.hidePopover(); } catch {} }
  for (const k of ["min-width", "max-width", "max-height", "left", "top"]) pop.style.removeProperty(k);
  if (pop._home && pop.parentElement !== pop._home) pop._home.appendChild(pop);  // back beside its button
  if (back?.isConnected) back.focus();
}
/** Places an open list under its trigger (turned up when there is no room below), inside the window. A style
 *  length and a rectangle may differ by the zoom of the interface size, so their factor is measured on the list. */
function placePop(pop, trigger) {
  const r = trigger.getBoundingClientRect(), win = document.documentElement.getBoundingClientRect(), pad = 8, gap = 7;
  for (const k of ["min-width", "max-width", "max-height", "left", "top"]) pop.style.removeProperty(k);
  pop.style.left = "0px"; pop.style.top = "0px";
  const zero = pop.getBoundingClientRect();
  pop.style.left = "100px"; pop.style.top = "100px";
  const hundred = pop.getBoundingClientRect();
  const kx = (hundred.left - zero.left) / 100 || 1, ky = (hundred.top - zero.top) / 100 || 1;  // rect px per style px
  pop.style.maxWidth = `${(win.width - 2 * pad) / kx}px`; pop.style.maxHeight = `${(win.height - 2 * pad) / ky}px`;
  if (pop.classList.contains("psel-pop")) pop.style.minWidth = `${r.width / kx}px`;  // never narrower than its picker
  const box = pop.getBoundingClientRect();
  let left = isRTL() ? r.left : r.right - box.width;  // flush with the picker's end edge
  left = Math.max(pad, Math.min(left, win.width - pad - box.width));
  let top = r.bottom + gap;
  if (top + box.height > win.height - pad && r.top - gap - box.height >= 0) top = r.top - gap - box.height;  // no room below: upwards
  top = Math.max(pad, Math.min(top, win.height - pad - box.height));
  pop.style.left = `${(left - zero.left) / kx}px`; pop.style.top = `${(top - zero.top) / ky}px`;
  pop._at = { x: r.left, y: r.top };  // where its trigger was: a scroll that moves it from there closes the list
}
// opens the list under its button; a chosen item is handed to onPick(key, value). Opened from the keyboard
// (a click without a pointer), the focus goes to the chosen item — on an engine without the top layer the
// list sits at the window's root while open, out of the Tab order that follows its button
function wirePsel(p, onPick) {
  const btn = p.querySelector(":scope > button"), pop = p.querySelector(".popover");
  pop._home = p; pop._trigger = btn;
  btn.addEventListener("click", ev => { ev.stopPropagation(); const o = !pop.classList.contains("open"); closeLists(); if (!o) return; openPop(pop, btn); if (ev.detail === 0) (pop.querySelector(".pop-item.sel") || pop.querySelector(".pop-item"))?.focus(); });
  pop.querySelectorAll("[data-v]").forEach(it => it.addEventListener("click", ev => { ev.stopPropagation(); closeLists(); onPick(p.dataset.psel, it.dataset.v); }));
}
/** Closes every open list (wherever the engine keeps it); the keyboard focus returns to the button that opened it. */
function closeLists() {
  document.querySelectorAll(".popover.open").forEach(closePop);
  document.querySelectorAll(".psel > button[aria-expanded], #langBtn[aria-expanded]").forEach(b => b.setAttribute("aria-expanded", "false"));
}
/** Microphone (report 114), the same in Settings and in the wizard: the input on its own full-width line with
 *  the refresh action as an icon button at its end, then the test and its level meter on one line. */
const micBox = (pick, val, refresh, test, meter, verdict) => {
  const v = verdict ? micVerdict() : null;
  return `<div class="mic-box">
    <div class="mic-line">${psel(pick, val, micOptions(), pick, true)}<button class="icon-btn" id="${refresh}" type="button" title="${esc(T.micRefresh)}" aria-label="${esc(T.micRefresh)}">${ICONS.refresh}</button></div>
    <div class="mic-line"><button class="t-btn mint" id="${test}" type="button">${esc(T.micTest)}</button><div class="mic-level" id="${meter}" aria-hidden="true">${"<span></span>".repeat(12)}</div>${verdict ? `<small class="mic-verdict${v.tone}" id="${verdict}" role="status" aria-live="polite">${esc(v.text)}</small>` : ""}</div>
    ${st.mics && !st.mics.length ? `<small class="s-note">${esc(T.noMic)}</small>` : ""}</div>`;
};
const seg3 = (key, val, opts) => `<div class="seg-3" role="group" aria-label="${esc(key)}">${opts.map(([v, l]) => `<button type="button" class="${v === val ? "active" : ""}" data-seg="${esc(key)}" data-v="${esc(v)}" aria-pressed="${v === val}">${esc(l)}</button>`).join("")}</div>`;
const CMD_DEFAULTS = {
  fa: { newline: ["خط جدید", "سطر جدید"], comma: ["ویرگول"], period: ["نقطه"], question: ["علامت سوال"], exclamation: ["علامت تعجب"], colon: ["دو نقطه"], clear: ["پاک کن", "پاک کردن"], next: ["بعدی"] },
  en: { newline: ["new line", "next line"], comma: ["comma"], period: ["period", "full stop"], question: ["question mark"], exclamation: ["exclamation mark", "exclamation point"], colon: ["colon"], clear: ["clear", "clear all", "delete all"], next: ["next"] },
  ru: { newline: ["новая строка", "с новой строки"], comma: ["запятая"], period: ["точка"], question: ["вопросительный знак"], exclamation: ["восклицательный знак"], colon: ["двоеточие"], clear: ["очистить", "стереть всё"], next: ["дальше"] },
};
// The interface fonts offered for the interface language: Persian typefaces for Persian, Latin ones for
// English, the system font for Russian (no Cyrillic typeface is bundled).
function fontOptions(current) {
  const ui = getUI(), d = ` (${T.fontDefault})`, vazir = T.fontVazir.replace(/ \(.*\)/, "");
  let opts;
  if (ui === "fa") opts = [["", vazir + d], ["estedad", T.fontEstedad], ["shabnam", T.fontShabnam], ["system", T.fontSystem]];
  else if (ui === "en") opts = [["", T.fontInter + d], ["system", T.fontSystem], ["vazirmatn", vazir]];
  else opts = [["", T.fontSystem + d], ["inter", T.fontInter], ["vazirmatn", vazir]];
  // a font chosen in another language stays selectable
  if (current && !opts.some(([v]) => v === current)) opts.push([current, ({ estedad: T.fontEstedad, shabnam: T.fontShabnam, inter: T.fontInter, system: T.fontSystem, vazirmatn: vazir })[current] || current]);
  return opts;
}
function renderSettings() {
  if (!st || !T.grpAppearance) return;
  closeLists();  // the cards are built anew: a list left open belonged to the old ones
  const s = st.settings, body = $("settingsBody");
  // a pastel iOS-style switch: the checkbox keeps the keyboard and screen-reader access of a plain one
  const chk = (key, on, tone = "", hint = "") => `<input type="checkbox" class="ios-switch ${tone}" data-k="${key}" ${on ? "checked" : ""} aria-label="${esc(hint)}">`;
  const key = (k, v) => `<button class="kbd-btn" type="button" data-cap="${k}" title="${esc(T.disable)}"><kbd>${esc(pretty(v) || T.off)}</kbd></button>`;
  const num = (id, v, max) => `<input type="number" class="num-in" id="${id}" min="0" max="${max}" step="1" value="${v}" aria-label="${esc(T.minLen)}">`;
  // the minimum length is kept in seconds and shown in the unit the user chose
  const unit = s.keepAudioUnit === "sec" ? "sec" : "min";
  const minVal = Math.round(s.keepAudioMinSec / (unit === "min" ? 60 : 1));
  const days = String(s.autoDeleteDays || 0);
  const hasPin = !!st.hasPin;
  const cmdKeys = [["newline", "cmdNewline"], ["comma", "cmdComma"], ["period", "cmdPeriod"], ["question", "cmdQuestion"], ["exclamation", "cmdExclamation"], ["colon", "cmdColon"], ["clear", "cmdClear"], ["next", "cmdNext"]];
  const windows = st.platform === "windows";
  body.innerHTML =
    sCard(T.grpAppearance,
      sRow("moon", "lav", T.theme, "", seg3("theme", s.theme, [["system", T.system], ["light", T.light], ["dark", T.dark]])) +
      sRow("globe", "sky", T.uiLang, "", psel("ui", s.ui, [["fa", "فارسی"], ["en", "English"], ["ru", "Русский"]])) +
      sRow("font", "mint", T.font, T.fontHint, psel("font", s.font || "", fontOptions(s.font || ""))) +
      sRow("moon", "peach", T.highContrast, "", chk("highContrast", s.highContrast, "peach", T.highContrast)) +
      sRow("font", "lav", T.uiScale, "", psel("uiScale", String(s.uiScale || 100), [["90", t("sizeName", { n: 90 })], ["100", t("sizeName", { n: 100 })], ["110", t("sizeName", { n: 110 })], ["125", t("sizeName", { n: 125 })], ["150", t("sizeName", { n: 150 })]]))) +
    sCard(T.grpLang,
      sRow("mic", "sky", T.langLabel, T.langHint, psel("lang", s.lang, [["auto", T.langAuto], ...installedLangs().map(l => [l.code, l.name])])) +
      sRow("spark", "lav", T.finalPass, T.finalPassHint, chk("finalPass", s.finalPass, "mint", T.finalPass))) +
    sCard(T.grpMic,
      sRow("headset", "lav", T.mic, T.micHint, micBox("micPick", s.mic, "micRefresh", "micTestBtn", "micLevel", "micVerdict"), true) +
      sRow("bell", "mint", T.sound, T.soundHint, chk("sound", s.sound, "mint", T.sound)) +
      (windows ? sRow("music", "peach", T.pauseMusic, T.pauseMusicHint, chk("pauseMusic", s.pauseMusic, "peach", T.pauseMusic), true) : "") +
      sRow("bar", "sky", T.flowBar, T.flowBarHint, chk("flowBar", s.flowBar, "sky", T.flowBar)) +
      sRow("captions", "mint", T.captions, T.captionsHint, `<div class="upd-box"><label class="chk-inline"><input type="checkbox" class="ios-switch mint" data-k="captions" ${s.captions ? "checked" : ""} aria-label="${esc(T.captions)}"></label><button class="t-btn" id="captionsShowBtn" type="button">${esc(T.captionsShow)}</button></div>`, true)) +
    sCard(T.grpVoices,
      sRow("wave", "peach", T.keepAudio, T.keepAudioHint, chk("keepAudio", s.keepAudio, "peach", T.keepAudio)) +
      sRow("bolt", "sky", T.minLen, T.minLenHint, `<div class="upd-box">${num("minLenIn", minVal, 9999)}${psel("minUnit", unit, [["min", T.unitMin], ["sec", T.unitSec]])}</div>`) +
      sRow("refresh", "peach", T.skipSilence, T.skipSilenceHint, chk("skipSilence", s.skipSilence, "peach", T.skipSilence)) +
      sRow("clock", "lav", T.timeMarks, T.timeMarksHint, chk("timeMarks", s.timeMarks, "lav", T.timeMarks)) +
      sRow("refresh", "lav", T.autoDelete, T.autoDeleteHint, psel("autoDel", days, [["0", T.daysOff], ["7", t("daysN", { n: 7 })], ["14", t("daysN", { n: 14 })], ["30", t("daysN", { n: 30 })], ["90", t("daysN", { n: 90 })], ["180", t("daysN", { n: 180 })]])) +
      sRow("folder", "lav", T.recDir, T.recDirHint, `<div class="upd-box"><button class="t-btn" id="recChangeBtn" type="button">${esc(T.change)}</button><button class="t-btn" id="recOpenBtn" type="button">${esc(T.open)}</button><small class="s-path" title="${esc(st.recordingsDir || "")}">${esc(st.recordingsDir || "")}</small></div>`, true)) +
    sCard(T.grpTexts,
      sRow("folder", "mint", T.textsDir, T.textsDirHint, `<div class="upd-box"><button class="t-btn" id="txtChangeBtn" type="button">${esc(T.change)}</button><button class="t-btn" id="txtOpenBtn" type="button">${esc(T.open)}</button><small class="s-path" title="${esc(st.textsDir || "")}">${esc(st.textsDir || "")}</small></div>`, true)) +
    sCard(T.grpInsert,
      sRow("clipboard", "sky", T.insertMode, T.insertModeHint, psel("insertMode", s.insertMode, [["paste", T.paste], ["type", T.type], ["chars", T.insertChars], ["live", T.insertLive]]), true) +
      sRow("spark", "mint", T.smartInsert, T.smartInsertHint, chk("smartInsert", s.smartInsert !== false, "mint", T.smartInsert), true) +
      sRow("keyboard", "lav", T.insertLive, T.insertLiveHint, "", true) +
      sRow("keyboard", "sky", T.insertChars, T.insertCharsHint, "", true) +
      sRow("clipboard", "peach", T.autoInsert, "", chk("autoInsert", s.autoInsert, "peach", T.autoInsert), true)) +
    sCard(T.grpCmds,
      sRow("wand", "lav", T.voiceCmds, T.voiceCmdsHint, chk("voiceCmds", s.voiceCmds, "lav", T.voiceCmds), true) +
      (s.voiceCmds ? cmdKeys.map(([k, lbl]) => sRow("keyboard", "sky", T[lbl], "", `<div class="upd-box"><input type="text" class="cmd-in" data-cmd="${k}" value="${esc((s.voiceCmdPhrases || {})[k] || "")}" placeholder="${esc((CMD_DEFAULTS[s.lang] || CMD_DEFAULTS.en)[k].join(" | "))}" aria-label="${esc(T[lbl])}"></div>`)).join("") +
        `<div class="cmd-foot"><button class="t-btn" id="cmdResetBtn" type="button">${esc(T.resetCmds)}</button></div>` : "") +
      sRow("font", "mint", T.numbers, T.numbersHint, psel("numbers", s.numbers || "auto", [["auto", T.numAuto], ["digits", T.numDigits], ["words", T.numWords]]), true) +
      sRow("spark", "sky", T.spoken, T.spokenHint,
        `<div class="spoken-list" id="spokenList">${(s.spokenPhrases || []).map(([say, write], i) => `<div class="spoken-row"><input type="text" class="cmd-in" data-say="${i}" value="${esc(say)}" placeholder="${esc(T.spokenSay)}" aria-label="${esc(T.spokenSay)}"><span aria-hidden="true">→</span><input type="text" class="cmd-in" data-write="${i}" value="${esc(write)}" placeholder="${esc(T.spokenWrite)}" aria-label="${esc(T.spokenWrite)}"><button class="t-btn danger" type="button" data-spoken-rm="${i}" aria-label="${esc(T.spokenRemove)}" title="${esc(T.spokenRemove)}">×</button></div>`).join("")}</div>`
        + `<div class="cmd-foot"><button class="t-btn" id="spokenAddBtn" type="button">${esc(T.spokenAdd)}</button></div>`, true)) +
    sCard(T.grpKeys,
      sRow("keyboard", "peach", T.holdKey, T.holdKeyHint, key("holdKey", s.holdKey)) +
      sRow("bolt", "sky", T.toggleKey, T.toggleKeyHint, key("toggleKey", s.toggleKey))) +
    sCard(T.grpSys,
      (windows ? sRow("power", "mint", T.autostart, T.autostartHint, chk("autostart", s.autostart, "mint", T.autostart)) +
        sRow("moon", "lav", T.autostartHidden, T.autostartHiddenHint, chk("autostartHidden", s.autostartHidden, "lav", T.autostartHidden)) : "") +
      sRow("moon", "lav", T.closeToTray, T.closeToTrayHint, chk("closeToTray", s.closeToTray, "", T.closeToTray)) +
      sRow("cpu", "mint", T.threads, "", psel("threads", String(s.threads), [["0", T.auto], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4"]])) +
      sRow("refresh", "sky", T.updAuto, T.updAutoHint, chk("updatesAuto", s.updatesAuto, "sky", T.updAuto)) +
      sRow("cloud", "mint", T.updManual, T.updManualHint, `<div class="upd-box"><button class="t-btn mint" id="updNow" type="button">${esc(T.updNow)}</button><small id="updStatus" role="status" aria-live="polite"></small></div>`, true) +
      `<div class="ver-line">${esc(t("verLine", { v: st.version ?? "", platform: PLATFORM[st.platform] || st.platform || "", e: st.engineVersion ?? "" }))}</div>`) +
    sCard(T.grpPrivacy,
      sRow("lock", "lav", T.pinLabel, T.pinHint, hasPin ? `<div class="upd-box"><button class="t-btn" id="pinChangeBtn" type="button">${esc(T.pinChange)}</button><button class="t-btn danger" id="pinRemoveBtn" type="button">${esc(T.pinRemove)}</button></div>` : `<div class="upd-box"><button class="t-btn mint" id="pinSetBtn" type="button">${esc(T.pinSet)}</button></div>`, true)) +
    sCard(T.grpUsage,
      `<div class="usage"><div class="usage-days" id="usageDays"></div><p class="usage-total" id="usageTotal"></p><small class="s-note">${esc(T.usageHint)}</small></div>`) +
    sCard(T.grpHelp,
      sRow("wand", "sky", T.runWizard, T.runWizardHint, `<button class="t-btn mint" id="openWizardBtn" type="button">${esc(T.runWizardBtn)}</button>`));
  body.querySelectorAll("input[data-k]").forEach(el => el.addEventListener("change", () => save({ [el.dataset.k]: el.checked })));
  body.querySelectorAll("button[data-seg]").forEach(b => b.addEventListener("click", () => save({ [b.dataset.seg]: b.dataset.v })));
  body.querySelectorAll(".psel").forEach(p => wirePsel(p, (k, v) => {
    if (k === "minUnit") saveMinLen(v); else if (k === "autoDel") save({ autoDeleteDays: +v }); else if (k === "micPick") save({ mic: v }); else if (k === "threads" || k === "uiScale") save({ [k]: +v }); else save({ [k]: v });
  }));
  // the user's spoken phrases: (spoken, written) pairs, saved as they are typed
  const spokenList = body.querySelector("#spokenList");
  const readSpoken = () => [...spokenList.querySelectorAll(".spoken-row")].map(r => [r.querySelector("[data-say]").value.trim(), r.querySelector("[data-write]").value]).filter(([say]) => say);
  const saveSpoken = () => save({ spokenPhrases: readSpoken() });
  if (spokenList) {
    spokenList.addEventListener("change", e => { if (e.target.matches("input[data-say], input[data-write]")) saveSpoken(); });
    spokenList.addEventListener("click", e => { const b = e.target.closest("[data-spoken-rm]"); if (b) { b.closest(".spoken-row").remove(); saveSpoken(); } });
  }
  body.querySelector("#spokenAddBtn")?.addEventListener("click", () => {
    const i = spokenList.querySelectorAll(".spoken-row").length;
    spokenList.insertAdjacentHTML("beforeend", `<div class="spoken-row"><input type="text" class="cmd-in" data-say="${i}" placeholder="${esc(T.spokenSay)}" aria-label="${esc(T.spokenSay)}"><span aria-hidden="true">→</span><input type="text" class="cmd-in" data-write="${i}" placeholder="${esc(T.spokenWrite)}" aria-label="${esc(T.spokenWrite)}"><button class="t-btn danger" type="button" data-spoken-rm="${i}" aria-label="${esc(T.spokenRemove)}" title="${esc(T.spokenRemove)}">×</button></div>`);
    spokenList.lastElementChild.querySelector("[data-say]").focus();
  });
  const minLenIn = body.querySelector("#minLenIn");
  if (minLenIn) minLenIn.addEventListener("change", () => saveMinLen(unit));
  function saveMinLen(u) {
    let n = Math.max(0, Math.min(9999, parseInt(minLenIn.value, 10) || 0));
    // a new unit keeps the length it stood for: two minutes become 120 seconds, not two seconds
    if (u !== unit) n = Math.max(0, Math.round(n * (u === "sec" ? 60 : 1 / 60)));
    save({ keepAudioMinSec: n * (u === "min" ? 60 : 1), keepAudioUnit: u });
  }
  body.querySelectorAll("input[data-cmd]").forEach(el => el.addEventListener("change", () => {
    const phrases = { ...(s.voiceCmdPhrases || {}) }, v = el.value.trim();
    if (v) phrases[el.dataset.cmd] = v; else delete phrases[el.dataset.cmd];
    save({ voiceCmdPhrases: phrases });
  }));
  body.querySelector("#cmdResetBtn")?.addEventListener("click", () => save({ voiceCmdPhrases: {} }));
  body.querySelector("#txtOpenBtn")?.addEventListener("click", () => invoke("open_texts").catch(e => toast(`${T.openFailed}: ${e}`, true)));
  body.querySelector("#captionsShowBtn")?.addEventListener("click", async () => { try { await invoke("captions_toggle"); } catch (e) { toast(String(e), true); } });
  const askPin = (title, current) => askText(title, current ? T.pinCurrent : T.pinNew, "", true);
  body.querySelector("#pinSetBtn")?.addEventListener("click", async () => {
    const pin = await askPin(T.pinSet, false); if (!pin) return;
    try { await invoke("set_pin", { current: "", newPin: pin }); toast(T.pinDone); } catch (e) { toast(pinError(e), true); }
    await refreshState();
  });
  body.querySelector("#pinChangeBtn")?.addEventListener("click", async () => {
    const cur = await askPin(T.pinChange, true); if (!cur) return;
    const pin = await askPin(T.pinChange, false); if (!pin) return;
    try { await invoke("set_pin", { current: cur, newPin: pin }); toast(T.pinDone); } catch (e) { toast(pinError(e), true); }
    await refreshState();
  });
  body.querySelector("#pinRemoveBtn")?.addEventListener("click", async () => {
    const cur = await askPin(T.pinRemove, true); if (!cur) return;
    try { await invoke("remove_pin", { current: cur }); toast(T.pinRemoved); } catch (e) { toast(pinError(e), true); }
    await refreshState();
  });
  paintUsage();
  body.querySelector("#txtChangeBtn")?.addEventListener("click", async () => {
    try {
      const dir = await dialog.open({ directory: true, multiple: false, defaultPath: st.textsDir || undefined });
      if (dir) await save({ textsDir: dir });
    } catch (e) { toast(String(e), true); }
  });
  body.querySelectorAll("button[data-cap]").forEach(b => b.addEventListener("click", () => capture(b.dataset.cap, b)));
  const refresh = body.querySelector("#micRefresh");
  if (refresh) refresh.addEventListener("click", refreshMics);
  const test = body.querySelector("#micTestBtn");
  if (test) { test.textContent = obMicTesting ? T.micTestStop : T.micTest; test.addEventListener("click", obMicToggle); }
  const now = body.querySelector("#updNow");
  if (now) now.addEventListener("click", () => { const a = updAction(); if (a.run) a.run().catch(e => toast(String(e), true)); });
  body.querySelector("#openWizardBtn")?.addEventListener("click", openWizard);
  body.querySelector("#recOpenBtn")?.addEventListener("click", () => invoke("open_recordings").catch(e => toast(`${T.openFailed}: ${e}`, true)));
  body.querySelector("#recChangeBtn")?.addEventListener("click", async () => {
    try {
      const dir = await dialog.open({ directory: true, multiple: false, defaultPath: st.recordingsDir || undefined });
      if (dir) await save({ recordingsDir: dir });
    } catch (e) { toast(String(e), true); }
  });
  paintUpdStatus();
}

// ---- live captions: the small always-on-top window; the switch follows what is shown
$("captionsBtn").addEventListener("click", async () => {
  try { const on = await invoke("captions_toggle"); await save({ captions: on }); } catch (e) { toast(String(e), true); }
});
// ---- the PIN lock: the window starts behind it when a PIN is set; nothing is recorded or typed until it is opened
let lockBusy = false;
function paintLock(locked) {
  const o = $("lockOverlay");
  if (locked) closeLists();  // no list stays open above the lock screen
  o.classList.toggle("open", locked); o.setAttribute("aria-hidden", String(!locked));
  $("shell").inert = locked;
  if (locked) { $("lockMsg").textContent = ""; $("lockPin").value = ""; setTimeout(() => $("lockPin").focus(), 50); }
}
$("lockForm").addEventListener("submit", async ev => {
  ev.preventDefault();
  if (lockBusy) return;
  const pin = $("lockPin").value;
  if (!pin) return;
  lockBusy = true; $("lockUnlock").disabled = true;
  try {
    const ok = await invoke("unlock", { pin });
    if (ok) paintLock(false); else { $("lockMsg").textContent = T.lockWrong; $("lockPin").value = ""; $("lockPin").focus(); }
  } catch (e) { toast(String(e), true); }
  lockBusy = false; $("lockUnlock").disabled = false;
});
// ---- usage statistics of the last seven days: a bar per day
async function paintUsage() {
  const box = $("usageDays"); if (!box) return;
  try {
    const u = await invoke("usage_stats", { days: 7 });
    const max = Math.max(1, ...u.days.map(d => d.sec));
    // the days in the interface's calendar and digits (Persian: the Persian calendar)
    const locale = getUI() === "fa" ? "fa-IR" : getUI() === "ru" ? "ru-RU" : "en-US";
    const dayName = (iso, style) => { try { return new Intl.DateTimeFormat(locale, style).format(new Date(`${iso}T12:00:00`)); } catch { return iso; } };
    box.innerHTML = u.days.map(d => `<div class="usage-day${d.sec ? " has" : ""}" title="${esc(dayName(d.day, { dateStyle: "medium" }))} · ${fmt(Math.round(d.sec / 6) / 10)} ${esc(T.usageMinutes)}"><i style="height:${Math.max(d.sec ? 8 : 0, Math.round(100 * d.sec / max))}%"></i><span>${esc(dayName(d.day, { day: "numeric" }))}</span></div>`).join("");
    const today = u.days.at(-1);
    const min = sec => fmt(Math.round(sec / 6) / 10);
    $("usageTotal").textContent = u.totalSec ? t("usageTotal", { min: min(u.totalSec), words: fmt(u.totalWords), days: fmt(u.daysUsed) }) + (today.sec ? ` · ${T.usageToday}: ${min(today.sec)} ${T.usageMinutes}, ${fmt(today.words)} ${T.usageWords}` : "") : T.usageNone;
  } catch { box.innerHTML = ""; }
}

// ---- updates: a check by hand and its result (the automatic check shows the same notice bar) ----
let updStatus = { state: "", text: "" };
async function updCheckNow() {
  updStatus = { state: "checking", text: "" }; paintUpdStatus();
  try { await invoke("update_check"); } catch (e) { updStatus = { state: "error", text: String(e) }; paintUpdStatus(); }  // the result arrives as an `update` message
}
// What the button of the updates card does in the current state: check, update (Windows: download, then
// install and restart), open the release page (Linux, macOS), or nothing while busy.
function updAction() {
  const win = st?.platform === "windows", s = updStatus.state;
  if (s === "found") return win ? { label: T.updUpdateNow, run: () => invoke("update_download") } : { label: T.updGet, run: () => invoke("update_open") };
  if (s === "downloading") return { label: `${T.updDownloading}${updStatus.total ? " " + Math.round(100 * updStatus.bytes / updStatus.total) + "%" : ""}`, busy: true };
  if (s === "ready") return win ? { label: T.updInstall, run: () => invoke("update_install") } : { label: T.updGet, run: () => invoke("update_open") };
  if (s === "checking") return { label: T.updChecking, busy: true };
  if (s === "installing") return { label: T.updInstalling || T.updInstall, busy: true };
  return { label: s === "error" ? T.updCheckAgain : T.updNow, run: updCheckNow };
}
function paintUpdButton() {
  const b = $("updNow"); if (!b) return;
  const a = updAction();
  b.textContent = a.label; b.disabled = !!a.busy; b.classList.toggle("mint", updStatus.state === "found" || updStatus.state === "ready");
}
/** A failed check whose cause is that there is no release to compare with — no manifest was published (a 404)
 *  or what came back is not a manifest: the running version is then the newest there is. Anything else (a
 *  request that could not be made, a broken manifest) is a real error and stays one. */
// "no release to compare with" is only a missing release file (HTTP 404); a network error is an error
const noRelease = text => /\b404\b|release manifest (is not json|has no version)/i.test(text || "");
// the result line: 'checking' neutral; 'none' — and a check that found no release to compare with — in mint
// with "You have the latest version" (report 112), for a check by hand and the automatic one alike; a real error in peach
function paintUpdStatus() {
  const el = $("updStatus"); if (!el) return;
  const tt = (k, v) => T[k].replace("{v}", v || ""), s = updStatus.state;
  const latest = s === "none" || (s === "error" && noRelease(updStatus.text));
  el.className = latest || s === "ready" || s === "found" ? "ok" : s === "error" ? "err" : "";
  el.title = s === "error" ? updStatus.text : "";
  el.textContent = s === "checking" ? T.updChecking : latest ? T.updLatest : s === "downloading" ? `${T.updDownloading} ${updStatus.total ? Math.round(100 * updStatus.bytes / updStatus.total) + "%" : ""}`
    : s === "found" ? tt("updFound", updStatus.text) : s === "ready" ? tt("updReady", updStatus.text) : s === "error" ? T.updErr : "";
  paintUpdButton();
}
function onUpdate(m) {
  updStatus = { state: m.state || "", text: m.text || "", bytes: m.bytes || 0, total: m.total || 0 };
  paintUpdStatus();
  const tt = (k, v) => T[k].replace("{v}", v || "");
  const act = fn => { const a = () => fn().catch(e => toast(`${e}`, true)); a.isUpdate = true; return a; };
  if (m.state === "found") {
    // Windows: the Update button downloads the installer (shown like a model download) and installs it silently
    if (st?.platform === "windows") showNotice(tt("updFound", m.text), T.updInstall, act(async () => { hideNotice(); showNotice(T.updDownloadStart, "", null); await invoke("update_download"); }));
    else showNotice(tt("updFound", m.text), T.updGet, act(() => invoke("update_open")));
  } else if (m.state === "downloading") {
    const p = m.total ? Math.min(100, 100 * m.bytes / m.total) : 5;
    $("dlbar").classList.add("show"); $("dlText").textContent = tt("updFound", m.text); $("dlPct").textContent = `${fmt(Math.round(p))}%`; $("dlFill").style.width = `${p}%`;
  } else if (m.state === "ready") {
    $("dlbar").classList.remove("show");
    if (st?.platform === "windows") { updStatus.state = "installing"; paintUpdStatus(); toast(T.updInstalling); act(() => invoke("update_install"))(); }
    else showNotice(tt("updReady", m.text), T.updGet, act(() => invoke("update_open")));
  } else if (m.state === "none") {
    $("dlbar").classList.remove("show");
    if (noticeAction?.isUpdate) hideNotice();
    toast(T.updLatest);
  }
  // a missing manifest (no release published yet) is said like 'none' — the latest version, no error; a request
  // that failed is an error, with its detail in the notice
  else if (m.state === "error") { $("dlbar").classList.remove("show"); if (noRelease(m.text)) toast(T.updLatest); else toast(`${T.updErr}: ${m.text}`, true); }
}
// Microphone: the input devices of the system (or a note that there is none), asked for again by the refresh buttons of Settings and the wizard
async function refreshMics() {
  try { st.mics = await invoke("mic_devices"); } catch (e) { toast(String(e), true); return; }
  if ($("settingsBody").querySelector(".psel[data-psel='micPick']")) renderSettings();
  if (wizardOpen()) fillWzMic();
}
function capture(key, btn) {
  btn.classList.add("capturing"); btn.querySelector("kbd").textContent = T.pressKeys;
  const done = () => { window.removeEventListener("keydown", onKey, true); renderSettings(); };
  const onKey = ev => {
    ev.preventDefault(); ev.stopPropagation();
    if (ev.key === "Escape") { done(); return; }
    if (ev.key === "Backspace" || ev.key === "Delete") { save({ [key]: "" }); done(); return; }
    if (["Shift", "Control", "Alt", "Meta", "OS", "AltGraph"].includes(ev.key)) return;
    const mods = [ev.shiftKey && "Shift", ev.ctrlKey && "Ctrl", ev.altKey && "Alt", ev.metaKey && "Meta"].filter(Boolean);
    const fkey = /^F([1-9]|1[0-2])$/.test(ev.code);  // a function key on its own is a shortcut too (Fn itself never reaches apps)
    if (!mods.length && !fkey) { toast("Ctrl / Alt / Shift + … · F1–F12", true); return; }
    const sc = [...mods, ev.code].join("+");
    save({ [key]: sc }); done();
  };
  window.addEventListener("keydown", onKey, true);
}
async function save(patch) {
  try {
    st.settings = await invoke("set_settings", { patch });
    if (patch.ui) setUI(patch.ui);
    if (patch.recordingsDir !== undefined) refreshVoices();
    // the phrase inputs already show what they saved; rebuilding the settings mid-typing would drop the
    // text of the field the user is typing into next
    const typing = Object.keys(patch).every(k => k === "spokenPhrases" || k === "voiceCmdPhrases");
    if (!typing) { applyTexts(); renderLangs(); applyTheme(); applyFont(); }
    if (viewName === "settings" && !typing) renderSettings();
  } catch (e) { toast(String(e), true); }
}

// ---- the transcript follows its newest line: off with the switch, or paused while the user has scrolled up ----
let followOn = (localStorage.getItem("talky.follow") ?? "1") === "1";
let followPaused = false;
function tBody() { return document.querySelector("#transcriptCard .t-body"); }
function followText() {
  const b = tBody();
  if (b && followOn && !followPaused) b.scrollTop = b.scrollHeight;
}
function paintFollow() { $("followBtn").setAttribute("aria-pressed", String(followOn)); $("followBtn").title = followOn ? T.followOn : T.followOff; }
$("followBtn").addEventListener("click", () => { followOn = !followOn; localStorage.setItem("talky.follow", followOn ? "1" : "0"); followPaused = false; paintFollow(); followText(); });
tBody().addEventListener("scroll", () => { const b = tBody(); followPaused = b.scrollHeight - b.scrollTop - b.clientHeight > 40; }, { passive: true });

// ---- the transcript card's actions ----
$("copyBtn").addEventListener("click", async () => { const text = transcript.text(); if (!text) return; try { await navigator.clipboard.writeText(text); toast(T.copied); } catch { toast("clipboard", true); } });
$("insertBtn").addEventListener("click", async () => {
  const text = transcript.text(); if (!text) { toast(T.nothing); return; }
  try { await invoke("insert_text", { text }); toast(T.inserted); } catch (e) { toast(String(e), true); }
});
// ---- export: the transcript as TXT, Markdown, Word, JSON (with the words' times), SRT, VTT, or copied with time stamps
wirePsel($("exportPsel"), (k, v) => exportAs(v));
const clock = sec => { const s = Math.max(0, Math.floor(sec || 0)); return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; };
/** The timed words of a paragraph: the recognised ones, or — after an edit — the edited text spread
 *  evenly over the time the paragraph takes (the edit has no times of its own). */
function timedWords(p) {
  if (!p.edited) return p.words || [];
  const text = (p.text || "").trim();
  if (!text) return [];
  const orig = p.words || [];
  const start = orig.length ? +orig[0].start || 0 : 0;
  const end = Math.max(orig.length ? +orig[orig.length - 1].end || 0 : 0, +p.durSec || 0, start + 1);
  const span = end - start, total = Math.max(1, text.length);
  let at = 0;
  const out = [];
  for (const part of text.split(/(\n+)/)) {
    if (!part) continue;
    if (/^\n+$/.test(part)) { out.push({ text: "\n", start, end: start }); continue; }
    for (const t of part.split(/\s+/).filter(Boolean)) {
      const s = start + span * at / total; at += t.length + 1;
      out.push({ text: t, start: s, end: start + span * Math.min(at, total) / total });
    }
  }
  return out;
}
function timedCues() {  // one list of cues over all paragraphs, each paragraph's time continuing after the previous one
  const out = []; let offset = 0;
  for (const p of transcript.paras) {
    const cues = buildCues(timedWords(p));
    for (const c of cues) out.push({ start: c.start + offset, end: c.end + offset, text: c.text });
    const last = Math.max(p.durSec || 0, ...(timedWords(p)).map(w => +w.end || 0));
    offset += last + 0.5;
  }
  return out;
}
function vttOf(cues) {
  const t = sec => srtTime(sec).replace(",", ".");
  return `WEBVTT\n\n${cues.map((c, i) => `${i + 1}\n${t(c.start)} --> ${t(c.end)}\n${c.text}\n`).join("\n")}`;
}
async function exportAs(fmt) {
  const text = transcript.text();
  if (!text) { toast(T.nothing, true); return; }
  const d = new Date(), p2 = n => String(n).padStart(2, "0");
  const stamp = `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}_${p2(d.getHours())}-${p2(d.getMinutes())}-${p2(d.getSeconds())}`;
  try {
    if (fmt === "copytime") {
      await navigator.clipboard.writeText(timedCues().map(c => `[${clock(c.start)}] ${c.text}`).join("\n"));
      toast(T.copied); return;
    }
    const lang = transcript.paras.filter(p => p.lang).at(-1)?.lang || null;
    if (fmt === "docx") {
      const paras = transcript.paras.map(p => [transcript.paraText(p).trim(), !!(p.lang && RTL.has(p.lang.split("-")[0]))]).filter(([t]) => t);
      await invoke("save_docx", { paras, stem: stamp, lang });
      toast(T.savedIn, false, () => showView("texts"), T.showTexts); return;
    }
    let content = text, ext = "txt";
    if (fmt === "json") {
      ext = "json";
      content = JSON.stringify({ created: d.toISOString(), text, paragraphs: transcript.paras.map(p => ({ lang: p.lang || "", text: transcript.paraText(p).trim(), words: timedWords(p).filter(w => w.text && w.text.trim() && w.text !== "\n").map(w => ({ text: w.text, start: +w.start || 0, end: +w.end || 0 })) })).filter(p => p.text) }, null, 1);
    } else if (fmt === "srt") { ext = "srt"; content = srtOf(timedCues()); }
    else if (fmt === "vtt") { ext = "vtt"; content = vttOf(timedCues()); }
    else if (fmt === "md") {
      // a document: its first sentence as the title, then the paragraphs
      ext = "md";
      const paras = transcript.paras.map(p => transcript.paraText(p).trim()).filter(Boolean);
      const sentence = (paras[0] || "").match(/^.*?[.!?…](?:\s|$)/);
      const title = ((sentence ? sentence[0] : paras[0] || "").trim().slice(0, 80)) || "Talky";
      content = `# ${title}\n\n${paras.join("\n\n")}\n`;
    }
    await saveText(content, ext, null, lang);
    toast(T.savedIn, false, () => showView("texts"), T.showTexts);
  } catch (e) { toast(String(e), true); }
}
$("saveBtn").addEventListener("click", async () => {
  const text = transcript.text(); if (!text) return;
  try { await saveText(text, "txt", null, transcript.paras.filter(p => p.lang).at(-1)?.lang || null); toast(T.savedIn, false, () => showView("texts"), T.showTexts); } catch (e) { toast(String(e), true); }
});
/** Writes a text into the texts folder under the local time stamp (the name of a second is never reused). */
async function saveText(text, ext = "txt", stem = null, lang = null) {
  const d = new Date(), p = n => String(n).padStart(2, "0");
  const name = stem || `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}_${p(d.getHours())}-${p(d.getMinutes())}-${p(d.getSeconds())}`;
  const path = await invoke("save_text_into", { text, stem: name, ext, lang });
  if (viewName === "texts") refreshTexts();
  return path;
}
$("editBtn").addEventListener("click", () => { editing = !editing; view.setEditing(editing); $("editBtn").textContent = editing ? T.doneEdit : T.edit; updateCount(); updateEmpty(); });
$("clearBtn").addEventListener("click", () => {
  if (editing) { view.setEditing(false); editing = false; $("editBtn").textContent = T.edit; }
  const prevParas = transcript.paras, prevRecId = recId, prevMeta = lastMeta;
  transcript.clear(); view.rebuild(); recId = 0; player.stop(); lastMeta = { lang: "", dur: 0 };
  setPill("", T.idle); updateCount(); updateEmpty();
  toast(T.cleared, false, () => {  // Undo: the cleared text (with its recordings' audio) comes back
    transcript.paras = prevParas; recId = prevRecId; lastMeta = prevMeta;
    view.rebuild(); updateCount(); updateEmpty(); paintMeta(); followText();
  });
});
$("openRecBtn").addEventListener("click", () => { showView("voices"); });
$("purgeBtn").addEventListener("click", async () => { if (!(await askConfirm(T.confirmPurge))) return; try { await invoke("delete_all_models"); await refreshState(); } catch (e) { toast(String(e), true); } });

// ---- boot ----
(async () => {
  try {
    setUI(localStorage.getItem("talky.ui") || "fa");
    await listen("talky", ev => onMsg(ev.payload));
    // files dropped on the window arrive as paths (the webview's own drop handling is off)
    try {
      await listen("tauri://drag-drop", ev => { const paths = ev.payload?.paths || []; if (paths.length) onDropped(paths); });
      await listen("tauri://drag-enter", () => { $("dropzone").classList.add("drag"); $("subDropzone").classList.add("drag"); });
      await listen("tauri://drag-leave", () => { $("dropzone").classList.remove("drag"); $("subDropzone").classList.remove("drag"); });
    } catch {}
    try { await currentWindow()?.onResized?.(() => paintMax()); } catch {}
    await refreshState();
    // the interface language saved in the settings wins over the window-side copy
    if (st.settings.ui && st.settings.ui !== getUI()) { setUI(st.settings.ui); await refreshState(); }
    paintRail(); refreshVoices().catch(() => {}); refreshTexts().catch(() => {});
    paintLock(await invoke("lock_state").catch(() => false));
    // end-to-end tests name files in TALKY_TEST_DROP: they are handled like a drop on the window
    try { const paths = await invoke("test_drop_paths"); if (paths.length) onDropped(paths); } catch {}
    if (!st.settings.onboarded) openWizard();
    setPill("", () => T.idle);
    updateCount(); updateEmpty(); paintAudioBtn(); drawWaveOnce();
  } catch (e) {
    document.body.textContent = "Talky failed to start: " + e;
  }
})();
