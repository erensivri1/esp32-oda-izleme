// mqtt.ino
// MQTT: ölçümleri ve olayları Mac'teki Mosquitto'ya gönderir, Mac'ten komut alır.
// Buradaki fonksiyonları da yalnız ağ görevi çağırır.

#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

const char *KONU_OLCUM = "room1/sensors";   // kart -> Mac: 10 saniyede bir ölçüm
const char *KONU_OLAY  = "room1/events";    // kart -> Mac: alarm başladı, bitti...
const char *KONU_DURUM = "room1/status";    // kart -> Mac: online / offline
const char *KONU_AYAR  = "room1/config";    // Mac -> kart: eşik değiştir, sustur...

WiFiClient mqttSoketi;
PubSubClient mqtt(mqttSoketi);
unsigned long sonMqttDenemeMs = 0;
bool mqttIlkDeneme = true;

// Mac'ten room1/config konusuna mesaj gelince çalışır.
// Komutu çözer ve ana döngüye iletir; eşikleri kendisi değiştirmez.
void mqttMesajGeldi(char *konu, byte *veri, unsigned int uzunluk) {
  JsonDocument doc;
  if (deserializeJson(doc, veri, uzunluk)) {
    Serial.println("MQTT: anlasilmayan komut yok sayildi");
    return;
  }
  const char *komut = doc["komut"] | "";
  Komut k;
  memset(&k, 0, sizeof(k));
  if (strcmp(komut, "esik") == 0) {
    k.tur = KOMUT_ESIK;
    strlcpy(k.ad, doc["ad"] | "", sizeof(k.ad));
    k.deger = doc["deger"] | NAN;
  } else if (strcmp(komut, "esik_sifirla") == 0) {
    k.tur = KOMUT_ESIK_SIFIRLA;
  } else if (strcmp(komut, "sustur") == 0) {
    k.tur = KOMUT_SUSTUR;
  } else if (strcmp(komut, "erken_uyari") == 0) {
    k.tur = KOMUT_ERKEN_UYARI;
    k.deger = doc["sure_sn"] | 60.0;
  } else {
    Serial.println("MQTT: bilinmeyen komut yok sayildi");
    return;
  }
  xQueueSend(komutKuyrugu, &k, 0);
}

void mqttBaslat() {
  mqtt.setServer(MQTT_SUNUCU, MQTT_PORT);
  mqtt.setBufferSize(512);     // varsayılan 256 bayt bizim mesajlara dar gelir
  mqtt.setKeepAlive(10);       // 10 saniye: kopma hızlı fark edilsin
  mqtt.setSocketTimeout(5);
  mqtt.setCallback(mqttMesajGeldi);
}

// Bağlıysa gelen mesajları işler; değilse 10 saniyede bir bağlanmayı dener.
void mqttKontrol(unsigned long simdi) {
  if (mqtt.connected()) {
    mqtt.loop();
    mqttBagli = true;
    return;
  }
  if (mqttBagli) Serial.println("MQTT baglantisi koptu");
  mqttBagli = false;
  if (!mqttIlkDeneme && simdi - sonMqttDenemeMs < 10000) return;
  mqttIlkDeneme = false;
  sonMqttDenemeMs = simdi;

  // Son vasiyet (LWT): kart aniden koparsa Mosquitto bizim yerimize "offline" yayınlar.
  bool tamam = mqtt.connect(MQTT_ISTEMCI_ADI, MQTT_KULLANICI, MQTT_SIFRE,
                            KONU_DURUM, 1, true, "offline");
  if (tamam) {
    mqtt.publish(KONU_DURUM, "online", true);
    mqtt.subscribe(KONU_AYAR, 1);
    mqttBagli = true;
    Serial.println("MQTT baglandi");
    return;
  }
  int kod = mqtt.state();
  Serial.print("MQTT baglanamadi, kod=");
  Serial.print(kod);
  if (kod == -2) Serial.println(" (sunucuya ulasilamadi: Mac'in IP adresi dogru mu, Mosquitto acik mi?)");
  else if (kod == 4 || kod == 5) Serial.println(" (kullanici adi ya da sifre yanlis)");
  else Serial.println();
}

double birOndalik(float x) {
  return round(x * 10.0) / 10.0;
}

// Bir ölçüm paketini room1/sensors konusuna yayınlar.
bool mqttOlcumYayinla(const TelemetriMesaji &t) {
  JsonDocument doc;
  doc["ts"] = t.ts;
  doc["seq"] = t.seq;
  if (t.olcum.dhtGecerli) {
    doc["t"] = birOndalik(t.olcum.sicaklik);
    doc["h"] = birOndalik(t.olcum.nem);
  } else {
    doc["t"] = nullptr;      // DHT22 okunamıyorsa değer yerine null gider
    doc["h"] = nullptr;
  }
  doc["ses"] = t.olcum.ses;
  doc["rssi"] = t.rssi;
  doc["heap"] = t.heap;
  doc["durum"] = durumAdi(t.durum);
  JsonObject e = doc["esik"].to<JsonObject>();
  e["sicaklik"] = birOndalik(t.esik.sicaklik);
  e["nem_ust"] = birOndalik(t.esik.nemUst);
  e["nem_alt"] = birOndalik(t.esik.nemAlt);
  e["ses"] = t.esik.ses;
  char yuk[400];
  size_t n = serializeJson(doc, yuk, sizeof(yuk));
  return mqtt.publish(KONU_OLCUM, (const uint8_t *)yuk, n, false);
}

// Bir olayı room1/events konusuna yayınlar.
bool mqttOlayYayinla(const OlayMesaji &m) {
  if (!mqtt.connected()) return false;
  JsonDocument doc;
  doc["ts"] = m.ts;
  doc["olay"] = olayAdi(m.tur);
  JsonArray neden = doc["neden"].to<JsonArray>();
  if (m.neden & NEDEN_SICAKLIK)   neden.add("sicaklik");
  if (m.neden & NEDEN_NEM_YUKSEK) neden.add("nem_yuksek");
  if (m.neden & NEDEN_NEM_DUSUK)  neden.add("nem_dusuk");
  if (m.neden & NEDEN_SES)        neden.add("ses");
  if (m.olcum.dhtGecerli) {
    doc["t"] = birOndalik(m.olcum.sicaklik);
    doc["h"] = birOndalik(m.olcum.nem);
  } else {
    doc["t"] = nullptr;
    doc["h"] = nullptr;
  }
  doc["ses"] = m.olcum.ses;
  JsonObject e = doc["esik"].to<JsonObject>();
  e["sicaklik"] = birOndalik(m.esik.sicaklik);
  e["nem_ust"] = birOndalik(m.esik.nemUst);
  e["nem_alt"] = birOndalik(m.esik.nemAlt);
  e["ses"] = m.esik.ses;
  char yuk[400];
  size_t n = serializeJson(doc, yuk, sizeof(yuk));
  return mqtt.publish(KONU_OLAY, (const uint8_t *)yuk, n, false);
}
