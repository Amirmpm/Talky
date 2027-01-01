# تاکی Talky

تغییرنامۀ این پروژه:

این سایت، نسخهٔ شخصی‌شدهٔ صفحهٔ وبِ پروژهٔ **[tinyasr](https://github.com/dkaraush/tinyasr)**
اثر **dkaraush** (مجوز Apache License 2.0) است.

قطعات تغییرنخورده (کپی بایت‌به‌بایت از upstream (نسخهٔ ۲: همان چهار اسکریپت بدون تغییر)):

- موتور WebAssembly (`web/wasm/tinyasr*.wasm`)
- اسکریپت‌های موتور داخل `web/index.html`: `threads-src`، `worker-src` (به‌جز افزودهٔ مشخص‌شدهٔ `unload` برای تخلیهٔ مدل از RAM)، `helper-src`، `lid-src`
- فهرست مدل‌ها (`MODELS`)، نگاشت تشخیص زبان (`MODEL_OF`) و منطق ضبط/تشخیص زبان

قطعات افزوده یا بازطراحی‌شده:

- رابط کاربری دوزبانه (فارسی/انگلیسی) با طراحی Studio و امکانات جدید (آرشیو، سند یکپارچه، ویجت ضبط شناور)
- کش مدل‌ها در Cache Storage (دانلود فقط یک‌بار + کارکرد آفلاین)
- PWA (نصب‌پذیری + کش آفلاین برنامه)
- خروجی TXT / SRT / VTT / JSON، تاریخچه، جستجو، موج‌نگار و …

مدل‌های گفتار (فایل‌های `.tzf`) و اجزای `tinylid` / `tinypar` / `silero_vad` متعلق به پروژهٔ tinyasr
هستند و به‌طور پیش‌فرض از آینهٔ رسمی آن پروژه بارگیری می‌شوند؛ داده‌های آموزش مدل‌ها عمدتاً
YODAS (مجوز CC BY 3.0) است.

## LICENSE / NOTICE (English)

This project is a personalized edition of the web demo of [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr)
(Apache License 2.0). The wasm engine files, the engine worker scripts embedded in `web/index.html`
(`threads-src`, `worker-src` except the marked `unload` addition, `helper-src`, `lid-src`), the model
list and the recognition logic are copied from upstream. The UI, model caching layer, PWA support and
export/history features are new. Speech models (`.tzf` files) and `tinylid` / `tinypar` / `silero_vad`
belong to the tinyasr project and are by default fetched from its official mirror; training data is
mostly YODAS (CC BY 3.0).

## Fonts bundled with the desktop app
All four are published under the SIL Open Font License 1.1 (https://openfontlicense.org/).

- **Inter** — © 2016 The Inter Project Authors (Rasmus Andersson), https://github.com/rsms/inter. Latin and Cyrillic subsets.
- **Vazirmatn** — © 2015 The Vazirmatn Project Authors (Saber Rastikerdar), https://github.com/rastikerdar/vazirmatn-font.
- **Shabnam** — © 2014 The Shabnam Project Authors (Saber Rastikerdar), https://github.com/rastikerdar/shabnam-font.
- **Estedad** — © 2024 The Estedad Project Authors (Amin Abedi), https://github.com/aminabedi68/Estedad.
