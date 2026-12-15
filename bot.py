import urllib.request
import urllib.parse
import json
import ssl
import os
from datetime import datetime, timezone, timedelta

ssl_ayari = ssl._create_unverified_context()

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = "955499131"

# --- DENGELİ VE YÜKSEK BAŞARI ODAKLI KRİTERLER ---
MIN_PARA_MS = 10000          # Maç Sonucu için minimum 10.000 € (Hafta içi uyumlu)
MIN_PARA_YAN_PAZAR = 3500    # Alt/Üst ve KG Var için minimum 3.500 € (Daha sık yan pazar)
MIN_YUZDE = 80.0             # Seçiciliği korumak için %80 yığılma şartı sabit kaldı
MIN_ORAN_CANLI = 1.45        # Gol sonrası ölü oranları elemek için canlıda 1.45+ şart
MIN_ORAN_MAC_ONU = 1.30      # Maç önü için 1.30+ oranlar geçerli
MAX_ORAN = 4.50              # Maksimum oynanabilir oran
MIN_ORAN_DUSUS_YUZDESI = 5.0 # Oran açılışa göre en az %5 düşmüş olmalı
EK_GIRIS_ESIGI = 3000        # Önceki taramaya göre +3.000 € yeni para girerse EK GİRİŞ atar

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Referer": "https://betwatch.fr"
}

HAFIZA_DOSYASI = "bildirilenler.json"

def hafiza_yukle():
    if os.path.exists(HAFIZA_DOSYASI):
        try:
            with open(HAFIZA_DOSYASI, "r") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def hafiza_kaydet(veri):
    with open(HAFIZA_DOSYASI, "w") as f:
        json.dump(veri, f)

def telegram_gonder(mesaj):
    if not TELEGRAM_TOKEN:
        return
    try:
        ana_sunucu = "https://" + "api." + "telegram.org"
        api_adresi = f"{ana_sunucu}/bot{TELEGRAM_TOKEN}/sendMessage"
        veri = urllib.parse.urlencode({
            "chat_id": TELEGRAM_CHAT_ID,
            "text": mesaj,
            "parse_mode": "HTML"
        }).encode("utf-8")
        req = urllib.request.Request(api_adresi, data=veri)
        urllib.request.urlopen(req, timeout=10, context=ssl_ayari)
    except Exception as e:
        print(f"[Telegram Hatası]: {e}")

def secimi_turkcelestir(pazar, taraf, ev_sahibi, deplasman, canli_mi):
    on_ek = "Canlı " if canli_mi == 1 else ""
    if pazar == "Match Odds":
        if taraf == "1":
            return f"{on_ek}MS 1 ({ev_sahibi})"
        elif taraf == "2":
            return f"{on_ek}MS 2 ({deplasman})"
        else:
            return f"{on_ek}MS X (Beraberlik)"
    elif "Over/Under" in pazar:
        gol = pazar.replace("Over/Under ", "").replace(" Goals", "")
        yon = "Üst" if taraf == "Over" else "Alt"
        return f"{on_ek}{gol} {yon}"
    elif pazar == "Both teams to Score?":
        return f"{on_ek}KG Var" if taraf == "Yes" else f"{on_ek}KG Yok"
    return f"{on_ek}{pazar} ({taraf})"

def url_olustur(tip="canli", sayfa=1):
    tr_saati = datetime.now(timezone(timedelta(hours=3)))
    bugun = tr_saati.strftime("%Y-%m-%d")
    live_param = "true" if tip == "canli" else "false"
    prematch_param = "false" if tip == "canli" else "true"
    yol = "/football/delayed/getMoney"
    return (
        f"https://betwatch.fr{yol}?"
        f"live_only={live_param}&prematch_only={prematch_param}&finished_only=false"
        f"&favorite_only=false&utc=3&step={sayfa}&date={bugun}"
        f"&order_by_time=false&not_countries=&not_leagues="
    )

def veri_getir(url):
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15, context=ssl_ayari) as yanit:
            veri = json.loads(yanit.read().decode("utf-8"))
            return veri.get("data", [])
    except Exception:
        return []

if __name__ == "__main__":
    tr_tz = timezone(timedelta(hours=3))
    tr_simdi = datetime.now(tr_tz)
    bugun_tarih = tr_simdi.date()
    yarin_tarih = (tr_simdi + timedelta(days=1)).date()
    saat_etiketi = tr_simdi.strftime("%Y-%m-%d_%H")
    
    hafiza = hafiza_yukle()
    onceki_tarama = hafiza.get("son_tarama_paralar", {})
    bildirilenler = hafiza.get("bildirilenler", {})
    yeni_tarama_paralar = {}
    
    tum_ham_veri = []
    tum_ham_veri.extend(veri_getir(url_olustur("canli", 1)))
    tum_ham_veri.extend(veri_getir(url_olustur("mac_onu", 1)))
    
    tekil_maclar = {mac["iid"]: mac for mac in tum_ham_veri}.values()
    print(f"Taranan tekil pazar: {len(tekil_maclar)}")
    
    for mac in tekil_maclar:
        iid = mac.get("iid")
        mac_adi = mac.get("m", "Bilinmiyor")
        ev = mac.get("htn", "Ev Sahibi")
        dep = mac.get("atn", "Deplasman")
        lig = mac.get("ln", "Bilinmeyen Lig")
        ulke = mac.get("cn", "")
        pazar = mac.get("n", "Match Odds")
        toplam_para = mac.get("v", 0)
        canli_mi = mac.get("l", 0)
        baslangic_utc = mac.get("ce", "")

        if toplam_para <= 0:
            continue

        mac_saat_etiketi = "Canlı"
        if baslangic_utc:
            try:
                dt_utc = datetime.fromisoformat(baslangic_utc.replace("Z", "+00:00"))
                dt_tr = dt_utc.astimezone(tr_tz)
                mac_tarihi = dt_tr.date()
                
                if canli_mi != 1 and mac_tarihi not in (bugun_tarih, yarin_tarih):
                    continue
                    
                gun_adi = "Bugün" if mac_tarihi == bugun_tarih else ("Yarın" if mac_tarihi == yarin_tarih else dt_tr.strftime("%d.%m"))
                mac_saat_etiketi = f"{gun_adi} {dt_tr.strftime('%H:%M')}"
            except Exception:
                pass

        gerekli_para = MIN_PARA_MS if pazar == "Match Odds" else MIN_PARA_YAN_PAZAR
        gecerli_min_oran = MIN_ORAN_CANLI if canli_mi == 1 else MIN_ORAN_MAC_ONU

        for secenek in mac.get("i", []):
            taraf = secenek[0]
            girilen_para = secenek[1]
            ilk_oran = secenek[2]
            guncel_oran = secenek[3]

            anahtar = f"{iid}_{taraf}"
            yeni_tarama_paralar[anahtar] = girilen_para
            
            eski_para = onceki_tarama.get(anahtar, 0)
            yeni_giris = (girilen_para - eski_para) if eski_para > 0 else girilen_para

            if not (gecerli_min_oran <= guncel_oran <= MAX_ORAN):
                continue
            if ilk_oran <= 0 or guncel_oran >= ilk_oran:
                continue
                
            dusus_yuzdesi = ((ilk_oran - guncel_oran) / ilk_oran) * 100
            if dusus_yuzdesi < MIN_ORAN_DUSUS_YUZDESI:
                continue

            yuzde = (girilen_para / toplam_para) * 100
            if girilen_para >= gerekli_para and yuzde >= MIN_YUZDE:
                son_bildirilen = bildirilenler.get(anahtar, 0)
                
                if son_bildirilen == 0 or (girilen_para - son_bildirilen) >= EK_GIRIS_ESIGI:
                    bildirilenler[anahtar] = girilen_para
                    
                    baslik_durum = "CANLI ANİ GİRİŞ" if canli_mi == 1 else f"MAÇ ÖNÜ ({mac_saat_etiketi})"
                    ek_etiket = " · EK GİRİŞ" if son_bildirilen > 0 else ""
                    turkce_tercih = secimi_turkcelestir(pazar, taraf, ev, dep, canli_mi)
                    
                    tg_mesaj = (
                        f"<b>[{baslik_durum}{ek_etiket}]</b>\n"
                        f"🏆 {ulke} - {lig}\n"
                        f"⚽ <b>{mac_adi}</b>\n"
                        f"🎯 <b>{turkce_tercih}</b>\n"
                        f"💰 Yeni Giriş: <b>+€{yeni_giris:,.0f}</b> (Toplam: €{girilen_para:,.0f} · <b>%{yuzde:.0f}</b>)\n"
                        f"📉 Oran: {ilk_oran} ➔ <b>{guncel_oran}</b> (<b>-%{dusus_yuzdesi:.1f}</b>)"
                    )
                    telegram_gonder(tg_mesaj)

    if hafiza.get("son_nabiz_saati") != saat_etiketi:
        hafiza["son_nabiz_saati"] = saat_etiketi
        telegram_gonder(f"🟢 <b>Bulut Botu Aktif ({tr_simdi.strftime('%H:%M')}):</b> Dengeli filtrelerle tarama kesintisiz sürüyor.")

    hafiza["son_tarama_paralar"] = yeni_tarama_paralar
    hafiza["bildirilenler"] = bildirilenler
    hafiza_kaydet(hafiza)
