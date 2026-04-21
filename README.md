# LH-Laskuri — Kaukolämmön säästölaskuri

Yksinkertainen Flask-pohjainen selainsovellus, joka arvioi taloyhtiön potentiaalisen
rahallisen säästön kaukolämpökustannuksista. Versio 1 käyttää **10 %:n säästöolettamaa**.

## Ominaisuudet

- Kaupungin valinta (63 suomalaista kaupunkia, tiedot `data/kaupungit.json`)
- Asiakastietojen (As Oy, yhteyshenkilö, puhelin, sähköposti) syöttö ja tallennus
- Taloyhtiön tiedot: asuntojen ja yleistilojen määrä, vuosikulutus (MWh)
- Laskelma: nykyinen vuosikustannus, uusi kustannus ja säästö
- Tallennetut laskelmat katseltavissa omassa näkymässä

## Asennus

```bash
cd LH_Laskuri
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
```

## Käynnistys

```bash
python app.py
```

Sovellus käynnistyy osoitteessa <http://127.0.0.1:5000>.

## Tiedostorakenne

```
LH_Laskuri/
├── app.py                   # Flask-sovellus
├── requirements.txt
├── README.md
├── Hinnat.xlsx              # Alkuperäinen hintataulukko
├── data/
│   ├── kaupungit.json       # Kaupungit ja energia€/MWh
│   └── laskelmat.json       # Tallennetut laskelmat (luodaan automaattisesti)
├── templates/
│   ├── base.html
│   ├── index.html           # Laskurinäkymä
│   └── laskelmat.html       # Tallennetut laskelmat
└── static/
    └── style.css
```

## Kaupunkien hintojen muokkaus

Hinnat tallennetaan `data/kaupungit.json`-tiedostoon. Muokkaa halutessasi
arvoa `energia_hinta_eur_per_mwh` per kaupunki. Oletuksena käytössä 85 €/MWh
(verollinen) paikkaan pidettävänä arviona.

```json
{
  "Helsinki": {
    "energia_hinta_eur_per_mwh": 85.0,
    "alv_sisaltyy": true
  }
}
```

## Säästöolettaman muokkaus

Muuta `app.py`-tiedostosta vakio `SAASTO_OLETUS = 0.10` (10 %).

## Tulevat versiot

- Tarkat kaukolämmön energiahinnat kaupungeittain
- Tehomaksujen (tiered) huomiointi `Hinnat.xlsx`-taulukosta
- PDF-tarjous / raportti laskelmasta
- Tiedostojen vienti CSV/Excel
