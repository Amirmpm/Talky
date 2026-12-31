# Talky — gizli konuşmadan yazıya

**Talky**, konuşmayı tamamen cihazınızın üzerinde yazıya döker. Açık kaynak [TinyASR](https://github.com/dkaraush/tinyasr) motorunun (Apache-2.0) WebAssembly sürümünü tarayıcınızda çalıştırır: hiçbir ses, metin veya kişisel veri bilgisayarınızdan ayrılmaz.

**Canlı:** **https://talky.kanar.ir/** · Cloudflare Pages aynası: https://talky-ddm.pages.dev/

| | |
|---|---|
| Diller | 37 resmî TinyASR paketinde 75 dil ve yazı sistemi (önce Farsça, İngilizce ve Rusça; tam liste uygulamada) |
| İşleme | %100 yerel — tarayıcıda WebAssembly, hiçbir şey yüklenmez |
| Modeller | paket başına ~30–38 MB; bir kez indirilir, doğrulanır ve çevrimdışı kullanım için saklanır |
| Sözcük düzeyinde dinleme | Herhangi bir sözcüğe tıklayın, kaydın o anını dinleyin |
| Gizlilik | Hesap yok, telemetri yok, üçüncü taraf betik yok |

![Talky kullanımı: kaydedin, canlı metni okuyun, bir sözcüğe tıklayarak dinleyin](docs/assets/talky-usage.gif)

## Bu README'nin dilleri

[English](README.md) · [فارسی](README.fa.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [हिन्दी](README.hi.md) · **Türkçe** · [中文](README.zh.md)

## Özellikler

- **Canlı yazıya döküm** resmî TinyASR akış motoruyla: sözcükler konuşurken belirir, her cümle tam bağlamla yeniden çözümlenir ve son metin noktalama, büyük harf ve sözcük başına zaman damgaları içerir.
- **Otomatik dil algılama** (tinylid) veya seçtiğiniz sabit dil; Farsça, İngilizce ve Rusça tek tıkla.
- **Sözcük düzeyinde ses çalma** — kaydın o sözcüğün tam zaman damgasından çalması için bir sözcüğe tıklayın; geçerli sözcük vurgulanır.
- **Ses ve video dosyaları** — yazıya dökmek için dosyayı sayfaya bırakın (sınırlı bellek; bir saatlik dosyalar sorun değildir).
- Kaydurma durduktan sonra **isteğe bağlı daha yüksek doğruluklu son geçiş** (beam 4).
- **Kitaplık** — kayıtlar ve metinler cihazınızda kalır; düzenleme, arama, kopyalama, paylaşma ve TXT / SRT / VTT / JSON dışa aktarma.
- **Model yöneticisi** — kullanılan alan, paketleri kaldırma, `.tzf` model dosyası içe aktarma, indirme kaynağını seçme.
- **Çevrimdışı** — model bir kez kaydedildikten sonra Talky internet olmadan çalışır; PWA olarak kurulabilir.
- **Temalar** (açık/koyu), Farsça ve İngilizce arayüz, değiştirilebilir klavye kısayolları.
- **Masaüstü ve Android uygulamaları** — [Masaüstü ve mobil](#masaüstü-ve-mobil) bölümüne bakın.

## Talky resmî demo kadar hızlı neden

Talky, resmî TinyASR web demosuyla birebir aynı WebAssembly ikililerini ve worker betiklerini (bayt bayt aynı, sha256 ile doğrulanmış), aynı model dosyalarını ve aynı ses hattını kullanır; bu yüzden metinler aynıdır ve tanıma hızı da aynıdır. Aynı makinede yapılan kontrollü karşılaştırmada (aynı dosya, aynı model, aynı tarayıcı) motor Talky'de 16,9×, demoda 16,1× gerçek zaman faktörüne ulaştı. Talky'nin önceki sürümleri yavaş görünüyordu çünkü süsleyici CSS animasyonları tarayıcının birleştiricisini meşgul edip motorun iş parçacıklarını işlemcisiz bırakıyordu; artık Talky boşta hiçbir şey yapmaz (ölçüldü: 3 saniyede 0 ms CPU). Ayrıntılar: [EXECUTION_LOG.md](docs/engineering/EXECUTION_LOG.md), [TEST_RESULTS.md](docs/engineering/TEST_RESULTS.md).

## Kullanım

1. https://talky.kanar.ir/ adresini açın ve konuşulan dili seçin (veya *Otomatik algıla*'yı bırakın). Dil paketi (~35 MB) bir kez indirilir ve saklanmadan önce doğrulanır.
2. **Kaydı başlat**'a (veya `R`) basın ve konuşun. Durdurmak için yeniden basın. `P` duraklatır.
3. Kaydın o bölümünü dinlemek için metindeki herhangi bir sözcüğe tıklayın.
4. Araç çubuğundan metni düzenleyin, kopyalayın, paylaşın veya dışa aktarın.

**Tarayıcı gereksinimleri:** WebAssembly ve AudioWorklet destekli güncel bir Chrome, Edge, Firefox veya Safari. Çok iş parçacıklı tanıma, sitenin cross-origin isolation başlıklarıyla etkinleştirdiği `SharedArrayBuffer` gerektirir; bu olmadan Talky tek iş parçacığında çalışır (modern bir bilgisayarda yine de gerçek zamandan kat kat hızlı).

**Klavye kısayolları:** `R` başlat/durdur · `P` duraklat/sürdür · `/` ara · `T` tema · `L` arayüz dili · `Esc` pencereleri kapat. Ayarlardan değiştirilebilir.

## Gizlilik

- Ses Web Audio API ile kaydedilir ve sayfanızın WebAssembly worker'larında tanınır; asla yüklenmez.
- Metinler ve (isterseniz) kayıtlar yalnızca tarayıcınızda saklanır (localStorage / IndexedDB). Kayıtları saklamak istemiyorsanız Ayarlar'dan *Kaydedilen sesi sakla*'yı kapatın; bir notu silmek sesini de siler.
- Tek ağ istekleri uygulamanın kendi dosyaları ve resmî TinyASR kaynaklarından (Hugging Face, ardından GitHub Pages aynası) dil modelleridir. Analiz yok, çerez yok, üçüncü taraf betik yok.
- Tam denetim: [SECURITY_AUDIT.md](docs/engineering/SECURITY_AUDIT.md).

## Masaüstü ve mobil

- **Masaüstü (Linux, Windows, macOS):** aynı motor üzerinde yerel bir Tauri uygulaması — sistem tepsisi, genel **basılı tutarak kaydet** ve **başlat/durdur** kısayolları (değiştirilebilir), sözcük çalmalı canlı metin, doğrulanmış model indirmeleri ve **metni herhangi bir uygulamaya ekleme** (pano geri yüklenir). Linux derlemesi oluşturuldu ve sınandı; Windows ve macOS yükleyicilerini CI üretir ([desktop/README.md](desktop/README.md), [mimari](docs/engineering/DESKTOP_ARCHITECTURE.md)) ve testlerini geçince [Releases](https://github.com/Amirmpm/Talky/releases/tag/v3.0.0) sayfasında yayımlanır(3.0.0 yükleyicileri yayımlandı, imzasız).
- **Android:** yerel kayıt ve tanıma, model yönetimi, düzenleme ve sözcük çalma özellikli yerel uygulama. 3.0.0 sürümünün imzasız APK'sı [Releases](https://github.com/Amirmpm/Talky/releases/tag/v3.0.0) sayfasında (CI'da derlendi, henüz aygıtta test edilmedi).

## Bilinen sınırlamalar

- Kayıt başına tek bir dil tanınır; model otomatik ya da sizin tarafınızdan seçilir. Farsça konuşmadaki İngilizce sözcükleri Farsça paketi tanır (ve paketin desteklediği yerde tersi de geçerlidir), ancak kayıt sırasında ilişkisiz bir dile geçmek yeni bir paragraf başlatır.
- Canlı kısmi sözcükler açgözlü çözümlemenin ürünüdür ve cümle bitene kadar değişebilir; kesinleşen metin tam bağlamlı sonucudur.
- Canlı metin ve dosya yazıya dökümü açgözlü çözümleme kullanır (demonun varsayılanı). İsteğe bağlı son geçiş (beam 4), hız pahasına zor kayıtları iyileştirebilir.
- Tarayıcı, depolama baskısı altında önbellekteki modelleri silebilir; Modeller penceresi depolamanın kalıcı olup olmadığını gösterir.
- Şarkı sözleri ve şarkı söylemek, bu boyuttaki bir model için konuşmadan çok daha zordur.
- Masaüstü: derlemeler kod imzalı değildir; metin ekleme sentetik tuş vuruşları kullanır (Linux'ta X11, Wayland değil) ve panodaki kopyalanmış *dosyaları* koruyamaz; dosya yazıya dökümü yalnızca WAV okur.

## Geliştirme

```
index.html            sayfa + TinyASR motor betikleri (upstream ile bayt bayt aynı) metin blokları olarak
css/app.css           stiller (açık/koyu), boştayken animasyon yok
js/                   ES modülleri: engine, recorder, transcript (model + çizici + çalar), models (depo), store, i18n, app
wasm/                 motorun WebAssembly derlemeleri (tek iş parçacığı / iş parçacıkları × SIMD / relaxed SIMD)
tests/harness/        resmî demoya karşı karşılaştırmalı test düzeneği
tests/web/            Playwright testleri: mikrofon yaşam döngüsü, çizim performansı, model deposu, boşta CPU
desktop/              ortak Rust çekirdeği core/talky-core üzerinde masaüstü uygulaması (Tauri 2)
docs/engineering/     mimari, test sonuçları, kıyaslamalar, güvenlik denetimi, sınırlamalar, görev listesi ve yürütme günlüğü
```

Yerel çalıştırma: `python3 serve.py 8766` (klasörü çok iş parçacıklı motorun gerektirdiği cross-origin isolation başlıklarıyla sunar). Testler: `tests/web/*.py` (Python 3 + Playwright).

## Teşekkürler ve lisans

Talky, [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) web demosunun (Apache License 2.0) kişiselleştirilmiş sürümüdür. WebAssembly motoru, `index.html` içine gömülü worker betikleri ve model listesi upstream'den kopyalanmıştır; arayüz, kaydedici, yazı modeli, model deposu ve testler Talky'ye aittir. Konuşma modelleri (`tinyasr`, `tinylid`, `tinypar`, Silero VAD) TinyASR projesine aittir ve resmî kaynaklarından indirilir; eğitim verisi çoğunlukla [YODAS](https://huggingface.co/datasets/espnet/yodas3) (CC BY 3.0)dir. Talky'nin kendisi Apache License 2.0 ile yayımlanır ([LICENSE](LICENSE)).

## Ekran görüntüleri

| Ana arayüz | Canlı yazı ile kayıt |
|---|---|
| ![Ana arayüz](docs/assets/02-main-interface.png) | ![Kayıt](docs/assets/03-recording-live-transcription.png) |

| Son metin ve sözcük çalma | Koyu tema |
|---|---|
| ![Sözcük çalma](docs/assets/05-word-playback.png) | ![Koyu](docs/assets/08-dark-theme.png) |
