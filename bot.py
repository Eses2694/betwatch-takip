import urllib.request
import urllib.parse
import json
import ssl
import os
from datetime import datetime, timezone, timedelta

ssl_ayari = ssl._create_unverified_context()

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = "955499131"

# --- KESKİN PARA (SHARP MONEY) STRATEJİ KRİTERLERİ ---
MIN_PARA_MS = 12000          # Lig maçlarında MS 1 / MS 2 için minimum 12.000 €
MIN_PARA_GOL = 3500          # 2.5 Üst ve KG Var için minimum 3.500 €
MIN_YUZDE = 85.0             # Paranın en az %85'i tek yerde toplanmış olmalı
MIN_ORAN = 1.70              # 1.70 altı "herkesin oynadığı favori tuzakları" yasak!
MAX_ORAN = 3.00              # 3.00 üstü sürpriz oranlar yasak!
MIN_ORAN_DUSUS_YUZDESI = 10.0 # Oran açılışa göre en az %10 sert düşmüş olmalı
MIN_KALAN_DAKIKA = 20        # Maç başlamadan en az 20 dakika önce yakalanmalı

# Rotasyon/yedek kadro tuzağı olan kupa organizasyonlarını eleme listesi
YASAKLI_KELIMELER = ["cup", "copa", "coupe", "pokal", "coppa", "trophy", "taça", "beker", "friendly", "hazırlık"]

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

def url_olustur(sayfa=1):
    tr_saati = datetime.now(timezone(timedelta(hours=3)))
    bugun = tr_saati.strftime("%Y-%m-%d")
    yol = "/football/delayed/getMoney"
    return (
        f"https://betwatch.fr{yol}?"
        f"live_only=false&prematch_only=true&finished_only=false"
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
    bildirilenler = hafiza.get("bildirilenler", {})
    
    # En yüksek hacimli ilk 3 sayfayı (45 maç önü pazarı) tara
    tum_ham_veri = []
    for s in:
        tum_ham_veri.extend(veri_getir(url_olustur(s)))
    
    tekil_maclar = {mac["iid"]: mac for mac in tum_ham_veri}.values()
    print(f"Taranan maç önü pazar sayısı: {len(tekil_maclar)}")
    
    for mac in tekil_maclar:
        iid = mac.get("iid")
        mac_adi = mac.get("m", "Bilinmiyor")
        ev = mac.get("htn", "Ev Sahibi")
        dep = mac.get("atn", "Deplasman")
        lig = mac.get("ln", "Bilinmeyen Lig")
        ulke = mac.get("cn", "")
        pazar = mac.get("n", "")
        toplam_para = mac.get("v", 0)
        canli_mi = mac.get("l", 0)
        baslangic_utc = mac.get("ce", "")

        if canli_mi == 1 or toplam_para <= 0:
            continue

        # --- KUPA VE HAZIRLIK MAÇLARINI ELE ---
        lig_kucuk = lig.lower()
        if any(kelime in lig_kucuk for kelime in YASAKLI_KELIMELER):
            continue

        # --- SADECE 3 ANA PAZAR (MS, 2.5 ÜST, KG VAR) ---
        if pazar not in ["Match Odds", "Over/Under 2.5 Goals", "Both teams to Score?"]:
            continue

        if not baslangic_utc:
            continue
        try:
            dt_utc = datetime.fromisoformat(baslangic_utc.replace("Z", "+00:00"))
            dt_tr = dt_utc.astimezone(tr_tz)
            mac_tarihi = dt_tr.date()
            
            if mac_tarihi not in (bugun_tarih, yarin_tarih):
                continue
                
            kalan_dakika = (dt_tr - tr_simdi).total_seconds() / 60
            if kalan_dakika < MIN_KALAN_DAKIKA:
                continue
                
            gun_adi = "Bugün" if mac_tarihi == bugun_tarih else "Yarın"
            mac_saat_etiketi = f"{gun_adi} {dt_tr.strftime('%H:%M')}"
        except Exception:
            continue

        gerekli_para = MIN_PARA_MS if pazar == "Match Odds" else MIN_PARA_GOL

        for secenek in mac.get("i", []):
            taraf = secenek[0]
            girilen_para = secenek[1]
            ilk_oran = secenek[2]
            guncel_oran = secenek[3]

            # Sadece MS 1, MS 2, 2.5 ÜST ve KG VAR seçeneklerine izin ver
            if pazar == "Match Odds" and taraf not in ["1", "2"]:
                continue
            if pazar == "Over/Under 2.5 Goals" and taraf != "Over":
                continue
            if pazar == "Both teams to Score?" and taraf != "Yes":
                continue

            if not (MIN_ORAN <= guncel_oran <= MAX_ORAN):
                continue
            if ilk_oran <= 0 or guncel_oran >= ilk_oran:
                continue
                
            dusus_yuzdesi = ((ilk_oran - guncel_oran) / ilk_oran) * 100
            if dusus_yuzdesi < MIN_ORAN_DUSUS_YUZDESI:
                continue

            yuzde = (girilen_para / toplam_para) * 100
            if girilen_para >= gerekli_para and yuzde >= MIN_YUZDE:
                anahtar = f"{iid}_{taraf}"
                if anahtar not in bildirilenler:
                    bildirilenler[anahtar] = girilen_para
                    
                    if pazar == "Match Odds":
                        turkce_tercih = f"MS 1 ({ev})" if taraf == "1" else f"MS 2 ({dep})"
                    elif pazar == "Over/Under 2.5 Goals":
                        turkce_tercih = "2.5 ÜST"
                    else:
                        turkce_tercih = "KG VAR"
                    
                    tg_mesaj = (
                        f"💎 <b>KESKİN PARA SİNYALİ (LİG)</b>\n"
                        f"⏰ <b>Başlangıç:</b> {mac_saat_etiketi}\n"
                        f"🏆 <b>Lig:</b> {ulke} - {lig}\n"
                        f"⚽ <b>Maç:</b> {mac_adi}\n"
                        f"🎯 <b>Tercih:</b> <b>{turkce_tercih}</b>\n"
                        f"💰 <b>Yığılan Para:</b> €{girilen_para:,.0f} / €{toplam_para:,.0f} (<b>%{yuzde:.0f}</b>)\n"
                        f"📉 <b>Sert Oran Düşüşü:</b> {ilk_oran} ➔ <b>{guncel_oran}</b> (<b>-%{dusus_yuzdesi:.1f}</b>)"
                    )
                    telegram_gonder(tg_mesaj)

    if hafiza.get("son_nabiz_saati") != saat_etiketi:
        hafiza["son_nabiz_saati"] = saat_etiketi
        telegram_gonder(f"🟢 <b>Bulut Botu Aktif ({tr_simdi.strftime('%H:%M')}):</b> Keskin para filtreleri (1.70+ oran, Kupa yasak, %10+ düşüş) devrede.")

    hafiza["bildirilenler"] = bildirilenler
    hafiza_kaydet(hafiza)
