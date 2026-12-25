# deney.py
# Ağ deneyleri için ölçüm betiği (Kablosuz ve Mobil Ağlar projesi).
# Köprüden ayrı, ikinci bir MQTT istemcisidir: köprüyü durdurmaz, kartı ve köprüyü dinler.
# Gecikme ve ısıtma deneyinde karta eşik komutu da gönderir.
# Çalıştırmak: python deney.py
# Sonuçlar: deneyler/ klasörüne CSV olarak yazılır.

import csv
import json
import math
import os
import sys
import statistics
import threading
import time
from datetime import datetime

import paho.mqtt.client as mqtt

import ayarlar

KLASOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "deneyler")
OLCUM_ARALIGI = 10   # kart 10 saniyede bir ölçüm paketi gönderiyor


# ---------- Yardımcılar ----------

def saat(z):
    return datetime.fromtimestamp(z).strftime("%H:%M:%S.%f")[:-3]


def sayi_sor(soru, varsayilan):
    metin = input(soru + " [" + str(varsayilan) + "]: ").strip().replace(",", ".")
    if not metin:
        return varsayilan
    try:
        return type(varsayilan)(float(metin))
    except ValueError:
        print("Sayı anlaşılmadı, " + str(varsayilan) + " kullanılıyor.")
        return varsayilan


def ozet(liste):
    if not liste:
        return {"n": 0}
    s = sorted(liste)
    p95 = s[min(len(s) - 1, math.ceil(0.95 * len(s)) - 1)]
    return {
        "n": len(s),
        "ortalama": round(statistics.mean(s), 2),
        "medyan": round(statistics.median(s), 2),
        "std": round(statistics.stdev(s), 2) if len(s) > 1 else 0.0,
        "min": round(s[0], 2),
        "max": round(s[-1], 2),
        "p95": round(p95, 2),
    }


def ozet_yaz(baslik, o, birim):
    if o["n"] == 0:
        print("  " + baslik + ": veri yok")
        return
    print("  " + baslik + f": n={o['n']}  ortalama={o['ortalama']} {birim}  medyan={o['medyan']}"
          f"  std={o['std']}  min={o['min']}  max={o['max']}  p95={o['p95']}")


def csv_yaz(ad, satirlar):
    # ad: "d1-mesafe.csv" gibi. Dosya adının başına bugünün tarihi eklenir; dosya varsa sonuna eklenir.
    if not satirlar:
        return None
    os.makedirs(KLASOR, exist_ok=True)
    yol = os.path.join(KLASOR, datetime.now().strftime("%d-%m-%Y") + "-" + ad)
    alanlar = list(satirlar[0].keys())
    yeni = not os.path.exists(yol)
    with open(yol, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=alanlar)
        if yeni:
            w.writeheader()
        w.writerows(satirlar)
    return yol


def geri_say(saniye, metin):
    bitis = time.time() + saniye
    while True:
        kalan = int(round(bitis - time.time()))
        if kalan <= 0:
            break
        print(f"\r  {metin}: {kalan} sn   ", end="", flush=True)
        time.sleep(1)
    print("\r" + " " * 60 + "\r", end="")


# ---------- MQTT dinleyici ----------

class Dinleyici:
    def __init__(self):
        self.kilit = threading.Lock()
        self.kayitlar = []          # (mac_zamani, konu, veri, retained)
        self.bagli = threading.Event()
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                             client_id="oda1-deney-" + str(os.getpid()))
        self.c.username_pw_set(ayarlar.MQTT_KULLANICI, ayarlar.MQTT_SIFRE)
        self.c.on_connect = self._baglaninca
        self.c.on_message = self._mesaj

    def baslat(self):
        try:
            self.c.connect(ayarlar.MQTT_SUNUCU, ayarlar.MQTT_PORT, keepalive=30)
        except OSError as hata:
            raise SystemExit("Mosquitto'ya bağlanılamadı (" + str(hata)
                             + "). baslat.command penceresi açık mı?")
        self.c.loop_start()
        if not self.bagli.wait(10):
            raise SystemExit("Mosquitto bağlantıyı kabul etmedi (.env kullanıcı/şifre?).")

    def _baglaninca(self, c, veri, bayrak, kod, oz):
        if kod.is_failure:
            print("MQTT bağlantıyı reddetti:", kod)
            return
        c.subscribe([(ayarlar.KONU_OLCUM, 1), (ayarlar.KONU_OLAY, 1),
                     (ayarlar.KONU_DURUM, 1), (ayarlar.KONU_AYAR, 1)])
        self.bagli.set()

    def _mesaj(self, c, veri, m):
        simdi = time.time()
        metin = m.payload.decode("utf-8", "replace")
        if m.topic == ayarlar.KONU_DURUM:
            icerik = metin.strip()
        else:
            try:
                icerik = json.loads(metin)
            except ValueError:
                return
            if not isinstance(icerik, dict):
                return
        with self.kilit:
            self.kayitlar.append((simdi, m.topic, icerik, bool(m.retain)))

    def ilk(self, kosul, baslangic, zaman_asimi, ilerleme=None):
        # baslangic anından sonra gelen ve kosul(konu, veri) sağlayan ilk mesajı bekler.
        # Dönüş: (mac_zamani, veri) ya da zaman aşımında None.
        bitis = time.time() + zaman_asimi
        while True:
            with self.kilit:
                for z, k, v, r in self.kayitlar:
                    if z >= baslangic and not r and kosul(k, v):
                        if ilerleme:
                            print()
                        return z, v
            if time.time() >= bitis:
                if ilerleme:
                    print()
                return None
            if ilerleme and time.time() - getattr(self, "_son_yazi", 0) > 1:
                self._son_yazi = time.time()
                print(f"\r  {ilerleme}: {time.time() - baslangic:5.0f} sn", end="", flush=True)
            time.sleep(0.01)

    def aralik(self, konu, bas, bit):
        with self.kilit:
            return [(z, v) for z, k, v, r in self.kayitlar
                    if k == konu and bas <= z <= bit and not r]

    def son_olcum(self):
        with self.kilit:
            for z, k, v, r in reversed(self.kayitlar):
                if k == ayarlar.KONU_OLCUM:
                    return z, v
        return None

    def gonder(self, komut):
        self.c.publish(ayarlar.KONU_AYAR, json.dumps(komut), qos=1)


def olcum_mu(k, v):
    return k == ayarlar.KONU_OLCUM


def olay_mi(ad):
    return lambda k, v: k == ayarlar.KONU_OLAY and v.get("olay") == ad


def durum_mu(metin):
    return lambda k, v: k == ayarlar.KONU_DURUM and v == metin


def taze_olcum(d):
    # Son 15 saniyede ölçüm yoksa bir sonrakini bekler.
    son = d.son_olcum()
    if son and time.time() - son[0] < 15:
        return son[1]
    r = d.ilk(olcum_mu, time.time() - 15, 15, "Karttan ölçüm bekleniyor")
    if not r:
        print("  Karttan ölçüm gelmiyor. Kart açık mı, OLED'de MQTT bağlı mı?")
        return None
    return r[1]


# ---------- D1: mesafe ve engel ----------

def d1_mesafe(d, etiket=None, dakika=None):
    print("D1 Mesafe ve engel. Kart masada kalır; telefonu (hotspot) karttan uzaklaştırırsın.")
    if etiket is None:
        print("Her konumda ayrı çalıştır: 1m, 3m, 5m, 10m, duvar arkası.")
        etiket = input("Konum etiketi (ör. 1m): ").strip() or "konum"
        dakika = sayi_sor("Kaç dakika ölçülsün?", 5.0)
        input("Telefonu yerine koy, sonra Enter'a bas...")
    else:
        dakika = float(dakika or 5)
        print("Konum: " + etiket + ", süre: " + str(dakika) + " dk")
    bas = time.time()
    bitis = bas + dakika * 60
    while time.time() < bitis:
        paketler = d.aralik(ayarlar.KONU_OLCUM, bas, time.time())
        rssi = paketler[-1][1].get("rssi") if paketler else "-"
        kalan = int(bitis - time.time())
        print(f"\r  kalan {kalan // 60}:{kalan % 60:02d}  paket {len(paketler)}  son RSSI {rssi} dBm   ",
              end="", flush=True)
        time.sleep(1)
    print()
    paketler = d.aralik(ayarlar.KONU_OLCUM, bas, time.time())
    satirlar = []
    for z, v in paketler:
        ts = v.get("ts") or 0
        satirlar.append({"etiket": etiket, "mac_saati": saat(z), "mac_epoch": round(z, 3),
                         "seq": v.get("seq"), "rssi": v.get("rssi"), "t": v.get("t"), "h": v.get("h"),
                         "ses": v.get("ses"), "kart_ts": ts,
                         "gecikmeli_sn": round(z - ts, 1) if ts else ""})
    seqler = sorted({v.get("seq") for _, v in paketler if v.get("seq") is not None})
    rssiler = [v["rssi"] for _, v in paketler if isinstance(v.get("rssi"), (int, float)) and v["rssi"] < 0]
    beklenen_sure = round(dakika * 60 / OLCUM_ARALIGI)
    if seqler and seqler[-1] >= seqler[0]:
        beklenen_seq = seqler[-1] - seqler[0] + 1
    else:
        beklenen_seq = 0
    kayip = beklenen_seq - len(seqler) if beklenen_seq else 0
    teslim = round(100 * len(seqler) / beklenen_seq, 1) if beklenen_seq else 0
    o = ozet(rssiler)
    print("Sonuç (" + etiket + "):")
    ozet_yaz("RSSI", o, "dBm")
    print(f"  Paket: alınan {len(seqler)}, seq aralığına göre beklenen {beklenen_seq}, "
          f"kayıp {kayip}, teslim oranı %{teslim} (süreye göre beklenen ~{beklenen_sure})")
    yol = csv_yaz("d1-mesafe-paketler.csv", satirlar)
    csv_yaz("d1-mesafe-ozet.csv", [{
        "etiket": etiket, "baslangic": saat(bas), "dakika": dakika,
        "alinan": len(seqler), "beklenen_seq": beklenen_seq, "beklenen_sure": beklenen_sure,
        "kayip": kayip, "teslim_yuzde": teslim, "rssi_ort": o.get("ortalama"),
        "rssi_std": o.get("std"), "rssi_min": o.get("min"), "rssi_max": o.get("max")}])
    print("  Kaydedildi:", yol)


def d1_seri(d, dakika="3", *etiketler):
    # Birden çok konumu sırayla ölçer; her konumdan önce Enter bekler.
    etiketler = etiketler or ("1m", "3m", "5m", "10m", "duvar")
    for i, etiket in enumerate(etiketler, 1):
        print()
        print(f"\a[{i}/{len(etiketler)}] Telefonu (hotspot) '{etiket}' konumuna koy.")
        input("Telefon yerindeyken bu pencerede Enter'a bas...")
        d1_mesafe(d, etiket, dakika)
    print("\a\nBütün konumlar bitti. Telefonu geri getirebilirsin.")


# ---------- D2a: MQTT gidiş-dönüş gecikmesi ----------

def d2_gecikme(d, tekrar=None):
    print("D2a MQTT gidiş-dönüş gecikmesi: Mac karta eşik komutu yollar, kart 'ayar_degisti'")
    print("olayıyla cevap verir. İki ucu da Mac'in saatiyle ölçüldüğü için saat farkı karışmaz.")
    print("Eşik aynı değerle yeniden yazılır; hiçbir şey değişmez.")
    print("DİKKAT: köprü her tekrarda Telegram'a 'Kart yeni eşikleri kaydetti' yazar.")
    print("        Botu birkaç dakika sessize alabilirsin.")
    p = taze_olcum(d)
    if not p:
        return
    esik_ses = (p.get("esik") or {}).get("ses")
    if esik_ses is None:
        print("  Kartın eşiği okunamadı.")
        return
    if tekrar is None:
        tekrar = sayi_sor("Kaç tekrar?", 30)
        input("Başlamak için Enter...")
    else:
        tekrar = int(tekrar)
    satirlar = []
    rttler = []
    for i in range(1, tekrar + 1):
        t0 = time.time()
        d.gonder({"komut": "esik", "ad": "ses", "deger": esik_ses})
        r = d.ilk(olay_mi("ayar_degisti"), t0, 5)
        son = d.son_olcum()
        rssi = son[1].get("rssi") if son else ""
        if r:
            rtt = (r[0] - t0) * 1000
            rttler.append(rtt)
            print(f"  {i:2d}/{tekrar}: {rtt:7.1f} ms   (RSSI {rssi} dBm)")
        else:
            rtt = ""
            print(f"  {i:2d}/{tekrar}: cevap gelmedi (5 sn)")
        satirlar.append({"tekrar": i, "gonderim": saat(t0), "rtt_ms": round(rtt, 1) if rtt != "" else "",
                         "rssi": rssi})
        time.sleep(2.5)
    o = ozet(rttler)
    print("Sonuç:")
    ozet_yaz("Gidiş-dönüş", o, "ms")
    print(f"  Cevapsız: {tekrar - len(rttler)}. Tek yön için kabaca yarısı alınabilir.")
    print("  Raporda: kartın ağ görevi her turda olay kuyruğunu 100 ms'ye kadar bekliyor;")
    print("  gecikmenin bir kısmı Wi-Fi'dan değil bu bekleme ve kartın döngüsünden gelir.")
    yol = csv_yaz("d2a-mqtt-rtt.csv", satirlar)
    print("  Kaydedildi:", yol)


# ---------- D2b: alarm -> telefon bildirimi ----------

def d2_bildirim(d, tekrar=None):
    print("D2b Alarm -> telefon bildirimi (elle). Gürültü alarmı kullanılır:")
    print("telefondan white noise'u mikrofona tut; 3 sn sürünce alarm başlar.")
    print("İki kez Enter'a basacaksın: buzzer İLK öttüğünde ve telefona 'ALARM' bildirimi düştüğünde.")
    print("Kart 60 saniyeden sık yeni alarm mesajı göndermediği için tekrarlar arası 70 sn beklenir.")
    print("(Tepki süren her iki Enter'da da olduğu için fark büyük ölçüde birbirini götürür.)")
    tekrar = int(tekrar) if tekrar else sayi_sor("Kaç tekrar?", 5)
    satirlar = []
    sureler = []
    for i in range(1, tekrar + 1):
        if i > 1:
            geri_say(70, "Sonraki tekrar için bekle")
        input(f"[{i}/{tekrar}] Hazır. Sesi aç; buzzer İLK öttüğü an Enter'a bas...")
        t_buzzer = time.time()
        input("        Telefona bildirim DÜŞTÜĞÜ an Enter'a bas...")
        t_tel = time.time()
        print("        Sesi kapat.")
        r = d.ilk(olay_mi("alarm_basladi"), t_buzzer - 15, 2)
        t_mac = r[0] if r else None
        sure = t_tel - t_buzzer
        sureler.append(sure)
        mac_fark = round(t_mac - t_buzzer, 2) if t_mac else ""
        print(f"        Buzzer -> telefon: {sure:.2f} sn   Buzzer -> Mac (MQTT olayı): "
              f"{mac_fark if mac_fark != '' else 'olay görülmedi'} sn")
        satirlar.append({"tekrar": i, "buzzer": saat(t_buzzer), "telefon": saat(t_tel),
                         "telefon_sn": round(sure, 2), "mac_olay_sn": mac_fark})
    o = ozet(sureler)
    print("Sonuç:")
    ozet_yaz("Buzzer -> telefon", o, "sn")
    print("  Not: eşik aşımından alarma kadar ayrıca 3 sn (ses) / ~6 sn (sıcaklık-nem) doğrulama süresi var.")
    yol = csv_yaz("d2b-bildirim.csv", satirlar)
    print("  Kaydedildi:", yol)


# ---------- D4: bağlantı kesintisi ----------

def d4_kesinti(d, sure=None):
    print("D4 Bağlantı kesintisi: hotspot'u 60 sn kapatıp açacaksın.")
    print("Mac de hotspot'tan düşer; Mosquitto ve bu betik Mac'in içinde olduğu için çalışmaya devam eder.")
    print("ÖNEMLİ: Mac başka bir Wi-Fi'a geçerse, hotspot açılınca Mac'i hemen telefonun erişim noktasına geri bağla.")
    if not taze_olcum(d):
        return
    sure = int(sure) if sure else sayi_sor("Kesinti kaç saniye sürsün?", 60)
    input("Telefonda hotspot'u KAPAT ve aynı anda Enter'a bas...")
    t_kapat = time.time()
    geri_say(sure, "Hotspot kapalı, açmak için bekle")
    print("\a>>> ŞİMDİ hotspot'u AÇ.")
    input("Hotspot'u açtığın an Enter'a bas...")
    t_ac = time.time()
    r_on = d.ilk(durum_mu("online"), t_ac, 180, "Kartın yeniden bağlanması bekleniyor")
    if not r_on:
        print("  Kart 3 dakikada bağlanmadı. baslat.command 'adres değişmiş' diyor mu? Mac hotspot'ta mı?")
    else:
        print("  Kart yeniden bağlandı. Tampondaki paketler için 40 sn bekleniyor...")
        geri_say(40, "Toplanıyor")
    bitis = time.time()

    r_off = d.ilk(durum_mu("offline"), t_kapat, 0)
    once = d.aralik(ayarlar.KONU_OLCUM, t_kapat - 120, t_kapat)
    sonra = d.aralik(ayarlar.KONU_OLCUM, t_kapat, bitis)
    son_seq_once = once[-1][1].get("seq") if once else None
    son_paket_once = once[-1][0] if once else None
    tampon = [v for z, v in sonra if v.get("ts") and z - v["ts"] > 15]
    canli = [(z, v) for z, v in sonra if not (v.get("ts") and z - v["ts"] > 15)]
    seqler = sorted({v.get("seq") for _, v in sonra if v.get("seq") is not None})
    if son_seq_once is not None and seqler:
        beklenen = seqler[-1] - son_seq_once
        kayip = beklenen - len([s for s in seqler if s > son_seq_once])
    else:
        beklenen, kayip = "", ""
    lwt_sn = round(r_off[0] - t_kapat, 1) if r_off else ""
    yeniden_sn = round(r_on[0] - t_ac, 1) if r_on else ""
    bosluk = ""
    if son_paket_once and canli:
        bosluk = round(canli[0][0] - son_paket_once, 1)
    print("Sonuç:")
    print(f"  Broker'ın kopmayı fark etmesi (offline/LWT): {lwt_sn} sn (kapatmadan sonra)")
    print(f"  Yeniden bağlanma (hotspot açılınca -> online): {yeniden_sn} sn")
    print(f"  Kesintide üretilip tampondan sonradan gelen paket: {len(tampon)}")
    print(f"  Kesinti boyunca beklenen paket: {beklenen}, kayıp: {kayip}")
    print(f"  Canlı veri boşluğu (son paket -> ilk canlı paket): {bosluk} sn")
    satir = {"baslangic": saat(t_kapat), "kesinti_sn": sure, "lwt_sn": lwt_sn,
             "yeniden_baglanma_sn": yeniden_sn, "tampondan_gelen": len(tampon),
             "beklenen": beklenen, "kayip": kayip, "veri_boslugu_sn": bosluk}
    yol = csv_yaz("d4-kesinti.csv", [satir])
    paket_satirlari = [{"baslangic": saat(t_kapat), "mac_epoch": round(z, 3), "mac_saati": saat(z),
                        "seq": v.get("seq"), "kart_ts": v.get("ts"), "rssi": v.get("rssi"),
                        "gecikmeli_sn": round(z - v["ts"], 1) if v.get("ts") else ""}
                       for z, v in once[-6:] + sonra]
    csv_yaz("d4-kesinti-paketler.csv", paket_satirlari)
    print("  Kaydedildi:", yol)


# ---------- D5: LWT ----------

def d5_lwt(d, tekrar=None):
    print("D5 Son vasiyet (LWT): kartın fişini çekince broker 'offline' yayınlar.")
    print("Kartta keepalive 10 sn; broker 1,5 katı (15 sn) ses alamayınca kopuk sayar.")
    tekrar = int(tekrar) if tekrar else sayi_sor("Kaç tekrar?", 3)
    satirlar = []
    for i in range(1, tekrar + 1):
        if not taze_olcum(d):
            return
        input(f"[{i}/{tekrar}] Kartın USB kablosunu ÇEK ve aynı anda Enter'a bas...")
        t0 = time.time()
        r = d.ilk(durum_mu("offline"), t0, 60, "'offline' bekleniyor")
        lwt = round(r[0] - t0, 2) if r else ""
        print(f"  Fiş -> offline: {lwt if lwt != '' else 'gelmedi (60 sn)'} sn")
        input("USB'yi geri TAK ve aynı anda Enter'a bas...")
        t1 = time.time()
        r2 = d.ilk(durum_mu("online"), t1, 120, "'online' bekleniyor")
        acilis = round(r2[0] - t1, 2) if r2 else ""
        r3 = d.ilk(olcum_mu, t1, 30, "İlk ölçüm bekleniyor") if r2 else None
        ilk = round(r3[0] - t1, 2) if r3 else ""
        print(f"  Güç -> online: {acilis} sn, güç -> ilk ölçüm: {ilk} sn")
        satirlar.append({"tekrar": i, "cekme": saat(t0), "lwt_sn": lwt,
                         "acilis_online_sn": acilis, "acilis_ilk_olcum_sn": ilk})
    print("Sonuç:")
    ozet_yaz("Fiş -> offline", ozet([s["lwt_sn"] for s in satirlar if s["lwt_sn"] != ""]), "sn")
    ozet_yaz("Güç -> online", ozet([s["acilis_online_sn"] for s in satirlar
                                    if s["acilis_online_sn"] != ""]), "sn")
    yol = csv_yaz("d5-lwt.csv", satirlar)
    print("  Kaydedildi:", yol)


# ---------- Yapay zekâ erken uyarı ----------

def erken_uyari(d, hedef=None):
    print("Erken uyarı deneyi: sıcaklığı hızla artırırsın; köprünün erken uyarısı ile kartın")
    print("alarmı arasındaki süre ölçülür. Köprü (baslat.command) çalışıyor olmalı.")
    print("Erken uyarı için köprüde en az 3 dakikalık kesintisiz veri olmalı;")
    print("aynı ölçüm için iki erken uyarı arasında 5 dakika geçmeli.")
    p = taze_olcum(d)
    if not p:
        return
    t_simdi = p.get("t")
    eski_esik = (p.get("esik") or {}).get("sicaklik")
    if t_simdi is None or eski_esik is None:
        print("  Sıcaklık ya da eşik okunamadı.")
        return
    oneri = float(math.ceil(t_simdi) + 3)
    otomatik = hedef is not None
    if otomatik:
        hedef = oneri if hedef == "oneri" else float(hedef)
    else:
        hedef = sayi_sor(f"Deney eşiği (şu an {t_simdi} °C, eşik {eski_esik} °C)", oneri)
    if abs(hedef - eski_esik) > 0.05:
        t0 = time.time()
        d.gonder({"komut": "esik", "ad": "sicaklik", "deger": hedef})
        if d.ilk(olay_mi("ayar_degisti"), t0, 5):
            print(f"  Kartın sıcaklık eşiği {hedef} °C yapıldı.")
        else:
            print("  Kart eşiği onaylamadı; deney eski eşikle sürecek.")
            hedef = eski_esik
    input("Isıtmaya BAŞLADIĞIN an Enter'a bas (avuçlarınla DHT22'yi sar ya da fönü 40 cm'den tut)...")
    bas = time.time()
    te = ta = None
    bitis = bas + 600
    try:
        while time.time() < bitis:
            if te is None:
                r = d.ilk(lambda k, v: k == ayarlar.KONU_AYAR and v.get("komut") == "erken_uyari", bas, 0)
                if r:
                    te = r[0]
                    print(f"\n  >>> Erken uyarı geldi: {te - bas:.0f}. sn")
            if ta is None:
                r = d.ilk(olay_mi("alarm_basladi"), bas, 0)
                if r:
                    ta = r[0]
                    print(f"\n  >>> Kart alarmı başladı: {ta - bas:.0f}. sn. 20 sn daha kaydediliyor...")
                    bitis = min(bitis, ta + 20)
            son = d.son_olcum()
            if son:
                v = son[1]
                print(f"\r  {time.time() - bas:5.0f} sn   T={v.get('t')} °C   N=%{v.get('h')}   ",
                      end="", flush=True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n  Erken bitirildi.")
    print()
    seri = d.aralik(ayarlar.KONU_OLCUM, bas - 180, time.time())
    asim = next((z for z, v in seri if z >= bas and v.get("t") is not None and v["t"] > hedef), None)
    no = datetime.now().strftime("%H%M%S")
    satirlar = [{"deney": no, "sn": round(z - bas, 1), "t": v.get("t"), "h": v.get("h"),
                 "durum": v.get("durum"), "esik": hedef} for z, v in seri]
    csv_yaz("erken-uyari-seri.csv", satirlar)
    once = round(ta - te, 1) if (te and ta) else ""
    once_asim = round(asim - te, 1) if (te and asim) else ""
    print("Sonuç:")
    print(f"  Erken uyarı: {round(te - bas, 1) if te else 'gelmedi'} sn,  eşik aşımı (ölçüm): "
          f"{round(asim - bas, 1) if asim else 'yok'} sn,  kart alarmı: {round(ta - bas, 1) if ta else 'yok'} sn")
    print(f"  Erken uyarı, alarmdan {once} sn / eşik aşımından {once_asim} sn önce geldi.")
    yol = csv_yaz("erken-uyari-ozet.csv", [{
        "deney": no, "esik": hedef, "baslangic_t": t_simdi,
        "erken_uyari_sn": round(te - bas, 1) if te else "",
        "esik_asimi_sn": round(asim - bas, 1) if asim else "",
        "alarm_sn": round(ta - bas, 1) if ta else "",
        "alarmdan_once_sn": once, "asimdan_once_sn": once_asim}])
    print("  Kaydedildi:", yol)
    if abs(hedef - eski_esik) > 0.05:
        cevap = "" if otomatik else input(f"Eşiği eski değerine ({eski_esik} °C) döndüreyim mi? [E/h]: ").strip().lower()
        if cevap in ("", "e", "evet"):
            d.gonder({"komut": "esik", "ad": "sicaklik", "deger": eski_esik})
            print("  Eşik geri gönderildi. Alarm hâlâ ötüyorsa Telegram'dan /sustur yaz.")
    print("  Isıtmayı bırak; sıcaklık oturmadan ve 5 dakika geçmeden tekrar etme.")


# ---------- Menü ----------

DENEYLER = [
    ("D1  Mesafe ve engel (RSSI, paket teslim oranı)", d1_mesafe),
    ("D2a Gecikme: MQTT gidiş-dönüş (otomatik)", d2_gecikme),
    ("D2b Gecikme: alarm -> telefon bildirimi (elle)", d2_bildirim),
    ("D4  Bağlantı kesintisi (hotspot kapat-aç)", d4_kesinti),
    ("D5  LWT: fişi çekince 'çevrimdışı' süresi", d5_lwt),
    ("AI  Erken uyarı (ısıtma)", erken_uyari),
]


KISA_ADLAR = {"mesafe": d1_mesafe, "mesafe_seri": d1_seri, "gecikme": d2_gecikme, "bildirim": d2_bildirim,
              "kesinti": d4_kesinti, "lwt": d5_lwt, "isitma": erken_uyari}


def main():
    d = Dinleyici()
    d.baslat()
    print("Mosquitto'ya bağlandı.")
    p = taze_olcum(d)
    if p:
        print(f"Kart: T={p.get('t')} °C  N=%{p.get('h')}  ses={p.get('ses')}  RSSI={p.get('rssi')} dBm")
    if len(sys.argv) > 1:
        # Tek deney, sorusuz: python deney.py gecikme 30
        print(datetime.now().strftime("%H:%M:%S") + " başladı: " + " ".join(sys.argv[1:]))
        try:
            KISA_ADLAR[sys.argv[1]](d, *sys.argv[2:])
        except KeyboardInterrupt:
            print("\n  Deney yarıda kesildi.")
        print(datetime.now().strftime("%H:%M:%S") + " BİTTİ")
        d.c.loop_stop()
        d.c.disconnect()
        return
    while True:
        print()
        for i, (ad, _) in enumerate(DENEYLER, 1):
            print(f"  {i}. {ad}")
        secim = input("Deney numarası (çıkmak için q): ").strip().lower()
        if secim in ("q", "c", "cik", "çık"):
            break
        if not secim.isdigit() or not 1 <= int(secim) <= len(DENEYLER):
            continue
        print()
        try:
            DENEYLER[int(secim) - 1][1](d)
        except KeyboardInterrupt:
            print("\n  Deney yarıda kesildi; menüye dönüldü.")
    d.c.loop_stop()
    d.c.disconnect()


if __name__ == "__main__":
    main()
