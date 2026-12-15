// Page de lancement : voyants, image en direct, ordonnance qui se coche, résultats en direct,
// alertes visibles et sonores, Lancer / Arrêt d'urgence / Terminer le lot.
const $ = (id) => document.getElementById(id);
const ACTIFS = ["demarrage", "mesure", "acquisition", "fin"];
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
  li.classList.toggle("ok", ok);
  li.classList.toggle("attention", !ok && attention);
  li.classList.toggle("ko", !ok && !attention);
  li.querySelector(".detail").textContent = detail;
}

function afficherVoyants(v) {
  const f = v.flux;
  voyant("voyant-flux", f.recu,
    f.recu ? `${f.largeur}×${f.hauteur} · ${f.fps} i/s${f.source === "simulation" ? " · simulé" : ""}` : "aucune image reçue");
  const a = v.arduino;
  voyant("voyant-arduino", a.connecte, a.connecte ? (a.source === "simulation" ? "simulé" : "connecté") : "non connecté");
  const b = v.bdpm;
  voyant("voyant-bdpm", b.chargee && !b.en_cours,
    b.en_cours ? "chargement…" : b.erreur ? b.erreur : b.chargee ? `${b.specialites} spécialités${b.demo ? " (démo)" : ""}` : "absente",
    b.en_cours || b.demo);
  $("alerte-flux").hidden = f.recu || !f.largeur;
}

/* ---------- Ordonnance (liste qui se coche) ---------- */
function afficherOrdonnance(o, rapport) {
  $("ordonnance").hidden = !o;
  $("sans-ordonnance").hidden = !!o;
  $("depot").hidden = !!o;
  if (!o) return;
  $("ordonnance-patient").textContent = o.patient || "Patient non renseigné";
  $("ordonnance-info").textContent = [o.date, o.prescripteur, o.fichier].filter(Boolean).join(" · ");
  const suivi = Object.fromEntries(((rapport && rapport.lignes) || []).map((l) => [l.ligne, l]));
  $("ordonnance-lignes").replaceChildren(...o.lignes.map((l) => {
    const s = suivi[l.ligne] || { trouve: 0, etat: "en_attente" };
    const li = el("li", `ligne-${rapport && rapport.final && s.etat === "en_attente" ? "manquant" : s.etat}`);
    const coche = el("span", "coche", s.etat === "complet" ? "✓" : s.etat === "excedent" ? "!" : "");
    const nom = el("span", "nom", [l.nom || l.substance, l.dosage, l.forme].filter(Boolean).join(" "));
    if (l.substance_deduite) nom.title = `Molécule retrouvée dans la BDPM : ${l.substance}`;
    // En fin de lot, une ligne jamais trouvée n'est plus « en attente » mais manquante
    const etatLigne = rapport && rapport.final && s.etat === "en_attente" ? "manquant" : (ETATS_LIGNE[s.etat] || s.etat);
    const qte = el("span", "doux", `${s.trouve} / ${l.quantite} · ${etatLigne}`);
    li.append(coche, nom, qte);
    return li;
  }));
}

async function envoyerOrdonnance(fichier) {
  const donnees = new FormData();
  donnees.append("fichier", fichier);
  const reponse = await fetch("/api/ordonnance", { method: "POST", body: donnees });
  const json = await reponse.json();
  $("erreur-ordonnance").hidden = reponse.ok;
  if (!reponse.ok) { $("erreur-ordonnance").textContent = json.erreur; return; }
  afficherOrdonnance(json, null);
}

$("fichier-ordonnance").addEventListener("change", (e) => e.target.files[0] && envoyerOrdonnance(e.target.files[0]));
const depot = $("depot");
["dragenter", "dragover"].forEach((t) => depot.addEventListener(t, (e) => { e.preventDefault(); depot.classList.add("survol"); }));
["dragleave", "drop"].forEach((t) => depot.addEventListener(t, (e) => { e.preventDefault(); depot.classList.remove("survol"); }));
depot.addEventListener("drop", (e) => e.dataTransfer.files[0] && envoyerOrdonnance(e.dataTransfer.files[0]));
$("retirer-ordonnance").addEventListener("click", async () => {
  await fetch("/api/ordonnance", { method: "DELETE" });
  afficherOrdonnance(null);
});

/* ---------- Commandes ---------- */
$("lancer").addEventListener("click", async () => {
  // Le son ne peut démarrer qu'après un clic : on prépare l'alerte sonore ici
  audio = audio || new (window.AudioContext || window.webkitAudioContext)();
  const reponse = await fetch("/api/lancer", { method: "POST" });
  if (!reponse.ok) { $("message").textContent = (await reponse.json()).erreur; return; }
  nbCritiquesVues = 0;
  $("lien-rapport").hidden = true;
  rafraichir();
});
$("arret").addEventListener("click", () => fetch("/api/arret", { method: "POST" }).then(rafraichir));
$("terminer").addEventListener("click", () => fetch("/api/terminer", { method: "POST" }).then(rafraichir));

/* ---------- Alerte sonore ---------- */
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

/* ---------- Suivi ---------- */
let minuteurSuivi = null;

async function rafraichir() {
  clearTimeout(minuteurSuivi);
  let etat = null;
  try {
    etat = await (await fetch("/api/etat")).json();
  } catch (e) {
    $("message").textContent = "Le serveur MediScan ne répond pas";
    minuteurSuivi = setTimeout(rafraichir, 2000);
    return null;
  }
  $("etat").textContent = ETATS[etat.etat] || etat.etat;
  $("message").textContent = etat.message || "";
  $("lancer").disabled = etat.en_cours;
  $("terminer").hidden = !(etat.en_cours && etat.etat === "acquisition");
  $("objet-en-cours").textContent = etat.objet_en_cours ? `n° ${etat.objet_en_cours}` : "—";
  $("decalage").textContent = etat.decalage !== null && etat.decalage !== undefined ? `${etat.decalage} s` : "—";
  afficherVoyants(etat.voyants);
  afficherOrdonnance(etat.ordonnance, etat.rapport);
  afficherResultats(etat);

  pluie(ACTIFS.includes(etat.etat));
  if (!etat.en_cours && etat.id) {
    $("lien-rapport").hidden = false;
    $("lien-rapport").querySelector("a").href = `/lancement/${etat.id}`;
  }
  // Rafraîchissement rapide pendant un lancement, lent sinon (voyants)
  minuteurSuivi = setTimeout(rafraichir, etat.en_cours ? 500 : 1500);
  return etat;
}

/* ---------- Animation : médicaments qui tombent ---------- */
// Couleurs du thème : bleu-violet, violet, bleu nuit, beige, blanc cassé
const COULEURS = [["#4f46f0", "#faf8f6"], ["#7357f6", "#e7e5fb"], ["#0b1033", "#4f46f0"], ["#1d35e8", "#d5cbc4"], ["#faf8f6", "#7357f6"]];
let minuteur = null;

function goutte() {
  const e = el("div", Math.random() < 0.6 ? "gelule" : "comprime");
  const [c1, c2] = COULEURS[Math.floor(Math.random() * COULEURS.length)];
  e.style.left = `${Math.random() * 100}vw`;
  e.style.setProperty("--c1", c1);
  e.style.setProperty("--c2", c2);
  e.style.setProperty("--duree", `${3 + Math.random() * 4}s`);
  e.style.setProperty("--rotation", `${(Math.random() - 0.5) * 720}deg`);
  e.addEventListener("animationend", () => e.remove());
  $("pluie").append(e);
}

function pluie(active) {
  if (active && !minuteur) minuteur = setInterval(goutte, 400);
  if (!active && minuteur) { clearInterval(minuteur); minuteur = null; }
}

rafraichir();
