"""Mise a jour automatique des jours de chasse ONF (lance chaque jour par GitHub Actions).

Lit le calendrier de chaque foret domaniale sur onf.fr, met a jour les dates de
chasse de chasse/data.json et ajoute le perimetre des nouveaux lots s'il y en a.
Ecrit chasse/verif.json avec la date et le resultat de la verification.
Sans dependance externe : uniquement la bibliotheque standard de Python.
"""
import datetime
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
ONF = "https://www.onf.fr"
FORETS = {
    "Amblonville": "f12425w::jours-chasses-en-foret-domaniale-damblonville",
    "Les Éparges": "f12609y::jours-chasses-en-foret-domaniale-des-eparges",
    "Sommedieue": "f24690p::jours-chasses-en-foret-domaniale-de-sommedieue",
    "Verdun": "f12346v::jours-chasses-en-foret-domaniale-de-verdun",
    "Ranzières": "f11659k::jours-chasses-en-foret-domaniale-de-ranzieres",
    "La Montagne": "f11754b::jours-chasses-en-foret-domaniale-de-la-montagne",
    "Haudronville": "f11850t::jours-chasses-en-foret-domaniale-de-haudronville",
    "Souilly": "f12301c::jours-chasses-en-foret-domaniale-de-souilly",
    "Pontoux": "f12616f::jours-chasses-en-foret-domaniale-du-pontoux",
    "Marcaulieu": "f11546b::jours-chasses-en-foret-domaniale-de-marcaulieu",
    "La Pitancerie": "f11800v::jours-chasses-en-foret-domaniale-de-la-pitancerie",
    "Meuse-Benoite-Vaux": "f11884b::jours-chasses-en-foret-domaniale-de-meuse-benoite-vaux",
    "Spincourt": "f48826x::jours-chasses-en-foret-domaniale-de-spincourt",
    "Morthomme": "f11873q::jours-chasses-en-foret-domaniale-du-morthomme",
    "Gobessart": "f11624b::jours-chasses-en-foret-domaniale-de-gobessart",
    "Gaumont": "f11681g::jours-chasses-en-foret-domaniale-de-gaumont",
    "Mortmare": "f10666f::jours-chasses-en-foret-domaniale-de-mortmare",
    "Liouville": "f11526h::jours-chasses-en-foret-domaniale-de-liouville",
    "Hauts-de-Mad": "f10943w::jours-chasses-en-foret-domaniale-des-hauts-de-mad",
    "Apremont": "f11663o::jours-chasses-en-foret-domaniale-dapremont",
    "Haute-Charrière": "f11667s::jours-chasses-en-foret-domaniale-de-haute-charriere",
    "Les Koeurs": "f11540v::jours-chasses-en-foret-domaniale-de-les-koeurs",
    "Camp des Romains": "f49539i::jours-chasses-en-foret-domaniale-du-camp-des-romains",
}
NOMS = {"AMBLONVI": "Amblonville", "DEPARGES": "Les Éparges", "MORTHOMM": "Morthomme",
        "DSOMMEDI": "Sommedieue", "DSPINCOU": "Spincourt", "VERDUND": "Verdun",
        "LAPITANC": "La Pitancerie", "DRANZIER": "Ranzières", "MEUSEBEN": "Meuse-Benoite-Vaux",
        "LAMONTAG": "La Montagne", "PONTOUX": "Pontoux", "DSOUILLY": "Souilly", "HAUDRONV": "Haudronville",
        "APREMODO": "Apremont", "GAUMONT": "Gaumont", "HTECHARR": "Haute-Charrière", "LIOUVILL": "Liouville",
        "HAUTS": "Hauts-de-Mad", "MORTMARE": "Mortmare", "GOBESSAR": "Gobessart", "LESKOEUR": "Les Koeurs"}
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36",
      "Accept-Language": "fr-FR,fr;q=0.9"}


def lire(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


def evenements(slug):
    page = lire(f"{ONF}/chasse/les-calendriers-de-chasse-en-foret-domaniale/++cc++{slug}.html")
    m = re.search(r'data-ams-events="([^"]*)"', page) or re.search(r"data-ams-events='([^']*)'", page)
    if not m:
        if "en cours de préparation" in page:
            return []  # calendrier pas encore publie par l'ONF
        raise RuntimeError("calendrier introuvable dans la page")
    return json.loads(html.unescape(m.group(1)))


def perimetre(contrat):
    """Perimetre d'un contrat de chasse, en Web Mercator, simplifie a 5 m."""
    env = json.dumps({"xmin": 4.6, "ymin": 48.5, "xmax": 6.0, "ymax": 49.7, "spatialReference": {"wkid": 4326}})
    q = urllib.parse.urlencode({
        "returnGeometry": "true", "where": f"id_nat_contrat in ('{contrat}')", "outSR": "3857", "outFields": "*",
        "inSR": "4326", "geometry": env, "geometryType": "esriGeometryEnvelope",
        "spatialRel": "esriSpatialRelIntersects", "geometryPrecision": "0", "maxAllowableOffset": "5",
        "resultType": "tile", "f": "geojson"})
    j = json.loads(lire(f"{ONF}/arcgis/rest/services/artemis_cal/artemis_ref_chasse/MapServer/1/query?{q}"))
    if not j.get("features"):
        return None
    f = j["features"][0]
    g = f["geometry"]
    polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    return f["properties"], [r for p in polys for r in p]


def main():
    data_path = os.path.join(ICI, "data.json")
    D = json.load(open(data_path, encoding="utf-8"))
    P0 = D["proj"]

    def P(x, y):
        return ((x - P0["mx0"]) / P0["s"], (P0["my1"] - y) / P0["s"])

    dates = {}
    foret_de = {}
    erreurs = []
    for foret, slug in FORETS.items():
        try:
            for e in evenements(slug):
                dates.setdefault(e["id_contrat"], set()).add(e["date"][:10])
                foret_de.setdefault(e["id_contrat"], foret)
        except Exception as exc:  # une foret en echec n'empeche pas les autres
            erreurs.append(f"{foret} : {exc}")
    if len(erreurs) == len(FORETS):
        print("Echec complet :", erreurs)
        sys.exit(1)

    lots = {l["c"]: l for l in D["lots"]}
    rates = {f for f in FORETS if any(e.startswith(f) for e in erreurs)}
    change = False
    for l in D["lots"]:
        if l["f"] in rates:
            continue  # on garde les anciennes dates de cette foret
        nv = sorted(dates.get(l["c"], []))
        if nv != l["d"]:
            l["d"] = nv
            change = True
    for c in sorted(set(dates) - set(lots)):
        try:
            res = perimetre(c)
        except Exception as exc:
            erreurs.append(f"nouveau lot {c} : {exc}")
            continue
        if not res:
            erreurs.append(f"nouveau lot {c} : perimetre introuvable")
            continue
        props, rings = res
        code = props.get("code", "")
        parts = code.split("_")
        foret = NOMS.get(parts[1] if len(parts) > 2 else "", foret_de.get(c, "Autre"))
        num = parts[2] if len(parts) > 2 else code
        pts = [P(x, y) for r in rings for x, y in r]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        D["lots"].append({
            "c": c, "f": foret, "n": "lot unique" if num in ("0", "00") else "lot " + num.zfill(2),
            "ha": round(props.get("st_area(shape)", 0) / 1e4 * 0.43),
            "p": "".join("M" + " ".join("%.1f,%.1f" % P(x, y) for x, y in r[:-1]) + "Z" for r in rings),
            "x": round((min(xs) + max(xs)) / 2, 1), "y": round((min(ys) + max(ys)) / 2, 1),
            "bb": [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)],
            "d": sorted(dates[c])})
        change = True

    auj = datetime.date.today()
    mois = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
            "septembre", "octobre", "novembre", "décembre"]
    jour = f"{auj.day} {mois[auj.month - 1]} {auj.year}"
    if change:
        D["maj"] = jour
        json.dump(D, open(data_path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    json.dump({"verif": jour, "iso": auj.isoformat(), "change": change, "erreurs": erreurs},
              open(os.path.join(ICI, "verif.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("Modifie :", change, "| Erreurs :", erreurs)


if __name__ == "__main__":
    main()
