# yorum.py
# Yapay zekâ katmanı: hazır olguları Ollama'daki modele verir, Türkçe yorum alır.
# Model karar vermez ve sayı üretmez; yazdığı her sayı olgularla karşılaştırılır.
# Tutmuyorsa model çıktısı atılır, yerine hazır şablon gönderilir.

import json
import re
import time
from typing import Literal

from ollama import Client
from pydantic import BaseModel, ValidationError

import ayarlar

YS = chr(10)   # satır başı karakteri

istemci = Client(host=ayarlar.OLLAMA_ADRES, timeout=120)


class Yorum(BaseModel):
    durum: Literal["NORMAL", "UYARI", "ALARM"]
    neden: str
    oneri: str


SISTEM_YORUM = (
    "Sen bir oda izleme sisteminin durum yorumcususun. "
    "Sana ölçümlerden hesaplanmış olgular JSON olarak verilir." + YS
    + "Kurallar:" + YS
    + "1. Yalnızca olgulardaki sayıları kullan. Yeni sayı hesaplama, tahmin etme, uydurma." + YS
    + "2. Türkçe yaz. Kısa ve net ol." + YS
    + "3. neden alanı tek cümle olsun: ne oldu, hangi değer hangi eşiği aştı." + YS
    + "4. oneri alanı tek cümle olsun ve içinde hiç sayı bulunmasın." + YS
    + "5. durum alanı NORMAL, UYARI ya da ALARM olsun."
)

SISTEM_SORU = (
    "Sen bir oda izleme sisteminin asistanısın. Sana son ölçümlerden hesaplanmış "
    "olgular JSON olarak verilir ve kullanıcı bir soru sorar." + YS
    + "Kurallar:" + YS
    + "1. Yalnızca olgulara dayan. Olgularda cevap yoksa: Bu bilgi kayıtlarda yok." + YS
    + "2. Yalnızca olgulardaki sayıları kullan; yeni sayı hesaplama." + YS
    + "3. Türkçe ve en fazla üç cümle yaz."
)

SAYI_KALIBI = re.compile(
    "(?<![0-9A-Za-zÇĞİÖŞÜçğıöşü.,])[0-9]+(?:[.,][0-9]+)?(?![0-9A-Za-zÇĞİÖŞÜçğıöşü])"
)


def olgu_sayilari(veri):
    # Olguların içindeki bütün sayıları toplar (iç içe sözlük ve listeler dahil).
    sayilar = []
    if isinstance(veri, bool):
        return sayilar
    if isinstance(veri, (int, float)):
        sayilar.append(abs(float(veri)))
    elif isinstance(veri, dict):
        for deger in veri.values():
            sayilar.extend(olgu_sayilari(deger))
    elif isinstance(veri, list):
        for deger in veri:
            sayilar.extend(olgu_sayilari(deger))
    return sayilar


def uydurma_sayi(metin, olgular):
    # Metindeki her sayı olgularda var mı? Olmayan ilk sayıyı döndürür; hepsi varsa None.
    izinli = olgu_sayilari(olgular)
    for parca in SAYI_KALIBI.findall(metin):
        x = float(parca.replace(",", "."))
        uyuyor = any(abs(x - f) <= 0.051 or x == round(f) for f in izinli)
        if not uyuyor:
            return parca
    return None


def model_sor(mesajlar, sema=None):
    # Modeli çağırır; cevabın metnini ve geçen süreyi döndürür.
    secenekler = {"temperature": 0}
    baslangic = time.time()
    try:
        cevap = istemci.chat(model=ayarlar.OLLAMA_MODEL, messages=mesajlar, format=sema,
                             options=secenekler, think=False)
    except Exception as hata:
        # Bazı modeller "think" ayarını tanımaz; onsuz bir kez daha dene.
        if "think" not in str(hata).lower():
            raise
        cevap = istemci.chat(model=ayarlar.OLLAMA_MODEL, messages=mesajlar, format=sema,
                             options=secenekler)
    return (cevap.message.content or "").strip(), time.time() - baslangic


def json_ayikla(metin):
    # Model JSON'un çevresine yazı eklediyse ilk { ile son } arasını alır.
    bas = metin.find("{")
    son = metin.rfind("}")
    if bas == -1 or son <= bas:
        return metin
    return metin[bas:son + 1]


def sablon_alarm(olgular):
    # Model kullanılamadığında gönderilen, tamamen koddan üretilen özet.
    simdi = olgular.get("simdi", {})
    esik = olgular.get("esikler", {})
    gecmis = olgular.get("gecmis", {})
    nedenler = ", ".join(olgular.get("nedenler") or []) or "bilinmiyor"
    satirlar = ["Alarm nedeni: " + nedenler + "."]
    if "sicaklik" in simdi and "sicaklik" in esik:
        satirlar.append("Sıcaklık " + str(simdi["sicaklik"]) + " °C, eşik " + str(esik["sicaklik"]) + " °C.")
    if "nem" in simdi and "nem_ust" in esik:
        satirlar.append("Nem %" + str(simdi["nem"]) + ", eşikler %" + str(esik["nem_alt"])
                        + " ve %" + str(esik["nem_ust"]) + ".")
    if "gurultu" in simdi and "gurultu" in esik:
        satirlar.append("Gürültü seviyesi " + str(simdi["gurultu"]) + ", eşik " + str(esik["gurultu"]) + ".")
    if "sicaklik_ilk" in gecmis:
        satirlar.append("Son " + str(gecmis["sure_dakika"]) + " dakikada sıcaklık "
                        + str(gecmis["sicaklik_ilk"]) + " → " + str(gecmis["sicaklik_son"])
                        + " °C, nem %" + str(gecmis.get("nem_ilk", "?")) + " → %"
                        + str(gecmis.get("nem_son", "?")) + ".")
    return YS.join(satirlar)


def sablon_ozet(olgular):
    simdi = olgular.get("simdi", {})
    gecmis = olgular.get("gecmis", {})
    satirlar = []
    if simdi:
        satirlar.append("Şu an: sıcaklık " + str(simdi.get("sicaklik", "?")) + " °C, nem %"
                        + str(simdi.get("nem", "?")) + ", gürültü " + str(simdi.get("gurultu", "?"))
                        + ", durum " + str(simdi.get("durum", "?")) + ".")
    if "sicaklik_en_dusuk" in gecmis:
        satirlar.append("Son " + str(gecmis["sure_dakika"]) + " dakika: sıcaklık "
                        + str(gecmis["sicaklik_en_dusuk"]) + " ile " + str(gecmis["sicaklik_en_yuksek"])
                        + " °C arasında, nem %" + str(gecmis.get("nem_en_dusuk", "?")) + " ile %"
                        + str(gecmis.get("nem_en_yuksek", "?")) + " arasında, en yüksek gürültü "
                        + str(gecmis.get("gurultu_en_yuksek", "?")) + ".")
    for o in olgular.get("son_olaylar", []):
        satirlar.append(str(o["kac_dakika_once"]) + " dakika önce: " + o["olay"] + ".")
    return YS.join(satirlar) if satirlar else "Henüz kayıtlı ölçüm yok."


def alarm_yorumu(olgular):
    # Alarm için yorum üretir. Sonuç: (mesaj metni, kaynak); kaynak "model" ya da "sablon".
    mesajlar = [
        {"role": "system", "content": SISTEM_YORUM},
        {"role": "user", "content": "Olgular:" + YS + json.dumps(olgular, ensure_ascii=False, indent=1)},
    ]
    try:
        metin, sure = model_sor(mesajlar, Yorum.model_json_schema())
        yorum = Yorum.model_validate_json(json_ayikla(metin))
        uydurma = uydurma_sayi(yorum.neden + " " + yorum.oneri, olgular)
        if uydurma is not None:
            raise ValueError("model olgularda olmayan bir sayı yazdı: " + uydurma)
        mesaj = ("Yapay zekâ yorumu" + YS + "Durum: " + yorum.durum + YS + "Ne oldu: " + yorum.neden
                 + YS + "Öneri: " + yorum.oneri + YS + "(" + ayarlar.OLLAMA_MODEL + ", "
                 + str(round(sure, 1)) + " sn)")
        return mesaj, "model"
    except (ValidationError, ValueError) as hata:
        print("Yorum reddedildi:", str(hata).splitlines()[0])
        neden = "Model çıktısı doğrulamadan geçmedi; hazır özet:"
    except Exception as hata:
        print("Ollama'ya ulaşılamadı:", hata)
        neden = "Yapay zekâ şu an çalışmıyor; hazır özet:"
    return neden + YS + sablon_alarm(olgular), "sablon"


def serbest_metin(sistem, kullanici, olgular, baslik):
    # Rapor ve soru-cevap için düz metin cevap üretir; sayılar yine denetlenir.
    mesajlar = [{"role": "system", "content": sistem}, {"role": "user", "content": kullanici}]
    try:
        metin, sure = model_sor(mesajlar)
        if not metin:
            raise ValueError("model boş cevap verdi")
        uydurma = uydurma_sayi(metin, olgular)
        if uydurma is not None:
            raise ValueError("model olgularda olmayan bir sayı yazdı: " + uydurma)
        return baslik + YS + metin + YS + "(" + ayarlar.OLLAMA_MODEL + ", " + str(round(sure, 1)) + " sn)", "model"
    except ValueError as hata:
        print("Cevap reddedildi:", hata)
        neden = "Model çıktısı doğrulamadan geçmedi; kayıtların özeti:"
    except Exception as hata:
        print("Ollama'ya ulaşılamadı:", hata)
        neden = "Yapay zekâ şu an çalışmıyor; kayıtların özeti:"
    return neden + YS + sablon_ozet(olgular), "sablon"


def rapor(olgular):
    kullanici = ("Olgular:" + YS + json.dumps(olgular, ensure_ascii=False, indent=1) + YS
                 + "Görev: Bu olgulara göre odanın son durumunu en fazla üç cümleyle özetle.")
    return serbest_metin(SISTEM_SORU, kullanici, olgular, "Yapay zekâ raporu")


def soru_cevapla(soru, olgular):
    kullanici = ("Olgular:" + YS + json.dumps(olgular, ensure_ascii=False, indent=1) + YS
                 + "Soru: " + soru)
    return serbest_metin(SISTEM_SORU, kullanici, olgular, "Yapay zekâ cevabı")


if __name__ == "__main__":
    # Tek başına deneme: python yorum.py
    ornek = {
        "olay": "alarm başladı",
        "nedenler": ["sıcaklık"],
        "simdi": {"sicaklik": 30.4, "nem": 46.2, "gurultu": 118, "durum": "ALARM"},
        "esikler": {"sicaklik": 30.0, "nem_ust": 70.0, "nem_alt": 30.0, "gurultu": 300},
        "gecmis": {"sure_dakika": 5, "olcum_sayisi": 30, "sicaklik_ilk": 27.1, "sicaklik_son": 30.4,
                   "sicaklik_en_dusuk": 27.1, "sicaklik_en_yuksek": 30.4, "sicaklik_degisim": 3.3,
                   "nem_ilk": 47.0, "nem_son": 46.2, "nem_en_dusuk": 46.0, "nem_en_yuksek": 47.1,
                   "nem_degisim": -0.8, "gurultu_ortalama": 95, "gurultu_en_yuksek": 140},
    }
    print("Model:", ayarlar.OLLAMA_MODEL)
    print("Modele verilen olgular:")
    print(json.dumps(ornek, ensure_ascii=False, indent=1))
    print()
    metin, kaynak = alarm_yorumu(ornek)
    print(metin)
    print()
    print("Kaynak:", kaynak)
