"""Évalue les lancements d'essai par rapport à une vérité terrain notée à la main (docs/VALIDATION.md).

    python outils/evaluer.py exemples/verite_terrain_exemple.csv

Vérité terrain : CSV (séparateur ;) avec une ligne par objet passé :
    lancement;objet;nom;substance;dosage;lot;peremption
    2026-12-15_140209;1;Actisoufre;;4 mg/50 mg par 10 ml;PA170;11/2026

Pour chaque champ, un résultat est :
  - exact   : valeur lue = valeur notée ;
  - vide    : champ laissé vide (« à vérifier »), conforme à E6 ;
  - faux    : valeur lue différente. Un faux sur un objet au statut « lu » est une erreur
              silencieuse : c'est ce que E6 interdit.

Mesures : E3 (lot), E4 (péremption), E5 (médicament + dosage), E6, E8 (contrôle croisé),
E9 (délai d'affichage), E10 (coupures du flux), part d'objets « à vérifier ».
"""
import csv
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from rapidfuzz import fuzz  # noqa: E402
from traitement.bdpm import nom_court  # noqa: E402
from traitement.extraction import normaliser_date  # noqa: E402
from traitement.normalisation import memes_dosages, normaliser  # noqa: E402

OBJECTIFS = {"lot": 0.95, "peremption": 0.95, "medicament": 0.98}   # E3, E4, E5 [à confirmer]


def juger(champ: str, lu: str, attendu: str) -> str:
    if not lu:
        return "vide"
    if champ == "lot":
        return "exact" if normaliser(lu).replace(" ", "") == normaliser(attendu).replace(" ", "") else "faux"
    if champ == "peremption":
        return "exact" if lu == (normaliser_date(attendu) or attendu) else "faux"
    raise ValueError(champ)


def juger_medicament(objet: dict, verite: dict) -> str:
    """E5 : bonne molécule (ou bon nom si la molécule n'est pas notée) et bon dosage."""
    if not objet.get("nom") and not objet.get("substance"):
        return "vide"
    if verite.get("substance"):
        meme = fuzz.token_set_ratio(normaliser(objet.get("substance", "")), normaliser(verite["substance"])) >= 90
    else:
        meme = fuzz.token_set_ratio(nom_court(objet.get("nom", "")), normaliser(verite["nom"])) >= 90
    if not meme:
        return "faux"
    dosage = memes_dosages(objet.get("dosage", ""), verite.get("dosage", ""))
    return "exact" if dosage is not False else "faux"


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        verites = list(csv.DictReader(f, delimiter=";"))

    resultats = {c: Counter() for c in ("lot", "peremption", "medicament")}
    silencieuses, a_verifier, delais, lancements = [], 0, [], {}
    for v in verites:
        fichier = config.DOSSIER_RESULTATS / v["lancement"] / "lancement.json"
        if v["lancement"] not in lancements:
            lancements[v["lancement"]] = json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else None
        lancement = lancements[v["lancement"]]
        objet = next((o for o in (lancement or {}).get("objets", []) if o["objet"] == int(v["objet"])), None)
        if objet is None:
            print(f"! objet {v['objet']} du lancement {v['lancement']} introuvable")
            for c in resultats:
                resultats[c]["absent"] += 1
            continue
        verdicts = {"lot": juger("lot", objet.get("lot", ""), v["lot"]),
                    "peremption": juger("peremption", objet.get("peremption", ""), v["peremption"]),
                    "medicament": juger_medicament(objet, v)}
        for champ, verdict in verdicts.items():
            resultats[champ][verdict] += 1
            if verdict == "faux" and objet.get("statut") == "lu":
                silencieuses.append(f"{v['lancement']} objet {v['objet']} : {champ}")
        a_verifier += objet.get("statut") != "lu"
        if "delai_s" in objet:
            delais.append(objet["delai_s"])

    total = len(verites)
    print(f"\n=== Évaluation sur {total} objet(s), {len(lancements)} lancement(s) ===\n")
    for champ, ref in (("lot", "E3"), ("peremption", "E4"), ("medicament", "E5")):
        c = resultats[champ]
        taux = c["exact"] / total if total else 0
        print(f"{ref} {champ:<11} exact {c['exact']:>3} · vide {c['vide']:>3} · faux {c['faux']:>3}"
              f" · absent {c['absent']:>3}  ->  {taux:.0%} (objectif {OBJECTIFS[champ]:.0%})"
              f"{'' if taux >= OBJECTIFS[champ] else '  ✗'}")
    print(f"\nE6 erreurs silencieuses (valeur fausse au statut « lu ») : {len(silencieuses)}"
          f"{'  ✗' if silencieuses else '  ✓'}")
    for s in silencieuses:
        print(f"   - {s}")
    print(f"Objets « à vérifier » : {a_verifier} / {total} ({a_verifier / total:.0%})" if total else "")

    if delais:
        dans_cible = sum(d <= config.DELAI_CIBLE_S for d in delais) / len(delais)
        print(f"E9 délai d'affichage : moyen {statistics.mean(delais):.1f} s · max {max(delais):.1f} s · "
              f"{dans_cible:.0%} sous {config.DELAI_CIBLE_S} s")
    coupures = sum((l or {}).get("flux", {}).get("coupures", 0) for l in lancements.values())
    print(f"E10 coupures du flux : {coupures}{'  ✗' if coupures else '  ✓'}")
    ecarts = [i for i, l in lancements.items() if l and l.get("controle_croise", {}).get("objets_arduino")
              and l["controle_croise"]["objets_arduino"] != l["controle_croise"]["objets_camera"]]
    print(f"E8 contrôle croisé caméra / Arduino : {len(ecarts)} lancement(s) en écart{'  ✗' if ecarts else '  ✓'}")
    decalages = [l["decalage_s"] for l in lancements.values() if l and l.get("decalage_s") is not None]
    if decalages:
        print(f"Décalage du flux mesuré : {min(decalages)} à {max(decalages)} s")


if __name__ == "__main__":
    main()
