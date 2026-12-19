import urllib.request
import urllib.parse
import json
import ssl
import os
from datetime import datetime, timezone, timedelta

ssl_ayari = ssl._create_unverified_context()

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = "955499131"
# Eğer ileride GitHub Secrets içine BETWATCH_COOKIE eklersen otomatik 5 sayfa (150 pazar) tarar!
BETWATCH_COOKIE = os.environ.get("BETWATCH_COOKIE", "")

# --- TÜM BAHİS TÜRLERİ İÇİN OPTİMİZE KRİTERLER ---
# 1. MAÇ ÖNÜ (MS 1/2 + Alt/Üst + KG Var)
MIN_PARA_MAC_ONU_MS = 10000      # Maç önü MS 1 / MS 2 için minimum 10.000 €
MIN_PARA_MAC_ONU_GOL = 1500      # Maç önü Alt/Üst ve KG Var için minimum 1.500 €
MIN_YUZDE_MAC_ONU = 75.0         # Yığılma en az %75 olmalı
MIN_DUSUS_MAC_ONU = 1.5          # Oran açılışa göre en az %1.5 düşmüş olmalı

# 2. CANLI (MS 1/2 + Alt/Üst + KG Var - İlk 55 Dakika Korumalı)
MIN_PARA_CANLI_MS = 15000        # Canlı MS 1 / MS 2 için toplam en az 15.000 €
CANLI_TAZE_PARA_MS = 4000        # Canlı MS için son 5 dk'da en az +4.000 € taze giriş şart
MIN_PARA_CANLI_GOL = 300         # Canlı Alt/Üst ve KG Var için minimum 300 €
CANLI_TAZE_PARA_GOL = 150        # Canlı Gol için son 5 dk'da en az +150 € taze giriş şart
MIN_YUZDE_CANLI = 75.0           # Canlıda tek tarafa yığılma en az %75 olmalı
MIN_DUSUS_CANLI = 1.5            # Canlıda oran en az %1.5 düşmüş olmalı
CANLI_MAX_GECEN_DAKIKA = 65      # Başlangıçtan 65 dk geçtiyse (55. dk sonrası) bildirim ATMA!

MIN_ORAN = 1.35
MAX_ORAN = 4.20
EK_GIRIS_ESIGI = 2500

YASAKLI_KELIMELER = ["friendly", "hazırlık"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Referer": "https://betwatch.fr"
}
if BETWATCH_COOKIE:
    HEADERS["Cookie"] = BETWATCH_COOKIE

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

def secimi_turkcelestir(pazar, taraf, ev_sahibi, deplasman):
    if pazar == "Match Odds":
        if taraf == "1":
            return f"MS 1 ({ev_sahibi})"
        elif taraf == "2":
            return f"MS 2 ({deplasman})"
        else:
            return "Beraberlik (X)"
    elif "Over/Under" in pazar:
        gol = pazar.replace("Over/Under ", "").replace(" Goals", "")
        yon = "ÜST" if taraf == "Over" else "ALT"
        return f"{gol} {yon}"
    elif pazar == "Both teams to Score?":
        return "KG VAR" if taraf == "Yes" else "KG YOK"
    return f"{pazar} ➔ {taraf}"

def url_olustur(tip="canli", sayfa=1, ek_parametre=""):
    tr_saati = datetime.now(timezone(timedelta(hours=3)))
    bugun = tr_saati.strftime("%Y-%m-%d")
    live_param = "true" if tip == "canli" else "false"
    prematch_param = "false" if tip == "canli" else "true"
    yol = "/football/delayed/getMoney"
    return (
        f"https://betwatch.fr{yol}?"
        f"live_only={live_param}&prematch_only={prematch_param}&finished_only=false"
        f"&favorite_only=false&utc=3&step={sayfa}&date={bugun}"
        f"&order_by_time=false&not_countries=&not_leagues={ek_parametre}"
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
    # Cookie varsa 5 sayfa (150 pazar), yoksa izin verilen 1. sayfa + gol odaklı sorgular
    maks_sayfa = 5 if BETWATCH_COOKIE else 1
    
    for s in range(1, maks_sayfa + 1):
        tum_ham_veri.extend(veri_getir(url_olustur("canli", s)))
        tum_ham_veri.extend(veri_getir(url_olustur("mac_onu", s)))
        
    # Üyeliksiz modda Alt/Üst ve KG pazarlarını yakalamak için ekstra filtreli sorgular
    if not BETWATCH_COOKIE:
        tum_ham_veri.extend(veri_getir(url_olustur("canli", 1, "&markets=Over%2FUnder")))
        tum_ham_veri.extend(veri_getir(url_olustur("mac_onu", 1, "&markets=Over%2FUnder")))
        tum_ham_veri.extend(veri_getir(url_olustur("canli", 1, "&markets=Both+teams+to+Score%3F")))
        tum_ham_veri.extend(veri_getir(url_olustur("mac_onu", 1, "&markets=Both+teams+to+Score%3F")))
    
    tekil_maclar = {mac["iid"]: mac for mac in tum_ham_veri}.values()
    print(f"Taranan toplam benzersiz pazar: {len(tekil_maclar)}")
    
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

        if toplam_para <= 0:
            continue

        if any(kelime in lig.lower() for kelime in YASAKLI_KELIMELER):
            continue

        # Tüm ana ve gol pazarları açık
        izinli_pazarlar = [
            "Match Odds", 
            "Over/Under 0.5 Goals", 
            "Over/Under 1.5 Goals", 
            "Over/Under 2.5 Goals", 
            "Over/Under 3.5 Goals", 
            "Both teams to Score?"
        ]
        if pazar not in izinli_pazarlar:
            continue

        mac_saat_etiketi = "CANLI"
        tahmini_dk_etiketi = ""
        if baslangic_utc:
            try:
                dt_utc = datetime.fromisoformat(baslangic_utc.replace("Z", "+00:00"))
                dt_tr = dt_utc.astimezone(tr_tz)
                mac_tarihi = dt_tr.date()
                
                if canli_mi == 1:
                    gecen_sure = (tr_simdi - dt_tr).total_seconds() / 60
                    if gecen_sure > CANLI_MAX_GECEN_DAKIKA:
                        continue
                    tahmini_dk = int(gecen_sure) if gecen_sure <= 45 else int(gecen_sure - 15)
                    tahmini_dk_etiketi = f" (~{max(1, tahmini_dk)}. dk)"
                else:
                    if mac_tarihi not in (bugun_tarih, yarin_tarih):
                        continue
                    if (dt_tr - tr_simdi).total_seconds() / 60 < 15:
                        continue
                    gun_adi = "Bugün" if mac_tarihi == bugun_tarih else "Yarın"
                    mac_saat_etiketi = f"{gun_adi} {dt_tr.strftime('%H:%M')}"
            except Exception:
                pass

        is_ms = (pazar == "Match Odds")
        if canli_mi == 1:
            gerekli_para = MIN_PARA_CANLI_MS if is_ms else MIN_PARA_CANLI_GOL
            gerekli_taze = CANLI_TAZE_PARA_MS if is_ms else CANLI_TAZE_PARA_GOL
            gerekli_yuzde = MIN_YUZDE_CANLI
            gerekli_dusus = MIN_DUSUS_CANLI
        else:
            gerekli_para = MIN_PARA_MAC_ONU_MS if is_ms else MIN_PARA_MAC_ONU_GOL
            gerekli_taze = 0
            gerekli_yuzde = MIN_YUZDE_MAC_ONU
            gerekli_dusus = MIN_DUSUS_MAC_ONU

        for secenek in mac.get("i", []):
            taraf = secenek[0]
            girilen_para = secenek[1]
            ilk_oran = secenek[2]
            guncel_oran = secenek[3]

            if is_ms and taraf not in ["1", "2"]:
                continue
            if "Over/Under" in pazar and taraf != "Over":
                continue
            if pazar == "Both teams to Score?" and taraf != "Yes":
                continue

            anahtar = f"{iid}_{taraf}"
            yeni_tarama_paralar[anahtar] = girilen_para
            
            eski_para = onceki_tarama.get(anahtar, 0)
            yeni_giris = (girilen_para - eski_para) if eski_para > 0 else 0

            if not (MIN_ORAN <= guncel_oran <= MAX_ORAN):
                continue

            if ilk_oran <= 0 or guncel_oran >= ilk_oran:
                continue
            dusus_yuzdesi = ((ilk_oran - guncel_oran) / ilk_oran) * 100
            if dusus_yuzdesi < gerekli_dusus:
                continue

            yuzde = (girilen_para / toplam_para) * 100

            if girilen_para >= gerekli_para and yuzde >= gerekli_yuzde:
                if canli_mi == 1 and yeni_giris < gerekli_taze:
                    continue

                son_bildirilen = bildirilenler.get(anahtar, 0)
                if son_bildirilen == 0 or (girilen_para - son_bildirilen) >= EK_GIRIS_ESIGI:
                    bildirilenler[anahtar] = girilen_para
                    
                    durum_baslik = f"🔴 CANLI SİNYAL{tahmini_dk_etiketi}" if canli_mi == 1 else f"⏳ MAÇ ÖNÜ ({mac_saat_etiketi})"
                    turkce_tercih = secimi_turkcelestir(pazar, taraf, ev, dep)
                    yeni_giris_metni = f" (<b>+€{yeni_giris:,.0f} Taze Giriş</b>)" if yeni_giris > 0 else ""
                    
                    tg_mesaj = (
                        f"<b>{durum_baslik} · {pazar}</b>\n"
                        f"🏆 {ulke} - {lig}\n"
                        f"⚽ <b>{mac_adi}</b>\n"
                        f"━━━━━━━━━━━━━━━━━━\n"
                        f"🎯 <b>{turkce_tercih}</b>{yeni_giris_metni}\n"
                        f"💰 <b>€{girilen_para:,.0f}</b> / €{toplam_para:,.0f} (<b>%{yuzde:.0f}</b>)\n"
                        f"📉 Oran: {ilk_oran} ➔ <b>{guncel_oran}</b> (<b>-%{dusus_yuzdesi:.1f}</b>)"
                    )
                    telegram_gonder(tg_mesaj)

    if hafiza.get("son_nabiz_saati") != saat_etiketi:
        hafiza["son_nabiz_saati"] = saat_etiketi
        telegram_gonder(f"🟢 <b>Bulut Botu Aktif ({tr_simdi.strftime('%H:%M')}):</b> Tüm bahis türleri ({len(tekil_maclar)} benzersiz pazar) taranıyor.")

    hafiza["son_tarama_paralar"] = yeni_tarama_paralar
    hafiza["bildirilenler"] = bildirilenler
    hafiza_kaydet(hafiza)
