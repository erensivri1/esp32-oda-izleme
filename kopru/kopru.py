# kopru.py
# Köprü programı. Mac'te çalışır ve üç işi birleştirir:
#   1. Karttan MQTT ile gelen ölçüm ve olayları kaydeder, erken uyarı arar.
#   2. Alarm olduğunda ve sen istediğinde yapay zekâya yorum yazdırır.
#   3. Telegram'dan yazdığın komutları karta iletir.
# Çalıştırmak için: python kopru.py      Durdurmak için: Ctrl + C

import json
import queue
import threading
import time

import paho.mqtt.client as mqtt

import analiz
import ayarlar
import telegram_api
import yorum
from veritabani import Veritabani

YS = chr(10)   # satır başı karakteri

YARDIM = YS.join([
    "Komutlar:",
    "/durum - son ölçümler ve eşikler",
    "/ai_rapor - yapay zekânın son 10 dakika özeti",
    "/esik sicaklik 28 - sıcaklık eşiğini değiştir",
    "/esik nem_ust 65 - nem üst eşiğini değiştir",
    "/esik nem_alt 35 - nem alt eşiğini değiştir",
    "/esik ses 150 - gürültü eşiğini değiştir",
    "/esik sifirla - koddaki eşiklere dön",
    "/sustur - öten alarmı sustur",
    "Komut dışında bir şey yazarsan soru sayılır; örnek: Son on dakikada ne oldu?",
])

ESIK_ADLARI = {
    "sicaklik": "sicaklik", "sıcaklık": "sicaklik",
    "nem_ust": "nem_ust", "nemust": "nem_ust", "nem_üst": "nem_ust",
    "nem_alt": "nem_alt", "nemalt": "nem_alt",
    "ses": "ses", "gurultu": "ses", "gürültü": "ses",
}

is_kuyrugu = queue.Queue()      # MQTT'den ve Telegram'dan gelen işler buraya düşer
yorum_kuyrugu = queue.Queue()   # yapay zekâya gidecek işler

# Kart hakkında bildiklerimiz
kart = {"cevrimici": None, "olcum": None, "olcum_zamani": 0.0, "durum": "?",
        "esik": None, "son_seq": None, "kayip": 0}
son_erken_uyari = {}
onay_bekleyen = 0.0
db = None
mqtt_istemci = None


# ---------- MQTT ----------

def baglaninca(istemci, veri, bayraklar, kod, ozellikler):
    if kod.is_failure:
        print("MQTT: bağlantı reddedildi (" + str(kod) + "). .env dosyasındaki kullanıcı adı ve şifreyi kontrol et.")
        return
    print("MQTT: Mosquitto'ya bağlandı")
    istemci.subscribe([(ayarlar.KONU_OLCUM, 1), (ayarlar.KONU_OLAY, 1), (ayarlar.KONU_DURUM, 1)])


def kopunca(istemci, veri, bayraklar, kod, ozellikler):
    print("MQTT: bağlantı koptu, yeniden deneniyor")


def mesaj_gelince(istemci, veri, mesaj):
    is_kuyrugu.put(("mqtt", (mesaj.topic, mesaj.payload.decode("utf-8", "replace"))))


def karta_gonder(komut):
    mqtt_istemci.publish(ayarlar.KONU_AYAR, json.dumps(komut), qos=1)


# ---------- Yardımcı metinler ----------

def esik_metni(e):
    if not e:
        return "Eşikler henüz bilinmiyor."
    return ("Eşikler: sıcaklık " + str(e["sicaklik"]) + " °C, nem %" + str(e["nem_alt"])
            + " ve %" + str(e["nem_ust"]) + ", gürültü " + str(e["ses"]) + ".")


def durum_metni():
    p = kart["olcum"]
    if not p:
        return "Karttan henüz ölçüm gelmedi. Kart açık mı, Mosquitto'ya bağlı mı?"
    e = kart["esik"] or {}
    baglanti = "çevrimiçi" if kart["cevrimici"] else "çevrimdışı"
    satirlar = ["Durum: " + kart["durum"] + " (kart " + baglanti + ")"]
    if p.get("t") is not None:
        satirlar.append("Sıcaklık: " + str(p["t"]) + " °C (eşik " + str(e.get("sicaklik", "?")) + ")")
        satirlar.append("Nem: %" + str(p["h"]) + " (eşikler " + str(e.get("nem_alt", "?"))
                        + " ve " + str(e.get("nem_ust", "?")) + ")")
    else:
        satirlar.append("Sıcaklık ve nem: okunamıyor")
    satirlar.append("Gürültü seviyesi: " + str(p.get("ses")) + " (eşik " + str(e.get("ses", "?")) + ")")
    satirlar.append("Wi-Fi sinyali: " + str(p.get("rssi")) + " dBm")
    satirlar.append("Son ölçüm: " + str(round(time.time() - kart["olcum_zamani"])) + " saniye önce")
    satirlar.append("Kaybolan paket: " + str(kart["kayip"]))
    return YS.join(satirlar)


def guncel_olgular():
    # Rapor ve sorular için olgular: yalnız son 10 dakikanın kayıtları.
    # Kart 1 dakikadır ölçüm göndermiyorsa "şimdiki" değer verilmez; eski sayı güncel sanılmasın.
    simdiki = None
    if kart["olcum"] and time.time() - kart["olcum_zamani"] < 60:
        simdiki = dict(kart["olcum"])
        simdiki["durum"] = kart["durum"]
    sure = ayarlar.OZET_DAKIKA * 60
    return analiz.olgular(db.son_olcumler(ayarlar.PENCERE, sure), db.son_olaylar(sure),
                          kart["esik"], simdiki=simdiki)


# ---------- Karttan gelenler ----------

def olcum_isle(p):
    ts = p.get("ts") or 0
    taze = ts == 0 or abs(time.time() - ts) < 60    # bağlantı yokken birikmiş eski paket mi?
    db.olcum_ekle(p, ts if ts > 1700000000 else time.time())

    seq = p.get("seq")
    if seq is not None and kart["son_seq"] is not None and seq > kart["son_seq"] + 1:
        kart["kayip"] += seq - kart["son_seq"] - 1
    kart["son_seq"] = seq
    if p.get("esik"):
        kart["esik"] = p["esik"]
    if not taze:
        return
    kart["olcum"] = p
    kart["olcum_zamani"] = time.time()
    if p.get("durum"):
        kart["durum"] = p["durum"]

    # Erken uyarı: yalnız alarm yokken aranır
    if kart["durum"] not in ("NORMAL", "UYARI"):
        return
    sonuc = analiz.erken_uyari(db.son_olcumler(ayarlar.PENCERE), kart["esik"])
    if not sonuc:
        return
    ad, mesaj = sonuc
    if time.time() - son_erken_uyari.get(ad, 0) < ayarlar.ERKEN_UYARI_ARALIGI:
        return
    son_erken_uyari[ad] = time.time()
    print("Erken uyarı:", ad)
    telegram_api.gonder(mesaj)
    karta_gonder({"komut": "erken_uyari", "sure_sn": 60})   # kartta sarı LED yanar


def olay_isle(p):
    global onay_bekleyen
    db.olay_ekle(p)
    ad = p.get("olay")
    print("Karttan olay:", ad)
    if p.get("esik"):
        kart["esik"] = p["esik"]
    if ad in ("alarm_basladi", "alarm_tekrar", "alarm_suruyor"):
        kart["durum"] = "ALARM"
    elif ad == "susturuldu":
        kart["durum"] = "SUSTURULDU"
    elif ad == "alarm_bitti":
        kart["durum"] = "NORMAL"

    if ad == "alarm_basladi":
        simdiki = dict(p)
        simdiki["durum"] = "ALARM"
        olgular = analiz.olgular(db.son_olcumler(30, 300), [], kart["esik"], simdiki=simdiki, olay=p)
        yorum_kuyrugu.put(("alarm", olgular, None))
    elif ad == "ayar_degisti":
        onay_bekleyen = 0.0
        telegram_api.gonder("Kart yeni eşikleri kaydetti." + YS + esik_metni(kart["esik"]))


def baglanti_isle(metin):
    yeni = metin.strip() == "online"
    onceki = kart["cevrimici"]
    kart["cevrimici"] = yeni
    print("Kart:", "çevrimiçi" if yeni else "çevrimdışı")
    if onceki is None or onceki == yeni:
        return
    if yeni:
        telegram_api.gonder("Kart yeniden çevrimiçi.")
    else:
        telegram_api.gonder("Kart çevrimdışı: Wi-Fi bağlantısı koptu ya da gücü kesildi.")


def mqtt_isle(konu, metin):
    if konu == ayarlar.KONU_DURUM:
        baglanti_isle(metin)
        return
    try:
        p = json.loads(metin)
    except ValueError:
        print("Anlaşılmayan MQTT mesajı:", konu, metin[:80])
        return
    if konu == ayarlar.KONU_OLCUM:
        olcum_isle(p)
    elif konu == ayarlar.KONU_OLAY:
        olay_isle(p)


# ---------- Telegram'dan gelenler ----------

def esik_komutu(parcalar):
    global onay_bekleyen
    if not parcalar:
        telegram_api.gonder(esik_metni(kart["esik"]) + YS + "Değiştirmek için örnek: /esik sicaklik 28")
        return
    if not kart["cevrimici"]:
        telegram_api.gonder("Kart çevrimdışı; komut gönderilemedi.")
        return
    if parcalar[0].lower() in ("sifirla", "sıfırla"):
        karta_gonder({"komut": "esik_sifirla"})
        onay_bekleyen = time.time()
        telegram_api.gonder("Sıfırlama komutu karta gönderildi.")
        return
    ad = ESIK_ADLARI.get(parcalar[0].lower())
    try:
        deger = float(parcalar[1].replace(",", "."))
    except (IndexError, ValueError):
        deger = None
    if ad is None or deger is None:
        telegram_api.gonder("Anlayamadım. Örnek: /esik sicaklik 28" + YS
                            + "Adlar: sicaklik, nem_ust, nem_alt, ses")
        return
    e = kart["esik"] or {}
    sinirlar = {
        "sicaklik": 0 <= deger <= 60,
        "nem_ust": e.get("nem_alt", 0) < deger <= 100,
        "nem_alt": 0 <= deger < e.get("nem_ust", 100),
        "ses": 10 <= deger <= 4095,
    }
    if not sinirlar[ad]:
        telegram_api.gonder("Bu değer kabul edilen aralığın dışında: " + ad + " = " + str(deger))
        return
    karta_gonder({"komut": "esik", "ad": ad, "deger": deger})
    onay_bekleyen = time.time()
    telegram_api.gonder("Komut karta gönderildi: " + ad + " = " + str(deger)
                        + ". Kart kaydedince onay mesajı gelecek.")


def komut_isle(m):
    # Güvenlik: yalnız kayıtlı chat ID'den gelen mesajlar işlenir.
    if m["chat_id"] != str(ayarlar.TELEGRAM_CHAT_ID):
        print("Yetkisiz mesaj yok sayıldı. Chat ID:", m["chat_id"])
        return
    metin = m["metin"]
    parcalar = metin.split()
    komut = parcalar[0].lower().split("@")[0] if metin.startswith("/") else ""
    print("Telegram:", metin[:60])

    if komut in ("/start", "/yardim", "/help"):
        telegram_api.gonder(YARDIM)
    elif komut == "/durum":
        telegram_api.gonder(durum_metni())
    elif komut == "/esik":
        esik_komutu(parcalar[1:])
    elif komut == "/sustur":
        if not kart["cevrimici"]:
            telegram_api.gonder("Kart çevrimdışı; komut gönderilemedi.")
        elif kart["durum"] != "ALARM":
            telegram_api.gonder("Şu an öten bir alarm yok (durum: " + kart["durum"] + ").")
        else:
            karta_gonder({"komut": "sustur"})
            telegram_api.gonder("Susturma komutu karta gönderildi.")
    elif komut == "/ai_rapor":
        telegram_api.gonder("Yapay zekâ raporu hazırlanıyor...")
        yorum_kuyrugu.put(("rapor", guncel_olgular(), None))
    elif komut:
        telegram_api.gonder("Bu komutu tanımıyorum." + YS + YARDIM)
    else:
        telegram_api.gonder("Soruna bakıyorum...")
        yorum_kuyrugu.put(("soru", guncel_olgular(), metin))


# ---------- Arka plan işleri ----------

def telegram_dinle():
    sonraki = telegram_api.eski_mesajlari_atla()
    while True:
        try:
            mesajlar, sonraki = telegram_api.guncellemeleri_al(sonraki)
            for m in mesajlar:
                is_kuyrugu.put(("telegram", m))
        except Exception as hata:
            print("Telegram dinleme hatası:", hata)
            time.sleep(5)


def yorum_iscisi():
    # Model cevabı saniyeler sürebilir; ayrı çalıştığı için komutları bekletmez.
    while True:
        tur, olgular, soru = yorum_kuyrugu.get()
        try:
            if tur == "alarm":
                metin, kaynak = yorum.alarm_yorumu(olgular)
            elif tur == "rapor":
                metin, kaynak = yorum.rapor(olgular)
            else:
                metin, kaynak = yorum.soru_cevapla(soru, olgular)
            telegram_api.gonder(metin)
            print("Yorum gönderildi (" + tur + ", kaynak: " + kaynak + ")")
        except Exception as hata:
            print("Yorum hatası:", hata)


def zamanlayici():
    global onay_bekleyen
    if onay_bekleyen and time.time() - onay_bekleyen > 10:
        onay_bekleyen = 0.0
        telegram_api.gonder("Kart 10 saniyedir onay göndermedi; komut ulaşmamış olabilir.")


def main():
    global db, mqtt_istemci
    db = Veritabani(ayarlar.VERITABANI)

    mqtt_istemci = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="oda1-kopru")
    mqtt_istemci.username_pw_set(ayarlar.MQTT_KULLANICI, ayarlar.MQTT_SIFRE)
    mqtt_istemci.on_connect = baglaninca
    mqtt_istemci.on_disconnect = kopunca
    mqtt_istemci.on_message = mesaj_gelince
    try:
        mqtt_istemci.connect(ayarlar.MQTT_SUNUCU, ayarlar.MQTT_PORT, keepalive=30)
    except OSError as hata:
        raise SystemExit("HATA: Mosquitto'ya bağlanılamadı (" + str(hata) + "). Mosquitto çalışıyor mu?")
    mqtt_istemci.loop_start()

    threading.Thread(target=telegram_dinle, daemon=True).start()
    threading.Thread(target=yorum_iscisi, daemon=True).start()
    print("Köprü çalışıyor. Model: " + ayarlar.OLLAMA_MODEL + ". Durdurmak için Ctrl + C.")

    try:
        while True:
            try:
                tur, veri = is_kuyrugu.get(timeout=1)
            except queue.Empty:
                zamanlayici()
                continue
            try:
                if tur == "mqtt":
                    mqtt_isle(veri[0], veri[1])
                else:
                    komut_isle(veri)
            except Exception as hata:
                print("İşlem hatası:", hata)
    except KeyboardInterrupt:
        print()
        print("Köprü durduruldu.")
    finally:
        mqtt_istemci.loop_stop()
        mqtt_istemci.disconnect()


if __name__ == "__main__":
    main()
