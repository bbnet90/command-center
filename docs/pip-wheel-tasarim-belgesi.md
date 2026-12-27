# `pip-wheel` command installer tasarımı

> Durum: uygulandı (`src/command_center/wheel.py`). Tasarımdan farkı: Python sürüm
> uygunluğunu (`Requires-Python`) ayrı bir kontrol yerine pip denetler. Uymazsa kurulum
> durur ve oluşturulan sanal ortam silinir.

## Kapsam ve sabit kararlar

Cleaner'ın dağıtım paketi `supurge`, `installer = "pip-wheel"` ile yönetilen bir `kind = "command"` modülü olarak kurulur. `ref` alanı bulunamaz. `source`, `https://github.com/<owner>/<repo>/releases/download/<tag>/<file>.whl` biçiminde olmalı; katalogda 64 küçük harfli hex SHA-256 zorunludur. Kurulum, katalogdaki wheel'i indirip hash doğrulamasından sonra yeni ve izole bir venv'e kurar. Prefix düzeni `prefixes(id)/token` olur.

Wheel'in kendi hash'i doğrulanır; wheel'in bağımlılıkları pip ile PyPI'dan edinilir ve katalog bunları doğrulamaz. Kurulum yalnızca wheel dağıtımlarına izin verir (`--only-binary=:all:`); sdist kabul edilmez. Kurulumdan önce Python sürümü kontrol edilir; `supurge` için `requires-python >= 3.11` sağlanmalıdır.

Descriptor kontrolü npm-tarball ile aynı sözleşmedir: `panel --describe` JSON'u `format = 1`, katalog `id`'si, wheel'den doğrulanan `version`, `kind = "command"` içermeli; `panel`, `open` ve varsa `list` argv dizilerinin ilk elemanı katalogdaki executable olmalıdır.

## A) Akış ve npm-tarball ile karşılaştırma

Mevcut npm akışı `src/command_center/installer.py` içinde katalog türünü seçer, yönetilen yükleyicide kurulum/kaldırma işlemlerini çağırır. Asıl npm mekanizması `src/command_center/managed.py` içindedir.

| Adım | Mevcut npm-tarball akışı (dosya:satır) | pip-wheel davranışı |
|---|---|---|
| Katalog doğrulama ve tür yönlendirmesi | `catalog.py:67-81` installer/kind/ref, `.tgz`, hash ve executable doğrular; `installer.py:194-203` yönetilen türü seçer ve prefix'i gösterir | Aynı sınır; kabul edilen installer `.whl`, biçim HTTPS GitHub release URL'i; `ref` yasak; hash zorunlu; ayrıca Python >= 3.11 kontrolü |
| Runtime önkoşulu | `managed.py:165-185`: node/npm bulunur, Node 20+ doğrulanır | Python executable/sürümü bulunur ve `supurge` minimumu 3.11 doğrulanır |
| İşlem kilidi ve mevcut kayıt | `managed.py:186-190`: `record(id)` kontrolü, `exclusive()` kilidi | Aynen |
| İndirme ve hash | `managed.py:69-94`, `191-195`: HTTPS indirme, boyut/zaman sınırı, sonra SHA-256 karşılaştırması | Aynı indirme sınırı ve yönlendirme politikası; pip'e vermeden önce indirilen `.whl` baytlarının SHA-256 karşılaştırması |
| Paket doğrulama / kurulum | `managed.py:97-119`, `196-212`: tar içeriği, bağımlılıksız npm paketi ve bin doğrulaması; npm `--ignore-scripts --offline` | Wheel dosyası/metadata doğrulama; bağımlılık kurulumuna izin var. Token prefix altında venv kur, sonra wheel'i pip ile kur: `--only-binary=:all:`; wheel için sdist yolu yok. PyPI bağımlılıkları hash/katalog doğrulamasından geçmez |
| Komut ve descriptor | `managed.py:213-238`: geçici kayıtla executable çalıştırılır; descriptor doğrulanır; kayıt atomik yazılır | Aynen; argv executable'ı venv içindeki kurulu console-script olmalı. `panel --describe` sözleşme kontrolleri birebir korunur |
| Hata temizliği | `managed.py:239-242`: kısmi prefix'i sil, boş `prefixes(id)` dizinini kaldır | Aynı; kapsam token prefix'iyle sınırlı ve güvenli yol kontrolünden sonra rmtree |
| Kaldırma | `installer.py:245-259` managed remove çağrısı; `managed.py:245-263` kaydı önce unlink eder, token prefix'ini siler, boş üst prefix'i kaldırır ve lock dosyasını temizler | npm-tarball ile aynı: `~/.config/command-center/modules.d/<id>.toml` kaydı önce silinir; ardından yalnızca `prefixes(<id>)/<token>/` (venv dahil) silinir |

## B) Güvenlik

- Hash doğrulaması indirme tamamlandıktan hemen sonra ve wheel `pip install`'a verilmeden önce yapılır. Eşleşme yoksa venv oluşturulmaz/kurulum yapılmaz.
- Katalog yalnızca release wheel'ini sabitler ve doğrular. Bağımlılıklar PyPI'dan pip tarafından çözülür; katalog bunların kaynağını, sürümünü veya hash'ini doğrulamaz. Bu tedarik zinciri farkı açıkça kabul edilir.
- `--only-binary=:all:` pip'e her bağımlılık için wheel kullanmasını söyler; sdist'e düşülmez. Yerel Python/platform için uygun wheel yoksa kurulum başarısız olur.
- C eklentili bağımlılıklar (ör. `psutil`) bazı platformlarda wheel sunmayabilir. `--only-binary` nedeniyle bu durumda kurulum başarısız olabilir; bu kabul edilen bir risktir.
- Her token için ayrı venv kullanılır; kurulum sistem Python'una veya başka modülün venv'ine yazmaz. Venv kurulum prefix'inin içindedir.
- Python sürüm kontrolü herhangi bir indirme/kurulumdan önce yapılır; `>=3.11` gereksinimi karşılanmazsa işlem durur.
- Descriptor, npm-tarball ile aynı doğrulama kurallarına tabidir; descriptor argv'si farklı bir executable'a yönlendirilemez.

## C) Kaldırma kapsamı

Sıra korunur: kaydı doğrula, kayıt dosyasını önce sil, sonra dosya temizliğine geç. Temizlikte geçmiş veya yedek kurulumu tutulmaz.

| İşlem | Yol / kapsam |
|---|---|
| Sil | `~/.config/command-center/modules.d/<id>.toml` modül kaydı; kaldırmanın ilk adımı |
| Sil | `prefixes(<id>)/<token>/` tümü; izole venv dahil |
| Koru | `~/.config/supurge` ve altındaki kullanıcı yapılandırmaları; kaldırma bunlara dokunmaz |
| Koru | `~/.local/state/supurge`; kaldırma buna dokunmaz |
| Koru | Trash |
| Koru | `~/.cache` altındaki tarama hedefleri |
| Koru | `~/.config/command-center` içindeki modül kaydı dışındaki tüm yollar |
| Koru | Başka modüllerin token prefix'leri |

Geçmiş/yedek kurulumu tutulmaz. Temizleme kapsamı yalnızca tablodaki iki silme yoludur. `~/.config/supurge`, `~/.local/state/supurge`, Trash ve `~/.cache` tarama hedefleri kaldırma işleminin parçası değildir.

`shutil.rmtree` çağrısından önce token hedefi `resolve()` edilip `prefixes(<id>).resolve()` altında olduğu ve token'ın kayıt biçimine (`[0-9a-f]{32}`) uyduğu doğrulanmalıdır. Silinecek hedef token prefix'inin kendisi olmalı; prefix kökü, ev dizini veya herhangi bir ortak üst dizin rmtree hedefi olamaz. Symlink/resolve kontrolü prefix dışına taşmayı reddetmelidir. Kayıt dosyası `~/.config/command-center/modules.d/<id>.toml` yoluyla sınırlıdır.

## D) Test planı

Şablon `tests/test_managed.py` npm testleridir. Yeni testler gerçek ağa çıkmaz; `download` monkeypatch'i testin ürettiği sahte `.whl` baytlarını döndürür. Hash, bu baytlardan hesaplanır. Pip runner sahte olur; argv ve venv/prefix düzeni kontrol edilir. Dosya işlemlerinde mevcut `tmp_path`/XDG monkeypatch yaklaşımı kullanılır.

| Mevcut npm testi | pip-wheel karşılığı / doğrulaması |
|---|---|
| `test_decline_and_manual_collision` | Aynı: onay reddinde indirme yok; elle yapılandırılmış kayıt korunur |
| `test_missing_runtime` | `test_missing_python_runtime`: Python bulunmuyorsa kurulum yok |
| `test_transaction` | `test_wheel_transaction`: başarılı sahte wheel, venv ve descriptor; `digest`, `pip`, `descriptor`, `invalid-list-descriptor`, `list-descriptor`, `interrupted`, `other-prefix` varyantları; başarısızlıkta token prefix ve kayıt yok; remove sonrası diğer token korunur |
| `test_parallel_adds_share_one_lock` | Aynı: paralel ekleme tek kilit kullanır; ikinci işlem başlamaz |
| `test_invalid_catalog_entry` | `test_invalid_pip_wheel_catalog_entry`: yanlış URL, `.whl` uzantısı, eksik/bozuk SHA, ref varlığı, yanlış kind/installer reddedilir |
| `test_windows_missing_npm_script` | `test_python_version_too_old` (platformdan bağımsız): Python <3.11 ise indirme ve runner çağrısı olmaz |
| — | `test_only_binary_option`: pip argv `--only-binary=:all:` içerir; sdist kurulumu denenmez |
| — | `test_remove_cleanup_scope`: kayıt ve token prefix'i kaldırılır; `~/.config/supurge`, `~/.local/state/supurge`, Trash ve `~/.cache` altındaki dosyalar kaldırma sonrası aynen kalır; prefix dışındaki hiçbir yol silinmez; başka token korunur. |

Wheel fixture'ı ağdan indirilmez. Sahte wheel, testin oluşturduğu metadata/console-script fixture'ı veya kontrollü runner ile temsil edilir; kurulum argümanları ve descriptor çıktısı deterministik doğrulanır.

Uçtan uca kabul testi elle yapılır: gerçek wheel build edilir, yerel release olarak servis edilir ve `supurge panel --describe` çıktısı kontrol edilir. Bu test CI'da çalışmaz.

## E) Varsayımlar

- Constraints/lock dosyası ilk sürümde yoktur. PyPI'dan pip ile çözümlenen, katalogca doğrulanmayan bağımlılık seti kabul edilen durumdur. Wheel hash'i doğrulansa bile bağımlılıkların sürüm/içeriği sabitlenmediği ve katalogca doğrulanmadığı için tedarik zinciri riski vardır.
- Mevcut interpreter sürümü kontrol edilir; venv, aynı interpreter ile `sys.executable -m venv` çağrılarak kurulur. PATH üzerinde interpreter araması yapılmaz.
- Python sürüm gereksinimi sabit `supurge >= 3.11` kuralı değildir; indirilen wheel'in `METADATA` içindeki `Requires-Python` alanından okunur ve kurulum interpreter'ının buna uyduğu doğrulanır.

## F) Updates ve rollback

- `updates.py:118-152` `check_updates` içinde yalnızca `installer == "npm-tarball"` için özel checksum/source karşılaştırması vardır. Diğer türler `_target`'a gider; `updates.py:109-115` `_target`, `module.installer is not None` olduğunda `(None, None)` döndürür. Bu nedenle `pip-wheel`, `updates` listesinde `unsupported` olur ve “Bu modül türü için güvenli güncelleme henüz desteklenmiyor.” mesajını gösterir (`updates.py:149-152`).
- `updates.py:209-241` `update_one` yalnızca `npm-tarball` için managed güncelleme dalına sahiptir; devamındaki genel wheel güncelleme akışı Git tabanlı panel varsayar (`updates.py:242-250`). `pip-wheel` bu kapsamda değildir. CLI yalnızca `available` durumundaki satırları update hedefi yapar; `unsupported` güncelleme başlatmaz ve hedef yoksa “Güncellenebilir modül bulunamadı.” der (`cli.py:164-168`).
- Rollback tarafında `updates.py:336-361`, manifestte `kind == "managed"` olan npm-tarball kayıtlarını destekler. `pip-wheel` için managed rollback kaydı üretilmez; manifestte geri alınabilir current/previous kaydı yoksa `updates.py:340-345` “Geri alınabilecek sürüm kaydı yok.” veya “Geri alınabilecek önceki sürüm yok.” hatasını verir. CLI bunu “Geri alma başarısız: …” olarak gösterir (`cli.py:157-163`).
- `restore_record` yalnızca `updates.py` içinden çağrılır (satır 229, 351, 357). Pip-wheel kayıtları manifeste yazılmadığı için rollback bu kayıtlara ulaşmaz. Uygulama aşamasında `rollback_one` içine installer kontrolü eklenecek.
- Bu ilk sürümde pip-wheel updates ve rollback kapsam dışıdır. Güncellemeyi engelleyen kontrol `updates.py:109-115` içindeki `module.installer is not None` kapısıdır; rollback ise pip-wheel için kayıt oluşturulmadığından manifest current/previous kontrolünde durur. `managed.py:266-350` güncelleme fonksiyonu npm-tarball'a özeldir (Node/npm kontrolü ve npm tarball kurulumu); `managed.py:353-359` `restore_record` eski npm kurulum kaydını döndürme yoludur.

## G) Platform kapısı

İlk sürüm `pip-wheel` kurulumunu yalnızca POSIX sistemlerde destekler. Windows'ta, runtime kontrolü, indirme veya prefix oluşturma başlamadan önce açık bir “pip-wheel Windows'ta desteklenmiyor.” hatası verilir.

Venv executable yolu için tek yardımcı fonksiyon önerilir: `venv_python(prefix)`. Bu fonksiyon POSIX'te `<prefix>/bin/python` döndürür; platform kapısı Windows'ta kurulumu durdurduğundan ilk sürümde başka bir yol üretmez. Kurulum, descriptor çalıştırma ve kayıtlı argv üretimi aynı yardımcıyı kullanır.
