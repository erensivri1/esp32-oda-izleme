// hafiza.ino
// Uzaktan değiştirilen eşikleri kartın kalıcı belleğinde (NVS) saklar.
// Böylece kartın fişi çekilse de yeni eşikler unutulmaz.
// Mac'ten gelen komutlar da burada uygulanır.

#include <Preferences.h>

Preferences hafiza;

// Kalıcı bellekte kayıtlı eşik varsa onu, yoksa ayarlar.h'deki değeri kullanır.
void esikleriYukle() {
  hafiza.begin("oda", false);
  esik.sicaklik = hafiza.getFloat("sicaklik", ESIK_SICAKLIK);
  esik.nemUst   = hafiza.getFloat("nem_ust", ESIK_NEM_UST);
  esik.nemAlt   = hafiza.getFloat("nem_alt", ESIK_NEM_ALT);
  esik.ses      = hafiza.getInt("ses", ESIK_SES);
  hafiza.end();
}

void esikleriKaydet() {
  hafiza.begin("oda", false);
  hafiza.putFloat("sicaklik", esik.sicaklik);
  hafiza.putFloat("nem_ust", esik.nemUst);
  hafiza.putFloat("nem_alt", esik.nemAlt);
  hafiza.putInt("ses", esik.ses);
  hafiza.end();
}

// Kayıtlı eşikleri siler; ayarlar.h'deki değerlere döner.
void esikleriSifirla() {
  hafiza.begin("oda", false);
  hafiza.clear();
  hafiza.end();
  esik.sicaklik = ESIK_SICAKLIK;
  esik.nemUst = ESIK_NEM_UST;
  esik.nemAlt = ESIK_NEM_ALT;
  esik.ses = ESIK_SES;
}

// Mac'ten gelen bir komutu uygular. Ana döngüden (loop) çağrılır.
void komutUygula(const Komut &k) {
  if (k.tur == KOMUT_SUSTUR) {
    susturIstegi = true;
    return;
  }
  if (k.tur == KOMUT_ERKEN_UYARI) {
    float sure = k.deger;
    if (isnan(sure) || sure < 1) sure = 60;
    if (sure > 600) sure = 600;
    erkenUyariBaslaMs = millis();
    erkenUyariSureMs = (unsigned long)(sure * 1000);
    ekranNotuGoster("Erken uyari (Mac)", 5000);
    return;
  }
  if (k.tur == KOMUT_ESIK_SIFIRLA) {
    esikleriSifirla();
    ekranNotuGoster("Esikler sifirlandi", 5000);
    olayBildir(OLAY_AYAR_DEGISTI);
    return;
  }

  // KOMUT_ESIK: yalnız makul aralıktaki değerler kabul edilir
  bool gecerli = false;
  float d = k.deger;
  if (strcmp(k.ad, "sicaklik") == 0 && d >= 0 && d <= 60) {
    esik.sicaklik = d;
    gecerli = true;
  } else if (strcmp(k.ad, "nem_ust") == 0 && d > esik.nemAlt && d <= 100) {
    esik.nemUst = d;
    gecerli = true;
  } else if (strcmp(k.ad, "nem_alt") == 0 && d >= 0 && d < esik.nemUst) {
    esik.nemAlt = d;
    gecerli = true;
  } else if (strcmp(k.ad, "ses") == 0 && d >= 10 && d <= 4095) {
    esik.ses = (int)d;
    gecerli = true;
  }
  if (!gecerli) {
    Serial.println("Gecersiz esik komutu yok sayildi");
    return;
  }
  esikleriKaydet();
  char notu[22];
  snprintf(notu, sizeof(notu), "Yeni %s: %.1f", k.ad, d);
  ekranNotuGoster(notu, 5000);
  Serial.print("Esik degisti: ");
  Serial.println(notu);
  olayBildir(OLAY_AYAR_DEGISTI);
}
