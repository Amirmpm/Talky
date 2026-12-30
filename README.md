# تاکی Talky 🎙️

**تبدیل گفتار به نوشتار، ۱۰۰٪ داخل مرورگر** — ۷۵ زبان، کاملاً آفلاین و خصوصی.
ساخته‌شده بر پایهٔ پروژهٔ متنباز [tinyasr](https://github.com/dkaraush/tinyasr) (Apache-2.0) اثر dkaraush؛
مدل‌های رسمی از [TelegramMessenger/TinyASR](https://huggingface.co/TelegramMessenger/TinyASR) در HuggingFace.

> هیچ فایل صوتی یا متنی از دستگاه شما خارج نمی‌شود. میکروفون فقط با کلیک شما روشن می‌شود و
> بلافاصله بعد از توقف ضبط خاموش می‌شود. بعد از دانلود یک‌بارهٔ مدل‌ها، همه‌چیز آفلاین کار می‌کند.

## امکانات

- 🌍 ۷۵ زبان در ۳۷ بستهٔ مدل رسمی + تشخیص خودکار زبان گفتار (tinylid)
- ✅ پایپ‌لاین دانلود مطمئن: اعتبارسنجی امضای **TZF1–TZF7**، تلاش مجدد با backoff، لغو،
  تشخیص پاسخ‌های جعلی (مثل SPA-fallback کلادفلر) و بازیابی خودکار کش خراب
- 📱 رابط Studio دوزبانه (فا/EN، RTL/LTR): سند یکپارچهٔ قابل ویرایش، آرشیو ویس‌ها و یادداشت‌ها،
  جستجو، خروجی TXT/SRT/VTT/JSON، PWA قابل نصب، تم روشن/تاریک، فونت‌های فارسی + خمر + دوناگری
- 🌊 ویجت ضبط شناور با موج صدای **واقعی** (Web Audio API — همان MediaStream، بدون درخواست دوم میکروفون)
- 🧠 مدیریت مدل با ۹ وضعیت شفاف (not_downloaded / downloading / interrupted / failed / verified / loading / ready / unloading / corrupted) + تخلیهٔ خودکار RAM
- 🔒 حریم خصوصی مطلق: بدون سرور، بدون تحلیل رفتار، بدون ارسال صدا/متن

## انتشار در Cloudflare Pages از همین ریپوی GitHub (دیپلوی خودکار)

1. این ریپو را push کنید (یا fork کنید).
2. در داشبورد Cloudflare: **Workers & Pages → Create → Pages → Connect to Git** و این ریپو را انتخاب کنید.
3. تنظیمات Build:
   - **Framework preset:** `None`
   - **Build command:** *(خالی)*
   - **Build output directory:** `/`
4. **Save and Deploy** — تمام. هر push به شاخهٔ اصلی، خودکار منتشر می‌شود.
5. (اختیاری) از **Custom domains** دامنهٔ خودتان را وصل کنید.

آپلود مستقیم هم ممکن است: `npx wrangler pages deploy . --project-name=talky`
یا کشیدن پوشه در داشبورد Pages (Upload assets).

> فایل `_headers` صفحه، هدرهای COOP/COEP لازم برای موتور چندرشته‌ای WebAssembly را می‌فرستد؛
> اگر ایزوله‌سازی در دسترس نباشد، برنامه به‌طور خودکار تک‌رشته‌ای ادامه می‌دهد.

## مدل‌ها

مدل‌ها ۳۰ تا ۴۰ مگابایت به‌ازای هر زبان‌اند — بزرگ‌تر از سقف ۲۵MB «هر فایل» در Cloudflare Pages؛
بنابراین فقط یک‌بار از منابع رسمی (HuggingFace ← آینهٔ GitHub) دانلود و در مرورگر ذخیره می‌شوند.
برای میزبانی مدل‌ها روی زیرساخت خودتان (R2 یا هر هاست با CORS) راهنمای کامل در
[`models/README.md`](models/README.md) است و آدرس دلخواه از داخل خود برنامه
(**مدل‌ها ← تنظیمات**) تنظیم می‌شود؛ حتی می‌توانید فایل `.tzf` را مستقیم وارد کنید.

## ساختار

```
├── index.html          ← کل برنامه (موتور + رابط Studio)
├── sw.js               ← PWA + کش آفلاین + COI fallback
├── _headers            ← COOP/COEP برای Cloudflare Pages
├── manifest.webmanifest
├── wasm/               ← موتور WebAssembly (۴ فایل)
├── fonts/              ← وزیرمتن، اینتر، استعداد، شبنم، Noto خمر و دوناگری
├── assets/             ← لوگو، آیکون‌های PWA، تصویر خالی، بنر OG
├── models/             ← (اختیاری) مدل‌های میزبانی‌شدهٔ خودتان — توضیح داخلش
├── serve.py            ← سرور محلی با هدرهای COI برای توسعه/تست
└── LICENSE / NOTICE.md ← مجوز Apache-2.0 و اعتبار پروژهٔ اصلی
```

## توسعه و تست محلی

```bash
python3 serve.py 8766    # http://127.0.0.1:8766 — هدرهای COOP/COEP مثل محیط واقعی
```

## مجوز

- موتور و مدل‌ها: [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) — **Apache-2.0**
  (تغییرات این نسخه در [`NOTICE.md`](NOTICE.md))
- tinypar / tinylid / Silero VAD (MIT): جزو همان پروژه
- داده‌های آموزش: عمدتاً YODAS (CC BY 3.0)
