// oda_izleme.ino
// ESP32 oda izleme sisteminin ana dosyası.
//   - Ölçüm ve alarm loop() içinde, ağ işleri ayrı bir FreeRTOS görevinde çalışır.
//   - 10 saniyede bir ölçüm paketi bilgisayara gider (bağlantı yokken birikir, gelince akar).
//   - Bilgisayardan gelen komutlar (eşik değiştir, sustur, erken uyarı) uygulanır.

#include "ayarlar.h"
#include "secrets.h"

const unsigned long TELEMETRI_ARALIGI_MS = 10000;   // 10 saniyede bir ölçüm paketi

// ---------- Ortak değişkenler: bütün sekmeler bunları kullanır ----------
Olcum olcum = {0, 0, 0, 0, false};
Esikler esik = {ESIK_SICAKLIK, ESIK_NEM_UST, ESIK_NEM_ALT, ESIK_SES};
Durum durum = DURUM_NORMAL;
uint8_t alarmNedeni = 0;
bool sesAskida = false;
bool susturIstegi = false;
unsigned long erkenUyariBaslaMs = 0;
unsigned long erkenUyariSureMs = 0;
volatile bool wifiBagli = false;
volatile bool mqttBagli = false;
volatile int wifiRssi = 0;

QueueHandle_t olayKuyrugu;        // loop() -> agGorevi(): olaylar
QueueHandle_t telemetriKuyrugu;   // loop() -> agGorevi(): ölçüm paketleri
QueueHandle_t komutKuyrugu;       // agGorevi() -> loop(): Mac'ten gelen komutlar
unsigned long sonRaporMs = 0;
unsigned long sonTelemetriMs = 0;
uint32_t paketNo = 0;

// alarm.ino ve hafiza.ino bir olay olduğunda bu fonksiyonu çağırır.
void olayBildir(OlayTuru tur) {
  Serial.print(">>> OLAY: ");
  Serial.print(olayAdi(tur));
  if (tur == OLAY_ALARM_BASLADI || tur == OLAY_ALARM_TEKRAR || tur == OLAY_ALARM_SURUYOR) {
    Serial.print(" (");
    Serial.print(nedenYazisi(alarmNedeni));
    Serial.print(")");
  }
  Serial.println();

  OlayMesaji m;
  m.tur = tur;
  m.neden = alarmNedeni;
  m.olcum = olcum;
  m.esik = esik;
  m.zamanMs = millis();
  m.ts = saatEpoch();
  if (xQueueSend(olayKuyrugu, &m, 0) != pdTRUE) {
    Serial.println("Olay kuyrugu dolu, bildirim atlandi");
  }
}

// O anki ölçümleri bir pakete koyup ağ görevine bırakır.
// Kuyruk doluysa (Mac'e uzun süredir ulaşılamıyorsa) en eski paket atılır.
void telemetriHazirla() {
  TelemetriMesaji t;
  t.ts = saatEpoch();
  t.seq = paketNo++;
  t.olcum = olcum;
  t.esik = esik;
  t.durum = durum;
  t.rssi = wifiRssi;
  t.heap = ESP.getFreeHeap();
  if (xQueueSend(telemetriKuyrugu, &t, 0) != pdTRUE) {
    TelemetriMesaji eski;
    xQueueReceive(telemetriKuyrugu, &eski, 0);
    xQueueSend(telemetriKuyrugu, &t, 0);
  }
}

// Ağ görevi: Wi-Fi, MQTT ve Telegram işlerinin hepsi burada, çekirdek 0'da.
void agGorevi(void *parametre) {
  wifiBaslat();
  mqttBaslat();
  OlayMesaji olay;
  TelemetriMesaji paket;
  for (;;) {
    unsigned long simdi = millis();
    wifiKontrol(simdi);
    if (!wifiBagli) {
      mqttBagli = false;
      vTaskDelay(pdMS_TO_TICKS(500));
      continue;
    }
    mqttKontrol(simdi);

    // 1) Olaylar: önce Mac'e (MQTT), sonra telefona (Telegram)
    if (xQueueReceive(olayKuyrugu, &olay, pdMS_TO_TICKS(100)) == pdTRUE) {
      mqttOlayYayinla(olay);
      telegramSirayaAl(olay);
    }
    telegramIsle(millis());

    // 2) Ölçüm paketleri: MQTT bağlıyken birikenleri sırayla gönder
    while (mqttBagli && xQueuePeek(telemetriKuyrugu, &paket, 0) == pdTRUE) {
      if (!mqttOlcumYayinla(paket)) break;
      xQueueReceive(telemetriKuyrugu, &paket, 0);
    }
  }
}

void seriRapor(unsigned long simdi) {
  if (simdi - sonRaporMs < 2000) return;
  sonRaporMs = simdi;
  Serial.print("[");
  Serial.print(durumAdi(durum));
  Serial.print("] ");
  if (olcum.dhtGecerli) {
    Serial.print("T=");
    Serial.print(olcum.sicaklik, 1);
    Serial.print(" C  N=%");
    Serial.print(olcum.nem, 1);
  } else {
    Serial.print("DHT22 yok");
  }
  Serial.print("  ses=");
  Serial.print(olcum.ses);
  Serial.print("  | WiFi=");
  if (wifiBagli) Serial.print(wifiRssi);
  else Serial.print("yok");
  Serial.print("  MQTT=");
  Serial.println(mqttBagli ? "var" : "yok");
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println();
  Serial.println("=== Oda izleme sistemi ===");
  cikislarBaslat();
  ekranBaslat();
  sensorlerBaslat();
  esikleriYukle();
  Serial.print("Gecerli esikler: T>");
  Serial.print(esik.sicaklik, 1);
  Serial.print("  N<");
  Serial.print(esik.nemAlt, 0);
  Serial.print(" veya N>");
  Serial.print(esik.nemUst, 0);
  Serial.print("  ses>");
  Serial.println(esik.ses);

  olayKuyrugu = xQueueCreate(10, sizeof(OlayMesaji));
  telemetriKuyrugu = xQueueCreate(60, sizeof(TelemetriMesaji));   // 60 paket = 10 dakika
  komutKuyrugu = xQueueCreate(5, sizeof(Komut));
  xTaskCreatePinnedToCore(agGorevi, "ag", 16384, NULL, 1, NULL, 0);
  olayBildir(OLAY_ACILIS);
}

void loop() {
  unsigned long simdi = millis();

  Komut komut;                                   // Mac'ten komut geldiyse uygula
  while (xQueueReceive(komutKuyrugu, &komut, 0) == pdTRUE) komutUygula(komut);

  if (sesOlc(simdi)) sesKurali();
  if (dhtOlc(simdi)) dhtKurali();
  durumGuncelle(simdi);
  cikislariGuncelle(simdi);
  ekranGuncelle(simdi);
  seriRapor(simdi);

  if (simdi - sonTelemetriMs >= TELEMETRI_ARALIGI_MS) {
    sonTelemetriMs = simdi;
    telemetriHazirla();
  }
  delay(2);
}
