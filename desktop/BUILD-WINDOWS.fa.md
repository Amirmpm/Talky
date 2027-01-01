# ساخت نسخهٔ ویندوز تاکی روی کامپیوتر خودتان

با این راهنما می‌توانید همان فایل نصب ویندوز را روی کامپیوتر شخصی خودتان بسازید. به حقوق مدیر (Administrator) نیاز نیست؛ فقط یک بار باید ابزارها را نصب کنید.

## ۱) ابزارهای لازم (فقط یک بار)

| ابزار | از کجا | نکته |
|---|---|---|
| Git | https://git-scm.com/download/win | با گزینه‌های پیش‌فرض نصب شود |
| Rust | https://rustup.rs | همان گزینهٔ پیش‌فرض را انتخاب کنید (`stable-x86_64-pc-windows-msvc`) |
| Visual Studio Build Tools | https://visualstudio.microsoft.com/visual-studio-build-tools/ | در نصب‌کننده، گزینهٔ **Desktop development with C++** را تیک بزنید (حدود ۷ گیگابایت فضا) |
| Node.js 22 | https://nodejs.org (نسخهٔ LTS) | با گزینه‌های پیش‌فرض نصب شود |
| WebView2 Runtime | در ویندوز ۱۱ و ویندوز ۱۰ به‌روز از قبل هست | اگر نبود: https://developer.microsoft.com/microsoft-edge/webview2/ |

بعد از نصب، پنجرهٔ PowerShell را ببندید و دوباره باز کنید تا ابزارها شناخته شوند.

بررسی نصب: در PowerShell این سه فرمان را بزنید؛ هر کدام باید یک شمارهٔ نسخه نشان دهد:

```powershell
rustc --version
node --version
git --version
```

## ۲) گرفتن کد و ساخت

PowerShell را باز کنید و این سه خط را پشت‌سرهم اجرا کنید:

```powershell
git clone https://github.com/Amirmpm/Talky.git
cd Talky
powershell -ExecutionPolicy Bypass -File desktop\build-windows.ps1
```

- بار اول کمی طول می‌کشد (۱۰ تا ۳۰ دقیقه، بسته به سرعت اینترنت و کامپیوتر)، چون اجزای Rust دانلود و کامپایل می‌شوند. دفعه‌های بعد چند دقیقه است.
- اگر کد را قبلاً گرفته‌اید، به‌جای `clone` فقط وارد پوشه بروید و آخرین تغییرات را بگیرید:

```powershell
cd Talky
git pull
powershell -ExecutionPolicy Bypass -File desktop\build-windows.ps1
```

## ۳) خروجی

پس از پایان، مسیر فایل نصب نشان داده می‌شود و پوشهٔ آن باز می‌شود:

```
Talky\desktop\src-tauri\target\release\bundle\nsis\Talky_<نسخه>_x64-setup.exe
```

همین فایل را می‌توانید روی هر ویندوز ۶۴ بیتی اجرا کنید. خود برنامهٔ بدون نصب هم اینجا است:

```
Talky\desktop\src-tauri\target\release\talky.exe
```

برای ساخت و نصب و اجرای پشت‌سرهم:

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build-windows.ps1 -Run
```

## نکته‌ها

- **SmartScreen**: نسخه‌ای که خودتان می‌سازید امضای دیجیتال ندارد، پس ویندوز بار اول هشدار می‌دهد: «More info» و سپس «Run anyway».
- **به‌روزرسانی خودکار**: فقط نسخه‌های رسمی (ساخته‌شده در GitHub) امضای به‌روزرسانی دارند. نسخهٔ ساخته‌شده روی کامپیوتر شما به‌درستی نصب و کار می‌کند، ولی فایل به‌روزرسانی ندارد.
- مدل‌های زبان در فایل نصب نیستند؛ خود برنامه هنگام اولین استفاده آن‌ها را از منبع رسمی دانلود می‌کند (داخل برنامه، بخش «مدل‌ها»).
- اگر خطای `link.exe`، `MSVC` یا `Windows SDK` دیدید، یعنی Visual Studio Build Tools با گزینهٔ **Desktop development with C++** نصب نشده است.
- اگر خطا گفت Rust از نسخهٔ GNU استفاده می‌کند، این را اجرا کنید و دوباره بسازید:

```powershell
rustup default stable-x86_64-pc-windows-msvc
```
