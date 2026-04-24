"""
LH_Laskuri - Kaukolämmön säästölaskuri
Yksinkertainen Flask-sovellus potentiaalisen rahallisen säästön arviointiin
taloyhtiöille. Käyttää 10 %:n säästöolettamaa (v1).
"""
import json
import uuid
from datetime import datetime
from pathlib import Path
from flask import Flask, render_template, request, jsonify, redirect, url_for

# --- Polut ----------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

CITIES_FILE = DATA_DIR / "kaupungit.json"
RESULTS_FILE = DATA_DIR / "laskelmat.json"

# --- Vakiot ---------------------------------------------------------------
SAASTO_OLETUS = 0.10  # 10 % säästöolettama (v1)

# Leanheat-hinnasto 1.1.2025, sitoutuminen 100+, ALV 0 %
# Yksiköiden lukumäärä n = (asunnot + yleistilat) / 2

# Kertamaksun komponentit (kerta-investointi)
LAMMONSAADIN_HINTA = 705.60          # 1 kpl per käyttöpaikka
LAMMONSAADIN_ASENNUS = 726.80        # 1 kpl per käyttöpaikka
ANTURI_HINTA = 42.80                 # per yksikkö (n)
ANTURI_ASENNUS = 12.75               # per yksikkö (n)
KAYTTOONOTTO_PER_YKSIKKO = 35.70     # per yksikkö (n)
KAYTTOONOTTO_MIN = 611.60            # käyttöpaikan minimi
KAYTTOONOTTO_MAX = 1175.00           # käyttöpaikan maksimi

# Vuosimaksu (toistuva, porrastettu)
VUOSIMAKSU_TASO1_HINTA = 14.30       # €/yksikkö/v, 1-40 yksikköä
VUOSIMAKSU_TASO2_HINTA = 9.20        # €/yksikkö/v, 41+ yksikköä (vain ylimenevät)
VUOSIMAKSU_TASO1_RAJA = 40           # yksikköä
VUOSIMAKSU_MIN = 305.80              # käyttöpaikan minimi vuosimaksu

# Sopimuskausi
SOPIMUSKAUSI_VUODET = 6

app = Flask(__name__)


# --- Apumetodit -----------------------------------------------------------
def lataa_kaupungit() -> dict:
    """Lataa kaupungit JSON-tiedostosta."""
    if not CITIES_FILE.exists():
        return {}
    with open(CITIES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def lataa_laskelmat() -> list:
    """Lataa tallennetut laskelmat."""
    if not RESULTS_FILE.exists():
        return []
    with open(RESULTS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def tallenna_laskelmat(laskelmat: list) -> None:
    """Tallenna laskelmat JSON-tiedostoon."""
    with open(RESULTS_FILE, "w", encoding="utf-8") as f:
        json.dump(laskelmat, f, ensure_ascii=False, indent=2)


def laske_palvelumaksut(asunnot: int, yleistilat: int) -> dict:
    """
    Laskee palvelun kerta- ja vuosimaksun Leanheat-hinnaston mukaan.
    Yksiköiden määrä n = (asunnot + yleistilat) / 2.

    KERTAMAKSU = lämmönsäädin + lämmönsäätimen asennus
                 + n × (anturi + anturin asennus)
                 + clamp(n × käyttöönotto/yks; min; max)

    VUOSIMAKSU = max(min(n,40)×14,30 + max(0,n-40)×9,20; 305,80)
    """
    tilat_yht = (asunnot or 0) + (yleistilat or 0)
    n = tilat_yht / 2  # antureiden / yksiköiden lukumäärä

    # Kertamaksun komponentit
    anturit = n * ANTURI_HINTA
    anturi_asennus = n * ANTURI_ASENNUS
    kayttoonotto_brutto = n * KAYTTOONOTTO_PER_YKSIKKO
    kayttoonotto = max(KAYTTOONOTTO_MIN, min(KAYTTOONOTTO_MAX, kayttoonotto_brutto))

    kertamaksu = (
        LAMMONSAADIN_HINTA
        + LAMMONSAADIN_ASENNUS
        + anturit
        + anturi_asennus
        + kayttoonotto
    )

    # Vuosimaksun porrastus
    taso1 = min(n, VUOSIMAKSU_TASO1_RAJA) * VUOSIMAKSU_TASO1_HINTA
    taso2 = max(0, n - VUOSIMAKSU_TASO1_RAJA) * VUOSIMAKSU_TASO2_HINTA
    vuosimaksu_brutto = taso1 + taso2
    vuosimaksu = max(VUOSIMAKSU_MIN, vuosimaksu_brutto)

    return {
        "tilat_yht": tilat_yht,
        "n_yksikoa": n,
        # Kertamaksu erittely
        "lammonsaadin_eur": round(LAMMONSAADIN_HINTA, 2),
        "lammonsaadin_asennus_eur": round(LAMMONSAADIN_ASENNUS, 2),
        "anturit_eur": round(anturit, 2),
        "antureiden_asennus_eur": round(anturi_asennus, 2),
        "kayttoonotto_brutto_eur": round(kayttoonotto_brutto, 2),
        "kayttoonotto_eur": round(kayttoonotto, 2),
        "kertamaksu_yht_eur": round(kertamaksu, 2),
        # Vuosimaksu erittely
        "vuosimaksu_taso1_eur": round(taso1, 2),
        "vuosimaksu_taso2_eur": round(taso2, 2),
        "vuosimaksu_brutto_eur": round(vuosimaksu_brutto, 2),
        "vuosimaksu_yht_eur": round(vuosimaksu, 2),
    }


def laske_saasto(
    kulutus_mwh: float,
    energia_hinta: float,
    asunnot: int = 0,
    yleistilat: int = 0,
    saasto_prosentti: float = SAASTO_OLETUS,
    sopimuskausi_v: int = SOPIMUSKAUSI_VUODET,
) -> dict:
    """
    Laskee potentiaalisen säästön, palvelumaksut ja sopimuskauden netto.
    - kulutus_mwh: kaukolämmön vuosikulutus (MWh)
    - energia_hinta: energiahinta (€/MWh, verollinen)
    - asunnot, yleistilat: käytetään palvelumaksujen laskentaan
    - saasto_prosentti: säästöprosentti (0.10 = 10 %)
    - sopimuskausi_v: sopimuksen pituus vuosina (oletus 6)
    """
    # Kaukolämmön kustannukset ja säästöt
    nykyinen_kustannus = kulutus_mwh * energia_hinta
    brutto_saasto_eur = nykyinen_kustannus * saasto_prosentti
    uusi_kustannus = nykyinen_kustannus - brutto_saasto_eur

    # Palvelumaksut
    pm = laske_palvelumaksut(asunnot, yleistilat)
    kertamaksu = pm["kertamaksu_yht_eur"]
    vuosimaksu = pm["vuosimaksu_yht_eur"]

    # 1. vuoden netto (yleensä miinus, koska kertamaksu + vuosimaksu)
    netto_saasto_1v = brutto_saasto_eur - kertamaksu - vuosimaksu

    # Sopimuskauden (6v) kumulatiivinen
    kaudet_saastot = brutto_saasto_eur * sopimuskausi_v
    kaudet_kustannukset = kertamaksu + (vuosimaksu * sopimuskausi_v)
    kaudet_netto = kaudet_saastot - kaudet_kustannukset

    # Vuosittainen netto (v2+): vuosisäästö - vuosimaksu
    netto_saasto_vuosittainen = brutto_saasto_eur - vuosimaksu

    # Takaisinmaksuaika kuukausina: kertamaksu jaetaan vuosittain toistuvalla netolla
    if netto_saasto_vuosittainen > 0:
        takaisinmaksu_kk = (kertamaksu / netto_saasto_vuosittainen) * 12
    else:
        takaisinmaksu_kk = 0

    return {
        # Kaukolämpö
        "nykyinen_kustannus_eur": round(nykyinen_kustannus, 2),
        "uusi_kustannus_eur": round(uusi_kustannus, 2),
        "brutto_saasto_eur": round(brutto_saasto_eur, 2),
        "saasto_prosentti": round(saasto_prosentti * 100, 1),
        # 1. vuoden netto ja jatkuva vuosinetto
        "netto_saasto_1v_eur": round(netto_saasto_1v, 2),
        "netto_saasto_vuosittainen_eur": round(netto_saasto_vuosittainen, 2),
        "takaisinmaksu_kk": round(takaisinmaksu_kk, 1),
        # Sopimuskausi
        "sopimuskausi_vuodet": sopimuskausi_v,
        "kaudet_saastot_eur": round(kaudet_saastot, 2),
        "kaudet_kustannukset_eur": round(kaudet_kustannukset, 2),
        "kaudet_netto_eur": round(kaudet_netto, 2),
        **pm,
    }


# --- Reitit ---------------------------------------------------------------
@app.route("/")
def index():
    """Päänäkymä - laskuri."""
    kaupungit = lataa_kaupungit()
    return render_template(
        "index.html",
        kaupungit=sorted(kaupungit.keys()),
        saasto_oletus_prosentti=int(SAASTO_OLETUS * 100),
    )


@app.route("/api/kaupunki/<kaupunki>")
def api_kaupunki(kaupunki):
    """Palauttaa kaupungin tiedot (hinta)."""
    kaupungit = lataa_kaupungit()
    if kaupunki not in kaupungit:
        return jsonify({"error": "Kaupunkia ei löytynyt"}), 404
    return jsonify({"kaupunki": kaupunki, **kaupungit[kaupunki]})


@app.route("/api/laske", methods=["POST"])
def api_laske():
    """Laske säästö ja kertamaksu syötetyillä arvoilla."""
    data = request.get_json()

    kaupunki = data.get("kaupunki", "").strip()
    kulutus = float(data.get("kulutus_mwh", 0))
    asunnot = int(data.get("asuntojen_maara", 0) or 0)
    yleistilat = int(data.get("yleistilojen_maara", 0) or 0)

    kaupungit = lataa_kaupungit()
    if kaupunki not in kaupungit:
        return jsonify({"error": "Valitse kaupunki"}), 400
    if kulutus <= 0:
        return jsonify({"error": "Kulutus on oltava suurempi kuin 0"}), 400

    # Käytä lomakkeelta annettua hintaa, jos sellainen on - muuten kaupungin oletus
    energia_hinta_input = data.get("energia_hinta_eur_per_mwh")
    if energia_hinta_input is not None and energia_hinta_input != "":
        try:
            energia_hinta = float(energia_hinta_input)
            if energia_hinta <= 0:
                return jsonify({"error": "Energian hinta on oltava > 0"}), 400
        except (TypeError, ValueError):
            return jsonify({"error": "Energian hinta on virheellinen"}), 400
    else:
        energia_hinta = float(kaupungit[kaupunki]["energia_hinta_eur_per_mwh"])

    tulos = laske_saasto(kulutus, energia_hinta, asunnot, yleistilat)
    tulos["energia_hinta_eur_per_mwh"] = energia_hinta
    return jsonify(tulos)


@app.route("/api/kaupunki/<kaupunki>/hinta", methods=["POST"])
def api_paivita_hinta(kaupunki):
    """Päivitä kaupungin energiahinta."""
    data = request.get_json()
    try:
        hinta = float(data.get("energia_hinta_eur_per_mwh"))
        if hinta <= 0:
            return jsonify({"error": "Hinta on oltava > 0"}), 400
    except (TypeError, ValueError):
        return jsonify({"error": "Anna numeerinen hinta"}), 400

    kaupungit = lataa_kaupungit()
    if kaupunki not in kaupungit:
        return jsonify({"error": "Tuntematon kaupunki"}), 404

    kaupungit[kaupunki]["energia_hinta_eur_per_mwh"] = hinta
    with open(CITIES_FILE, "w", encoding="utf-8") as f:
        json.dump(kaupungit, f, ensure_ascii=False, indent=2)
    return jsonify({"ok": True, "kaupunki": kaupunki, "energia_hinta_eur_per_mwh": hinta})


@app.route("/api/hinnat", methods=["GET"])
def api_hinnat():
    """Palauttaa kaikkien kaupunkien hinnat."""
    return jsonify(lataa_kaupungit())


@app.route("/api/hinnat", methods=["POST"])
def api_paivita_hinnat():
    """Päivitä useamman kaupungin hinnat kerralla."""
    data = request.get_json()
    paivitykset = data.get("hinnat", {})

    kaupungit = lataa_kaupungit()
    paivitetyt = 0
    for nimi, hinta in paivitykset.items():
        if nimi not in kaupungit:
            continue
        try:
            h = float(hinta)
            if h > 0:
                kaupungit[nimi]["energia_hinta_eur_per_mwh"] = round(h, 2)
                paivitetyt += 1
        except (TypeError, ValueError):
            continue

    with open(CITIES_FILE, "w", encoding="utf-8") as f:
        json.dump(kaupungit, f, ensure_ascii=False, indent=2)
    return jsonify({"ok": True, "paivitetyt": paivitetyt})


@app.route("/hinnat")
def hinnat_sivu():
    """Sivu kaupunkien energiahintojen hallintaan."""
    kaupungit = lataa_kaupungit()
    rivit = [(k, v.get("energia_hinta_eur_per_mwh", 0)) for k, v in kaupungit.items()]
    rivit.sort(key=lambda x: x[0])
    return render_template("hinnat.html", rivit=rivit)


@app.route("/kulurakenne")
def kulurakenne_sivu():
    """Sisäinen sivu palvelun hinnoittelun erittelyyn (Leanheat)."""
    # Esimerkkilaskelmat
    esimerkit = []
    for as_count, yt_count in [(30, 4), (130, 2)]:
        e = laske_palvelumaksut(as_count, yt_count)
        e_kausi = e["kertamaksu_yht_eur"] + e["vuosimaksu_yht_eur"] * SOPIMUSKAUSI_VUODET
        esimerkit.append({
            "asunnot": as_count,
            "yleistilat": yt_count,
            "tilat_yht": e["tilat_yht"],
            "n": e["n_yksikoa"],
            "data": e,
            "kausi_yht": round(e_kausi, 2),
        })
    return render_template(
        "kulurakenne.html",
        lammonsaadin=LAMMONSAADIN_HINTA,
        lammonsaadin_asennus=LAMMONSAADIN_ASENNUS,
        anturi=ANTURI_HINTA,
        anturi_asennus=ANTURI_ASENNUS,
        kayttoonotto_per_yks=KAYTTOONOTTO_PER_YKSIKKO,
        kayttoonotto_min=KAYTTOONOTTO_MIN,
        kayttoonotto_max=KAYTTOONOTTO_MAX,
        vuosimaksu_taso1=VUOSIMAKSU_TASO1_HINTA,
        vuosimaksu_taso2=VUOSIMAKSU_TASO2_HINTA,
        vuosimaksu_taso1_raja=VUOSIMAKSU_TASO1_RAJA,
        vuosimaksu_min=VUOSIMAKSU_MIN,
        sopimuskausi_vuodet=SOPIMUSKAUSI_VUODET,
        saasto_oletus_prosentti=int(SAASTO_OLETUS * 100),
        esimerkit=esimerkit,
    )


@app.route("/api/tallenna", methods=["POST"])
def api_tallenna():
    """Tallenna asiakkaan laskelma."""
    data = request.get_json()

    # Validoi pakolliset kentät
    pakolliset = ["as_oy_nimi", "kaupunki", "asuntojen_maara", "kulutus_mwh"]
    puuttuvat = [k for k in pakolliset if not data.get(k)]
    if puuttuvat:
        return jsonify({"error": f"Puuttuvat kentät: {', '.join(puuttuvat)}"}), 400

    kaupungit = lataa_kaupungit()
    kaupunki = data["kaupunki"]
    if kaupunki not in kaupungit:
        return jsonify({"error": "Tuntematon kaupunki"}), 400

    # Käytä lomakkeelta annettua hintaa, jos sellainen on - muuten kaupungin oletus
    hinta_input = data.get("energia_hinta_eur_per_mwh")
    if hinta_input is not None and str(hinta_input).strip() != "":
        try:
            energia_hinta = float(hinta_input)
            if energia_hinta <= 0:
                return jsonify({"error": "Energian hinta on oltava > 0"}), 400
        except (TypeError, ValueError):
            return jsonify({"error": "Energian hinta on virheellinen"}), 400
    else:
        energia_hinta = float(kaupungit[kaupunki]["energia_hinta_eur_per_mwh"])
    kulutus = float(data["kulutus_mwh"])
    asunnot = int(data["asuntojen_maara"])
    yleistilat = int(data.get("yleistilojen_maara", 0) or 0)
    tulos = laske_saasto(kulutus, energia_hinta, asunnot, yleistilat)

    laskelma = {
        "id": str(uuid.uuid4())[:8],
        "aikaleima": datetime.now().isoformat(timespec="seconds"),
        "as_oy_nimi": data["as_oy_nimi"],
        "yhteyshenkilo": data.get("yhteyshenkilo", ""),
        "email": data.get("email", ""),
        "puhelin": data.get("puhelin", ""),
        "kaupunki": kaupunki,
        "asuntojen_maara": asunnot,
        "yleistilojen_maara": yleistilat,
        "kulutus_mwh": kulutus,
        "energia_hinta_eur_per_mwh": energia_hinta,
        "saasto_prosentti": tulos["saasto_prosentti"],
        "nykyinen_kustannus_eur": tulos["nykyinen_kustannus_eur"],
        "uusi_kustannus_eur": tulos["uusi_kustannus_eur"],
        "brutto_saasto_eur": tulos["brutto_saasto_eur"],
        # kertamaksu erittely
        "n_yksikoa": tulos["n_yksikoa"],
        "lammonsaadin_eur": tulos["lammonsaadin_eur"],
        "lammonsaadin_asennus_eur": tulos["lammonsaadin_asennus_eur"],
        "anturit_eur": tulos["anturit_eur"],
        "antureiden_asennus_eur": tulos["antureiden_asennus_eur"],
        "kayttoonotto_eur": tulos["kayttoonotto_eur"],
        "kertamaksu_yht_eur": tulos["kertamaksu_yht_eur"],
        # vuosimaksu erittely
        "vuosimaksu_taso1_eur": tulos["vuosimaksu_taso1_eur"],
        "vuosimaksu_taso2_eur": tulos["vuosimaksu_taso2_eur"],
        "vuosimaksu_yht_eur": tulos["vuosimaksu_yht_eur"],
        # 1. vuoden ja toistuva vuosinetto
        "netto_saasto_1v_eur": tulos["netto_saasto_1v_eur"],
        "netto_saasto_vuosittainen_eur": tulos["netto_saasto_vuosittainen_eur"],
        "takaisinmaksu_kk": tulos["takaisinmaksu_kk"],
        # sopimuskausi
        "sopimuskausi_vuodet": tulos["sopimuskausi_vuodet"],
        "kaudet_saastot_eur": tulos["kaudet_saastot_eur"],
        "kaudet_kustannukset_eur": tulos["kaudet_kustannukset_eur"],
        "kaudet_netto_eur": tulos["kaudet_netto_eur"],
        "muistiinpanot": data.get("muistiinpanot", ""),
    }

    laskelmat = lataa_laskelmat()
    laskelmat.append(laskelma)
    tallenna_laskelmat(laskelmat)

    return jsonify({"ok": True, "laskelma": laskelma})


@app.route("/laskelmat")
def laskelmat_sivu():
    """Näytä tallennetut laskelmat."""
    laskelmat = lataa_laskelmat()
    # uusin ensin
    laskelmat = sorted(laskelmat, key=lambda x: x.get("aikaleima", ""), reverse=True)
    return render_template("laskelmat.html", laskelmat=laskelmat)


@app.route("/laskelmat/<lid>/poista", methods=["POST"])
def poista_laskelma(lid):
    laskelmat = lataa_laskelmat()
    laskelmat = [l for l in laskelmat if l.get("id") != lid]
    tallenna_laskelmat(laskelmat)
    return redirect(url_for("laskelmat_sivu"))


# --- Kehitysajo -----------------------------------------------------------
if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
