// Page de lancement : import d'ordonnance, Lancer / Arrêt d'urgence, suivi en direct.
const $ = (id) => document.getElementById(id);
const ACTIFS = ["demarrage", "acquisition", "traitement"];
let suivi = null;

/* ---------- Ordonnance ---------- */
function afficherOrdonnance(o) {
  $("ordonnance").hidden = !o;
  $("sans-ordonnance").hidden = !!o;
  if (!o) return;
  $("ordonnance-patient").textContent = o.patient || "Patient non renseigné";
  $("ordonnance-info").textContent = [o.date, o.prescripteur, o.fichier].filter(Boolean).join(" · ");
  $("ordonnance-lignes").replaceChildren(...o.lignes.map((l) => {
    const li = document.createElement("li");
    const nom = document.createElement("span");
    nom.textContent = [l.nom || l.substance, l.dosage].filter(Boolean).join(" ");
    const qte = document.createElement("span");
    qte.className = "doux";
    qte.textContent = `× ${l.quantite}`;
    li.append(nom, qte);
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
  afficherOrdonnance(json);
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

/* ---------- Lancer / Arrêt ---------- */
$("lancer").addEventListener("click", async () => {
  const reponse = await fetch("/api/lancer", { method: "POST" });
  if (!reponse.ok) { $("message").textContent = (await reponse.json()).erreur; return; }
  $("progression").replaceChildren();
  $("lien-rapport").hidden = true;
  suivre();
});
$("arret").addEventListener("click", () => fetch("/api/arret", { method: "POST" }).then(rafraichir));

/* ---------- Suivi de l'état ---------- */
async function rafraichir() {
  const etat = await (await fetch("/api/etat")).json();
  $("etat").textContent = ETATS[etat.etat] || etat.etat;
  $("message").textContent = etat.message || "";
  $("lancer").disabled = etat.en_cours;
  afficherOrdonnance(etat.ordonnance);

  $("progression").replaceChildren(...etat.objets.map((o) => {
    const li = document.createElement("li");
    const nom = document.createElement("span");
    nom.innerHTML = `<strong>#${o.objet}</strong> `;
    nom.append(o.nom || "Non identifié");
    const info = document.createElement("span");
    info.className = "doux";
    info.textContent = [o.lot && `lot ${o.lot}`, o.peremption && `exp. ${o.peremption}`, o.statut].filter(Boolean).join(" · ");
    li.append(nom, info);
    return li;
  }));

  const actif = ACTIFS.includes(etat.etat);
  pluie(actif);
  if (!actif && etat.id) {
    $("lien-rapport").hidden = false;
    $("lien-rapport").querySelector("a").href = `/lancement/${etat.id}`;
  }
  if (!etat.en_cours && suivi) { clearInterval(suivi); suivi = null; }
  return etat;
}

function suivre() {
  if (!suivi) suivi = setInterval(rafraichir, 700);
  rafraichir();
}

/* ---------- Animation : médicaments qui tombent ---------- */
// Couleurs du thème : bleu-violet, violet, bleu nuit, beige, blanc cassé
const COULEURS = [["#4f46f0", "#faf8f6"], ["#7357f6", "#e7e5fb"], ["#0b1033", "#4f46f0"], ["#1d35e8", "#d5cbc4"], ["#faf8f6", "#7357f6"]];
let minuteur = null;

function goutte() {
  const el = document.createElement("div");
  const [c1, c2] = COULEURS[Math.floor(Math.random() * COULEURS.length)];
  el.className = Math.random() < 0.6 ? "gelule" : "comprime";
  el.style.left = `${Math.random() * 100}vw`;
  el.style.setProperty("--c1", c1);
  el.style.setProperty("--c2", c2);
  el.style.setProperty("--duree", `${3 + Math.random() * 4}s`);
  el.style.setProperty("--rotation", `${(Math.random() - 0.5) * 720}deg`);
  el.addEventListener("animationend", () => el.remove());
  $("pluie").append(el);
}

function pluie(active) {
  if (active && !minuteur) minuteur = setInterval(goutte, 180);
  if (!active && minuteur) { clearInterval(minuteur); minuteur = null; }
}

// Si un lancement tourne déjà (page rechargée), on reprend le suivi
rafraichir().then((etat) => etat.en_cours && suivre());
