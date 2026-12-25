// alarm.ino
// Kuralları değerlendirir, sistemin durumunu belirler;
// LED'leri, buzzer'ı ve butonu yönetir.
// Bütün karar kartın içinde verilir: Wi-Fi olmasa da çalışır.

bool ihlalSicaklik = false;
bool ihlalNemUst = false;
bool ihlalNemAlt = false;
bool ihlalSes = false;
int sayacSicaklik = 0;
int sayacNemUst = 0;
int sayacNemAlt = 0;
int sayacSesUst = 0;
int sayacSesAlt = 0;

bool buzzerAcik = false;
unsigned long buzzerKapanmaMs = 0;
unsigned long alarmBaslangicMs = 0;
unsigned long susturmaBaslangicMs = 0;
unsigned long sonHatirlatmaMs = 0;
bool arizaBildirildi = false;

volatile bool butonBayragi = false;
volatile unsigned long sonButonMs = 0;

// Butona basıldığı anda işlemci bu fonksiyonu çağırır (kesme).
void IRAM_ATTR butonKesmesi() {
  unsigned long simdi = millis();
  if (simdi - sonButonMs > 250) {   // 250 ms içindeki kontak titreşimini yok say
    sonButonMs = simdi;
    butonBayragi = true;
  }
}

void cikislarBaslat() {
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
  pinMode(PIN_YESIL, OUTPUT);
  pinMode(PIN_SARI, OUTPUT);
  pinMode(PIN_KIRMIZI, OUTPUT);
  pinMode(PIN_BUTON, INPUT_PULLUP);   // basılı değilken HIGH, basınca LOW

  // Açılış gösterisi: LED'ler sırayla, sonra kısa bip
  const int ledler[3] = {PIN_YESIL, PIN_SARI, PIN_KIRMIZI};
  for (int i = 0; i < 3; i++) {
    digitalWrite(ledler[i], HIGH);
    delay(250);
    digitalWrite(ledler[i], LOW);
  }
  digitalWrite(PIN_BUZZER, HIGH);
  delay(120);
  digitalWrite(PIN_BUZZER, LOW);
  buzzerKapanmaMs = millis();

  attachInterrupt(digitalPinToInterrupt(PIN_BUTON), butonKesmesi, FALLING);
}

const char *durumAdi(Durum d) {
  switch (d) {
    case DURUM_UYARI:      return "UYARI";
    case DURUM_ALARM:      return "ALARM";
    case DURUM_SUSTURULDU: return "SUSTURULDU";
    case DURUM_HATA:       return "HATA";
    default:               return "NORMAL";
  }
}

const char *olayAdi(OlayTuru t) {
  switch (t) {
    case OLAY_ACILIS:         return "acilis";
    case OLAY_ALARM_BASLADI:  return "alarm_basladi";
    case OLAY_ALARM_SURUYOR:  return "alarm_suruyor";
    case OLAY_ALARM_TEKRAR:   return "alarm_tekrar";
    case OLAY_SUSTURULDU:     return "susturuldu";
    case OLAY_ALARM_BITTI:    return "alarm_bitti";
    case OLAY_SENSOR_HATASI:  return "sensor_hatasi";
    case OLAY_SENSOR_DUZELDI: return "sensor_duzeldi";
    default:                  return "ayar_degisti";
  }
}

// Alarm nedenini kısa bir yazıya çevirir (ekran ve Seri Monitör için).
String nedenYazisi(uint8_t neden) {
  String s = "";
  if (neden & NEDEN_SICAKLIK)   s += "SICAKLIK ";
  if (neden & NEDEN_NEM_YUKSEK) s += "NEM-YUKSEK ";
  if (neden & NEDEN_NEM_DUSUK)  s += "NEM-DUSUK ";
  if (neden & NEDEN_SES)        s += "SES ";
  s.trim();
  return s;
}

// Değer sınırın ÜSTÜNE çıkınca ihlal sayılan kural (sıcaklık, yüksek nem).
// Üst üste DEBOUNCE_ORNEK ölçüm aşarsa ihlal başlar;
// değer sınırın histerezis kadar altına inince biter.
void ustKural(float deger, float sinir, float histerezis, int &sayac, bool &ihlal) {
  if (deger > sinir) {
    if (sayac < DEBOUNCE_ORNEK) sayac++;
    if (sayac >= DEBOUNCE_ORNEK) ihlal = true;
  } else {
    sayac = 0;
    if (deger < sinir - histerezis) ihlal = false;
  }
}

// Değer sınırın ALTINA inince ihlal sayılan kural (düşük nem).
void altKural(float deger, float sinir, float histerezis, int &sayac, bool &ihlal) {
  if (deger < sinir) {
    if (sayac < DEBOUNCE_ORNEK) sayac++;
    if (sayac >= DEBOUNCE_ORNEK) ihlal = true;
  } else {
    sayac = 0;
    if (deger > sinir + histerezis) ihlal = false;
  }
}

// Her yeni DHT22 ölçümünden sonra çağrılır.
void dhtKurali() {
  ustKural(olcum.sicaklik, esik.sicaklik, HISTEREZIS_SICAKLIK, sayacSicaklik, ihlalSicaklik);
  ustKural(olcum.nem, esik.nemUst, HISTEREZIS_NEM, sayacNemUst, ihlalNemUst);
  altKural(olcum.nem, esik.nemAlt, HISTEREZIS_NEM, sayacNemAlt, ihlalNemAlt);
}

// Her yeni ses ölçümünden sonra çağrılır.
// Tek bir alkış alarm üretmez: gürültü 3 saniye kesintisiz sürmelidir.
void sesKurali() {
  if (olcum.ses > esik.ses) {
    sayacSesAlt = 0;
    if (sayacSesUst < SES_IHLAL_ORNEK) sayacSesUst++;
    if (sayacSesUst >= SES_IHLAL_ORNEK) ihlalSes = true;
  } else {
    sayacSesUst = 0;
    if (olcum.ses < esik.ses * (1.0 - HISTEREZIS_SES)) {
      if (sayacSesAlt < SES_TEMIZ_ORNEK) sayacSesAlt++;
      if (sayacSesAlt >= SES_TEMIZ_ORNEK) ihlalSes = false;
    } else {
      sayacSesAlt = 0;
    }
  }
}

uint8_t ihlalNedeni() {
  uint8_t n = 0;
  if (ihlalSicaklik) n |= NEDEN_SICAKLIK;
  if (ihlalNemUst)   n |= NEDEN_NEM_YUKSEK;
  if (ihlalNemAlt)   n |= NEDEN_NEM_DUSUK;
  if (ihlalSes)      n |= NEDEN_SES;
  return n;
}

// Alarm yok ama değerler eşiğe yaklaştıysa true döner (sarı LED).
bool uyariKosulu(unsigned long simdi) {
  if (erkenUyariSureMs != 0 && simdi - erkenUyariBaslaMs < erkenUyariSureMs) return true;
  if (sayacSesUst > 0) return true;   // gürültü eşiği geçti ama 3 saniye dolmadı
  if (!olcum.dhtGecerli) return false;
  if (olcum.sicaklik > esik.sicaklik - UYARI_PAYI_SICAKLIK) return true;
  if (olcum.nem > esik.nemUst - UYARI_PAYI_NEM) return true;
  if (olcum.nem < esik.nemAlt + UYARI_PAYI_NEM) return true;
  return false;
}

// Butona son kontrolden beri basıldıysa true döner.
bool butonBasildi() {
  if (!butonBayragi) return false;
  butonBayragi = false;
  return true;
}

void alarmaGec(unsigned long simdi) {
  durum = DURUM_ALARM;
  alarmBaslangicMs = simdi;
  sonHatirlatmaMs = simdi;
}

// Durum makinesi: NORMAL, UYARI, ALARM, SUSTURULDU, HATA
void durumGuncelle(unsigned long simdi) {
  // 1) Sensör arızası: DHT22 okunamıyorsa sıcaklık ve nem kuralları değerlendirilemez
  bool ariza = sensorArizali();
  if (ariza) {
    ihlalSicaklik = false;
    ihlalNemUst = false;
    ihlalNemAlt = false;
    sayacSicaklik = 0;
    sayacNemUst = 0;
    sayacNemAlt = 0;
  }
  if (ariza != arizaBildirildi) {
    arizaBildirildi = ariza;
    olayBildir(ariza ? OLAY_SENSOR_HATASI : OLAY_SENSOR_DUZELDI);
  }

  // 2) Şu an hangi kurallar ihlal ediliyor, susturma isteği var mı
  uint8_t neden = ihlalNedeni();
  if (neden != 0) alarmNedeni = neden;
  bool sustur = butonBasildi();
  if (susturIstegi) {
    susturIstegi = false;
    sustur = true;
  }

  // 3) Geçişler
  if (durum == DURUM_ALARM) {
    if (neden == 0) {
      durum = DURUM_NORMAL;
      olayBildir(OLAY_ALARM_BITTI);
    } else if (sustur) {
      durum = DURUM_SUSTURULDU;
      susturmaBaslangicMs = simdi;
      olayBildir(OLAY_SUSTURULDU);
    } else if (simdi - sonHatirlatmaMs >= HATIRLATMA_MS) {
      sonHatirlatmaMs = simdi;
      olayBildir(OLAY_ALARM_SURUYOR);
    }
  } else if (durum == DURUM_SUSTURULDU) {
    if (neden == 0) {
      durum = DURUM_NORMAL;
      olayBildir(OLAY_ALARM_BITTI);
    } else if (simdi - susturmaBaslangicMs >= SUSTURMA_SURESI_MS) {
      alarmaGec(simdi);
      olayBildir(OLAY_ALARM_TEKRAR);
    }
  } else if (neden != 0) {
    alarmaGec(simdi);
    olayBildir(OLAY_ALARM_BASLADI);
  }

  // 4) Alarm yoksa görünen durumu seç
  if (durum != DURUM_ALARM && durum != DURUM_SUSTURULDU) {
    if (ariza) durum = DURUM_HATA;
    else if (uyariKosulu(simdi)) durum = DURUM_UYARI;
    else durum = DURUM_NORMAL;
  }
}

// LED'leri ve buzzer'ı duruma göre sürer.
void cikislariGuncelle(unsigned long simdi) {
  bool yanipSonme = ((simdi / 400) % 2) == 0;
  bool sari = (durum == DURUM_UYARI) || (durum == DURUM_HATA && yanipSonme);
  bool kirmizi = (durum == DURUM_ALARM) || (durum == DURUM_SUSTURULDU && yanipSonme);
  digitalWrite(PIN_YESIL, (durum == DURUM_NORMAL) ? HIGH : LOW);
  digitalWrite(PIN_SARI, sari ? HIGH : LOW);
  digitalWrite(PIN_KIRMIZI, kirmizi ? HIGH : LOW);

  // Buzzer yalnız ALARM durumunda, kesik kesik öter
  bool otmeli = false;
  if (durum == DURUM_ALARM) {
    unsigned long faz = (simdi - alarmBaslangicMs) % (BUZZER_ACIK_MS + BUZZER_KAPALI_MS);
    otmeli = faz < BUZZER_ACIK_MS;
  }
  if (otmeli != buzzerAcik) {
    buzzerAcik = otmeli;
    digitalWrite(PIN_BUZZER, otmeli ? HIGH : LOW);
    if (!otmeli) buzzerKapanmaMs = simdi;
  }

  // Sistem kendi alarmını duymasın: buzzer öterken ve hemen sonrasında ses ölçülmez
  sesAskida = buzzerAcik || (simdi - buzzerKapanmaMs < SES_ASKI_MS);
}
