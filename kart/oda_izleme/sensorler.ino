// sensorler.ino
// DHT22'yi (sıcaklık, nem) ve ses modülünü okur.
// Sonuçları ana dosyadaki "olcum" değişkenine yazar.

#include <DHT.h>

DHT dht(PIN_DHT, DHT22);
float sesFiltre = 0;            // filtrelenmiş ses seviyesi
unsigned long sonDhtMs = 0;
unsigned long sonSesMs = 0;
int dhtHataSayisi = 0;          // üst üste başarısız DHT22 okuması

void sensorlerBaslat() {
  dht.begin();
  pinMode(PIN_SES, INPUT);
  analogReadResolution(12);     // analogRead 0-4095 arası değer verir
}

// DHT22 üst üste çok kez okunamadıysa true döner.
bool sensorArizali() {
  return dhtHataSayisi >= DHT_HATA_SINIRI;
}

// 2 saniyede bir DHT22'yi okur. Yeni ve geçerli ölçüm geldiyse true döner.
bool dhtOlc(unsigned long simdi) {
  if (simdi - sonDhtMs < DHT_ARALIGI_MS) return false;
  sonDhtMs = simdi;
  float n = dht.readHumidity(true);   // true: sensörden taze ölçüm iste
  float s = dht.readTemperature();
  if (isnan(n) || isnan(s)) {
    if (dhtHataSayisi < 1000) dhtHataSayisi++;
    if (sensorArizali()) olcum.dhtGecerli = false;
    return false;
  }
  dhtHataSayisi = 0;
  olcum.nem = n;
  olcum.sicaklik = s;
  olcum.dhtGecerli = true;
  return true;
}

// 50 ms boyunca mikrofonu dinler.
// Ses bir dalgadır: en yüksek ile en düşük değerin farkı gürültünün şiddetini verir.
int sesPenceresi() {
  unsigned long baslangic = millis();
  int enAz = 4095;
  int enCok = 0;
  while (millis() - baslangic < SES_PENCERE_MS) {
    int v = analogRead(PIN_SES);
    if (v < enAz) enAz = v;
    if (v > enCok) enCok = v;
  }
  return enCok - enAz;
}

// Üç sayının ortancası: tek bir anlık sıçramayı eler.
int ortanca(int a, int b, int c) {
  if ((a >= b && a <= c) || (a <= b && a >= c)) return a;
  if ((b >= a && b <= c) || (b <= a && b >= c)) return b;
  return c;
}

// 200 ms'de bir ses seviyesini ölçer. Yeni ölçüm yapıldıysa true döner.
// Buzzer öterken ve sustuktan sonraki 1 saniyede ölçüm yapılmaz (sesAskida).
bool sesOlc(unsigned long simdi) {
  if (simdi - sonSesMs < SES_ARALIGI_MS) return false;
  sonSesMs = simdi;
  if (sesAskida) return false;
  int p1 = sesPenceresi();
  int p2 = sesPenceresi();
  int p3 = sesPenceresi();
  int ham = ortanca(p1, p2, p3);
  sesFiltre = SES_EMA_ALFA * ham + (1.0 - SES_EMA_ALFA) * sesFiltre;
  olcum.sesHam = ham;
  olcum.ses = (int)(sesFiltre + 0.5);
  return true;
}
