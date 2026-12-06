# Command Center

Python 3.11 veya üstü, Git ve pipx ile terminal panosunu kurup aç:

```sh
pipx install git+https://github.com/bbnet90/command-center.git
command-center
```

Bu sürümün kaynak kodunu indirdiysen proje klasöründe `pipx install .`
çalıştır. İlk açılışta kurulu panel yoksa katalog gelir. Bir panel seç,
Enter ile kaynağı ve komutu incele, y ile kurulumu onayla.
`command-center --plain` terminale tek bir özet yazar.

## Tuşlar

| Tuş | İşlem |
| --- | --- |
| Tab / Shift+Tab | Odağı ileri veya geri taşı |
| ↑ ↓ / PageUp PageDown | Paneli kaydır |
| r / R | Seçili paneli veya tüm panelleri yenile |
| [ / ] | Panel sırasını değiştir |
| Enter | Panelin programını aç veya soruyu gönder |
| l / t | Yerleşimi veya temayı değiştir |
| m | Kataloğu aç. Enter ile kurulum, x ile kaldırma planını gör |
| y / Esc | İşlemi onayla / pencereyi kapat |
| ? | Yardımı aç |
| q / Ctrl+C | Çık |

## Veri ve ağ

Command Center’ın hesap, telemetri veya analitik yoktur. Kendi çalışma verisi
makinende kalır. Şu dizinlerin her birinde bir `command-center` klasörü
kullanılır: `~/.config` (yapılandırma ve `modules.d` kayıtları),
`~/.local/state` (`state.json`: görülen katalog kimlikleri, panel sırası,
yerleşim, tema), `~/.cache` (indirilen katalog) ve `~/.local/share` (özel modül
kurulumları). XDG değişkenleri bu varsayılanları değiştirir. Modül kendi
verisini kendi seçtiği yerde tutar. Todo kullanıcı veri dizinini kullanır.

Ağ isteği yalnızca katalog açıldığında veya modül kurulduğunda yapılır:

- `command-center catalog` ve modül kataloğunu açmak (`m` ile ya da hiç modül
  kurulu değilse kendiliğinden), kataloğu ve imzasını raw.githubusercontent.com adresinden ister. İndirilen katalog yalnızca
  uygulamaya gömülü bir açık anahtarla atılmış geçerli imza taşıyorsa, sıra numarası
  önceki listeden düşük değilse ve süresi dolmamışsa kullanılır; aksi halde son iyi liste kalır.
  GitHub, her indirmede olduğu gibi IP adresini görür. Kapatmak için `catalog --offline` kullan ya da
  `catalog_refresh = false` yaz.
- `command-center add <id>` modülü indirir. Komut modülleri sabitlenmiş GitHub
  sürüm paketlerinden gelir ve SHA-256 ile doğrulanır. Python modüllerini pip
  veya pipx katalogdaki kaynaktan getirir. Python paneli kurulumu başarısız
  olursa çıktı, ortama uygun komutu elle yeniden çalıştırmak için ayrıca gösterir.
  Komutu terminalde çalıştırdıktan sonra panelin bulunması için panoyu yeniden aç.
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
altindadir. `command-center remove todo` özel kurulumu kaldırır. Todo v1.1.0,
kullanıcı veri dizinindeki görev listesini bağımsız Todo ile paylaşır.
Paneli kaldırıp yeniden kurduğunda görevlerin korunur.
