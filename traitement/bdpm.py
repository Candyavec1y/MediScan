"""Étape 6 : identification du médicament dans la Base de Données Publique des Médicaments.

Fichiers utilisés (séparés par des tabulations, sans en-tête) :
  CIS_bdpm.txt        : CIS, dénomination, forme, voies, ...
  CIS_CIP_bdpm.txt    : CIS, CIP7, libellé de présentation, ..., CIP13 (colonne 7)
  CIS_COMPO_bdpm.txt  : CIS, élément, code substance, substance, dosage, référence,
                        nature (SA = substance active, FT = fraction thérapeutique), n° de liaison
Selon les fichiers, l'encodage est UTF-8 ou Windows-1252 : on essaie les deux.
"""
import logging
import re
from collections import defaultdict
from pathlib import Path

from .normalisation import MOTIF_DOSAGE, dosage_canonique, normaliser

log = logging.getLogger(__name__)

FICHIERS = ("CIS_bdpm.txt", "CIS_CIP_bdpm.txt", "CIS_COMPO_bdpm.txt")


def _lire_tsv(chemin: Path) -> list[list[str]]:
    brut = chemin.read_bytes()
    try:
        texte = brut.decode("utf-8")
    except UnicodeDecodeError:
        texte = brut.decode("cp1252", errors="replace")
    return [ligne.split("\t") for ligne in texte.splitlines() if ligne.strip()]


def nom_court(denomination: str) -> str:
    """« DOLIPRANE 1000 mg, comprimé » -> « DOLIPRANE »."""
    nom = normaliser(denomination).split(",")[0]
    nom = re.split(r"\s\d", nom)[0]
    return nom.strip()


class BDPM:
    def __init__(self, dossier: Path):
        self.dossier = Path(dossier)
        self.denominations: dict[str, str] = {}          # CIS -> dénomination
        self.formes: dict[str, str] = {}                 # CIS -> forme pharmaceutique
        self.cip13_vers_cis: dict[str, str] = {}
        self.compositions: dict[str, list[dict]] = {}    # CIS -> [{substance, dosage}]
        self.par_nom_court: dict[str, list[str]] = defaultdict(list)
        self.chargee = False
        self._vocabulaire = None
        self._substances = None
        self._charger()

    @classmethod
    def depuis_config(cls):
        import config

        for dossier in (config.DOSSIER_BDPM, config.DOSSIER_BDPM_DEMO):
            if all((dossier / f).exists() for f in FICHIERS):
                if dossier == config.DOSSIER_BDPM_DEMO:
                    log.warning("BDPM complète absente : utilisation de la mini-BDPM de démonstration.")
                return cls(dossier)
        log.warning("Aucune BDPM trouvée : lancer outils/telecharger_bdpm.py")
        return cls(config.DOSSIER_BDPM)

    def _charger(self):
        if not all((self.dossier / f).exists() for f in FICHIERS):
            return
        for colonnes in _lire_tsv(self.dossier / "CIS_bdpm.txt"):
            if len(colonnes) >= 2:
                cis, denomination = colonnes[0].strip(), colonnes[1].strip()
                self.denominations[cis] = denomination
                self.formes[cis] = colonnes[2].strip() if len(colonnes) > 2 else ""
                self.par_nom_court[nom_court(denomination)].append(cis)

        for colonnes in _lire_tsv(self.dossier / "CIS_CIP_bdpm.txt"):
            if len(colonnes) >= 7:
                self.cip13_vers_cis[colonnes[6].strip()] = colonnes[0].strip()

        # Pour chaque liaison SA/FT, on préfère le nom de la fraction thérapeutique
        # (« METFORMINE » plutôt que « CHLORHYDRATE DE METFORMINE »).
        liaisons = defaultdict(dict)
        for colonnes in _lire_tsv(self.dossier / "CIS_COMPO_bdpm.txt"):
            if len(colonnes) >= 8:
                cis, nature, liaison = colonnes[0].strip(), colonnes[6].strip(), colonnes[7].strip()
                liaisons[(cis, liaison)][nature] = {
                    "substance": colonnes[3].strip(),
                    "dosage": colonnes[4].strip(),
                }
        for (cis, _), natures in liaisons.items():
            self.compositions.setdefault(cis, []).append(natures.get("FT") or natures.get("SA"))

        self.chargee = bool(self.denominations)
        log.info("BDPM chargée : %d spécialités, %d présentations", len(self.denominations), len(self.cip13_vers_cis))

    def _indexer(self):
        """Vocabulaire des mots (2 caractères et plus) des noms courts, pour la recherche approchée.
        Les mots courts comptent : « PARACETAMOL EG » ne doit pas valoir « PARACETAMOL » si « EG » n'est pas lu."""
        mots_des_noms = {nom: re.findall(r"[A-Z0-9]{2,}", nom) for nom in self.par_nom_court if len(nom) >= 4}
        self._vocabulaire = sorted({m for mots in mots_des_noms.values() for m in mots})
        position = {m: i for i, m in enumerate(self._vocabulaire)}
        self._mots_des_noms = {nom: [position[m] for m in mots] for nom, mots in mots_des_noms.items() if mots}

    # ------------------------------------------------------------------
    def fiche(self, cis: str, cip13: str = "") -> dict:
        compo = self.compositions.get(cis, [])
        nom = self.denominations.get(cis, "")
        # Le dosage affiché sur la boîte (et prescrit) est celui de la dénomination :
        # « METFORMINE 850 mg » alors que la fraction thérapeutique vaut 662,9 mg.
        dosages = list(MOTIF_DOSAGE.finditer(nom.split(",")[0]))
        if dosages:
            dosage = nom[dosages[0].start():dosages[-1].end()]
        else:
            dosage = " + ".join(c["dosage"] for c in compo)
        return {
            "cis": cis,
            "cip13": cip13,
            "nom": nom,
            "substance": " + ".join(c["substance"] for c in compo),
            "dosage": dosage,
            "forme": self.formes.get(cis, ""),
        }

    def par_cip13(self, cip13: str) -> dict | None:
        cis = self.cip13_vers_cis.get(cip13)
        return self.fiche(cis, cip13) if cis else None

    def par_substance(self, texte: str, seuil: int = 88) -> str:
        """Molécule la plus proche d'un nom lu (« Paractamol » -> PARACÉTAMOL), ou "".

        Sert aux ordonnances rédigées en DCI, quand l'OCR a abîmé le nom."""
        if self._substances is None:
            self._substances = {}
            for compo in self.compositions.values():
                for c in compo:
                    self._substances.setdefault(normaliser(c["substance"]), c["substance"])
        if not texte or not self._substances:
            return ""
        from rapidfuzz import fuzz, process

        trouve = process.extractOne(normaliser(texte), list(self._substances), scorer=fuzz.ratio, score_cutoff=seuil)
        return self._substances[trouve[0]] if trouve else ""

    def par_texte(self, lignes: list[str], dosages_lus: list[str], seuil: int = 80) -> dict | None:
        """Recherche approchée du nom (rapidfuzz), puis départage par le dosage lu.

        Renvoie la fiche avec "score" (0-1) et "ambigu" (plusieurs candidats possibles),
        ou None si aucun nom ne dépasse le seuil.
        """
        if not self.par_nom_court or not lignes:
            return None
        from rapidfuzz import fuzz, process

        # On compare mot à mot : chaque mot du nom est rapproché du mot lu le plus proche.
        # « AMOXICILINE DEM0 » donne ainsi (96 + 75) / 2 pour « AMOXICILLINE DEMO ».
        mots_lus = sorted(set(re.findall(r"[A-Z0-9]{2,}", normaliser(" ".join(lignes)))))
        if not mots_lus:
            return None
        if self._vocabulaire is None:
            self._indexer()
        meilleur_par_mot = process.cdist(mots_lus, self._vocabulaire, scorer=fuzz.ratio).max(axis=0)

        trouves = []
        for nom, indices in self._mots_des_noms.items():
            # Moyenne pondérée par la longueur des mots : « METFORMINE » compte plus que « LAB »
            poids = [len(self._vocabulaire[i]) for i in indices]
            score = sum(meilleur_par_mot[i] * p for i, p in zip(indices, poids)) / sum(poids)
            if score >= seuil:
                trouves.append((nom, float(score), len(indices) == 1))

        lus = {d for dosage in dosages_lus for d in dosage_canonique(dosage)}

        def dosage_present(nom):
            return any(dosage_canonique(self.denominations[cis]) & lus for cis in self.par_nom_court[nom])

        # Un nom d'un seul mot se confond vite avec un mot courant (« APRES » ~ « ALPRESS ») :
        # on exige alors une ressemblance plus forte, sauf si le dosage lu existe pour ce nom
        # (« IRAMORPH » + « 20 mg/1 ml » désigne bien ORAMORPH 20 mg/1 ml).
        trouves = [(nom, score) for nom, score, un_mot in trouves
                   if not un_mot or score >= max(seuil, 90) or (lus and dosage_present(nom))]
        if not trouves:
            return None

        # Priorité aux noms qui existent au dosage lu, puis au meilleur score ; à score égal,
        # le nom le plus long est le plus précis (« AMOXICILLINE BIOGARAN » > « AMOXICILLINE »).
        nom, score = max(trouves, key=lambda t: (bool(lus) and dosage_present(t[0]), round(t[1]), len(t[0])))
        candidats = sorted(self.par_nom_court[nom])

        remarque = ""
        if lus:
            canons = {cis: dosage_canonique(self.denominations[cis]) for cis in candidats}
            # D'abord les présentations dont tous les dosages ont été lus (« 500 mg » plutôt
            # que « 500 mg/5 ml »), sinon celles qui en partagent au moins un.
            retenus = ([cis for cis in candidats if canons[cis] and canons[cis] <= lus]
                       or [cis for cis in candidats if canons[cis] & lus])
            # Le plus précis l'emporte : « 10 mg et 2 ml » lus désignent « 10 mg/2 ml »,
            # pas « 10 mg, comprimé ».
            if retenus:
                plus_precis = max(len(canons[cis] & lus) for cis in retenus)
                retenus = [cis for cis in retenus if len(canons[cis] & lus) == plus_precis]
            if retenus:
                candidats = retenus
            else:
                remarque = f"dosage lu ({', '.join(dosages_lus[:3])}) inconnu de la BDPM pour {nom}"

        if len(candidats) > 1:
            # Départage par la forme : « LIBERATION MODIFIEE » lu désigne le comprimé LM,
            # pas le comprimé simple. On compte les mots de la dénomination retrouvés dans le texte.
            def mots_forme_lus(cis):
                mots = set(re.findall(r"[A-Z]{4,}", normaliser(self.denominations[cis]))) - set(nom.split())
                return sum(1 for m in mots if process.extractOne(m, mots_lus, scorer=fuzz.ratio, score_cutoff=85))
            comptes = {cis: mots_forme_lus(cis) for cis in candidats}
            meilleur = max(comptes.values())
            candidats = [cis for cis in candidats if comptes[cis] == meilleur]

        fiches = [self.fiche(cis) for cis in candidats]
        formes = {f["forme"] for f in fiches}
        substances = {f["substance"] for f in fiches}
        dosages = {f["dosage"] for f in fiches}
        unique = len(fiches) == 1
        # Plusieurs formes (comprimé, gélule…) d'une même substance au même dosage ne sont pas
        # une ambiguïté ; des substances ou des dosages différents en sont une : on laisse
        # alors le champ vide plutôt que de deviner.
        ambigu = len(substances) > 1 or len(dosages) > 1 or bool(remarque)
        return {
            "cis": fiches[0]["cis"] if unique else "",
            "cip13": "",
            "nom": fiches[0]["nom"] if unique else nom,
            "substance": next(iter(substances)) if len(substances) == 1 else "",
            "dosage": next(iter(dosages)) if len(dosages) == 1 and not remarque else "",
            "forme": next(iter(formes)) if len(formes) == 1 else "",
            "score": round(float(score) / 100, 3),
            "ambigu": ambigu,
            "remarque": remarque,
        }
