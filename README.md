# AksesuarApp

Şal, eşarp, bere, şapka ve çanta satabileceğimiz mağaza, butik ve toptancıları
**bulmak ve takip etmek** için tek kişilik bir araç.

Uygulama firmaları bulur ve mesajı hazırlar. **Mesajı siz gönderirsiniz.**
Otomatik toplu mesaj yoktur, Instagram'ı tarayan bot da yoktur.

## Neler yapıyor?

| Ekran | Ne işe yarar |
|---|---|
| **Google'da ara** | "şal toptancısı" + şehir (+ ilçe) ile Google Haritalar'da arar. Telefon, web sitesi, puan gösterir. Daha önce kaydettiklerinizi işaretler. |
| **Instagram ekle** | Instagram'da kendiniz bulduğunuz hesapların adlarını topluca yapıştırırsınız. Zaten kayıtlı olanları söyler. |
| **Aday detayı** | WhatsApp'ta hazır mesajla açma, Instagram mesaj ekranını açma, mesajı kopyalama, "Mesaj attım" ile kayıt. |
| **Web sitesinden bul** | Firmanın kendi web sitesinden Instagram hesabını ve numaralarını bulur. |
| **Bugün** | Takip zamanı gelenler ve henüz yazılmamış adaylar, durum sayıları (huni). |
| **Bir daha yazma** | İlgilenmeyen / ret diyen firmalar işaretlenir, mesaj butonları kapanır. |
| **Ürün grupları** | Her ürün grubu (ör. yaz şapkası) için hedef bölgeler, arama kelimeleri, Instagram hashtag'leri, web sitesi "uyum kelimeleri", mağazalara ulaşma ayları ve özel mesaj şablonları. |
| **Firma ekle** | Google Haritalar'da tarayıcıdan, fuarda veya çarşıda bulduğunuz firmayı elle ekleme. API çağrısı harcamaz; benzer kayıt varsa uyarır. |
| **Rapor** | Ürün grubu, işletme tipi ve kaynağa göre yanıt ve sipariş oranları. |
| **Öncelik puanı** | Her firmaya 0–100 puan ve nedenleri. Arama sonuçları ve "Bugün" listesi en uygun firmadan başlar. |
| **Katalog gönderimi** | Her ürün grubuna ayrı katalog linki; "Katalog gönderdim" butonu durumu ve takip tarihini günceller. |

Ürün gruplarını ve şablonları menüdeki **Ürün grupları** ve **Şablonlar** bölümlerinden
düzenleyin. Başlangıçta "Yaz şapkası" ve örnek olarak "Kış ürünleri" grubu gelir.

## En kolay yol: çift tıklayarak açma

1. https://www.python.org/downloads/ adresinden Python'u kurun. Windows'ta kurulumun
   ilk ekranında **"Add python.exe to PATH"** kutusunu işaretleyin.
2. Proje klasöründe Windows'ta **`baslat.bat`**, macOS'ta **`baslat.command`** dosyasına
   çift tıklayın. İlk açılışta kurulumu yapar ve sizden giriş için kullanıcı adı ve
   şifre ister. Sonraki açılışlarda doğrudan uygulamayı açar.
3. Uygulama tarayıcıda http://127.0.0.1:8000 adresinde açılır. Kullanırken siyah
   pencereyi kapatmayın; kapatınca uygulama da kapanır.

## Elle kurulum (Windows, macOS veya Linux)

Python 3.12 veya üstü gerekir.

```bash
git clone <repo-adresi> AksesuarApp
cd AksesuarApp
python -m venv .venv
```

Sanal ortamı açın. macOS/Linux:

```bash
source .venv/bin/activate
```

Windows (PowerShell):

```bash
.venv\Scripts\Activate.ps1
```

Sonra:

```bash
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Tarayıcıda http://127.0.0.1:8000 adresini açın ve oluşturduğunuz kullanıcıyla giriş yapın.

`.env` dosyasında en az `GOOGLE_PLACES_API_KEY` ve `CATALOG_URL` alanlarını doldurun.

## Google API anahtarı

1. https://console.cloud.google.com adresinde bir proje oluşturun ve faturalandırmayı açın.
2. "APIs & Services" bölümünden **Places API (New)** hizmetini etkinleştirin.
3. "Credentials" bölümünden bir API anahtarı oluşturun. Anahtarı yalnızca
   **Places API (New)** ile sınırlayın.
4. Anahtarı `.env` içindeki `GOOGLE_PLACES_API_KEY` satırına yazın.
5. Google Cloud'da bir **bütçe uyarısı** kurun. Uygulamadaki
   `GOOGLE_MONTHLY_CALL_LIMIT` ayrıca aylık çağrı sayısını sınırlar.

Telefon ve web sitesi alanları Google'ın daha pahalı fiyat grubundadır. Güncel
ücretleri ve aylık ücretsiz kullanım kotasını Google'ın fiyat sayfasından kontrol edin.

## Google verisi neden kaydedilmiyor?

Google'ın kuralları, Place ID dışındaki içeriğin (isim, telefon, adres…) kalıcı
saklanmasını kısıtlar. Bu yüzden:

- Kaydettiğiniz firmada yalnızca Google kimliği, verdiğiniz isim, sizin
  notlarınız ve firmanın kendi web sitesinden bulunan Instagram adı saklanır.
- Telefon detay ekranında Google'dan canlı gösterilir (1 API çağrısı).
- Numarayı arayıp/yazıp doğruladıktan sonra **"Bu numarayı doğruladım, kaydet"**
  derseniz artık sizin verinizdir ve Google'a tekrar sorulmaz.

## Öncelik puanı nasıl hesaplanır?

Bu bir satış olasılığı değil, "önce hangisine yazayım" sıralamasıdır
(`leads/services/scoring.py`):

| Kriter | En fazla | Nasıl |
|---|---|---|
| Ürün uyumu | 40 | Web sitesinde ürün grubunun "uyum kelimeleri" geçiyor mu; yoksa firma adında geçiyor mu |
| Ulaşılabilirlik | 25 | Cep telefonu (WhatsApp) 15, Instagram 10 |
| Aktif işletme | 20 | Google'daki yorum seviyesi (ham sayı saklanmaz) |
| İşletme tipi | 15 | Butik/mağaza/online 15, toptancı 8, bilinmiyor 5 |

70 ve üstü "Yüksek", 45–69 "Orta". Birkaç hafta sonra Rapor ekranındaki gerçek
yanıt oranlarına bakıp ağırlıkları değiştirin.

## Katalog linki

1. Kataloğu (PDF) Google Drive'a yükleyin, "Paylaş" → "Bağlantıya sahip olan herkes"
   → "Görüntüleyen" seçip linki kopyalayın.
2. Menüde **Ürün grupları** → ilgili grup → **Katalog linki** alanına yapıştırın.
   Yaz ve kış için ayrı katalog kullanabilirsiniz. Gruba link girilmezse `.env`
   içindeki `CATALOG_URL` kullanılır.
3. Mesajlardaki `{katalog}` bu linkle değişir. Gönderdikten sonra
   **"Katalog gönderdim"** butonuna basın.

## Mesaj şablonları

Menüdeki **Şablonlar** ile düzenlenir. Yer tutucular:

- `{firma}`: firma adı
- `{marka}`: `.env` içindeki `BRAND_NAME`
- `{katalog}`: `.env` içindeki `CATALOG_URL`
- `{urun}`: ürün grubunun adı
- `{urun_ozet}`: ürün grubundaki "Mesajda öne çıkacak cümle"

Bir şablona ürün grubu seçerseniz sadece o gruptaki firmalarda görünür.

## Dikkat edilecekler

- **WhatsApp:** Tanımadığınız numaralara kısa sürede çok mesaj atmak numaranızın
  kısıtlanmasına yol açabilir. Günde makul sayıda ve kişisel mesaj atın.
- **Mevzuat:** Firmalara ticari mesaj gönderirken 6563 sayılı kanun, İYS ve
  tacir/esnaf istisnasını bir hukukçuya teyit ettirin. Ret diyenleri
  "Bir daha yazma" ile işaretleyin.
- **Instagram:** Mesajlar elle gönderilir. Otomatik DM ya da tarama yapılmaz.

## Testler

```bash
python manage.py test leads
```

Testler Google'a gerçek istek atmaz; sahte yanıtlar kullanır.

## Klasör yapısı

```
aksesuar/            Django ayarları ve URL'ler
leads/
  models.py          Aday, temas kaydı, mesaj şablonu, API sayacı
  views.py           Ekranlar
  services/
    google_places.py Google Places API (New) istemcisi
    web_enrich.py    Web sitesinden Instagram/numara bulma (SSRF korumalı)
    quota.py         Aylık Google çağrı tavanı
    phone.py         Türk telefon numarası ve WhatsApp linki
    instagram.py     Instagram kullanıcı adı ayrıştırma
  templates/, static/
  tests/
```
