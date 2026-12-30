# Command Center Arayüz Tasarım Belgesi (güncel)

Bu belge, yeni düzen kuralları birleştirilmiş güncel sürümdür. Önceki kararlarla çelişen yerlerde bu belge geçerlidir.

## 1. Genel yapı

- **Üst çubuk (sabit):** tercihler düğmesi ve boşluk (spacing) alanı. Üst çubuk her zaman görünür.
- **Ana alan:** 3 sütun sabittir. Opsiyonel 4. sütun tercihlerden açılabilir.
- **Sütun sırası (soldan sağa):**
  - 3 sütun düzeninde: sol, orta, sağ
  - 4 sütun düzeninde: 1. sütun (opsiyonel, yeni), 2. sütun (sol), 3. sütun (orta), 4. sütun (sağ)
- Orta sütun her düzende orta sütundur. Eklenen 4. sütun en soldaki sütun olur.
- **Soru kutusu yoktur.** Yapay zeka desteği çekirdeğin parçası değildir; bir modül olarak gelir (bölüm 3 ve 12).

## 2. Sütun tipleri

**Yan sütunlar (sol, sağ, opsiyonel 4. sütun):**
- Bir veya daha fazla modül tutturulabilir.
- Tutturulan modüller arasındaki yükseklik oranı ayarlanabilir.
- Boş kalan sütunda "Henüz modül tutturulmadı. Katalog için m." ipucu gösterilir.
- Modül bir liste sağlıyorsa, yan sütunlarda liste satırları gösterilir; aksi halde blok satırları gösterilir.
- Liste boşsa blok satırları gösterilir; onlar da boşsa "Gösterilecek bir şey yok." mesajı gösterilir.
- Opsiyonel 4. sütun da diğer yan sütunlar gibi davranır.

**Orta sütun (özel):**
- Eski liste mantığında çalışır.
- Yeni eklenen modüller listenin altına gelir.
- Modüller yukarı ve aşağı taşınabilir (`[` ve `]`). Bu, mevcut sıralama davranışıyla aynıdır.
- Modüllerin boyutu değişmez.
- Yan sütunlar genişlediğinde orta sütun daralır, küçüldüğünde genişler.

## 3. Modül yerleştirme

- Modüller sol, sağ ve (açıksa) 4. sütun arasında taşınabilir.
- **Taşıma Tercihler'den yapılır** (Enes kararı, Stage 6): `o` → Yerleşim. Modül seçilir, ←→ ile Sol / Orta / Sağ sütuna atanır. Ayrı bir taşıma tuşu yoktur. Bir sütunun içindeki sıra `[` ve `]` ile değişir. Yan sütundaki paneller sütun yüksekliğini eşit paylaşır, `w/a/s/d` ile boyutlandırılır (şimdilik kaydedilmez).
- "Şimdi çalıyor" ve "yapay zeka" blokları da diğer modüller gibi taşınabilir. Sağdan sola ya da tersine geçebilirler.
- Varsayılan düzen ilk açılışta şu şekildedir: sol sütunda todo, sağda şimdi çalıyor ve altında yapay zeka. Bu düzen sonradan tamamen değiştirilebilir.
- **Yapay zeka bloğu bir modüldür.** Yapay zeka modülü kurulu değilse blok "henüz yapay zeka desteği eklenmedi" yazar. Kurulduğunda kendi içeriğini kendisi sağlar.

## 4. Boyutlandırma

- **Fare:** sütun ayırıcıları ve bloklar arasındaki çizgiler sürüklenerek boyut ayarlanır.
- **Klavye:** seçili bloğun boyutu `w`, `a`, `s`, `d` ile değiştirilir. Bu tuşlar seçili bloğu yukarı, aşağı, sağa ya da sola genişletir ya da daraltır.
- Orta sütun modülleri için boyutlandırma yoktur.

## 5. Tercihler ekranı

- Btop benzeri bir pencere olarak merkezde açılır.
- `o` tuşu ile açılır. Fare ile tıklama desteklenmez. (`s` tuşu boyutlandırma için ayrılmıştır, bölüm 4.)
- İçerik: tema (hazır paletlerden seçim), dil (Türkçe ve İngilizce), 4. sütun aç/kapa, modül tutturma ekranı, çıkış.
- Modül tutturma ekranında ok tuşları ile gezilir, Enter ile modül tutturulur.
- Çıkış onaysız doğrudan kapanır.

## 6. Minimum boyut ve küçük pencere

- **3 sütun:** her sütunun minimum genişliği, ana alanın 5 eşit sütunundan hesaplanır.
- **4 sütun:** her sütunun minimum genişliği, ana alanın 6 eşit sütunundan hesaplanır.
- **Minimum yükseklik:** 24 satır.
- Pencere bu sınırların altına düşerse tüm işlevler durur ve ekranda yalnızca şu mesaj görünür:
  - Türkçe: `!! Pencere Boyutu Çok Küçük !!`
  - İngilizce: `!! Window Size Too Small !!`
- Pencere büyüdüğünde işlevler kaldığı yerden devam eder.
- Sütunlar ve modüller arasındaki oranlar pencere küçülünce aynı oranda kalır.

## 7. Hata ve içerik gösterimi

- Uygulama hataları ortada bir popup olarak gösterilir. Popup Enter ya da Esc ile kapanır. Örnek: bir modülün komutu açılamadı.
- Modül hataları modülün kendi alanında gösterilir.
- **Her hata ve uyarı `!` ile başlar**, anlamı renge dayanmaz. Küçük pencere uyarısı `!!` ile başlar.
- Panel durumları (Stage 4):
  - *yükleniyor:* `yükleniyor…`
  - *normal:* başlık ve satırlar
  - *boş:* modül satır vermediyse `Gösterilecek bir şey yok.` (hata değildir, `!` almaz)
  - *ulaşılamıyor:* modül yüklenemedi ya da hata verdi → `! Bu modüle ulaşılamadı`
  - *yanıt vermiyor:* ilk yüklemede 10 saniyeyi aşarsa → `! Modül yanıt vermiyor…`
  - *eski veri:* yenileme başarısız ama önceki başarılı veri var → eski satırlar kalır, alt başlıkta `eski veri · SS:DD`
- Katalog çevrimdışıysa önbellekteki (ya da çatıyla gelen) liste gösterilir; altında `Kaynak:` satırı ve `!` ile başlayan kısa bir not çıkar.
- Blok gövdesi, mevcut çalışma şekliyle aynı kalır: başlık ve düz metin satırları. Uyarı rengi ya da rol işaretleme yoktur.
- Bir liste alandan taşarsa o alan aşağı ok tuşu ile kaydırılır; taşan alanın alt başlığında `↓ devamı var` görünür.
- Sabit metinler Türkçe ve İngilizce tutulur (`messages.py`). Dil, kullanıcı durum dosyasındaki `language` değerinden (`tr` / `en`) okunur, varsayılan Türkçe'dir. Dil seçimi ekranı Stage 5'te gelir.

## 8. Kalıcılık

- Kullanıcının düzeni ve tercihleri kullanıcıya özel bir dosyada saklanır.
- Kaydetme anı açık nokta olarak bırakıldı (bkz. bölüm 10).

## 9. Aşamalar

1. **Sözleşme (contract):** sütun modeli, minimum genişlik hesabı, modül tutturma veri yapısı, ayar dosyası biçimi
2. **Tema temeli:** hazır palet, arka plan ve yazı rengi çiftleri, 256 renk yedeği
3. **Sütun iskeleti:** üst çubuk, 3 sütun, orta liste, boşluk alanı. Soru kutusu bu aşamada kaldırılır; LLM çekirdekten çıkar.
4. **Panel durumları ve hatalar:** popup, modül içi hata, liste kaydırma, küçük pencere uyarısı (TR/EN)
5. **Tercihler ekranı:** tema, dil, çıkış, modül tutturma ekranı
6. **Yan sütunlar:** modül tutturma, yükseklik oranı, taşıma, `w/a/s/d` ile boyutlandırma
7. **Modüller tek tek:** todo-cli, budget-stream, home-inventory
8. **Şimdi çalıyor modülü:** MPRIS okuma, başlık, ilerleme göstergesi (kontrol düğmesi yok)
9. **Opsiyonel 4. sütun:** tercihten açma ve kapama, minimum genişlik kuralı
10. **Yapay zeka modülü:** çekirdek dışında, kurulduğunda AI bloğunu doldurur (bölüm 12)

## 10. Açık noktalar

- Düzen ve tutturma ayarları her değişiklikte mi, yoksa çıkışta mı kaydedilsin?
- Yan sütunlarda modül taşıma (karar verildi, Stage 6): ayrı tuş yok, Tercihler > Yerleşim ekranından yapılır.
- Yan blok boyutlarının (`w/a/s/d`) kaydedilmesi: şimdilik yalnızca oturum boyunca geçerli; kaydetme anı kararıyla birlikte netleşecek.
- Ok tuşları (Enes kararı): ← → sütunlar arası geçiş, o sütunda en son kullanılan bloğa döner; ↑ ↓ önce blok içinde kaydırır, sınıra gelince önceki / sonraki bloğa geçer. Başa sarma yoktur, boş sütun atlanır.
- Sürükleme ile ayırıcıyı tutarken fare hareketinin çözünürlüğü (hücre bazlı mı, piksel bazlı mı?). Terminal fare desteği piksel değil hücre bazlı olduğu için hücre bazlı varsayılmıştır.

## 11. Test

- 3 sütun ve 4 sütun düzenleri, farklı pencere boyutları
- Minimum boyut altı ve üstü geçişleri (genişlik ve 24 satır yükseklik)
- Oranların küçülen pencerede korunması
- Tercihten 4. sütunun açılıp kapanması
- Türkçe ve İngilizce küçük pencere uyarısı
- İlk açılış düzeni ve sonradan düzenlemenin kalıcılığı
- Yapay zeka modülü kurulu değilken AI bloğunun "henüz yapay zeka desteği eklenmedi" göstermesi

## 12. Yapay zeka (LLM) ilkesi

- Yapay zeka desteği çekirdeğin bağımlılığı değildir. Çekirdek bir model sağlayıcısı içermez ve bir model olmadan da tam çalışır.
- Yapay zeka, kataloğdan kurulan ayrı bir modüldür. Kurulu olduğunda kendi sağlayıcısını ve AI bloğunu kendisi sağlar.
- Çekirdek, mevcut `command_center.llm` giriş noktası sözleşmesi üzerinden sağlayıcıyı keşfeder; sağlayıcı yoksa AI bloğu yer tutucu metnini gösterir.
- Çekirdekte soru kutusu yoktur. Kullanıcı yapay zekaya soru sormak isterse bunu AI modülünün kendi arayüzünde yapar.
- Model boyutu ve seçimi (~4B sınıfı varsayılan, daha büyük modeller için kullanıcı seçimi) modül sorumluluğundadır, çekirdeğin değil.
