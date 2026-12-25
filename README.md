# ESP32 Akıllı Oda İzleme

Odanın sıcaklığını, nemini ve gürültüsünü izleyen; sınır aşılınca hem yerinde alarm çalan hem de telefona haber veren sistem. Bilgisayarda çalışan yerel bir dil modeli durumu Türkçe açıklıyor ve soruları cevaplıyor.

**Temel ilke:** Alarm kararını kart kendisi verir. Wi-Fi kopsa, bilgisayar kapansa ya da yapay zekâ çalışmasa da alarm çalışır.

![Sistem mimarisi](gorseller/mimari.png)

## Neler yapıyor

- **Yerelde alarm:** Eşik, histerezis ve doğrulama ESP32'nin içinde; buzzer, LED ve OLED'i kart sürer.
- **Kesintiye dayanıklı haberleşme:** MQTT ile 10 saniyede bir ölçüm. Bağlantı koparsa 10 dakikaya kadar veri kartta bekler, ağ dönünce gönderilir.
- **Erken uyarı:** Python köprüsü z-skoru ve eğimle eşiğe hızla yaklaşan değerleri yakalar.
- **Yapay zekâ yorumu:** Ollama üzerinde Qwen 3.5 (4B). Modelin yazdığı her sayı ölçümlerle karşılaştırılır; ölçümde olmayan sayı varsa cevap atılır, yerine hazır özet gider.
- **Telegram'dan kontrol:** `/durum`, `/esik`, `/sustur`, `/ai_rapor` ya da serbest soru.

<img src="gorseller/telegram.jpg" width="320" alt="Telegram'da durum, erken uyarı ve yapay zekâ raporu">

## Ölçülen sonuçlar

| Deney | Sonuç |
| --- | --- |
| 60 saniyelik bağlantı kesintisi | 9,7 saniyede yeniden bağlandı, 1 paket kayboldu |
| MQTT gidiş-dönüş (30 deneme) | medyan 246 ms |
| 10 m ve duvar arkası | 18/18 paket ulaştı |
| Isıtma deneyinde erken uyarı | kartın alarmından 5,3 saniye önce |

![Kesinti deneyi](gorseller/kesinti.png)

Ham ölçümler [`deneyler/`](deneyler) klasöründe.

**Bilinen sınırlar:** 10 dakikadan uzun kesintide en eski ölçümler silinir. Kart yeni açıldığında ısınma yüzünden yanlış erken uyarı çıkabiliyor. Gürültü değeri desibel değil, bağıl bir seviyedir.

## Donanım

| Parça | Bağlantı |
| --- | --- |
| ESP32-WROOM-32D | |
| DHT22 (AM2302) | GPIO 4, 3,3 V |
| Ses modülü (analog çıkış) | GPIO 34, 3,3 V |
| Aktif buzzer + BC547 + 1 kΩ + 1N4148 | GPIO 27, 5 V |
| Yeşil, sarı, kırmızı LED + 220 Ω | GPIO 18, 19, 23 |
| Susturma butonu | GPIO 32 → GND |
| 0,91" OLED (SSD1306, 128x32) | SDA 21, SCL 22 |

## Kurulum

**1. Kart** (Arduino IDE, `esp32` kart paketi 3.x)

Kütüphaneler: DHT sensor library, Adafruit SSD1306, PubSubClient, ArduinoJson. `kart/oda_izleme/secrets.ornek.h` dosyasını `secrets.h` adıyla kopyala, bilgilerini yaz ve karta yükle.

**2. Bilgisayar** (Python 3.13, Mosquitto, Ollama)

```bash
ollama pull qwen3.5:4b-q4_K_M
cd kopru
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp env.ornek .env      # Telegram ve MQTT bilgilerini yaz
python kopru.py
```

Mosquitto'nun ağdan bağlantı kabul etmesi için ayar dosyasında `listener 1883`, `allow_anonymous false` ve bir `password_file` satırı gerekir.

## Klasörler

| Klasör | İçerik |
| --- | --- |
| `kart/oda_izleme` | ESP32 kodu (C++, FreeRTOS) |
| `kopru` | Kayıt, erken uyarı, dil modeli ve Telegram (Python) |
| `deneyler` | Ağ deneylerinin ham verileri |

Mersin Üniversitesi, Kablosuz ve Mobil Ağlar dersi projesi, 2026.
