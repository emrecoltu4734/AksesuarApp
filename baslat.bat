@echo off
rem AksesuarApp - Windows baslatma dosyasi. Cift tiklayin.
cd /d "%~dp0"

if exist .venv\Scripts\python.exe goto kurulu
echo Ilk kurulum yapiliyor, birkac dakika surebilir...
py -m venv .venv 2>nul
if not exist .venv\Scripts\python.exe python -m venv .venv 2>nul
if not exist .venv\Scripts\python.exe goto pythonyok

:kurulu
echo Gerekli paketler kontrol ediliyor...
.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto pipbasarisiz
if not exist .env copy .env.example .env >nul
.venv\Scripts\python.exe manage.py migrate -v 0
if errorlevel 1 goto hata

if exist .kullanici-olusturuldu goto calistir
echo.
echo ============================================================
echo  Uygulamaya giris icin kullanici adi ve sifre belirleyin.
echo  E-posta sorulursa bos birakip Enter'a basabilirsiniz.
echo  Sifre yazarken ekranda gorunmez, bu normaldir.
echo ============================================================
.venv\Scripts\python.exe manage.py createsuperuser
if errorlevel 1 goto hata
echo ok> .kullanici-olusturuldu

:calistir
echo.
echo Uygulama aciliyor: http://127.0.0.1:8000
echo Kapatmak icin bu pencereyi kapatin.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8000"
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
pause
exit /b 0

:pythonyok
echo.
echo Python bulunamadi.
echo https://www.python.org/downloads/ adresinden Python indirin.
echo Kurulumun ilk ekraninda "Add python.exe to PATH" kutusunu isaretleyin.
echo Sonra bu dosyaya tekrar cift tiklayin.
pause
exit /b 1

:pipbasarisiz
echo.
echo Paketler yuklenemedi. Internet baglantinizi kontrol edip tekrar deneyin.
pause
exit /b 1

:hata
echo.
echo Bir hata olustu. Yukaridaki mesaji kaydedip destek isteyin.
pause
exit /b 1
