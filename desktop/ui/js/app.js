// Talky desktop — the window's logic. Shared modules (transcript model/renderer/player, i18n helpers,
// styles) are byte-identical copies of the web app's (desktop/sync.js); everything else talks to the Rust
// backend through Tauri commands and the `talky` event channel.
import { Transcript, TranscriptView, WordPlayer } from "../shared/transcript.js";
import { setUI, getUI, nextUI, isRTL, esc } from "../shared/i18n.js";

const { invoke } = window.__TAURI__.core;
const listen = window.__TAURI__.event.listen;
const dialog = window.__TAURI__.dialog;

// ---- texts (fa / en / ru); the first-run greeting stays "Hello" in every language ----
const S = {
  fa: {
    record: "شروع ضبط", stop: "توقف ضبط", cancelStart: "لغو", starting: "آماده‌سازی…", idle: "آماده", loading: "در حال بارگذاری مدل…",
    detected: "زبان: {lang} ({p}٪)", switching: "تعویض به {lang}…", unmodelled: "زبان {lang} ({p}٪) مدل ندارد؛ ادامه با {other}",
    noinstall: "مدل زبان {lang} نصب نیست؛ ادامه با {other}",
    finalizing: "پردازش نهایی با دقت بالاتر", done: "پایان · {w} · {t} ثانیه", recording: "در حال ضبط…",
    emptyTitle: "برای شروع صحبت، ضبط را بزنید", emptyDesc: "متن همین‌جا ظاهر می‌شود. روی هر کلمه بزنید تا همان لحظهٔ صدا پخش شود.",
    placeholder: "متن گفتار اینجا نمایش داده می‌شود…", insert: "درج در برنامهٔ دیگر", copy: "کپی", save: "ذخیره", edit: "ویرایش", doneEdit: "پایان ویرایش",
    clear: "پاک‌کردن", file: "پیاده‌سازی فایل", models: "مدل‌ها", settings: "تنظیمات",
    hint: "نگه‌داشتن {hold}: ضبط · {toggle}: شروع/توقف", copied: "کپی شد", inserted: "درج شد", cleared: "پاک شد",
    nothing: "متنی برای درج نیست", saved: "ذخیره شد", modelsTitle: "مدل‌های زبان", modelsSub: "هر بسته فقط وقتی شما بخواهید دانلود می‌شود و پیش از ذخیره اعتبارسنجی می‌شود.",
    storage: "فضای مصرف‌شده", download: "دانلود", remove: "حذف", downloading: "در حال دانلود…", verify: "تأییدشده",
    checking: "در حال بررسی…", unverified: "بدون هش مرجع", corrupted: "ناسالم", auxTitle: "فایل‌های کمکی (تشخیص زبان، نقطه‌گذاری، VAD)", purge: "حذف همهٔ مدل‌ها",
    source: "منبع: Hugging Face، سپس GitHub Pages (رسمی TinyASR)", settingsTitle: "تنظیمات", settingsSub: "همه‌چیز فقط روی همین دستگاه ذخیره می‌شود.",
    langLabel: "زبان گفتار", langAuto: "تشخیص خودکار (tinylid)", langHint: "در هر ضبط یک زبان تشخیص داده می‌شود.",
    mic: "میکروفون", micHint: "ورودی صدا برای ضبط؛ با Stereo Mix صدای در حال پخش روی کامپیوتر پیاده‌سازی می‌شود.", micDefault: "پیش‌فرض سیستم", micRefresh: "تازه‌سازی", noMic: "هیچ ورودی صدایی پیدا نشد", updAuto: "بررسی خودکار به‌روزرسانی", updAutoHint: "روزی یک‌بار وجود نسخهٔ جدید در GitHub بررسی می‌شود", updNow: "بررسی کن", updChecking: "در حال بررسی…", updNone: "آخرین نسخه در حال اجراست", updFound: "نسخهٔ {v} منتشر شده است", updReady: "نسخهٔ {v} آماده است", updInstall: "راه‌اندازی مجدد و به‌روزرسانی", updGet: "دریافت از صفحهٔ انتشار", updErr: "بررسی به‌روزرسانی ناموفق بود", updDownloading: "در حال دریافت به‌روزرسانی…", updVersion: "نسخه", updNoRelease: "نسخهٔ جدیدی پیدا نشد",
    finalPass: "پردازش نهایی با دقت بالاتر (beam 4)", finalPassHint: "کمی کندتر؛ متن نهایی را با زمینهٔ کامل دوباره رمزگشایی می‌کند.",
    holdKey: "میان‌بر «نگه‌دار برای ضبط»", holdKeyHint: "سراسری، در همهٔ برنامه‌ها؛ رها کردن کلید ضبط را پایان می‌دهد.",
    toggleKey: "میان‌بر «شروع/توقف»", toggleKeyHint: "سراسری؛ هر بار زدن، ضبط را شروع یا متوقف می‌کند.",
    pressKeys: "کلیدها را بزنید…", disable: "خاموش: Backspace", insertMode: "روش درج متن", insertModeHint: "«چسباندن» کلیپ‌بورد را موقتاً استفاده و سپس بازیابی می‌کند.",
    paste: "چسباندن (کلیپ‌بورد، با بازیابی)", type: "تایپ مستقیم", autoInsert: "پس از توقف، متن را در برنامهٔ قبلی درج کن",
    keepAudio: "نگه‌داشتن صدای ضبط (برای پخش کلمه)", closeToTray: "بستن پنجره، برنامه را در نوار سیستم نگه دارد",
    theme: "تم", system: "سیستم", light: "روشن", dark: "تیره", threads: "رشته‌های پردازش", auto: "خودکار",
    uiLang: "زبان رابط", flowBar: "نوار ضبط شناور", flowBarHint: "هنگام ضبط، یک نوار کوچک در پایین صفحه وضعیت را نشان می‌دهد و تمرکز صفحه‌کلید را نمی‌گیرد.",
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
    obInstalled: "نصب‌شده", openRec: "پوشهٔ ضبط‌ها", footLocal: "۱۰۰٪ لوکال — هیچ صدا یا متنی ارسال نمی‌شود",
    errStart: "خطا در شروع ضبط", confirmPurge: "همهٔ مدل‌های دانلودشده حذف شوند؟", confirmRemove: "مدل {name} حذف شود؟",
    sec: "{t} ثانیه", trayHint: "برای خروج، از منوی آیکون نوار سیستم «Quit» را بزنید.",
    files: "فایل صوتی (WAV)", fileBusy: "در حال پیاده‌سازی فایل…",
    needModel: "مدل «{file}» نصب نیست؛ از پنجرهٔ «مدل‌ها» دانلود کنید.", noticeInstall: "مدل زبان {lang} هنوز نصب نشده است", noticeNone: "برای شروع، یک مدل زبان دانلود کنید",
    pause: "توقف موقت", paused: "متوقف‌شده", resume: "ادامه", cancel: "لغو", retry: "تلاش دوباره", failed: "ناموفق", queued: "در صف", verifying: "در حال بررسی…",
    dlAgain: "دانلود دوباره", progress: "{mb} از {total} مگابایت", speed: "{s} بر ثانیه", eta: "{t} باقی‌مانده", etaMin: "{n} دقیقه",
    words: "{n} کلمه",
  },
  en: {
    record: "Start recording", stop: "Stop recording", cancelStart: "Cancel", starting: "Getting ready…", idle: "Ready", loading: "Loading the model…",
    detected: "Language: {lang} ({p}%)", switching: "Switching to {lang}…", unmodelled: "{lang} ({p}%) has no model; staying on {other}",
    noinstall: "The {lang} model is not installed; staying on {other}",
    finalizing: "Final pass (beam 4)", done: "Done · {w} · {t} s", recording: "Recording…",
    emptyTitle: "Press record and start speaking", emptyDesc: "Your words appear here. Click any word to hear that moment.",
    placeholder: "Your transcript appears here…", insert: "Insert into app", copy: "Copy", save: "Save", edit: "Edit", doneEdit: "Finish editing",
    clear: "Clear", file: "Transcribe file", models: "Models", settings: "Settings",
    hint: "Hold {hold} to record · {toggle} to start/stop", copied: "Copied", inserted: "Inserted", cleared: "Cleared",
    nothing: "Nothing to insert yet", saved: "Saved", modelsTitle: "Language models", modelsSub: "Each pack downloads only when you ask for it and is verified before it is stored.",
    storage: "Storage used", download: "Download", remove: "Remove", downloading: "Downloading…", verify: "Verified",
    checking: "Checking…", unverified: "No reference hash", corrupted: "Damaged", auxTitle: "Auxiliary files (language ID, punctuation, VAD)", purge: "Remove all models",
    source: "Sources: Hugging Face, then GitHub Pages (official TinyASR)", settingsTitle: "Settings", settingsSub: "Everything is stored on this device only.",
    langLabel: "Spoken language", langAuto: "Auto-detect (tinylid)", langHint: "One language is recognised per recording.",
    mic: "Microphone", micHint: "The audio input recordings use; with Stereo Mix, what the computer is playing is transcribed.", micDefault: "System default", micRefresh: "Refresh", noMic: "No audio input was found", updAuto: "Check for updates automatically", updAutoHint: "Once a day, GitHub is asked whether a newer version exists", updNow: "Check now", updChecking: "Checking…", updNone: "You have the latest version", updFound: "Version {v} is available", updReady: "Version {v} is ready", updInstall: "Restart to update", updGet: "Get it from the release page", updErr: "The update check failed", updDownloading: "Downloading the update…", updVersion: "Version", updNoRelease: "No new version was found",
    finalPass: "Higher-accuracy final pass (beam 4)", finalPassHint: "Slightly slower; re-decodes the final text with full context.",
    holdKey: "Hold-to-record shortcut", holdKeyHint: "Global, in every app; releasing the key ends the recording.",
    toggleKey: "Start/stop toggle shortcut", toggleKeyHint: "Global; each press starts or stops a recording.",
    pressKeys: "Press keys…", disable: "Off: Backspace", insertMode: "Text insertion", insertModeHint: "\"Paste\" borrows the clipboard and restores it afterwards.",
    paste: "Paste (clipboard, restored)", type: "Type directly", autoInsert: "After stopping, insert the text into the previous app",
    keepAudio: "Keep the recording (for word playback)", closeToTray: "Closing the window keeps Talky in the tray",
    theme: "Theme", system: "System", light: "Light", dark: "Dark", threads: "Engine threads", auto: "Automatic",
    uiLang: "Interface language", flowBar: "Floating recording bar", flowBarHint: "While recording, a small bar at the bottom of the screen shows the state without taking the keyboard focus.",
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
    obInstalled: "Installed", openRec: "Recordings folder", footLocal: "100% local — no audio or text ever leaves this device",
    errStart: "Could not start recording", confirmPurge: "Remove all downloaded models?", confirmRemove: "Remove the {name} model?",
    sec: "{t} s", trayHint: "To quit, use Quit in the tray icon menu.",
    files: "Audio file (WAV)", fileBusy: "Transcribing the file…",
    needModel: "The model \"{file}\" is not installed; download it from the Models window.", noticeInstall: "The {lang} model is not installed yet", noticeNone: "Download a language model to start",
    pause: "Pause", paused: "Paused", resume: "Resume", cancel: "Cancel", retry: "Retry", failed: "Failed", queued: "Queued", verifying: "Verifying…",
    dlAgain: "Download again", progress: "{mb} of {total} MB", speed: "{s}/s", eta: "{t} left", etaMin: "{n} min",
    words: "{n} words",
  },
  ru: {
    record: "Начать запись", stop: "Остановить запись", cancelStart: "Отмена", starting: "Подготовка…", idle: "Готово", loading: "Загрузка модели…",
    detected: "Язык: {lang} ({p}%)", switching: "Переключение на {lang}…", unmodelled: "Для языка {lang} ({p}%) нет модели; продолжаю на {other}",
    noinstall: "Модель языка {lang} не установлена; продолжаю на {other}",
    finalizing: "Финальная обработка (beam 4)", done: "Готово · {w} · {t} с", recording: "Запись…",
    emptyTitle: "Нажмите запись и начните говорить", emptyDesc: "Ваши слова появятся здесь. Нажмите на слово, чтобы услышать этот момент.",
    placeholder: "Здесь появится текст…", insert: "Вставить в приложение", copy: "Копировать", save: "Сохранить", edit: "Изменить", doneEdit: "Готово",
    clear: "Очистить", file: "Распознать файл", models: "Модели", settings: "Настройки",
    hint: "{hold} — удерживайте для записи · {toggle} — старт/стоп", copied: "Скопировано", inserted: "Вставлено", cleared: "Очищено",
    nothing: "Пока нечего вставлять", saved: "Сохранено", modelsTitle: "Языковые модели", modelsSub: "Каждый пакет загружается только по вашему запросу и проверяется перед сохранением.",
    storage: "Занято места", download: "Скачать", remove: "Удалить", downloading: "Загрузка…", verify: "Проверено",
    checking: "Проверка…", unverified: "Нет эталонного хеша", corrupted: "Повреждён", auxTitle: "Вспомогательные файлы (определение языка, пунктуация, VAD)", purge: "Удалить все модели",
    source: "Источники: Hugging Face, затем GitHub Pages (официальный TinyASR)", settingsTitle: "Настройки", settingsSub: "Всё хранится только на этом устройстве.",
    langLabel: "Язык речи", langAuto: "Автоопределение (tinylid)", langHint: "На каждую запись распознаётся один язык.",
    mic: "Микрофон", micHint: "Аудиовход для записи; со Stereo Mix распознаётся звук, который воспроизводит компьютер.", micDefault: "Системный по умолчанию", micRefresh: "Обновить", noMic: "Аудиовход не найден", updAuto: "Проверять обновления автоматически", updAutoHint: "Раз в день GitHub проверяется на наличие новой версии", updNow: "Проверить", updChecking: "Проверка…", updNone: "У вас последняя версия", updFound: "Доступна версия {v}", updReady: "Версия {v} готова", updInstall: "Перезапустить и обновить", updGet: "Скачать со страницы releases", updErr: "Не удалось проверить обновления", updDownloading: "Загрузка обновления…", updVersion: "Версия", updNoRelease: "Новая версия не найдена",
    finalPass: "Более точная финальная обработка (beam 4)", finalPassHint: "Немного медленнее; повторно распознаёт итоговый текст с полным контекстом.",
    holdKey: "Горячая клавиша «удерживать для записи»", holdKeyHint: "Глобальная, в любом приложении; отпускание клавиши завершает запись.",
    toggleKey: "Горячая клавиша «старт/стоп»", toggleKeyHint: "Глобальная; каждое нажатие начинает или останавливает запись.",
    pressKeys: "Нажмите клавиши…", disable: "Выкл.: Backspace", insertMode: "Вставка текста", insertModeHint: "«Вставить» временно использует буфер обмена и восстанавливает его.",
    paste: "Вставить (буфер обмена, с восстановлением)", type: "Печатать напрямую", autoInsert: "После остановки вставить текст в предыдущее приложение",
    keepAudio: "Сохранять запись (для воспроизведения слов)", closeToTray: "Закрытие окна сворачивает Talky в трей",
    theme: "Тема", system: "Системная", light: "Светлая", dark: "Тёмная", threads: "Потоки движка", auto: "Автоматически",
    uiLang: "Язык интерфейса", flowBar: "Плавающая панель записи", flowBarHint: "Во время записи небольшая панель внизу экрана показывает состояние, не забирая фокус клавиатуры.",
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
    obInstalled: "Установлено", openRec: "Папка записей", footLocal: "100% локально — ни звук, ни текст не покидают это устройство",
    errStart: "Не удалось начать запись", confirmPurge: "Удалить все скачанные модели?", confirmRemove: "Удалить модель {name}?",
    sec: "{t} с", trayHint: "Чтобы выйти, выберите Quit в меню значка в трее.",
    files: "Аудиофайл (WAV)", fileBusy: "Распознавание файла…",
    needModel: "Модель «{file}» не установлена; скачайте её в окне «Модели».", noticeInstall: "Модель языка {lang} ещё не установлена", noticeNone: "Скачайте языковую модель, чтобы начать",
    pause: "Пауза", paused: "Приостановлено", resume: "Продолжить", cancel: "Отмена", retry: "Повторить", failed: "Ошибка", queued: "В очереди", verifying: "Проверка…",
    dlAgain: "Скачать заново", progress: "{mb} из {total} МБ", speed: "{s}/с", eta: "осталось {t}", etaMin: "{n} мин",
    words: "{n} слов",
  },
};
let T = S.fa;
const t = (k, args = {}) => (T[k] ?? k).replace(/\{(\w+)\}/g, (_, n) => args[n] ?? "");
const fmt = n => getUI() === "fa" ? String(n).replace(/\d/g, d => "۰۱۲۳۴۵۶۷۸۹"[d]) : String(n);
/** "12 words" in the interface language, with the right plural form */
function wordsLabel(n) {
  const k = getUI();
  if (k === "en") return `${n} word${n === 1 ? "" : "s"}`;
  if (k === "ru") {
    const form = n % 10 === 1 && n % 100 !== 11 ? "слово" : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? "слова" : "слов";
    return `${n} ${form}`;
  }
  return t("words", { n: fmt(n) });
}
const mb = b => (b / 1e6).toFixed(1);

const $ = id => document.getElementById(id);
const transcript = new Transcript();
const view = new TranscriptView($("transcript"), { onWordClick: (pi, w) => player.play(pi, w) });
const player = new WordPlayer($("player"), view);
view.setModel(transcript);

let st = null, recording = false, starting = false, recId = 0, editing = false, fileBusy = false, highlight = null;
/** the downloads, keyed by pack file: { state, current, bytes, total, error, samples } */
const dl = new Map();
const langName = code => st?.langs.find(l => l.code === code)?.name || code || "";
const packOf = code => st?.packs.find(p => p.langs.includes(code));

window.addEventListener("error", ev => toast(String(ev.message || ev.error || "error"), true));
window.addEventListener("unhandledrejection", ev => toast(String(ev.reason?.message || ev.reason || "error"), true));
function toast(msg, err = false) {
  const el = $("toast"); el.textContent = msg; el.classList.toggle("err", err); el.classList.add("show");
  clearTimeout(toast.h); toast.h = setTimeout(() => el.classList.remove("show"), err ? 5000 : 2200);
}
/** the status pill; `text` may be a function so that it follows a change of interface language */
let pill = null;
function setPill(kind, text) {
  pill = { kind, text };
  const p = $("pill"); p.className = "live-pill" + (kind ? " " + kind : ""); $("pillText").textContent = typeof text === "function" ? text() : text;
}
const pretty = s => s ? s.split("+").join(" + ") : "—";

// ---- modals: keyboard friendly (focus moves in, Escape closes, Tab stays inside) ----
const MODALS = ["settingsModal", "modelsModal", "obModal"];
let lastFocus = null;
function openModal(id) {
  if (!MODALS.filter(m => $(m).classList.contains("open")).length) lastFocus = document.activeElement;
  const m = $(id); m.classList.add("open"); m.setAttribute("aria-hidden", "false");
  (m.querySelector(".modal-close:not([hidden])") || m.querySelector("button, select, input, [tabindex='0']"))?.focus();
}
function closeModal(id) {
  const m = $(id); m.classList.remove("open"); m.setAttribute("aria-hidden", "true");
  if (id === "settingsModal") $("settingsBody").dataset.open = "0";
  if (!MODALS.some(m => $(m).classList.contains("open")) && lastFocus?.focus) lastFocus.focus();
}
function topModal() {
  for (let i = MODALS.length - 1; i >= 0; i--) if ($(MODALS[i]).classList.contains("open")) return $(MODALS[i]);
  return null;
}
document.addEventListener("keydown", ev => {
  const m = topModal();
  if (!m) return;
  if (ev.key === "Escape" && m.id !== "obModal") { ev.preventDefault(); closeModal(m.id); return; }
  if (ev.key !== "Tab") return;
  const items = [...m.querySelectorAll("button, select, input, [tabindex='0']")].filter(el => !el.disabled && el.offsetParent !== null);
  if (!items.length) return;
  const first = items[0], last = items[items.length - 1];
  if (ev.shiftKey && document.activeElement === first) { ev.preventDefault(); last.focus(); }
  else if (!ev.shiftKey && document.activeElement === last) { ev.preventDefault(); first.focus(); }
  else if (!m.contains(document.activeElement)) { ev.preventDefault(); first.focus(); }
});

// ---- the "model not installed" offer ----
let noticeAction = null;
function showNotice(text, label, action) {
  $("noticeText").textContent = text;
  const b = $("noticeBtn"); b.textContent = label || ""; b.style.display = label ? "" : "none";
  noticeAction = action || null; $("notice").classList.add("show");
}
function hideNotice() { $("notice").classList.remove("show"); noticeAction = null; }
$("noticeBtn").addEventListener("click", () => noticeAction?.());
$("noticeClose").addEventListener("click", hideNotice);

function applyTexts() {
  T = S[getUI()] || S.fa;
  document.documentElement.lang = getUI(); document.documentElement.dir = isRTL() ? "rtl" : "ltr";
  $("uiBtn").textContent = { fa: "EN", en: "RU", ru: "فا" }[getUI()] || "EN";
  for (const [id, k] of [["fileBtn", "file"], ["modelsBtn", "models"], ["settingsBtn", "settings"], ["insertBtn", "insert"], ["copyBtn", "copy"], ["saveBtn", "save"], ["editBtn", editing ? "doneEdit" : "edit"], ["clearBtn", "clear"], ["purgeBtn", "purge"], ["obStart", "obStart"], ["obBack", "obBack"], ["obInstall", "download"], ["openRecBtn", "openRec"]]) {
    const el = $(id), span = el.querySelector(".lbl"); (span || el).textContent = T[k];
  }
  $("recordLbl").textContent = recording ? T.stop : starting ? T.cancelStart : T.record;
  if (pill) setPill(pill.kind, pill.text);
  $("emptyTitle").textContent = T.emptyTitle;
  $("emptyDesc").textContent = T.emptyDesc;
  $("transcript").dataset.placeholder = T.placeholder;
  $("footLeft").textContent = T.footLocal;
  $("brandSub").textContent = `v${st?.version ?? ""} · ${st?.platform ?? ""}`;
  $("modelsTitle").textContent = T.modelsTitle; $("modelsSub").textContent = T.modelsSub; $("storageLbl").textContent = T.storage;
  $("auxTitle").textContent = T.auxTitle; $("modelSrc").textContent = T.source;
  $("settingsTitle").textContent = T.settingsTitle; $("settingsSub").textContent = T.settingsSub;
  $("obHelloSub").textContent = T.wzHelloSub;
  $("obLight").textContent = T.wzLight; $("obDark").textContent = T.wzDark;
  $("obS2Title").textContent = T.wzS2Title; $("obS2Sub").textContent = T.wzS2Sub; $("obMicTitle").textContent = T.wzMicTitle; $("obMicSub").textContent = T.wzMicSub;
  $("obS3Title").textContent = T.wzS3Title; $("obS3Sub").textContent = T.wzS3Sub; $("obTryTitle").textContent = T.wzTryTitle; $("obTrySub").textContent = T.wzTrySub;
  $("obDoneTitle").textContent = T.wzDoneTitle; $("obDoneSub").textContent = T.wzDoneSub;
  renderObMic(); renderObTry(); renderObFooter();
  $("langSel").title = T.langLabel; $("langSel").setAttribute("aria-label", T.langLabel);
  const h = st?.settings;
  $("shortcutHint").innerHTML = h ? esc(T.hint).replace("{hold}", `<kbd>${esc(pretty(h.holdKey))}</kbd>`).replace("{toggle}", `<kbd>${esc(pretty(h.toggleKey))}</kbd>`) : "";
  if ($("settingsBody").dataset.open === "1") renderSettings();
  if ($("modelsModal").classList.contains("open")) renderModels();
  renderObStatus();
}
function applyTheme() {
  const pref = st?.settings.theme || "system";
  const dark = pref === "dark" || (pref === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);

function renderLangs() {
  const sel = $("langSel"); sel.innerHTML = "";
  const auto = document.createElement("option"); auto.value = "auto"; auto.textContent = T.langAuto; sel.append(auto);
  for (const l of st.langs) { const o = document.createElement("option"); o.value = l.code; o.textContent = l.name; sel.append(o); }
  sel.value = st.settings.lang;
  // the selected language's model is offered, never downloaded on its own
  const fixed = st.settings.lang !== "auto";
  const pack = fixed ? packOf(st.settings.lang) : null;
  if (pack && !pack.stored) showNotice(t("noticeInstall", { lang: langName(st.settings.lang) }), T.download, () => downloadPack(pack.file));
  else if (!st.packs.some(p => p.stored) && !dl.size) showNotice(T.noticeNone, T.models, () => openModels(null));
  else hideNotice();
}
$("langSel").addEventListener("change", async () => {
  const lang = $("langSel").value;
  st.settings = await invoke("set_settings", { patch: { lang } });
  renderLangs();
});

function updateCount() { $("count").textContent = fmt(transcript.wordCount()); }
function updateEmpty() {
  const has = transcript.paras.some(p => p.words.length || p.edited);
  $("empty").classList.toggle("hidden", has);
  $("transcript").classList.toggle("only-live", !has);
}
function updateRecordBtn() {
  const b = $("recordBtn");
  b.classList.toggle("is-recording", recording); b.classList.toggle("starting", starting && !recording);
  $("recordLbl").textContent = recording ? T.stop : starting ? T.cancelStart : T.record;
}
async function toggleRec() {
  if (recording || starting) { await invoke("stop_recording"); return; }  // a start that is still preparing is cancelled
  starting = true; updateRecordBtn();
  try { await invoke("start_recording", { lang: null }); }
  catch (e) { starting = false; toast(`${T.errStart}: ${e}`, true); updateRecordBtn(); }
}
$("recordBtn").addEventListener("click", toggleRec);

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
      recording = !!m.recording; if (!m.recording) { starting = false; if (obTryOn) obTryOn = false; }
      updateRecordBtn(); if (!m.recording) obTryEnded(); break;
    case "loading": setPill("", () => T.loading); break;
    case "recording": if (!recording) { recording = true; starting = false; updateRecordBtn(); } setPill("live", () => T.recording); break;
    case "detected": setPill("live", () => t("detected", { lang: langName(m.lang), p: fmt(Math.round(m.p * 100)) })); break;
    case "switching": setPill("live", () => t("switching", { lang: langName(m.lang) })); break;
    case "unmodelled": setPill("err", () => t("unmodelled", { lang: langName(m.lang), p: fmt(Math.round(m.p * 100)), other: langName(m.other) })); break;
    case "noinstall": setPill("err", () => t("noinstall", { lang: langName(m.lang), other: langName(m.other) })); break;
    case "finalizing": setPill("", () => T.finalizing); break;
    case "mic-level": obMicLevel(m.level); break;
    case "events":
      paraFor(m.id, m.lang);
      transcript.apply(m.events || [], { reset: !!m.reset });
      view.sync(); updateCount(); updateEmpty();
      break;
    case "level": drawLevel(m.level); break;
    case "progress": onProgress(m); break;
    case "download-state": onDownloadState(m); break;
    case "stopped": {
      const pi = transcript.paras.length - 1;
      if (m.path && pi >= 0) attachAudio(pi, m.path, m.dur);
      const n = transcript.wordCount();
      setPill(m.text ? "done" : "", m.text ? () => t("done", { w: wordsLabel(n), t: m.dur.toFixed(1) }) : () => T.idle);
      $("metaLang").textContent = langName(m.lang);
      $("metaDur").textContent = m.dur ? t("sec", { t: m.dur.toFixed(1) }) : "";
      break;
    }
    case "file-done": {
      fileBusy = false;
      transcript.newParagraph({ lang: m.lang, modelFile: null, audio: null, durSec: m.dur });
      transcript.apply([{ type: "commit", words: m.words }], {});
      view.rebuild(); updateCount(); updateEmpty();
      attachAudio(transcript.paras.length - 1, m.path, m.dur);
      setPill("done", () => t("done", { w: wordsLabel(m.words.length), t: m.dur.toFixed(1) }));
      $("metaLang").textContent = langName(m.lang);
      $("metaDur").textContent = t("sec", { t: m.dur.toFixed(1) });
      break;
    }
    case "update": onUpdate(m); break;
    case "need-model": onNeedModel(m); break;
    case "models": scheduleRefresh(); break;
    case "error": toast(String(m.text), true); setPill("err", String(m.text)); if (starting) { starting = false; updateRecordBtn(); } break;
  }
}
const hist = new Array(28).fill(0);
function drawLevel(level) {
  const c = $("wave"), g = c.getContext("2d"), W = c.width, H = c.height, n = hist.length, bw = W / n;
  g.clearRect(0, 0, W, H);
  hist.push(Math.min(1, (level || 0) * 6)); hist.shift();
  g.fillStyle = recording ? "#ef4444" : "#4f46e5";
  hist.forEach((v, i) => { const h = Math.max(3, v * H); g.globalAlpha = 0.3 + 0.7 * (i / n); g.fillRect(i * bw + 1, (H - h) / 2, bw - 2, h); });
  g.globalAlpha = 1;
}

// ---- downloads: progress, speed, remaining time; pause / resume / cancel / retry ----
function transferFor(file) {
  if (!dl.has(file)) dl.set(file, { state: "queued", current: "", bytes: 0, total: 0, error: "", samples: [] });
  return dl.get(file);
}
function onProgress(m) {
  const pct = m.total ? Math.min(100, Math.round(100 * m.bytes / m.total)) : null;
  if (m.file === "final" || m.file === "file") { setPill("", `${m.file === "final" ? T.finalizing : T.fileBusy} ${pct ?? ""}%`); return; }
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
  $("dlbar").classList.add("show");
  $("dlText").textContent = `${m.file !== key ? `${m.file} · ` : ""}${t("progress", { mb: mb(m.bytes), total: mb(m.total) })}`;
  $("dlPct").textContent = pct == null ? "" : `${pct}%`; $("dlFill").style.width = `${pct ?? 5}%`;
  renderModels(); renderObProgress();
}
function onDownloadState(m) {
  const d = transferFor(m.file);
  d.state = m.state; d.error = m.text || "";
  if (m.state === "queued" || m.state === "downloading") { d.samples = []; if (m.state === "downloading") d.current = ""; }
  if (m.state === "done" || m.state === "cancelled") { dl.delete(m.file); $("dlbar").classList.remove("show"); }
  if (m.state === "failed") toast(`${m.file}: ${d.error}`, true);
  renderModels(); renderObModel(); renderObStatus(); renderLangs(); scheduleRefresh();
}
function speedOf(d) {
  const s = d.samples;
  if (s.length < 2) return 0;
  const dt = (s[s.length - 1].t - s[0].t) / 1000;
  return dt > 0.15 ? Math.max(0, (s[s.length - 1].bytes - s[0].bytes) / dt) : 0;
}
const fmtSpeed = bps => bps >= 1e6 ? `${(bps / 1e6).toFixed(1)} MB/s` : `${Math.round(bps / 1e3)} KB/s`;
function fmtEta(sec) {
  if (!isFinite(sec) || sec < 0) return "";
  if (sec < 60) return t("eta", { t: `${Math.round(sec)} s` });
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
  if (starting) { starting = false; updateRecordBtn(); }
  openModels(highlight);
  toast(t("needModel", { file: m.file }), true);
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
  applyTexts(); renderLangs(); applyTheme(); renderModels(); renderObModel();  // the texts first: the lists are built from them
}
async function downloadPack(file) {
  try { await invoke("download_model", { file }); transferFor(file).state = "queued"; renderModels(); }
  catch (e) { toast(String(e), true); }
}
function packName(p) { return getUI() === "fa" ? p.fa : getUI() === "ru" ? p.en : p.en; }
async function removePack(file) {
  try { await invoke("delete_model", { file }); await refreshState(); } catch (e) { toast(String(e), true); }
}
function openModels(file) {
  highlight = file ?? null;
  renderModels(); openModal("modelsModal");
  if (highlight) $("modelGrid").querySelector(`[data-pack="${CSS.escape(highlight)}"]`)?.scrollIntoView({ block: "center" });
}
function renderModels() {
  if (!st) return;
  const total = st.aux.reduce((a, f) => a + f.bytes, 0) + st.packs.reduce((a, p) => a + p.bytes, 0);
  $("storageUsed").textContent = `${mb(total)} MB`;
  $("storageFill").style.width = `${Math.min(100, 100 * total / 2e9)}%`;
  $("storagePath").textContent = st.modelsDir;
  const card = (title, sub, size, inner, problem) => `<div class="model-card${problem ? " problem" : ""}${highlight && inner.data === highlight ? " highlight" : ""}" ${inner.data ? `data-pack="${esc(inner.data)}"` : ""}>
    <div class="model-card-head"><span class="model-name">${esc(title)}</span><span class="model-size">${esc(size)}</span></div>
    <div class="model-langs">${esc(sub)}</div>
    <div class="model-actions">${inner.body}</div>${problem ? `<div class="problem-text">${esc(problem)}</div>` : ""}</div>`;
  const badge = (state, text) => `<span class="badge-state ${state}">${esc(text)}</span>`;
  const btn = (label, attrs, primary) => `<button class="mini${primary ? " primary" : ""}" ${Object.entries(attrs).map(([k, v]) => `data-${k}="${esc(v)}"`).join(" ")}>${esc(label)}</button>`;
  $("modelGrid").innerHTML = st.packs.map(p => {
    const d = dl.get(p.file);
    const name = packName(p), size = `${p.mb} MB`;
    const pct = d && d.total ? `${fmt(Math.min(d.state === "downloading" ? 99 : 100, Math.round(100 * d.bytes / d.total)))}%` : "";
    let body;
    if (d && (d.state === "downloading" || d.state === "verifying")) {
      body = badge("downloading", d.state === "verifying" ? T.verifying : `${T.downloading}${pct ? " " + pct : ""}`) +
        `<div class="mprog">${esc(progressText(d))}</div>` + (d.state === "downloading" ? btn(T.pause, { pause: p.file }) : "") + btn(T.cancel, { cancel: p.file });
    } else if (d && d.state === "paused") {
      body = badge("paused", `${T.paused}${pct ? " · " + pct : ""}`) + `<div class="mprog">${esc(progressText(d))}</div>` + btn(T.resume, { resume: p.file }, true) + btn(T.cancel, { cancel: p.file });
    } else if (d && d.state === "failed") {
      body = badge("failed", T.failed) + `<div class="problem-text">${esc(d.error)}</div>` + btn(T.retry, { retry: p.file }, true) + btn(T.cancel, { cancel: p.file });
    } else if (d) {
      body = badge("downloading", T.queued) + btn(T.cancel, { cancel: p.file });
    } else if (p.stored && p.ok === false) {
      body = badge("failed", T.corrupted) + btn(T.dlAgain, { dl: p.file }, true) + btn(T.remove, { rm: p.file });
    } else if (p.stored) {
      body = badge(p.ok === null ? "checking" : "ready", p.ok === null ? T.checking : T.verify) + btn(T.remove, { rm: p.file });
    } else {
      body = btn(T.download, { dl: p.file }, true);
    }
    return card(name, `${p.langs.length} · ${p.file}`, size, { data: p.file, body }, p.problem);
  }).join("");
  $("auxGrid").innerHTML = st.aux.map(f => card(f.name, f.ok === false ? (f.problem || T.corrupted) : f.pinned ? T.verify : T.unverified, `${f.mb} MB`, { body: f.stored ? badge(f.ok === null ? "checking" : f.ok ? "ready" : "failed", f.ok === null ? T.checking : f.ok ? (f.pinned ? T.verify : T.unverified) : T.corrupted) : "" }, f.ok === false ? f.problem : null)).join("");
  // "download again" of a damaged file: the stored file is removed first, then the download starts
  $("modelGrid").querySelectorAll("[data-dl]").forEach(b => b.addEventListener("click", async () => {
    const file = b.dataset.dl;
    if (st.packs.find(p => p.file === file)?.ok === false) await removePack(file);
    downloadPack(file);
  }));
  $("modelGrid").querySelectorAll("[data-rm]").forEach(b => b.addEventListener("click", async () => {
    const p = st.packs.find(x => x.file === b.dataset.rm);
    if (p && !confirm(t("confirmRemove", { name: packName(p) }))) return;
    await removePack(b.dataset.rm);
  }));
  $("modelGrid").querySelectorAll("[data-pause]").forEach(b => b.addEventListener("click", () => invoke("pause_download", { file: b.dataset.pause })));
  $("modelGrid").querySelectorAll("[data-cancel]").forEach(b => b.addEventListener("click", () => invoke("cancel_download", { file: b.dataset.cancel })));
  for (const act of ["resume", "retry"]) $("modelGrid").querySelectorAll(`[data-${act}]`).forEach(b => b.addEventListener("click", () => downloadPack(b.dataset[act])));
}
// ---- onboarding (first run): the wizard — language and theme, the model and a microphone test, a first
// recording with the Flow Bar, done ----
const OB_PACKS = () => st.packs.slice(0, 40);
let obStep = 1, obMicTesting = false, obMicPeak = 0, obTryOn = false, obTryStarted = 0, obTryTimer = 0;
function obPage(n) {
  obStep = n;
  for (const i of [1, 2, 3, 4]) $(`obPage${i}`).classList.toggle("active", i === n);
  document.querySelectorAll("#obDots .dot-pill").forEach((d, i) => d.classList.toggle("active", i < n));
  $("obBack").style.visibility = n > 1 ? "visible" : "hidden";
  if (n === 2) fillObModels();
  renderObStatus();
}
function obModelReady() { return st.packs.find(p => p.stored && p.ok !== false); }
function renderObFooter() {
  const next = $("obStart");
  next.textContent = obStep === 4 ? T.obStart : obStep === 2 && !obModelReady() ? T.wzOpenModels : T.wzNext;
}
function fillObModels() {
  const sel = $("obModelSel"); const keep = sel.value; sel.innerHTML = "";
  for (const p of OB_PACKS()) { const o = document.createElement("option"); o.value = p.file; o.textContent = `${packName(p)} (${p.mb} MB)${p.stored ? ` — ${T.obInstalled}` : ""}`; sel.append(o); }
  sel.value = keep && st.packs.some(p => p.file === keep) ? keep : (st.packs.find(p => p.stored && p.ok !== false) || st.packs.find(p => [getUI()].some(l => p.langs.includes(l))) || st.packs.find(p => ["fa", "en", "ru"].some(l => p.langs.includes(l))) || st.packs[0]).file;
  renderObModel();
}
function renderObModel() {
  const p = st.packs.find(x => x.file === $("obModelSel").value); if (!p) return;
  $("obModelName").textContent = packName(p); $("obModelSize").textContent = `${p.mb} MB · ${p.file}`;
  const d = dl.get(p.file);
  const installed = p.stored && p.ok !== false;
  $("obInstall").disabled = installed || (!!d && d.state !== "paused" && d.state !== "failed");
  $("obInstall").textContent = installed ? T.obInstalled : d?.state === "paused" ? T.resume : d?.state === "failed" ? T.retry : T.download;
  renderObProgress();
}
function renderObProgress() {
  const p = st.packs.find(x => x.file === $("obModelSel").value); const d = p && dl.get(p.file);
  const active = d && ["downloading", "verifying", "paused"].includes(d.state);
  $("obProgress").classList.toggle("hidden", !active);
  $("obLoading").classList.toggle("hidden", !active);
  if (!active) { $("obProgressText").textContent = p && p.stored && p.ok !== false ? T.obInstalled : ""; return; }
  $("obProgressFill").style.width = `${d.total ? Math.min(100, 100 * d.bytes / d.total) : 5}%`;
  $("obProgressText").textContent = d.state === "paused" ? T.paused : progressText(d);
}
function renderObStatus() {
  if (!st || !$("obStatus")) return;
  const ready = obModelReady();
  $("obStatus").className = "ob-status" + (ready ? " ready" : " warn");
  $("obStatus").textContent = obStep === 2 ? (ready ? t("obReady", { name: packName(ready) }) : T.obNotReady) : "";
  renderObFooter();
}
// ---- the quick microphone test: the equalizer follows the loudness the backend reports
function renderObMic() {
  const b = $("obMicTest"); if (!b || !T) return;
  b.textContent = obMicTesting ? T.wzMicStop : T.wzMicStart;
  $("obMicEq").classList.toggle("on", obMicTesting);
}
async function obMicToggle() {
  if (obMicTesting) { await invoke("mic_test_stop"); return; }
  obMicTesting = true; obMicPeak = 0; $("obMicSub").textContent = T.wzMicSub; $("obMicSub").className = "box-sub";
  renderObMic();
  try { await invoke("mic_test_start"); } catch (e) { obMicTesting = false; $("obMicSub").textContent = `${e}`; renderObMic(); }
}
function obMicLevel(level) {
  if (level < 0) {  // the test ended: say whether a voice was heard
    obMicTesting = false; renderObMic();
    const heard = obMicPeak > 0.04;
    $("obMicSub").textContent = heard ? T.wzMicOk : T.wzMicNone;
    $("obMicSub").className = `box-sub ${heard ? "ok" : "warn"}`;
    return;
  }
  obMicPeak = Math.max(obMicPeak, level);
  document.querySelectorAll("#obMicEq span").forEach((bar, i) => {
    const v = Math.max(0.08, Math.min(1, level * (0.55 + 0.45 * Math.abs(Math.sin(performance.now() / 130 + i * 0.9)))));
    bar.style.transform = `scaleY(${v})`;
  });
}
// ---- the first recording: the real Flow Bar, the real transcript; the window comes back on the done page
function renderObTry() {
  const b = $("obTry"); if (!b || !T) return;
  b.textContent = obTryOn ? T.wzTryStop : T.wzTry;
  $("obFlowDemo").classList.toggle("hidden", !obTryOn);
  $("obHoldKey").textContent = pretty(st?.settings?.holdKey || ""); $("obToggleKey").textContent = pretty(st?.settings?.toggleKey || "");
  $("obFlowTxt").textContent = T.wzTryListening;
}
async function obTryToggle() {
  if (obTryOn) { await invoke("stop_recording"); return; }
  obTryOn = true; obTryStarted = performance.now(); renderObTry();
  closeModal("obModal");  // so the bar and the window are visible
  try { await invoke("start_recording", { lang: null }); } catch (e) { toast(`${T.errStart}: ${e}`, true); obTryOn = false; openModal("obModal"); renderObTry(); return; }
  obTryTimer = setInterval(() => {
    if (!obTryOn) return;
    const s = Math.floor((performance.now() - obTryStarted) / 1000);
    $("obFlowTime").textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
    if (s >= 6) { obTryOn = false; invoke("stop_recording"); }
  }, 250);
}
function obTryEnded() {  // the recording stopped: back to the wizard, on the done page
  if (!obTryOn && obStep !== 3) return;
  obTryOn = false; clearInterval(obTryTimer); renderObTry();
  if (!st.settings.onboarded && !$("obModal").classList.contains("open")) { openModal("obModal"); obPage(4); }
}
document.querySelectorAll("[data-ob-ui]").forEach(b => b.addEventListener("click", async () => {
  document.querySelectorAll("[data-ob-ui]").forEach(x => x.classList.toggle("selected", x === b));
  setUI(b.dataset.obUi); applyTexts();
  st.settings = await invoke("set_settings", { patch: { ui: b.dataset.obUi } });
  applyTexts(); renderLangs(); obPage(2);
}));
document.querySelectorAll("[data-ob-theme]").forEach(b => b.addEventListener("click", async () => {
  document.querySelectorAll("[data-ob-theme]").forEach(x => x.classList.toggle("selected", x === b));
  st.settings = await invoke("set_settings", { patch: { theme: b.dataset.obTheme } });
  $("obModal").querySelector(".ob-panel").dataset.theme = b.dataset.obTheme;
  applyTheme();
}));
$("obModelSel").addEventListener("change", renderObModel);
$("obInstall").addEventListener("click", () => downloadPack($("obModelSel").value));
$("obMicTest").addEventListener("click", obMicToggle);
$("obTry").addEventListener("click", obTryToggle);
$("obBack").addEventListener("click", () => obPage(Math.max(1, obStep - 1)));
$("obStart").addEventListener("click", async () => {
  if (obStep === 1) { obPage(2); return; }
  if (obStep === 2 && !obModelReady()) { highlight = null; openModal("modelsModal"); return; }  // the model manager downloads it
  if (obStep === 2) { obPage(3); return; }
  if (obStep === 3) { obPage(4); return; }
  st.settings = await invoke("set_settings", { patch: { onboarded: true } });
  closeModal("obModal"); renderLangs();
});

// `tone` names the pastel colour of a switch (and of the dot before its label): mint | lavender | peach | sky
const row = (label, hint, control, tone) => `<div class="setrow"><div class="lbl"><span>${tone ? `<i class="dot ${tone}"></i>` : ""}${esc(label)}</span>${hint ? `<small>${esc(hint)}</small>` : ""}</div>${control}</div>`;
function renderSettings() {
  const s = st.settings, body = $("settingsBody");
  // a pastel iOS-style switch: the hidden checkbox keeps the keyboard and screen-reader access of a plain one
  const chk = (key, on, tone = "mint") => `<label class="switch ${tone}"><input type="checkbox" data-k="${key}" ${on ? "checked" : ""}><span class="track"><span class="thumb"></span></span></label>`;
  const sel = (key, val, opts) => `<select class="styled-select" data-k="${key}">${opts.map(([v, l]) => `<option value="${esc(v)}" ${v === val ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  const key = (k, v) => `<div class="shortcut-row"><button class="keybtn" data-cap="${k}">${esc(pretty(v))}</button><small>${esc(T.disable)}</small></div>`;
  body.innerHTML =
    row(T.uiLang, "", sel("ui", s.ui, [["fa", "فارسی"], ["en", "English"], ["ru", "Русский"]])) +
    row(T.langLabel, T.langHint, sel("lang", s.lang, [["auto", T.langAuto], ...st.langs.map(l => [l.code, l.name])])) +
    row(T.mic, T.micHint, micPick(s.mic)) +
    row(T.finalPass, T.finalPassHint, chk("finalPass", s.finalPass, "mint"), "mint") +
    row(T.holdKey, T.holdKeyHint, key("holdKey", s.holdKey)) +
    row(T.toggleKey, T.toggleKeyHint, key("toggleKey", s.toggleKey)) +
    row(T.insertMode, T.insertModeHint, sel("insertMode", s.insertMode, [["paste", T.paste], ["type", T.type]])) +
    row(T.autoInsert, "", chk("autoInsert", s.autoInsert, "sky"), "sky") +
    row(T.flowBar, T.flowBarHint, chk("flowBar", s.flowBar, "lavender"), "lavender") +
    row(T.keepAudio, "", chk("keepAudio", s.keepAudio, "peach"), "peach") +
    row(T.closeToTray, T.trayHint, chk("closeToTray", s.closeToTray, "mint"), "mint") +
    row(T.updAuto, T.updAutoHint, `<div class="upd-box">${chk("updatesAuto", s.updatesAuto, "sky")}<button class="mini" id="updNow" type="button">${esc(T.updNow)}</button><small id="updStatus" role="status" aria-live="polite"></small></div>`, "sky") +
    row(T.theme, "", sel("theme", s.theme, [["system", T.system], ["light", T.light], ["dark", T.dark]])) +
    row(T.threads, "", sel("threads", String(s.threads), [["0", T.auto], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4"]]));
  body.querySelectorAll("input[data-k]").forEach(el => el.addEventListener("change", () => save({ [el.dataset.k]: el.checked })));
  paintDots();

  body.querySelectorAll("select[data-k]").forEach(el => el.addEventListener("change", () => save({ [el.dataset.k]: el.dataset.k === "threads" ? +el.value : el.value })));
  body.querySelectorAll("button[data-cap]").forEach(b => b.addEventListener("click", () => capture(b.dataset.cap, b)));
  const refresh = body.querySelector("#micRefresh");
  if (refresh) refresh.addEventListener("click", refreshMics);
  const now = body.querySelector("#updNow");
  if (now) now.addEventListener("click", updCheckNow);
  paintUpdStatus();
}
// ---- updates: a check by hand and its result (the automatic check shows the same notice bar) ----
let updStatus = { state: "", text: "" };
async function updCheckNow() {
  const b = $("updNow"); if (b) b.disabled = true;
  try { await invoke("update_check"); } catch {}  // the result arrives as an `update` message
  if (b) b.disabled = false;
}
function paintUpdStatus() {
  const el = $("updStatus"); if (!el) return;
  const t = (k, v) => T[k].replace("{v}", v || "");
  el.className = updStatus.state === "error" ? "err" : updStatus.state === "ready" || updStatus.state === "found" ? "ok" : "";
  el.textContent = updStatus.state === "checking" ? T.updChecking : updStatus.state === "none" ? T.updNone : updStatus.state === "downloading" ? `${T.updDownloading} ${updStatus.total ? Math.round(100 * updStatus.bytes / updStatus.total) + "%" : ""}`
    : updStatus.state === "found" ? t("updFound", updStatus.text) : updStatus.state === "ready" ? t("updReady", updStatus.text) : updStatus.state === "error" ? (/valid release JSON|404|not found|release/i.test(updStatus.text) ? T.updNoRelease : T.updErr) : "";
}
function onUpdate(m) {
  updStatus = { state: m.state || "", text: m.text || "", bytes: m.bytes || 0, total: m.total || 0 };
  paintUpdStatus();
  const t = (k, v) => T[k].replace("{v}", v || "");
  const act = fn => { const a = () => fn().catch(e => toast(`${e}`, true)); a.isUpdate = true; return a; };
  if (m.state === "ready") showNotice(t("updReady", m.text), T.updInstall, act(() => invoke("update_install")));
  else if (m.state === "found" && st?.platform !== "windows") showNotice(t("updFound", m.text), T.updGet, act(() => invoke("update_open")));
  else if (m.state === "none") { if (noticeAction?.isUpdate) hideNotice(); toast(T.updNone); }
  // a missing manifest (no published update yet) or a failed request: said in the user's words, the detail stays in the log
  else if (m.state === "error") toast(/valid release JSON|404|not found|release/i.test(m.text || "") ? T.updNoRelease : `${T.updErr}: ${m.text}`, true);
}
// The pastel dot before a switched setting is coloured while the switch is on (as the switch's own colour).
function paintDots() {
  document.querySelectorAll("#settingsBody .setrow, #settingsBody .setrow").forEach(r => {
    const input = r.querySelector("input[data-k]"), dot = r.querySelector(".lbl .dot");
    if (input && dot) dot.classList.toggle("on", input.checked);
  });
}
// Settings → Microphone: the input devices of the system (or a note that there is none) and a refresh button
function micPick(current) {
  const options = (st.mics || []).map(name => `<option value="${esc(name)}" ${name === current ? "selected" : ""}>${esc(name)}</option>`).join("");
  return `<div class="mic-pick"><select class="styled-select" data-k="mic" ${st.mics && !st.mics.length ? "disabled" : ""}><option value="">${esc(T.micDefault)}</option>${options}</select>` +
    (st.mics && !st.mics.length ? `<small class="mic-none">${esc(T.noMic)}</small>` : "") + `<button class="mini" id="micRefresh" title="${esc(T.micRefresh)}">↻</button></div>`;
}
async function refreshMics() {
  st.mics = await invoke("mic_devices");
  const body = $("settingsBody");
  if (body.querySelector("select[data-k='mic']")) renderSettings();
}
function capture(key, btn) {
  btn.classList.add("capturing"); btn.textContent = T.pressKeys;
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
    applyTexts(); renderLangs(); applyTheme();
  } catch (e) { toast(String(e), true); }
  renderSettings();
}

// ---- toolbar ----
$("copyBtn").addEventListener("click", async () => { const text = transcript.text(); if (!text) return; try { await navigator.clipboard.writeText(text); toast(T.copied); } catch { toast("clipboard", true); } });
$("insertBtn").addEventListener("click", async () => {
  const text = transcript.text(); if (!text) { toast(T.nothing); return; }
  try { await invoke("insert_text", { text }); toast(T.inserted); } catch (e) { toast(String(e), true); }
});
$("saveBtn").addEventListener("click", async () => {
  const text = transcript.text(); if (!text) return;
  try {
    const path = await dialog.save({ defaultPath: "talky-transcript.txt", filters: [{ name: "Text", extensions: ["txt"] }] });
    if (path) { await invoke("save_text", { path, text }); toast(T.saved); }
  } catch (e) { toast(String(e), true); }
});
$("editBtn").addEventListener("click", () => { editing = !editing; view.setEditing(editing); $("editBtn").textContent = editing ? T.doneEdit : T.edit; updateCount(); updateEmpty(); });
$("clearBtn").addEventListener("click", () => { if (editing) { view.setEditing(false); editing = false; $("editBtn").textContent = T.edit; } transcript.clear(); view.rebuild(); recId = 0; player.stop(); setPill("", T.idle); $("metaLang").textContent = ""; $("metaDur").textContent = ""; updateCount(); updateEmpty(); toast(T.cleared); });
$("fileBtn").addEventListener("click", async () => {
  if (fileBusy) return;
  try {
    const path = await dialog.open({ multiple: false, filters: [{ name: T.files, extensions: ["wav"] }] });
    if (!path) return;
    fileBusy = true; setPill("", T.fileBusy);
    await invoke("transcribe_file", { path });
  } catch (e) { fileBusy = false; toast(String(e), true); }
});
$("openRecBtn").addEventListener("click", () => invoke("open_recordings").catch(e => toast(String(e), true)));
$("uiBtn").addEventListener("click", () => save({ ui: nextUI() }));
$("modelsBtn").addEventListener("click", () => openModels(null));
$("settingsBtn").addEventListener("click", () => { $("settingsBody").dataset.open = "1"; renderSettings(); openModal("settingsModal"); });
$("purgeBtn").addEventListener("click", async () => { if (!confirm(T.confirmPurge)) return; try { await invoke("delete_all_models"); await refreshState(); } catch (e) { toast(String(e), true); } });
document.querySelectorAll(".modal-close").forEach(b => b.addEventListener("click", () => closeModal(b.dataset.close)));
document.querySelectorAll(".modal-backdrop").forEach(m => m.addEventListener("click", ev => { if (ev.target === m && m.id !== "obModal") closeModal(m.id); }));

// ---- boot ----
(async () => {
  try {
    setUI(localStorage.getItem("talky.ui") || "fa");
    await listen("talky", ev => onMsg(ev.payload));
    await refreshState();
    // the interface language saved in the settings wins over the window-side copy
    if (st.settings.ui && st.settings.ui !== getUI()) { setUI(st.settings.ui); await refreshState(); }
    if (st.settings.onboarded) closeModal("obModal"); else { obPage(1); openModal("obModal"); }
    setPill("", () => T.idle);
  } catch (e) {
    document.body.textContent = "Talky failed to start: " + e;
  }
})();
