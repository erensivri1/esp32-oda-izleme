# telegram_api.py
# Telegram Bot API ile konuşan iki küçük fonksiyon: mesaj gönder, gelen mesajları al.

import requests

import ayarlar

TABAN = ayarlar.TELEGRAM_ADRES + "/bot" + ayarlar.TELEGRAM_TOKEN


def gonder(metin):
    # Kayıtlı chat ID'ye mesaj gönderir. Başarılıysa True döner.
    try:
        cevap = requests.post(
            TABAN + "/sendMessage",
            json={"chat_id": ayarlar.TELEGRAM_CHAT_ID, "text": metin[:4000]},
            timeout=15,
        )
        if cevap.status_code == 200:
            return True
        print("Telegram hatası:", cevap.status_code, cevap.text[:200])
    except requests.RequestException as hata:
        print("Telegram'a ulaşılamadı:", hata)
    return False


def guncellemeleri_al(sonraki, bekleme=25):
    # Bota yazılan yeni mesajları ister. Mesaj yoksa "bekleme" saniye bekleyip boş döner.
    # Sonuç: (mesaj listesi, bir sonraki çağrıda kullanılacak numara)
    cevap = requests.get(
        TABAN + "/getUpdates",
        params={"timeout": bekleme, "offset": sonraki, "allowed_updates": '["message"]'},
        timeout=bekleme + 10,
    )
    if cevap.status_code == 409:
        raise RuntimeError("Aynı botu başka bir program da dinliyor (409). Öbür programı kapat.")
    cevap.raise_for_status()
    mesajlar = []
    for g in cevap.json().get("result", []):
        sonraki = g["update_id"] + 1
        m = g.get("message") or {}
        if "text" in m:
            mesajlar.append({"chat_id": str(m["chat"]["id"]), "metin": m["text"].strip()})
    return mesajlar, sonraki


def eski_mesajlari_atla():
    # Köprü kapalıyken yazılmış eski komutları çalıştırmamak için hepsini okunmuş sayar.
    try:
        cevap = requests.get(TABAN + "/getUpdates", params={"offset": -1, "timeout": 0}, timeout=15)
        sonuc = cevap.json().get("result", [])
        return sonuc[-1]["update_id"] + 1 if sonuc else None
    except (requests.RequestException, ValueError):
        return None


if __name__ == "__main__":
    # Tek başına deneme: python telegram_api.py
    if gonder("Köprü deneme mesajı: Mac'ten Telegram'a bağlantı çalışıyor."):
        print("Mesaj gönderildi. Telefonuna bak.")
    else:
        print("Mesaj gönderilemedi. .env dosyasındaki token ve chat ID'yi kontrol et.")
