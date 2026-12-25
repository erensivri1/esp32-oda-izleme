# veritabani.py
# Karttan gelen ölçümleri ve olayları tek bir dosyada (SQLite) saklar.

import sqlite3
import time


class Veritabani:
    def __init__(self, yol):
        self.baglanti = sqlite3.connect(yol)
        self.baglanti.execute(
            "CREATE TABLE IF NOT EXISTS olcum ("
            "alindi REAL, ts INTEGER, seq INTEGER, t REAL, h REAL, "
            "ses INTEGER, rssi INTEGER, heap INTEGER, durum TEXT)"
        )
        self.baglanti.execute(
            "CREATE TABLE IF NOT EXISTS olay ("
            "alindi REAL, ts INTEGER, olay TEXT, neden TEXT, t REAL, h REAL, ses INTEGER)"
        )
        self.baglanti.commit()

    def olcum_ekle(self, p, alindi):
        # alindi: ölçümün zamanı (kartın saati biliniyorsa o, bilinmiyorsa şu an)
        self.baglanti.execute(
            "INSERT INTO olcum VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (alindi, p.get("ts"), p.get("seq"), p.get("t"), p.get("h"),
             p.get("ses"), p.get("rssi"), p.get("heap"), p.get("durum")),
        )
        self.baglanti.commit()

    def olay_ekle(self, p):
        self.baglanti.execute(
            "INSERT INTO olay VALUES (?, ?, ?, ?, ?, ?, ?)",
            (time.time(), p.get("ts"), p.get("olay"), ",".join(p.get("neden") or []),
             p.get("t"), p.get("h"), p.get("ses")),
        )
        self.baglanti.commit()

    def son_olcumler(self, adet, saniye=None):
        # En yeni "adet" ölçümü eskiden yeniye sıralı döndürür.
        # "saniye" verilirse yalnız son "saniye" saniyenin ölçümlerine bakar.
        sinir = time.time() - saniye if saniye else 0
        satirlar = self.baglanti.execute(
            "SELECT alindi, t, h, ses FROM olcum WHERE alindi >= ? ORDER BY alindi DESC LIMIT ?",
            (sinir, adet),
        ).fetchall()
        satirlar.reverse()
        return [{"alindi": s[0], "t": s[1], "h": s[2], "ses": s[3]} for s in satirlar]

    def son_olaylar(self, saniye):
        sinir = time.time() - saniye
        satirlar = self.baglanti.execute(
            "SELECT alindi, olay, neden FROM olay WHERE alindi >= ? ORDER BY alindi", (sinir,)
        ).fetchall()
        return [{"alindi": s[0], "olay": s[1], "neden": s[2]} for s in satirlar]
