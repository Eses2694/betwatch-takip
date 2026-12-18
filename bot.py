import urllib.request
import urllib.parse
import json
import ssl
import os
from datetime import datetime, timezone, timedelta

ssl_ayari = ssl._create_unverified_context()

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = "955499131"

# --- YÜKSEK İSABET ODAKLI GÜNCELLENMİŞ KRİTERLER ---
MIN_PARA_MS = 25000          # Maç Sonucu (MS 1 / MS 2) için minimum hacim (€)
MIN_PARA_GOL = 1500          # Alt/Üst ve KG Var için 1.500 € (İlk 15'teki fırsatları kaçırmamak için)
MIN_YUZDE = 78.0             # Tek tarafa yığılma en az %78 olmalı
MIN_ORAN = 1.40              # 1.40 altı düşük oranları ele
MAX_ORAN = 4.00              # 4.00 üstü sürpriz oranları ele
MIN_ORAN_DUSUS_YUZDESI = 3.0 # Oran açılışa göre en az %3 düşmüş olmalı (Sabit oran tuzaklarını eler)

# Canlı Maç Kalkanları
CANLI_MAX_GECEN_DAKIKA = 85  # Başlangıçtan 85 dk geçtiyse (yaklaşık 70. dk sonrası) bildirim ATMA!
CANLI_TAZE_PARA_MS = 5000    # Canlı MS için son 5 dk'da en az +5.000 € taze giriş şart
CANLI_TAZE_PARA_GOL = 1000   # Canlı Gol pazarı için son 5 dk'da en az +1.000 € taze giriş şart
EK_GIRIS_ESIGI = 4000        # Bildirilen maça sonradan +4.000 € daha girerse tekrar uyar

YASAKLI_KELIMELER = ["friendly", "hazırlık"]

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
    tum_ham_veri.extend(veri_getir(url_olustur("canli")))
    tum_ham_veri.extend(veri_getir(url_olustur("mac_onu")))
    
    tekil_maclar = {mac["iid"]: mac for mac in tum_ham_veri}.values()
    print(f"Taranan toplam tekil pazar: {len(tekil_maclar)}")
    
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

        # Güvenilir ana pazarlar
        if pazar not in ["Match Odds", "Over/Under 0.5 Goals", "Over/Under 1.5 Goals", "Over/Under 2.5 Goals", "Over/Under 3.5 Goals", "Both teams to Score?"]:
            continue

        mac_saat_etiketi = "CANLI"
        tahmini_dk_etiketi = ""
        if baslangic_utc:
            try:
                dt_utc = datetime.fromisoformat(baslangic_utc.replace("Z", "+00:00"))
                dt_tr = dt_utc.astimezone(tr_tz)
                mac_tarihi = dt_tr.date()
                
                if canli_mi == 1:
                    # Başlangıçtan itibaren geçen süreyi hesapla (Devre arası 15 dk dahil)
                    gecen_sure = (tr_simdi - dt_tr).total_seconds() / 60
                    if gecen_sure > CANLI_MAX_GECEN_DAKIKA:
                        continue  # Maç 70. dakikayı geçtiyse (son dakika 90. dk tuzaklarını) atla!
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
        gerekli_para = MIN_PARA_MS if is_ms else MIN_PARA_GOL
        gerekli_canli_taze = CANLI_TAZE_PARA_MS if is_ms else CANLI_TAZE_PARA_GOL

        for secenek in mac.get("i", []):
            taraf = secenek[0]
            girilen_para = secenek[1]
            ilk_oran = secenek[2]
            guncel_oran = secenek[3]

            if is_ms and taraf == "X":
                continue

            anahtar = f"{iid}_{taraf}"
            yeni_tarama_paralar[anahtar] = girilen_para
            
            eski_para = onceki_tarama.get(anahtar, 0)
            yeni_giris = (girilen_para - eski_para) if eski_para > 0 else 0

            if not (MIN_ORAN <= guncel_oran <= MAX_ORAN):
                continue

            # Oran açılışa göre en az %3 düşmüş olmalı
            if ilk_oran <= 0 or guncel_oran >= ilk_oran:
                continue
            dusus_yuzdesi = ((ilk_oran - guncel_oran) / ilk_oran) * 100
            if dusus_yuzdesi < MIN_ORAN_DUSUS_YUZDESI:
                continue

            yuzde = (girilen_para / toplam_para) * 100

            if girilen_para >= gerekli_para and yuzde >= MIN_YUZDE:
                if canli_mi == 1 and yeni_giris < gerekli_canli_taze:
                    continue

                son_bildirilen = bildirilenler.get(anahtar, 0)
                if son_bildirilen == 0 or (girilen_para - son_bildirilen) >= EK_GIRIS_ESIGI:
                    bildirilenler[anahtar] = girilen_para
                    
                    durum_baslik = f"🔴 CANLI{tahmini_dk_etiketi}" if canli_mi == 1 else f"⏳ MAÇ ÖNÜ ({mac_saat_etiketi})"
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
        telegram_gonder(f"🟢 <b>Bulut Botu Aktif ({tr_simdi.strftime('%H:%M')}):</b> 70. dk kalkanı ve 1.500€ Alt/Üst filtresi devrede.")

    hafiza["son_tarama_paralar"] = yeni_tarama_paralar
    hafiza["bildirilenler"] = bildirilenler
    hafiza_kaydet(hafiza)
