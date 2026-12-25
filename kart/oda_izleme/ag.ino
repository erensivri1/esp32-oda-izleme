// ag.ino
// Wi-Fi bağlantısı ve Telegram bildirimi.
// Buradaki fonksiyonları yalnız ağ görevi (ana dosyadaki agGorevi) çağırır.
// Böylece yavaş bir internet bağlantısı buzzer'ı ve ölçümü asla bekletmez.

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <time.h>

const unsigned long TELEGRAM_ARALIK_MS = 3000;     // iki mesaj arasında en az 3 saniye
const unsigned long TELEGRAM_TEKRAR_MS = 5000;     // gönderilemeyen mesaj 5 saniye sonra yeniden denenir
const unsigned long ALARM_BILDIRIM_MS  = 60000;    // yeni "alarm başladı" mesajı en sık dakikada bir
const unsigned long ESKI_OLAY_MS       = 600000;   // 10 dakikadan eski olay artık gönderilmez
const int BEKLEYEN_SINIRI = 6;
const char SATIR = 10;                             // satır başı karakteri

String bekleyenMetin[BEKLEYEN_SINIRI];             // gönderilmeyi bekleyen mesajlar
int bekleyenDeneme[BEKLEYEN_SINIRI];
int bekleyenBas = 0;
int bekleyenAdet = 0;
unsigned long sonDenemeMs = 0;
unsigned long beklemeMs = 0;

unsigned long sonWifiDenemeMs = 0;
unsigned long sonAlarmBildirimMs = 0;
bool alarmBildirildi = false;      // en az bir alarm mesajı gönderildi mi
bool alarmBastirildi = false;      // son alarmın mesajı bastırıldı mı
int bastirilanSayisi = 0;

void wifiBaslat() {
  WiFi.mode(WIFI_STA);             // kart bir ağa bağlanan cihaz olarak çalışsın
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_ADI, WIFI_SIFRE);
  sonWifiDenemeMs = millis();
  Serial.print("Wi-Fi'a baglaniliyor: ");
  Serial.println(WIFI_ADI);
}

// Bağlantıyı izler; koptuysa 15 saniyede bir yeniden dener.
void wifiKontrol(unsigned long simdi) {
  bool bagli = (WiFi.status() == WL_CONNECTED);
  if (bagli && !wifiBagli) {
    Serial.print("Wi-Fi baglandi. Kartin IP adresi: ");
    Serial.println(WiFi.localIP());
    configTime(0, 0, "pool.ntp.org", "time.google.com");   // saati internetten al
  }
  if (!bagli && wifiBagli) Serial.println("Wi-Fi baglantisi koptu");
  wifiBagli = bagli;
  if (bagli) {
    wifiRssi = WiFi.RSSI();        // sinyal gücü (dBm); 0'a ne kadar yakınsa o kadar iyi
    return;
  }
  if (simdi - sonWifiDenemeMs < 15000) return;
  sonWifiDenemeMs = simdi;
  wl_status_t d = WiFi.status();
  if (d == WL_NO_SSID_AVAIL) {
    Serial.println("Wi-Fi: ag bulunamadi. Ag adi dogru mu? Ag 2,4 GHz mi?");
  } else if (d == WL_CONNECT_FAILED) {
    Serial.println("Wi-Fi: baglanti reddedildi. Sifre dogru mu?");
  } else {
    Serial.println("Wi-Fi: henuz baglanamadi, yeniden deneniyor");
  }
  WiFi.disconnect();
  WiFi.begin(WIFI_ADI, WIFI_SIFRE);
}

// Saat internetten alındıysa epoch saniyesini, alınmadıysa 0 döndürür.
uint32_t saatEpoch() {
  time_t t = time(nullptr);
  return (t > 1700000000) ? (uint32_t)t : 0;
}

// Telegram'a tek bir mesaj gönderir. Başarılıysa true döner.
bool telegramGonder(const String &metin) {
  WiFiClientSecure istemci;
  istemci.useBuiltinCACertBundle();   // sunucunun gerçekten Telegram olduğunu doğrula
  istemci.setHandshakeTimeout(8);     // saniye

  HTTPClient http;
  http.setConnectTimeout(5000);       // milisaniye
  http.setTimeout(5000);
  String adres = String("https://api.telegram.org/bot") + TELEGRAM_TOKEN + "/sendMessage";
  if (!http.begin(istemci, adres)) {
    Serial.println("Telegram: baglanti baslatilamadi");
    return false;
  }
  http.addHeader("Content-Type", "application/json");

  JsonDocument govde;
  govde["chat_id"] = TELEGRAM_CHAT_ID;
  govde["text"] = metin;
  String json;
  serializeJson(govde, json);

  int kod = http.POST(json);
  bool tamam = (kod == 200);
  if (tamam) {
    Serial.println("Telegram: mesaj gonderildi");
  } else {
    Serial.print("Telegram hatasi, kod=");
    Serial.print(kod);
    Serial.print(" ");
    Serial.println(kod > 0 ? http.getString() : http.errorToString(kod));
  }
  http.end();
  return tamam;
}

// Alarm nedenini Türkçe yazıya çevirir (Telegram mesajı için).
String nedenTurkce(uint8_t neden) {
  String s = "";
  if (neden & NEDEN_SICAKLIK)   s += "sıcaklık, ";
  if (neden & NEDEN_NEM_YUKSEK) s += "yüksek nem, ";
  if (neden & NEDEN_NEM_DUSUK)  s += "düşük nem, ";
  if (neden & NEDEN_SES)        s += "gürültü, ";
  if (s.length() >= 2) s.remove(s.length() - 2);
  return s;
}

// Ölçümleri ve eşikleri alt alta yazar.
String olcumSatirlari(const OlayMesaji &m) {
  String s = "";
  if (m.olcum.dhtGecerli) {
    s += "Sıcaklık: " + String(m.olcum.sicaklik, 1) + " °C (eşik " + String(m.esik.sicaklik, 1) + ")";
    s += SATIR;
    s += "Nem: %" + String(m.olcum.nem, 1) + " (eşikler " + String(m.esik.nemAlt, 0) + " ve " + String(m.esik.nemUst, 0) + ")";
    s += SATIR;
  } else {
    s += "Sıcaklık ve nem: okunamıyor";
    s += SATIR;
  }
  s += "Gürültü seviyesi: " + String(m.olcum.ses) + " (eşik " + String(m.esik.ses) + ")";
  return s;
}

// Bir olayı Telegram mesajına çevirir.
String olayMetni(const OlayMesaji &m) {
  String s = "";
  switch (m.tur) {
    case OLAY_ACILIS:
      s = "Oda izleme sistemi açıldı ve internete bağlandı.";
      return s;
    case OLAY_ALARM_BASLADI:
      s = "ALARM! Sınır aşıldı: " + nedenTurkce(m.neden) + ".";
      break;
    case OLAY_ALARM_SURUYOR:
      s = "Alarm sürüyor: " + nedenTurkce(m.neden) + ".";
      break;
    case OLAY_ALARM_TEKRAR:
      s = "Susturma süresi doldu, sınır hâlâ aşılıyor: " + nedenTurkce(m.neden) + ".";
      break;
    case OLAY_SUSTURULDU:
      s = "Alarm susturuldu. Sınır aşımı sürerse 5 dakika sonra yeniden öter.";
      break;
    case OLAY_ALARM_BITTI:
      s = "Değerler normale döndü, alarm bitti.";
      break;
    case OLAY_SENSOR_HATASI:
      s = "DHT22 okunamıyor: sıcaklık ve nem ölçülemiyor. Kabloları kontrol et.";
      return s;
    case OLAY_SENSOR_DUZELDI:
      s = "DHT22 yeniden okunuyor.";
      return s;
    default:
      return s;
  }
  s += SATIR;
  s += olcumSatirlari(m);
  return s;
}

// Bir olayı gönderilecek mesajlar sırasına ekler.
// Aynı uyarının telefonu doldurmasını önleyen kurallar burada.
void telegramSirayaAl(const OlayMesaji &m) {
  unsigned long simdi = millis();
  if (m.tur == OLAY_AYAR_DEGISTI) return;          // bunu Mac tarafı bildiriyor

  // Kural 1: bağlantı yokken birikmiş, çok eski olayları gönderme
  unsigned long yas = simdi - m.zamanMs;
  if (yas > ESKI_OLAY_MS) return;

  // Kural 2: "alarm başladı" mesajı en sık dakikada bir gider
  if (m.tur == OLAY_ALARM_BASLADI) {
    if (alarmBildirildi && simdi - sonAlarmBildirimMs < ALARM_BILDIRIM_MS) {
      alarmBastirildi = true;
      bastirilanSayisi++;
      Serial.println("Telegram: alarm mesaji bastirildi (son 1 dakikada zaten gonderildi)");
      return;
    }
    alarmBildirildi = true;
    alarmBastirildi = false;
    sonAlarmBildirimMs = simdi;
  }
  // Kural 3: başlangıcı gönderilmeyen alarmın bitişi de gönderilmez
  if (m.tur == OLAY_ALARM_BITTI && alarmBastirildi) {
    alarmBastirildi = false;
    return;
  }

  if (bekleyenAdet >= BEKLEYEN_SINIRI) {
    Serial.println("Telegram: sira dolu, mesaj atlandi");
    return;
  }
  String metin = olayMetni(m);
  if (metin.length() == 0) return;
  if (yas > 60000) {
    metin += SATIR;
    metin += "(Not: bu olay yaklaşık " + String(yas / 60000) + " dakika önce oldu; o sırada bağlantı yoktu.)";
  }
  if (bastirilanSayisi > 0 && m.tur == OLAY_ALARM_BASLADI) {
    metin += SATIR;
    metin += "(Bu arada " + String(bastirilanSayisi) + " alarm mesajı bastırıldı.)";
    bastirilanSayisi = 0;
  }
  bool alarmMesaji = (m.tur == OLAY_ALARM_BASLADI || m.tur == OLAY_ALARM_TEKRAR);
  int yer = (bekleyenBas + bekleyenAdet) % BEKLEYEN_SINIRI;
  bekleyenMetin[yer] = metin;
  bekleyenDeneme[yer] = alarmMesaji ? 3 : 2;       // alarm mesajı 3 kez, diğerleri 2 kez denenir
  bekleyenAdet++;
}

// Sıradaki mesajı gönderir. Her çağrıda en fazla bir deneme yapar.
void telegramIsle(unsigned long simdi) {
  if (bekleyenAdet == 0) return;
  if (simdi - sonDenemeMs < beklemeMs) return;
  bool tamam = telegramGonder(bekleyenMetin[bekleyenBas]);
  sonDenemeMs = millis();
  bekleyenDeneme[bekleyenBas]--;
  if (tamam || bekleyenDeneme[bekleyenBas] <= 0) {
    if (!tamam) Serial.println("Telegram: mesaj gonderilemedi, vazgecildi");
    bekleyenMetin[bekleyenBas] = "";
    bekleyenBas = (bekleyenBas + 1) % BEKLEYEN_SINIRI;
    bekleyenAdet--;
    beklemeMs = TELEGRAM_ARALIK_MS;
  } else {
    beklemeMs = TELEGRAM_TEKRAR_MS;
  }
}
