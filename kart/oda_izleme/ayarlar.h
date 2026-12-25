// ayarlar.h
// Pinler, eşikler, zamanlamalar ve ortak tipler.
// Kendi ortamına göre değiştirilecek tek yer 2. bölümdeki eşiklerdir.

#pragma once
#include <Arduino.h>

// ---------- 1) Pinler ----------
const int PIN_DHT     = 4;    // DHT22 veri pini (DAT / OUT)
const int PIN_SES     = 34;   // ses modülünün AO (analog) çıkışı
const int PIN_BUZZER  = 27;   // 1 kΩ direnç üzerinden BC547'nin bazı
const int PIN_YESIL   = 18;
const int PIN_SARI    = 19;
const int PIN_KIRMIZI = 23;
const int PIN_BUTON   = 32;   // butonun öbür ucu GND'de
const int PIN_SDA     = 21;   // OLED SDA
const int PIN_SCL     = 22;   // OLED SCL

// ---------- 2) Eşikler: DEĞİŞTİREBİLİRSİN ----------
const float ESIK_SICAKLIK = 30.0;   // °C; bunun üstü alarm
const float ESIK_NEM_UST  = 70.0;   // %; bunun üstü alarm
const float ESIK_NEM_ALT  = 30.0;   // %; bunun altı alarm
const int   ESIK_SES      = 300;    // bağıl gürültü seviyesi; kendi odanda ölçüp ayarla

// ---------- 3) Alarm davranışı ----------
const float HISTEREZIS_SICAKLIK = 1.0;    // alarm 30'da başlar, 29'un altında biter
const float HISTEREZIS_NEM      = 3.0;
const float HISTEREZIS_SES      = 0.10;   // oran: ses alarmı eşiğin %10 altında biter
const int   DEBOUNCE_ORNEK      = 3;      // üst üste 3 ölçüm (yaklaşık 6 saniye)
const float UYARI_PAYI_SICAKLIK = 2.0;    // eşiğe 2 °C kala sarı LED
const float UYARI_PAYI_NEM      = 5.0;    // eşiğe 5 puan kala sarı LED
const int   SES_IHLAL_ORNEK     = 15;     // 15 x 200 ms = 3 saniye kesintisiz gürültü
const int   SES_TEMIZ_ORNEK     = 10;     // ses alarmının bitmesi için 10 sessiz ölçüm
const int   DHT_HATA_SINIRI     = 5;      // üst üste 5 hatalı okuma = sensör arızası

const unsigned long SUSTURMA_SURESI_MS = 300000;  // susturma 5 dakika geçerli
const unsigned long HATIRLATMA_MS      = 300000;  // alarm sürerse 5 dakikada bir hatırlat
const unsigned long BUZZER_ACIK_MS     = 400;     // alarmda 0,4 saniye öt
const unsigned long BUZZER_KAPALI_MS   = 2100;    // 2,1 saniye sus
const unsigned long SES_ASKI_MS        = 1000;    // buzzer sustuktan sonra 1 saniye ses ölçme

// ---------- 4) Ölçüm zamanlaması ----------
const unsigned long DHT_ARALIGI_MS = 2000;   // DHT22 en sık 2 saniyede bir okunur
const unsigned long SES_ARALIGI_MS = 200;    // saniyede 5 ses ölçümü
const unsigned long SES_PENCERE_MS = 50;     // her dinleme penceresi 50 ms
const float SES_EMA_ALFA = 0.3;              // filtre: yeni ölçümün ağırlığı

// ---------- 5) Ortak tipler ----------
enum Durum { DURUM_NORMAL, DURUM_UYARI, DURUM_ALARM, DURUM_SUSTURULDU, DURUM_HATA };

// Alarm nedeni. Birden fazlası aynı anda olabilir; o yüzden bit bit tutulur.
const uint8_t NEDEN_SICAKLIK   = 1;
const uint8_t NEDEN_NEM_YUKSEK = 2;
const uint8_t NEDEN_NEM_DUSUK  = 4;
const uint8_t NEDEN_SES        = 8;

struct Olcum {
  float sicaklik;     // °C
  float nem;          // %
  int   ses;          // filtrelenmiş bağıl gürültü seviyesi
  int   sesHam;       // son ham ölçüm (eşik ayarlarken işe yarar)
  bool  dhtGecerli;   // DHT22 okunabiliyor mu
};

struct Esikler {
  float sicaklik;
  float nemUst;
  float nemAlt;
  int   ses;
};

enum OlayTuru {
  OLAY_ACILIS,
  OLAY_ALARM_BASLADI,
  OLAY_ALARM_SURUYOR,
  OLAY_ALARM_TEKRAR,
  OLAY_SUSTURULDU,
  OLAY_ALARM_BITTI,
  OLAY_SENSOR_HATASI,
  OLAY_SENSOR_DUZELDI,
  OLAY_AYAR_DEGISTI
};

// Ağ görevine iletilen olay paketi
struct OlayMesaji {
  OlayTuru tur;
  uint8_t  neden;
  Olcum    olcum;
  Esikler  esik;
  unsigned long zamanMs;   // olayın olduğu an (millis)
  uint32_t ts;             // olayın saati (epoch saniye); saat bilinmiyorsa 0
};

// Mac'e gönderilen ölçüm paketi
struct TelemetriMesaji {
  uint32_t ts;
  uint32_t seq;
  Olcum    olcum;
  Esikler  esik;
  Durum    durum;
  int      rssi;
  uint32_t heap;
};

// Mac'ten gelen komut
enum KomutTuru { KOMUT_ESIK, KOMUT_ESIK_SIFIRLA, KOMUT_SUSTUR, KOMUT_ERKEN_UYARI };

struct Komut {
  KomutTuru tur;
  char  ad[12];    // "sicaklik", "nem_ust", "nem_alt" ya da "ses"
  float deger;
};
