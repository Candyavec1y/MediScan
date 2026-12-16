// Éléments communs aux pages Lancement et Simulation : voyants, ordonnance qui se coche,
// résultats en direct, alertes visibles et sonores, suivi de l'état du serveur.
// Chaque page définit SOURCE_PAGE ("machine" ou "simulation") avant de charger ce fichier.
const $ = (id) => document.getElementById(id);
const ACTIFS = ["demarrage", "fond", "acquisition", "analyse"];
const ETATS_LIGNE = { en_attente: "en attente", partiel: "partiel", complet: "trouvé", excedent: "en trop" };
let nbCritiquesVues = 0;
let audio = null;

function el(tag, classe, texte) {
  const e = document.createElement(tag);
  if (classe) e.className = classe;
  if (texte !== undefined) e.textContent = texte;
  return e;
}

/* ---------- Voyants ---------- */
function voyant(id, ok, detail, attention = false) {
  const li = $(id);
  if (!li) return;
  li.classList.toggle("ok", ok);
  li.classList.toggle("attention", !ok && attention);
  li.classList.toggle("ko", !ok && !attention);
  li.querySelector(".detail").textContent = detail;
}

function afficherVoyants(v) {
  const c = v.cameras;
  voyant("voyant-cameras", c.connecte && !c.erreur,
    c.connecte ? (c.erreur || `${c.cameras.length} appareil(s) · ${c.url}`) : `digiCamControl injoignable (${c.url})`,
    c.connecte);
  const b = v.bdpm;
  voyant("voyant-bdpm", b.chargee && !b.en_cours,
    b.en_cours ? "chargement de la BDPM et de l'OCR…" : b.erreur ? b.erreur
      : b.chargee ? `${b.specialites} spécialités${b.demo ? " (démo)" : ""}` : "absente",
    b.en_cours || b.demo);
}

/* ---------- Ordonnance (liste qui se coche) ---------- */
function afficherOrdonnance(o, rapport) {
  $("ordonnance").hidden = !o;
  $("sans-ordonnance").hidden = !!o;
  $("depot").hidden = !!o;
  if (!o) return;
  $("ordonnance-patient").textContent = o.patient || "Patient non renseigné";
  $("ordonnance-info").textContent = [o.date, o.prescripteur, o.fichier].filter(Boolean).join(" · ");
  $("ordonnance-lecture").hidden = !o.lecture;
  $("ordonnance-lecture").textContent = o.lecture
    ? `Lu par ${o.lecture} : vérifiez que les lignes ci-dessous correspondent bien à l'ordonnance.` : "";
  const suivi = Object.fromEntries(((rapport && rapport.lignes) || []).map((l) => [l.ligne, l]));
  $("ordonnance-lignes").replaceChildren(...o.lignes.map((l) => {
    const s = suivi[l.ligne] || { trouve: 0, etat: "en_attente" };
    // En fin de lot, une ligne jamais trouvée n'est plus « en attente » mais manquante
    const manquant = rapport && rapport.final && s.etat === "en_attente";
    const li = el("li", `ligne-${manquant ? "manquant" : s.etat}`);
    const coche = el("span", "coche", s.etat === "complet" ? "✓" : s.etat === "excedent" ? "!" : "");
    const nom = el("span", "nom", [l.nom || l.substance, l.dosage, l.forme].filter(Boolean).join(" "));
    if (l.substance_deduite) nom.title = `Molécule retrouvée dans la BDPM : ${l.substance}`;
    if (l.texte) nom.title = `Lu dans le PDF : « ${l.texte} »`;
    const qte = el("span", "doux", `${s.trouve} / ${l.quantite} · ${manquant ? "manquant" : (ETATS_LIGNE[s.etat] || s.etat)}`);
    li.append(coche, nom, qte);
    return li;
  }));
}

async function envoyerOrdonnance(fichier) {
  const donnees = new FormData();
  donnees.append("fichier", fichier);
  $("erreur-ordonnance").hidden = false;
  $("erreur-ordonnance").classList.remove("erreur");
  $("erreur-ordonnance").textContent = fichier.name.toLowerCase().endsWith(".pdf")
    ? "Lecture du PDF… (un scan passe par l'OCR : quelques secondes)" : "Lecture…";
  const reponse = await fetch("/api/ordonnance", { method: "POST", body: donnees });
  const json = await reponse.json();
  $("erreur-ordonnance").classList.add("erreur");
  $("erreur-ordonnance").hidden = reponse.ok;
  if (!reponse.ok) { $("erreur-ordonnance").textContent = json.erreur; return; }
  afficherOrdonnance(json, null);
}

function brancherDepot(zone, entree, action) {
  entree.addEventListener("change", (e) => e.target.files.length && action(e.target.files));
  ["dragenter", "dragover"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.add("survol"); }));
  ["dragleave", "drop"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.remove("survol"); }));
  zone.addEventListener("drop", (e) => e.dataTransfer.files.length && action(e.dataTransfer.files));
}

brancherDepot($("depot"), $("fichier-ordonnance"), (fichiers) => envoyerOrdonnance(fichiers[0]));
$("retirer-ordonnance").addEventListener("click", async () => {
  await fetch("/api/ordonnance", { method: "DELETE" });
  afficherOrdonnance(null);
});

/* ---------- Alerte sonore ---------- */
function preparerSon() {
  // Le son ne peut démarrer qu'après un clic : on prépare l'alerte sonore au lancement
  audio = audio || new (window.AudioContext || window.webkitAudioContext)();
}

function bip() {
  if (!audio) return;
  [0, 0.25, 0.5].forEach((decalage) => {
    const osc = audio.createOscillator();
    const gain = audio.createGain();
    osc.frequency.value = 880;
    gain.gain.value = 0.2;
    osc.connect(gain).connect(audio.destination);
    osc.start(audio.currentTime + decalage);
    osc.stop(audio.currentTime + decalage + 0.15);
  });
}

/* ---------- Résultats en direct ---------- */
function ligneResultat(o, entree) {
  const niveau = (entree && entree.niveau) || o.niveau || "a_verifier";
  const li = el("li", `entree niveau-${niveau}`);
  const haut = el("div", "haut");
  const gauche = el("div");
  const titre = el("strong", "", `#${o.objet} · ${o.nom || "Non identifié"}`);
  const detail = el("div", "doux", [o.substance, o.dosage, o.lot && `lot ${o.lot}`, o.peremption && `exp. ${o.peremption}`,
    o.source, o.delai_s !== undefined && `résultat en ${o.delai_s} s`].filter(Boolean).join(" · "));
  gauche.append(titre, detail);
  haut.append(gauche, el("span", `pastille niveau-${niveau}`, LIBELLES[niveau]));
  li.append(haut);
  const problemes = (entree && entree.problemes) || [];
  if (problemes.length) {
    const ul = el("ul");
    problemes.forEach((p) => ul.append(el("li", "", p.message)));
    li.append(ul);
  }
  return li;
}

function afficherResultats(etat) {
  const entrees = Object.fromEntries(((etat.rapport && etat.rapport.entrees) || [])
    .filter((e) => e.objet).map((e) => [e.objet, e]));
  const objets = [...etat.objets].reverse();     // le plus récent en haut
  if (objets.length) $("progression").replaceChildren(...objets.map((o) => ligneResultat(o, entrees[o.objet])));
  else $("progression").replaceChildren(el("li", "doux vide", "Les objets s'afficheront ici au fur et à mesure."));

  $("alertes").replaceChildren(...etat.alertes.map((a) =>
    el("li", `alerte-ligne niveau-${a.niveau}`, `${a.heure} · ${a.message}`)));
  const critiques = etat.alertes.filter((a) => a.niveau === "critique");
  $("alerte-critique").hidden = !critiques.length;
  if (critiques.length) $("alerte-critique-texte").textContent = critiques[critiques.length - 1].message;
  if (critiques.length > nbCritiquesVues) { bip(); nbCritiquesVues = critiques.length; }
}

/* ---------- Suivi de l'état ---------- */
// `surEtat(etat, duLot)` : mise à jour propre à la page. duLot = le lot affiché est celui de cette page.
let minuteurSuivi = null;

async function rafraichir(surEtat) {
  clearTimeout(minuteurSuivi);
  let etat;
  try {
    etat = await (await fetch("/api/etat")).json();
  } catch (e) {
    $("message").textContent = "Le serveur MediScan ne répond pas";
    minuteurSuivi = setTimeout(() => rafraichir(surEtat), 2000);
    return;
  }
  const duLot = etat.source === SOURCE_PAGE;
  afficherVoyants(etat.voyants);
  afficherOrdonnance(etat.ordonnance, duLot ? etat.rapport : null);
  afficherResultats(duLot ? etat : { objets: [], alertes: [], rapport: null });
  $("etat").textContent = duLot ? (ETATS[etat.etat] || etat.etat) : ETATS.pret;
  $("message").textContent = duLot ? (etat.message || "")
    : etat.en_cours ? `Un lancement « ${etat.source} » est en cours sur l'autre page.` : "";
  if (!etat.en_cours && etat.id && duLot) {
    $("lien-rapport").hidden = false;
    $("lien-rapport").querySelector("a").href = `/lancement/${etat.id}`;
  }
  surEtat(etat, duLot);
  // Rafraîchissement rapide pendant un lancement, lent sinon (voyants)
  minuteurSuivi = setTimeout(() => rafraichir(surEtat), etat.en_cours ? 500 : 1500);
}
