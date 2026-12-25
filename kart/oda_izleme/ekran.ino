// ekran.ino
// 0,91 inç OLED ekranı (128x32) yönetir.
// 1. satır büyük yazıyla durum, 2. satır ölçümler, 3. satır neden ya da bağlantı bilgisi.

#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

Adafruit_SSD1306 ekran(128, 32, &Wire, -1);   // 128x32; 64 yazarsan görüntü bozulur
bool ekranVar = false;
unsigned long sonEkranMs = 0;
char ekranNotu[22] = "";          // 3. satırda kısa süre gösterilen not
unsigned long ekranNotuBaslaMs = 0;
unsigned long ekranNotuSureMs = 0;

void ekranBaslat() {
  Wire.begin(PIN_SDA, PIN_SCL);
  Wire.beginTransmission(0x3C);            // OLED 0x3C adresinde cevap veriyor mu?
  if (Wire.endTransmission() != 0) {
    Serial.println("OLED bulunamadi; sistem ekransiz devam ediyor");
    return;
  }
  ekranVar = ekran.begin(SSD1306_SWITCHCAPVCC, 0x3C, true, false);
  if (!ekranVar) return;
  ekran.clearDisplay();
  ekran.setTextColor(SSD1306_WHITE);
  ekran.setTextSize(1);
  ekran.setCursor(0, 0);
  ekran.print("Oda izleme");
  ekran.setCursor(0, 12);
  ekran.print("aciliyor...");
  ekran.display();
}

// 3. satırda geçici bir not gösterir (örnek: yeni eşik değeri).
void ekranNotuGoster(const char *metin, unsigned long sureMs) {
  strncpy(ekranNotu, metin, sizeof(ekranNotu) - 1);
  ekranNotu[sizeof(ekranNotu) - 1] = 0;
  ekranNotuBaslaMs = millis();
  ekranNotuSureMs = sureMs;
}

// Yarım saniyede bir ekranı yeniden çizer.
void ekranGuncelle(unsigned long simdi) {
  if (!ekranVar) return;
  if (simdi - sonEkranMs < 500) return;
  sonEkranMs = simdi;

  char satir[24];
  ekran.clearDisplay();
  ekran.setTextColor(SSD1306_WHITE);

  // 1. satır: durum (büyük yazı)
  ekran.setTextSize(2);
  ekran.setCursor(0, 0);
  ekran.print(durumAdi(durum));

  // 2. satır: ölçümler
  ekran.setTextSize(1);
  ekran.setCursor(0, 16);
  if (olcum.dhtGecerli) {
    snprintf(satir, sizeof(satir), "%.1fC %%%.0f ses:%d", olcum.sicaklik, olcum.nem, olcum.ses);
  } else {
    snprintf(satir, sizeof(satir), "DHT22 yok  ses:%d", olcum.ses);
  }
  ekran.print(satir);

  // 3. satır: geçici not, alarm nedeni ya da bağlantı durumu
  ekran.setCursor(0, 24);
  bool notVar = (ekranNotuSureMs != 0) && (simdi - ekranNotuBaslaMs < ekranNotuSureMs);
  if (notVar) {
    ekran.print(ekranNotu);
  } else if (durum == DURUM_ALARM || durum == DURUM_SUSTURULDU) {
    ekran.print(nedenYazisi(alarmNedeni));
  } else if (wifiBagli) {
    snprintf(satir, sizeof(satir), "WiFi:%d MQTT:%s", wifiRssi, mqttBagli ? "var" : "yok");
    ekran.print(satir);
  } else {
    ekran.print("WiFi: yok");
  }
  ekran.display();
}
