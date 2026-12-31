# Command Center

![Görev, bütçe, ev eşyası ve disk temizliği panelleri olan pano](docs/images/dashboard.png)

Resimdeki veriler uydurmadır.

Python 3.11 veya üstü, Git ve pipx ile terminal panosunu kurup aç:

```sh
pipx install git+https://github.com/bbnet90/command-center.git
command-center
```

Bu sürümün kaynak kodunu indirdiysen proje klasöründe `pipx install .`
çalıştır. İlk açılışta kurulu panel yoksa katalog gelir. Bir panel seç,
Enter ile kaynağı ve komutu incele, y ile kurulumu onayla.
`command-center --plain` terminale tek bir özet yazar.

## Android'de "Şimdi çalıyor"

1. Termux ile aynı yerden (F-Droid veya GitHub) Termux:API uygulamasını kur.
2. Termux'ta `pkg install termux-api` çalıştır.
3. Android ayarlarında Termux:API'ye bildirim erişimi ver.

Müzik uygulamasının bildirimindeki şarkı, sanatçı ve uygulama adı gösterilir.
Android süreyi bu yoldan vermez. Command Center diğer bildirimleri göstermez,
kaydetmez ve hiçbir yere göndermez.

## Güncelleme

Modüller ekranının (`m`) ilk satırı Command Center'ın kendisidir: kurulu sürümü,
güncel olup olmadığını, yeni sürümü ve boyutunu gösterir. Enter veya `u` ile
güncelle, sonra uygulamayı kapatıp yeniden aç.

## Kaldırma

`command-center uninstall` programı, modüllerini, ayarlarını ve önbelleğini
kaldırır. Önce silinecekleri listeler ve onay ister. Bütçe, eşya ve görev
kayıtların korunur.

## Tuşlar

| Tuş | İşlem |
| --- | --- |
| Tab / Shift+Tab | Odağı ileri veya geri taşı |
| ← → | Sol, orta ve sağ bölgeler arasında geç |
| ↑ ↓ / PageUp PageDown | Odaktaki bloğu kaydır |
| w a s d | Odaktaki yan bloğu veya sabitlenmiş paneli yeniden boyutlandır |
| r / R | Seçili paneli veya tüm panelleri yenile |
| + | Paneli sütun içinde bir aşağı taşı; en alttaysa başa geçer |
| Enter | Panelin programını aç |
| t | Temayı değiştir |
| o | Tercihler: tema, dil (Türkçe / English), modül yerleşimi, çıkış |
| m | Kataloğu aç. Enter ile kurulum, x ile kaldırma planını gör |
| y / Esc | İşlemi onayla / pencereyi kapat |
| ? | Yardımı aç |
| q / Ctrl+C | Çık |

Tercihler içindeki "Yerleşim" her modülü sol, orta veya sağ sütuna yerleştirir
(← →). Pano en az 60 sütun ve 24 satır ister; daha küçük terminalde bir boyut
uyarısı gösterir. Hata ve uyarılar her zaman `!` ile başlar.

## Temalar

Dashboard altı sabit, tek renk ailesine dayalı palet sunar. Modüller renk
seçmez; modül panellerinin yazı ve çerçeve renklerini etkin tema belirler.

| Etiket | Kimlik |
| --- | --- |
| Sarı | `sari` |
| Mavi | `mavi` |
| Kırmızı | `kirmizi` |
| Yeşil | `yesil` |
| Mor | `mor` |
| Gri | `gri` |

`~/.config/command-center/config.toml` içine `theme = "sari"` (veya
tablodaki başka bir kimlik) yaz. Varsayılan tema `sari`dir. state.json içindeki
geçerli tema seçimi config.toml değerinden önceliklidir. Bilinmeyen kimlikler
(eski Textual tema adları dâhil) sessizce `sari` temasına döner. Altı temayı
sırayla gezmek için `t` tuşuna bas.

Truecolor terminaller paletin tam hex renklerini kullanır. Diğer renk
modlarında xterm-256 yedekleri seçilir (indeksler 16–255 aralığındadır).
Yedek paletin zemin renkleri xterm gri rampasından gelen nötr, siyaha yakın
koyu grilerdir; truecolor zeminleri de çok koyu ve düşük doygunlukludur.

## Modül sözleşmesi

Python paneli, kurulu paketin pyproject.toml dosyasında command_center.panels
giriş noktası grubuna kaydedilen sıfır argümanlı bir fonksiyondur. Fonksiyon
{"title": "Başlık", "lines": ["Satır"]} biçiminde blok döndürür.
İsteğe bağlı open alanı, Enter ile çalıştırılacak argüman listesidir.

Aynı modül, ayrı bir sıfır argümanlı fonksiyonu command_center.lists grubuna
kaydedebilir. Giriş noktası adı panelinkiyle aynı olmalıdır. Örnek kayıt:

    [project.entry-points."command_center.lists"]
    example = "example_plugin:items"

Liste çıktısı {"rows": [{"text": "Görev", "value": "2", "done": false}]}
şeklindedir. text boş olmayan metin olmalı; isteğe bağlı value kısa bir sağ
alanı, done ise tamamlanma durumunu belirtir. Boş liste geçerlidir. Metinler
temizlenir; en fazla 500 satır, satır başına 300 karakterlik metin ve 40
karakterlik değer kabul edilir. Kırpma olduğunda son satır kısaltma bildirimidir.
Geçersiz tek bir satır bütün listeyi reddeder.

Python dışı komut modüllerinin format-1 --describe JSON çıktısına isteğe bağlı
list alanı eklenebilir. Bu alan, panel ve open gibi doğrulanan bir argv listesidir
ve ilk elemanı aynı çalıştırılabilir komut olmalıdır. Elle yazılan
[[command_panel]] kayıtlarında da list = ["todo", "list"] kullanılabilir.
modules.d kayıtlarında alan isteğe bağlıdır; eski tarifler ve kayıtlar değişmeden
çalışır. Format numarası 1 olarak kalır.

Blok ve liste çıktıları isteğe bağlı tam sayı refresh_seconds ipucu taşıyabilir.
Çekirdek 5–3600 saniye aralığına kırpar, başka türleri yok sayar. Bu yalnızca
bağlayıcı olmayan bir öneridir; bu aşamada zamanlayıcıya bağlanmaz.

Dashboard, listesi olan modülün bloğunda blok satırları yerine listeyi gösterir:
her satır tek satırdır, done için [x] / [ ] işareti konur, value sağa hizalanır.
Liste boşsa veya okunamazsa blok satırları gösterilir; onlar da boşsa
"Gösterilecek bir şey yok." yazar.

**Salt okunur kuralı:** Blok veya liste okunurken modül hiçbir dosya, dizin,
veritabanı ya da yapılandırma oluşturmamalı/değiştirmemeli; arka plan işi veya
başka bir süreç başlatmamalıdır. Yalnızca önceden var olan verinin anlık
görüntüsünü döndürmelidir.

## Yeni modül ekleme (`command-center.toml`)

Yeni bir depoyu bağlamanın en kolay yolu, deponun köküne bir
`command-center.toml` dosyası koymaktır. Bu dosya hangi komutların
çalıştırılacağını söyler:

```toml
manifest_version = 1

[module]
id = "water"
title = "Su Takibi"
version = "0.1.0"

[commands]
panel = ["python", "main.py", "panel"]   # paneli JSON olarak yazar
list = ["python", "main.py", "list"]     # isteğe bağlı: yan sütun satırları
open = ["python", "main.py"]             # isteğe bağlı: Enter ile çalışır
```

`panel` çıktısı `{"title": "Su Takibi", "lines": ["3 / 8"]}`, `list` çıktısı
`{"rows": [{"text": "1", "done": true}]}` biçimindedir. Komutlar `python` veya
`node` ile başlar ve modülün klasöründe çalışır. Bağımlılıklar kurulmaz.

Yayımlamadan önce modülü commit et ve yalnızca kendi bilgisayarını etkileyen
`~/.config/command-center/catalog.local.toml` dosyasına ekle:

```toml
format = 1

[[module]]
id = "water"
title = "Su Takibi"
description = "Bugün içilen suyu sayar."
kind = "manifest"
source = "git+file:///home/sen/water-tracker"
ref = "<git rev-parse HEAD çıktısı>"
```

Sonra `command-center add water` ve `command-center check water --isolated` çalıştır.

Paylaşmak için depoyu GitHub'a gönder, `source` alanını
`git+https://github.com/<sahip>/<depo>` yap ve bu kaydı
[command-center-catalog](https://github.com/bbnet90/command-center-catalog)
deposuna pull request olarak aç. Bakımcı o commit'teki kodu inceler ve kataloğu
imzalar. `ref` değiştiğinde kurulu modülü güncellemek için önce `remove`, sonra
`add` çalıştır.

Tüm alanlar, sınırlar ve bakımcı adımları:
[docs/module-manifest.md](docs/module-manifest.md) (İngilizce).

## Veri ve ağ

Command Center’ın hesap, telemetri veya analitik yoktur. Kendi çalışma verisi
makinende kalır. Şu dizinlerin her birinde bir `command-center` klasörü
kullanılır: `~/.config` (yapılandırma ve `modules.d` kayıtları),
`~/.local/state` (`state.json`: görülen katalog kimlikleri, panel sırası,
yerleşim, tema), `~/.cache` (indirilen katalog) ve `~/.local/share` (özel modül
kurulumları). XDG değişkenleri bu varsayılanları değiştirir. Modül kendi
verisini kendi seçtiği yerde tutar. Todo kullanıcı veri dizinini kullanır.

Ağ isteği yalnızca katalog açıldığında, modül kurulduğunda veya bir güncelleme
oluşturulup indirildiğinde yapılır:

- `command-center catalog` ve modül kataloğunu açmak (`m` ile ya da hiç modül
  kurulu değilse kendiliğinden), kataloğu ve imzasını raw.githubusercontent.com adresinden ister. İndirilen katalog yalnızca
  uygulamaya gömülü bir açık anahtarla atılmış geçerli imza taşıyorsa, sıra numarası
  önceki listeden düşük değilse ve süresi dolmamışsa kullanılır; aksi halde son iyi liste kalır.
  GitHub, her indirmede olduğu gibi IP adresini görür. Kapatmak için `catalog --offline` kullan ya da
  `catalog_refresh = false` yaz.
- `command-center add <id>` modülü indirir. Komut modülleri sabitlenmiş GitHub
  sürüm paketlerinden gelir ve SHA-256 ile doğrulanır. Süpürge gibi Python wheel
  paketlerinin bağımlılıklarını pip PyPI'dan indirir; katalog bunları doğrulamaz.
  Python modüllerini pip
  veya pipx katalogdaki kaynaktan getirir. Manifest modülleri sabitlenmiş commit'ten
  git ile indirilir. Python paneli kurulumu başarısız
  olursa çıktı, ortama uygun komutu elle yeniden çalıştırmak için ayrıca gösterir.
  Komutu terminalde çalıştırdıktan sonra panelin bulunması için panoyu yeniden aç.
- `command-center update` onaydan sonra sabitlenmiş sürümü oluşturur veya indirir.
  Python wheel oluşturma işlemi derleme gereksinimlerini indirebilir. Komut
  modülü güncellemesi doğrulanmış sürüm arşivini indirir.
- En az bir modül kuruluyken Dashboard’u açmak, `list`, `remove` ve `doctor`
  katalog isteği yapmaz.

Komut paneli, senin yetkinle çalışan ayrı bir programdır. Python paneli veya
isteğe bağlı soru sağlayıcısı, Command Center sürecinin içinde çalışan kurulu bir
pakettir. Sağlayıcı panel metnini görür (en fazla 4000 karakter). Kurduğun şeyi
kontrol et.

## Sorun giderme

- `command-center doctor` çevrimdışı çalışır. Kurulum ortamını, kullanılan dosyaları, yapılandırma hatalarını ve panel durumlarını gösterir.
- `command-center list` panelin görünür olup olmadığını, `command-center check <id>` hata ayrıntısını gösterir.
- Harici program açılmıyorsa aynı terminalde komutun PATH içinde olduğunu kontrol et.
- Katalog bağlantısını kapatmak için `~/.config/command-center/config.toml` dosyasına `catalog_refresh = false` yaz. XDG_CONFIG_HOME ayarlıysa onun altındaki command-center klasörü kullanılır.

[Yapılandırma ve modül yazma kılavuzu (İngilizce)](README.md)

### Katalogdan komut paneli kurma

Node.js 20+ ve npm PATH üzerinde olmalı. Modül kataloğunda Todo’yu seç veya
`command-center add todo` çalıştır. Kaynak, SHA-256 ve özel kurulum dizinini
kontrol edip onayla. `command-center check todo --isolated` ile doğrula.
Dashboard’da Todo paneline odaklanıp Enter ile aç, q ile dön.

Çatı paketin özetini doğrular, npm betiklerini kapatıp çevrimdışı kurar ve
kurulan programı bir kez çalıştırarak format-1 tarifini okur. Yalnızca
güvendiğin modülleri kur. Kayıtlar yapılandırma dizinindeki `modules.d`
altındadır. `command-center remove todo` özel kurulumu kaldırır. Todo v1.1.0,
kullanıcı veri dizinindeki görev listesini bağımsız Todo ile paylaşır.
Paneli kaldırıp yeniden kurduğunda görevlerin korunur.

Süpürge için `command-center add cleaner` çalıştır; Node.js gerekmez. Python wheel
paketi doğrulanır ve kendi sanal ortamına kurulur. Bağımlılıkları PyPI'dan hazır
wheel olarak gelir ve katalogca doğrulanmaz. Yalnızca Linux ve macOS desteklenir.
`update` bu türü henüz desteklemiyor: yeni sürüm için önce `remove`, sonra `add`
çalıştır. Süpürge ayarların korunur.
