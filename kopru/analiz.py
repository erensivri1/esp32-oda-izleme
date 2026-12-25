# analiz.py
# Sayılarla ilgili bütün iş burada yapılır: erken uyarı ve özet.
# Yapay zekâ bu dosyanın ürettiği sayıları yalnızca cümleye çevirir.

import statistics
import time

import ayarlar

NEDEN_ADLARI = {
    "sicaklik": "sıcaklık",
    "nem_yuksek": "yüksek nem",
    "nem_dusuk": "düşük nem",
    "ses": "gürültü",
}

OLAY_ADLARI = {
    "acilis": "kart açıldı",
    "alarm_basladi": "alarm başladı",
    "alarm_suruyor": "alarm sürüyor",
    "alarm_tekrar": "alarm yeniden başladı",
    "susturuldu": "alarm susturuldu",
    "alarm_bitti": "alarm bitti",
    "sensor_hatasi": "sensör okunamadı",
    "sensor_duzeldi": "sensör düzeldi",
    "ayar_degisti": "eşik değişti",
}


def yuvarla(x):
    return round(float(x), 1)


def seri(olcumler, alan):
    # Bir ölçüm listesinden tek bir alanın değerlerini çeker (boş olanları atlar).
    return [o[alan] for o in olcumler if o.get(alan) is not None]


def z_skoru(degerler):
    # Son değerin, öncekilerin ortalamasından kaç standart sapma uzakta olduğu.
    onceki = degerler[:-1]
    if len(onceki) < 2:
        return 0.0
    ortalama = statistics.mean(onceki)
    sapma = max(statistics.stdev(onceki), 0.15)   # çok durgun veride sıfıra bölmeyi önler
    return (degerler[-1] - ortalama) / sapma


def egim(degerler):
    # Son değer ile 1 dakika (EGIM_ADIMI ölçüm) önceki değerin farkı.
    if len(degerler) <= ayarlar.EGIM_ADIMI:
        return 0.0
    return degerler[-1] - degerler[-1 - ayarlar.EGIM_ADIMI]


BOSLUK_SINIRI = 25   # saniye; iki ölçüm arası bundan uzunsa veri kesintiye uğramış sayılır


def kesintisiz_son(olcumler):
    # Listenin sonundaki aralıksız ölçümleri döndürür.
    # Kart ya da köprü bir süre kapalı kaldıysa boşluktan önceki eski ölçümler atılır;
    # yoksa "son 1 dakikadaki değişim" eski bir değerle hesaplanır ve yanlış uyarı çıkar.
    bas = len(olcumler) - 1
    while bas > 0 and olcumler[bas]["alindi"] - olcumler[bas - 1]["alindi"] <= BOSLUK_SINIRI:
        bas -= 1
    return olcumler[max(bas, 0):]


def erken_uyari(olcumler, esik):
    # Değer henüz eşiği aşmadıysa ama olağandışı hızla eşiğe gidiyorsa
    # ve bu hızla 5 dakika içinde eşiğe varacaksa uyarı üretir.
    # Sonuç: (ölçüm adı, mesaj) ya da None.
    olcumler = kesintisiz_son(olcumler)
    if len(olcumler) < ayarlar.EN_AZ_OLCUM or not esik:
        return None

    t = seri(olcumler, "t")
    if len(t) >= ayarlar.EN_AZ_OLCUM and t[-1] <= esik["sicaklik"]:
        e = egim(t)
        z = z_skoru(t)
        hizli = e >= ayarlar.EGIM_SICAKLIK or (z >= ayarlar.Z_SINIRI and e >= 0.5)
        kalan = (esik["sicaklik"] - t[-1]) / e if hizli else None   # bu hızla eşiğe kaç dakika var
        if hizli and kalan <= ayarlar.ERKEN_UYARI_DAKIKA:
            return ("sicaklik",
                    "Erken uyarı: sıcaklık son 1 dakikada " + str(yuvarla(e)) + " °C arttı "
                    "(şimdi " + str(yuvarla(t[-1])) + " °C). Bu hızla " + str(yuvarla(esik["sicaklik"]))
                    + " °C eşiğine yaklaşık " + str(max(1, round(kalan))) + " dakikada ulaşır.")

    h = seri(olcumler, "h")
    if len(h) >= ayarlar.EN_AZ_OLCUM and esik["nem_alt"] <= h[-1] <= esik["nem_ust"]:
        e = egim(h)
        z = z_skoru(h)
        hizli = abs(e) >= ayarlar.EGIM_NEM or (abs(z) >= ayarlar.Z_SINIRI and abs(e) >= 4.0)
        hedef = esik["nem_ust"] if e > 0 else esik["nem_alt"]
        kalan = abs(hedef - h[-1]) / abs(e) if hizli else None
        if hizli and kalan <= ayarlar.ERKEN_UYARI_DAKIKA:
            yon = "arttı" if e > 0 else "azaldı"
            return ("nem",
                    "Erken uyarı: nem son 1 dakikada " + str(yuvarla(abs(e))) + " puan " + yon
                    + " (şimdi %" + str(yuvarla(h[-1])) + "). %" + str(yuvarla(hedef))
                    + " eşiğine yaklaşıyor.")
    return None


def olgular(olcumler, olaylar, esik, simdiki=None, olay=None):
    # Yapay zekâya verilecek olguları hazırlar. Bütün sayılar burada hesaplanır.
    sonuc = {}
    if olay:
        sonuc["olay"] = OLAY_ADLARI.get(olay.get("olay"), olay.get("olay"))
        sonuc["nedenler"] = [NEDEN_ADLARI.get(n, n) for n in (olay.get("neden") or [])]
    if simdiki:
        sonuc["simdi"] = {}
        if simdiki.get("t") is not None:
            sonuc["simdi"]["sicaklik"] = yuvarla(simdiki["t"])
        if simdiki.get("h") is not None:
            sonuc["simdi"]["nem"] = yuvarla(simdiki["h"])
        if simdiki.get("ses") is not None:
            sonuc["simdi"]["gurultu"] = int(simdiki["ses"])
        if simdiki.get("durum"):
            sonuc["simdi"]["durum"] = simdiki["durum"]
    if esik:
        sonuc["esikler"] = {
            "sicaklik": yuvarla(esik["sicaklik"]),
            "nem_ust": yuvarla(esik["nem_ust"]),
            "nem_alt": yuvarla(esik["nem_alt"]),
            "gurultu": int(esik["ses"]),
        }
    if len(olcumler) >= 2:
        sure = max(1, round((olcumler[-1]["alindi"] - olcumler[0]["alindi"]) / 60))
        gecmis = {"sure_dakika": sure, "olcum_sayisi": len(olcumler)}
        t = seri(olcumler, "t")
        if t:
            gecmis["sicaklik_ilk"] = yuvarla(t[0])
            gecmis["sicaklik_son"] = yuvarla(t[-1])
            gecmis["sicaklik_en_dusuk"] = yuvarla(min(t))
            gecmis["sicaklik_en_yuksek"] = yuvarla(max(t))
            gecmis["sicaklik_degisim"] = yuvarla(t[-1] - t[0])
        h = seri(olcumler, "h")
        if h:
            gecmis["nem_ilk"] = yuvarla(h[0])
            gecmis["nem_son"] = yuvarla(h[-1])
            gecmis["nem_en_dusuk"] = yuvarla(min(h))
            gecmis["nem_en_yuksek"] = yuvarla(max(h))
            gecmis["nem_degisim"] = yuvarla(h[-1] - h[0])
        s = seri(olcumler, "ses")
        if s:
            gecmis["gurultu_ortalama"] = round(statistics.mean(s))
            gecmis["gurultu_en_yuksek"] = max(s)
        sonuc["gecmis"] = gecmis
    if olaylar:
        simdi = time.time()
        sonuc["son_olaylar"] = [
            {"olay": OLAY_ADLARI.get(o["olay"], o["olay"]),
             "kac_dakika_once": max(0, round((simdi - o["alindi"]) / 60))}
            for o in olaylar[-8:]
        ]
    return sonuc
