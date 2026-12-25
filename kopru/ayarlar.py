# ayarlar.py
# Köprünün ayarları. Gizli bilgiler koddan değil, .env dosyasından okunur.

import os
from dotenv import load_dotenv

load_dotenv()   # aynı klasördeki .env dosyasını okur


def zorunlu(ad):
    deger = os.getenv(ad, "").strip()
    if not deger or deger.startswith("BURAYA"):
        raise SystemExit("HATA: .env dosyasında " + ad + " doldurulmamış.")
    return deger


# ---------- Gizli bilgiler (.env dosyasından) ----------
TELEGRAM_TOKEN = zorunlu("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = zorunlu("TELEGRAM_CHAT_ID")
MQTT_KULLANICI = zorunlu("MQTT_KULLANICI")
MQTT_SIFRE = zorunlu("MQTT_SIFRE")

# ---------- Adresler: değiştirmen gerekmez ----------
MQTT_SUNUCU = os.getenv("MQTT_SUNUCU", "127.0.0.1")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
OLLAMA_ADRES = os.getenv("OLLAMA_ADRES", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:4b-q4_K_M")
TELEGRAM_ADRES = os.getenv("TELEGRAM_ADRES", "https://api.telegram.org")
VERITABANI = os.getenv("VERITABANI", "oda.db")

# ---------- MQTT konuları: karttaki mqtt.ino ile aynı ----------
KONU_OLCUM = "room1/sensors"
KONU_OLAY = "room1/events"
KONU_DURUM = "room1/status"
KONU_AYAR = "room1/config"

# ---------- Erken uyarı ayarları ----------
PENCERE = 60                  # 60 ölçüm x 10 saniye = 10 dakikalık pencere
EN_AZ_OLCUM = 18              # 3 dakikalık veri birikmeden erken uyarı verilmez
EGIM_ADIMI = 6                # eğim: 6 ölçüm (1 dakika) önceki değerle fark
Z_SINIRI = 3.0                # ortalamadan 3 standart sapma uzaklık olağandışı sayılır
EGIM_SICAKLIK = 1.0           # 1 dakikada 1 °C'den hızlı değişim
EGIM_NEM = 8.0                # 1 dakikada 8 puandan hızlı değişim
ERKEN_UYARI_DAKIKA = 5        # yalnız 5 dakika içinde eşiğe varacak gidişler uyarılır
ERKEN_UYARI_ARALIGI = 300     # aynı ölçüm için erken uyarı en sık 5 dakikada bir
OZET_DAKIKA = 10              # rapor ve sorularda bakılan süre
