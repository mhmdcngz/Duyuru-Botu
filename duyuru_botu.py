import requests
from bs4 import BeautifulSoup
import os
import sys

# --- KENDİ BİLGİLERİNİ BURAYA GİR ---
TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
# ------------------------------------

# DENEME=1 ile çalıştırılırsa Telegram'a mesaj atmaz, hafıza dosyalarına yazmaz;
# yalnız neyi göndereceğini ekrana yazar.
DENEME = os.getenv("DENEME") == "1"

# Hafıza dosyasında en fazla kaç duyuru tutulacağı (sayfalarda 10-29 duyuru listeleniyor)
HAFIZA_SINIRI = 200

# Bir sitede tek seferde bundan fazla "yeni" duyuru çıkarsa büyük ihtimalle sitenin
# yapısı ya da link biçimi değişmiştir; Telegram'a toplu mesaj yağdırmamak için
# gönderilmez, hepsi görüldü sayılır ve çalışma başarısız gösterilir.
TOPLU_YENI_SINIRI = 15

# Yeni biçimdeki hafıza dosyalarının ilk satırı. Bu satır yoksa dosya eski biçimdedir
# (yalnız en son duyurunun başlığı).
HAFIZA_BASLIGI = "# duyuru-botu hafiza v2"

SITELER = [
    {
        "isim": "Yazılım Mühendisliği",
        "url": "https://yazilimtf.firat.edu.tr/announcements-all",
        "ana_link": "https://yazilimtf.firat.edu.tr",
        "kutu_class": "news-section-cards",
        "dosya_adi": "hafiza_yazilim.txt"
    },
    {
        "isim": "Teknoloji Fakültesi",
        "url": "https://teknolojif.firat.edu.tr/announcements-all",
        "ana_link": "https://teknolojif.firat.edu.tr",
        "kutu_class": "news-section-cards",
        "dosya_adi": "hafiza_teknoloji.txt"
    },
    {
        "isim": "Fırat Üniversitesi Ana Sayfa",
        "url": "https://www.firat.edu.tr/tr/page/announcement",
        "ana_link": "https://www.firat.edu.tr",
        "kutu_class": "blog-listing",
        "dosya_adi": "hafiza_firat.txt",
        "baslik_tag": ["h2", "h3"],
        "baslik_class": "title",
        "ozet_class": "item-excerpt"
    },
]

def telegram_mesaj_gonder(mesaj):
    """Mesajı gönderir; başarılıysa True döner."""
    api_url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    parametreler = {"chat_id": CHAT_ID, "text": mesaj}
    try:
        cevap = requests.post(api_url, data=parametreler, timeout=20)
    except requests.exceptions.RequestException as hata:
        print(f"Telegram'a bağlanılamadı: {hata.__class__.__name__}")
        return False
    if cevap.status_code != 200:
        print(f"Telegram mesajı gönderilemedi. Hata: {cevap.status_code}")
        return False
    return True

def tam_link(href, ana_link):
    """Link zaten http ile başlıyorsa olduğu gibi al, başlamıyorsa site adresiyle birleştir."""
    if not href:
        return ""
    if href.startswith("http"):
        return href
    return ana_link + href

def sayfadaki_duyurular(site, duyuru_kutusu):
    """Sayfadaki bütün duyuruları en yeniden eskiye liste olarak döner.

    Her duyuru: {"anahtar", "baslik", "ozet", "link"}. Anahtar duyuruyu tanımak için
    kullanılır: linki varsa link, yoksa başlık.
    """
    duyurular = []
    gorulen_anahtarlar = set()

    if "baslik_tag" in site:
        # Ana sayfa: her duyurunun başlığı ayrı bir <h2 class="title"> içinde (eskiden <h3> idi)
        for baslik_el in duyuru_kutusu.find_all(site["baslik_tag"], class_=site.get("baslik_class")):
            baslik_a = baslik_el.find("a")
            baslik = baslik_a.get_text(strip=True) if baslik_a else baslik_el.get_text(strip=True)
            if not baslik:
                continue
            link = tam_link(baslik_a.get("href") if baslik_a else None, site["ana_link"])

            # Özet, başlıkla aynı duyuru kartının içinde
            kart = baslik_el.parent
            ozet_div = kart.find("div", class_=site.get("ozet_class")) if kart else None
            ozet = ozet_div.get_text(strip=True) if ozet_div else ""

            duyurular.append({"baslik": baslik, "ozet": ozet, "link": link})
    else:
        # Fakülte sayfaları: her duyuru bir <a> bağlantısı; ilk satır başlık, ikincisi özet
        for a in duyuru_kutusu.find_all("a"):
            # Sayfa numaraları (1, 2, ... 99, Önceki, Sonraki) duyuru değil
            href = a.get("href")
            if not href or "/announcements-all" in href:
                continue
            satirlar = [satir.strip() for satir in a.text.splitlines() if satir.strip()]
            if not satirlar:
                continue
            duyurular.append({
                "baslik": satirlar[0],
                "ozet": satirlar[1] if len(satirlar) > 1 else "",
                "link": tam_link(href, site["ana_link"]),
            })

    # Anahtarı belirle ve aynı duyuru iki kez geçiyorsa birini at
    benzersiz = []
    for duyuru in duyurular:
        duyuru["anahtar"] = duyuru["link"] or duyuru["baslik"]
        if duyuru["anahtar"] in gorulen_anahtarlar:
            continue
        gorulen_anahtarlar.add(duyuru["anahtar"])
        benzersiz.append(duyuru)
    return benzersiz

def hafizayi_oku(dosya_adi):
    """(anahtar_listesi, eski_baslik) döner.

    Yeni biçimde eski_baslik None'dır. Eski biçimde (dosyada yalnız son duyurunun
    başlığı varsa) anahtar listesi None, eski_baslik o başlıktır. Dosya yoksa ikisi de None.
    """
    if not os.path.exists(dosya_adi):
        return None, None
    with open(dosya_adi, "r", encoding="utf-8") as dosya:
        icerik = dosya.read()
    satirlar = icerik.splitlines()
    if satirlar and satirlar[0] == HAFIZA_BASLIGI:
        return [satir for satir in satirlar[1:] if satir.strip()], None
    return None, icerik.strip()

def hafizaya_yaz(dosya_adi, anahtarlar):
    """Anahtarları en yeniden eskiye, en fazla HAFIZA_SINIRI tane olacak şekilde yazar."""
    if DENEME:
        return
    with open(dosya_adi, "w", encoding="utf-8") as dosya:
        dosya.write(HAFIZA_BASLIGI + "\n")
        for anahtar in anahtarlar[:HAFIZA_SINIRI]:
            dosya.write(anahtar + "\n")

def yeni_duyurulari_bul(isim, duyurular, dosya_adi):
    """Hafızaya göre yeni olan duyuruları en yeniden eskiye döner, ve hafızadaki listeyi."""
    anahtarlar, eski_baslik = hafizayi_oku(dosya_adi)

    if anahtarlar is not None:
        gorulenler = set(anahtarlar)
        return [d for d in duyurular if d["anahtar"] not in gorulenler], anahtarlar

    if eski_baslik:
        # Eski biçimden geçiş: kayıtlı başlığın üstünde kalanlar yeni
        for sira, duyuru in enumerate(duyurular):
            if duyuru["baslik"] == eski_baslik:
                print(f"[{isim}] Hafıza yeni biçime geçiriliyor.")
                return duyurular[:sira], []
        print(f"[{isim}] Eski hafızadaki başlık sayfada bulunamadı; mevcut duyurular gönderilmeden görüldü sayılıyor.")
        return [], []

    # Hiç hafıza yoksa (ilk kurulum) sayfadaki her şeyi göndermek yerine görüldü say
    print(f"[{isim}] Hafıza dosyası yok; mevcut duyurular gönderilmeden görüldü sayılıyor.")
    return [], []

def duyurulari_kontrol_et():
    """Tüm siteleri kontrol eder; sorun çıkan sitelerin isim listesini döner."""
    hatali_siteler = []
    for site in SITELER:
        isim = site["isim"]
        dosya_adi = site["dosya_adi"]

        print(f"[{isim}] Site kontrol ediliyor...")
        try:
            response = requests.get(site["url"], timeout=20)
        except requests.exceptions.RequestException as hata:
            print(f"[{isim}] Siteye bağlanılamadı, atlanıyor: {hata.__class__.__name__}")
            hatali_siteler.append(isim)
            continue

        if response.status_code != 200:
            print(f"[{isim}] Siteye ulaşılamadı. Hata: {response.status_code}")
            hatali_siteler.append(isim)
            continue

        soup = BeautifulSoup(response.content, "html.parser")
        duyuru_kutusu = soup.find("div", class_=site["kutu_class"])
        if not duyuru_kutusu:
            print(f"[{isim}] Duyuru kutusu bulunamadı.")
            hatali_siteler.append(isim)
            continue

        duyurular = sayfadaki_duyurular(site, duyuru_kutusu)
        if not duyurular:
            print(f"[{isim}] Sayfada duyuru bulunamadı, atlanıyor...")
            hatali_siteler.append(isim)
            continue

        yeniler, hafiza = yeni_duyurulari_bul(isim, duyurular, dosya_adi)
        sayfadaki_anahtarlar = [d["anahtar"] for d in duyurular]

        if len(yeniler) > TOPLU_YENI_SINIRI:
            print(f"[{isim}] {len(yeniler)} yeni duyuru çıktı; site yapısı değişmiş olabilir. "
                  f"Gönderilmeden görüldü sayılıyor, kontrol et.")
            hafizaya_yaz(dosya_adi, sayfadaki_anahtarlar + [a for a in hafiza if a not in set(sayfadaki_anahtarlar)])
            hatali_siteler.append(isim)
            continue

        if not yeniler:
            # Hafıza ilk kez oluşuyor ya da yeni biçime geçiyorsa yine de kaydet
            if not hafiza:
                hafizaya_yaz(dosya_adi, sayfadaki_anahtarlar)
            print(f"[{isim}] Yeni duyuru yok. Sistem beklemede.")
            continue

        print(f"[{isim}] {len(yeniler)} yeni duyuru bulundu! Telegram'a gönderiliyor...")

        # Eskiden yeniye gönder; gönderilemeyen duyuru hafızaya yazılmaz, sonraki çalışmada tekrar denenir
        gonderilemeyenler = set()
        for duyuru in reversed(yeniler):
            mesaj = (f"🚨 YENİ DUYURU - {isim} 🚨\n\n📌 Başlık: {duyuru['baslik']}"
                     f"\n\n📝 Özet: {duyuru['ozet']}\n\n🔗 Link: {duyuru['link']}")
            if DENEME:
                print(f"[{isim}] (deneme, gönderilmedi) {duyuru['baslik']} | {duyuru['link']}")
                continue
            if not telegram_mesaj_gonder(mesaj):
                # Sıra bozulmasın diye bu ve daha yeni duyurular sonraki çalışmaya kalır
                sira = yeniler.index(duyuru)
                gonderilemeyenler = {d["anahtar"] for d in yeniler[:sira + 1]}
                break

        # Yeni hafıza: sayfadaki duyurular (gönderilemeyenler hariç) + eski hafızadaki diğerleri
        yeni_hafiza = [a for a in sayfadaki_anahtarlar if a not in gonderilemeyenler]
        yeni_hafiza += [a for a in hafiza if a not in set(yeni_hafiza) and a not in gonderilemeyenler]
        hafizaya_yaz(dosya_adi, yeni_hafiza)

        if gonderilemeyenler:
            hatali_siteler.append(isim)
        else:
            print(f"[{isim}] İşlem tamamlandı.")

    return hatali_siteler

if __name__ == "__main__":
    if not DENEME and (not TOKEN or not CHAT_ID):
        print("TELEGRAM_TOKEN veya TELEGRAM_CHAT_ID tanımlı değil.")
        sys.exit(1)

    hatalar = duyurulari_kontrol_et()
    if hatalar:
        # Çalışma GitHub Actions'ta "failed" görünsün diye 0 dışı kodla çık
        print(f"Kontrol edilemeyen siteler ({len(hatalar)}/{len(SITELER)}): {', '.join(hatalar)}")
        sys.exit(1)
    print("Tüm siteler başarıyla kontrol edildi.")
