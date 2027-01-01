# پوشهٔ مدل‌ها / Models folder

این پوشه به‌طور پیش‌فرض **خالی** است و مدل‌ها (فایل‌های `*.tzf.gz` به‌همراه `tinylid.bin`،
`silero_vad.onnx` و `tinypar.tpar`) هنگام اولین استفاده از **منابع رسمی** دانلود،
اعتبارسنجی (امضای TZF1–TZF7) و در Cache Storage مرورگر ذخیره می‌شوند — فقط یک‌بار و برای همیشه.

منابع رسمی (به‌ترتیب تلاش):
1. `https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/` — مخزن رسمی HuggingFace
2. `https://dkaraush.github.io/tinyasr/models/` — آینهٔ GitHub Pages پروژه
3. پوشهٔ `models/` همین سایت (برای میزبانی خودتان) — **دقت:** اگر فایل موجود نباشد و هاستِ شما
   برای مسیرهای غایب صفحهٔ اصلی را با status 200 برگرداند (رفتار SPA در Cloudflare Pages)،
   برنامه به‌طور خودکار آن منبع را کنار می‌گذارد و از منبع بعدی استفاده می‌کند؛ پاسخ‌های HTML
   هرگز به‌عنوان مدل پذیرفته نمی‌شوند.

## میزبانی ۱۰۰٪ خودتان (اختیاری — مثلاً با Cloudflare R2)

1. فایل‌های مدل را از [مخزن رسمی](https://huggingface.co/TelegramMessenger/TinyASR/tree/main/models) بگیرید.
2. در یک باکت R2 (۱۰GB رایگان، بدون هزینهٔ ترافیک) آپلود کنید و Public Access + دامنهٔ سفارشی فعال کنید.
3. قانون CORS روی باکت:
```json
[{
  "AllowedOrigins": ["https://<your-site>.pages.dev", "https://<your-domain>"],
  "AllowedMethods": ["GET", "HEAD"],
  "AllowedHeaders": ["range", "content-type"],
  "MaxAgeSeconds": 86400
}]
```
4. در خود برنامه: **مدل‌ها → تنظیمات → آدرس منبع مدل‌ها → آدرس سفارشی** را انتخاب و آدرس باکت را بدهید.

همچنین می‌توانید فایل مدل (`.tzf` یا `.tzf.gz`) را از داخل خود برنامه
(**گزینه‌های بیشتر ← واردکردن فایل مدل**) مستقیم وارد کنید — همان اعتبارسنجی TZF اجرا می‌شود.

---

By default this folder is empty: models are fetched once from the official sources
(HuggingFace `TelegramMessenger/TinyASR`, then the GitHub Pages mirror), TZF-verified, and cached
in the browser's Cache Storage. The app never accepts an HTML/SPA-fallback response as a model,
and never re-downloads a cached model. See above for fully self-hosting the files on R2 or
importing a model file directly.
