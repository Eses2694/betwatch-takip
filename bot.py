import urllib.request
import urllib.parse
import json
import ssl
import os
from datetime import datetime, timezone, timedelta

ssl_ayari = ssl._create_unverified_context()

# --- TELEGRAM BİLGİLERİN (Güncel token'ını buraya yazdığından emin ol) ---
TELEGRAM_TOKEN = "9213280016:AAH3e939elcb01szg_b0swKC9cHSLz-VxdE"
TELEGRAM_CHAT_ID = "955499131"

# --- HAFTA İÇİ & HAFTA SONU UYUMLU AKILLI KRİTERLER ---
MIN_PARA_MS = 15000          # Maç Sonucu için tek tarafa en az 15.000 €
MIN_PARA_YAN_PAZAR = 5000    # Alt/Üst ve KG Var için tek tarafa en az 5.000 €
MIN_YUZDE = 80.0             # Toplam paranın en az %80'i tek yerde olmalı
MIN_ORAN = 1.40              # 1.40 altı ölü oranları ele
MAX_ORAN = 4.50              # 4.50 üstü uçuk oranları ele
MIN_ORAN_DUSUS_YUZDESI = 3.0 # Oran açılışa göre en az %3 düşmüş olmalı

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
        print("Telegram mesajı başarıyla gönderildi.")
    except Exception as e:
        print(f"[Telegram Hatası]: {e}")

def secimi_turkcelestir(pazar, taraf, ev_sahibi, deplasman):
    if pazar == "Match Odds":
        if taraf == "1":
            return f"MS 1 ({ev_sahibi})"
        elif taraf == "2":
            return f"MS 2 ({deplasman})"
        else:
            return "MS X (Beraberlik)"
    elif "Over/Under" in pazar:
        gol = pazar.replace("Over/Under ", "").replace(" Goals", "")
        yon = "ÜST" if taraf == "Over" else "ALT"
        return f"{gol} {yon}"
    elif pazar == "Both teams to Score?":
        return "KG VAR" if taraf == "Yes" else "KG YOK"
    return f"{pazar} -> {taraf}"

def url_olustur(tip="canli"):
    tr_saati = datetime.now(timezone(timedelta(hours=3)))
    bugun = tr_saati.strftime("%Y-%m-%d")
    live_param = "true" if tip == "canli" else "false"
    prematch_param = "false" if tip == "canli" else "true"
    yol = "/football/delayed/getMoney"
    return (
        f"https://betwatch.fr{yol}?"
        f"live_only={live_param}&prematch_only={prematch_param}&finished_only=false"
        f"&favorite_only=false&utc=3&step=1&date={bugun}"
        f"&order_by_time=false&not_countries=&not_leagues="
    )

def veri_getir(url):
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15, context=ssl_ayari) as yanit:
            veri = json.loads(yanit.read().decode("utf-8"))
            return veri.get("data", [])
    except Exception as e:
        print(f"[Veri Hatası]: {e}")
        return []

if __name__ == "__main__":
    tr_simdi = datetime.now(timezone(timedelta(hours=3)))
    saat_etiketi = tr_simdi.strftime("%Y-%m-%d_%H")
    
    bildirilenler = hafiza_yukle()
    tum_ham_veri = []
    
    tum_ham_veri.extend(veri_getir(url_olustur("canli")))
    tum_ham_veri.extend(veri_getir(url_olustur("mac_onu")))
    
    tekil_maclar = {mac["iid"]: mac for mac in tum_ham_veri}.values()
    print(f"Taranan toplam tekil pazar: {len(tekil_maclar)}")
    
    bulunan = 0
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
        durum = "🔴 CANLI" if canli_mi == 1 else "⏳ MAÇ ÖNÜ"

        if toplam_para <= 0:
            continue

        gerekli_para = MIN_PARA_MS if pazar == "Match Odds" else MIN_PARA_YAN_PAZAR

        for secenek in mac.get("i", []):
            taraf = secenek[0]
            girilen_para = secenek[1]
            ilk_oran = secenek[2]
            guncel_oran = secenek[3]

            if not (MIN_ORAN <= guncel_oran <= MAX_ORAN):
                continue
            if ilk_oran <= 0 or guncel_oran >= ilk_oran:
                continue
                
            dusus_yuzdesi = ((ilk_oran - guncel_oran) / ilk_oran) * 100
            if dusus_yuzdesi < MIN_ORAN_DUSUS_YUZDESI:
                continue

            yuzde = (girilen_para / toplam_para) * 100
            if girilen_para >= gerekli_para and yuzde >= MIN_YUZDE:
                bulunan += 1
                anahtar = f"{iid}_{taraf}"
                if anahtar not in bildirilenler:
                    bildirilenler[anahtar] = girilen_para
                    turkce_tercih = secimi_turkcelestir(pazar, taraf, ev, dep)
                    tg_mesaj = (
                        f"🔥 <b>SİSTEME UYAN PARA GİRİŞİ</b> ({durum})\n\n"
                        f"⚽ <b>Maç:</b> {mac_adi}\n"
                        f"🏆 <b>Lig:</b> {ulke} - {lig}\n"
                        f"🎯 <b>Seçenek:</b> <b>{turkce_tercih}</b>\n"
                        f"📉 <b>Oran Düşüşü:</b> {ilk_oran} ➔ <b>{guncel_oran}</b> (<b>-%{dusus_yuzdesi:.1f}</b>)\n"
                        f"💰 <b>Yığılan Para:</b> <b>{girilen_para:,.0f} €</b> / {toplam_para:,.0f} € (<b>%{yuzde:.1f}</b>)"
                    )
                    telegram_gonder(tg_mesaj)

    # Saat başı sistemin aktif olduğunu bildiren nabız mesajı
    if bildirilenler.get("son_nabiz_saati") != saat_etiketi:
        bildirilenler["son_nabiz_saati"] = saat_etiketi
        telegram_gonder(f"🟢 <b>Bulut Botu Aktif ({tr_simdi.strftime('%H:%M')}):</b> Son taramada {len(tekil_maclar)} pazar incelendi, takip kesintisiz sürüyor.")

    hafiza_kaydet(bildirilenler)
