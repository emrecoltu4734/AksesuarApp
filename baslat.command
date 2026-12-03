#!/bin/bash
# AksesuarApp - macOS baslatma dosyasi. Cift tiklayin.
cd "$(dirname "$0")" || exit 1

if [ ! -x .venv/bin/python ]; then
  echo "Ilk kurulum yapiliyor, birkac dakika surebilir..."
  if ! python3 -m venv .venv; then
    echo "Python bulunamadi. https://www.python.org/downloads/ adresinden Python kurun."
    read -r -p "Kapatmak icin Enter'a basin." _
    exit 1
  fi
fi

echo "Gerekli paketler kontrol ediliyor..."
if ! .venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt; then
  echo "Paketler yuklenemedi. Internet baglantinizi kontrol edin."
  read -r -p "Kapatmak icin Enter'a basin." _
  exit 1
fi
[ -f .env ] || cp .env.example .env
.venv/bin/python manage.py migrate -v 0 || { read -r -p "Hata olustu. Enter." _; exit 1; }

if [ ! -f .kullanici-olusturuldu ]; then
  echo
  echo "Uygulamaya giris icin kullanici adi ve sifre belirleyin."
  echo "E-posta sorulursa bos birakip Enter'a basabilirsiniz. Sifre yazarken gorunmez."
  .venv/bin/python manage.py createsuperuser && echo ok > .kullanici-olusturuldu
fi

echo
echo "Uygulama aciliyor: http://127.0.0.1:8000  (kapatmak icin bu pencereyi kapatin)"
(sleep 3 && open http://127.0.0.1:8000) &
.venv/bin/python manage.py runserver 127.0.0.1:8000
