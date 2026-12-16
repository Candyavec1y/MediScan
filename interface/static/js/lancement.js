// Page Lancement (machine) : Lancer / Arrêt d'urgence / Terminer le lot, dernières photos
// des deux caméras, compteurs. Le reste est dans commun.js.

function afficherMachine(etat, duLot) {
  $("lancer").disabled = etat.en_cours || !etat.voyants.cameras.connecte;
  $("lancer").title = etat.voyants.cameras.connecte ? "" : "digiCamControl injoignable : voir docs/DIGICAMCONTROL.md";
  $("terminer").hidden = !(duLot && etat.en_cours && etat.etat === "acquisition");
  const p = (duLot && etat.progression) || {};
  $("compteur-photos").textContent = p.photos ?? "—";
  $("compteur-vides").textContent = p.vides ?? "—";
  $("compteur-objets").textContent = p.objets ?? "—";
  const photos = duLot ? etat.dernieres_photos : [];
  $("dernieres-photos").replaceChildren(...(photos.length ? photos.map((chemin) => {
    const img = el("img");
    img.src = `/photos/${etat.id}/${chemin}`;
    img.alt = chemin;
    return img;
  }) : [el("p", "doux", "Les dernières photos des deux caméras s'afficheront ici.")]));
  pluie(duLot && ACTIFS.includes(etat.etat));
}

$("lancer").addEventListener("click", async () => {
  preparerSon();
  const reponse = await fetch("/api/lancer", { method: "POST" });
  if (!reponse.ok) { $("message").textContent = (await reponse.json()).erreur; return; }
  nbCritiquesVues = 0;
  $("lien-rapport").hidden = true;
  rafraichir(afficherMachine);
});
$("arret").addEventListener("click", () => fetch("/api/arret", { method: "POST" }).then(() => rafraichir(afficherMachine)));
$("terminer").addEventListener("click", () => fetch("/api/terminer", { method: "POST" }).then(() => rafraichir(afficherMachine)));

/* ---------- Animation : médicaments qui tombent pendant les prises de vue ---------- */
// Couleurs du thème : bleu-violet, violet, bleu nuit, beige, blanc cassé
const COULEURS = [["#4f46f0", "#faf8f6"], ["#7357f6", "#e7e5fb"], ["#0b1033", "#4f46f0"], ["#1d35e8", "#d5cbc4"], ["#faf8f6", "#7357f6"]];
let minuteurPluie = null;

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
  if (active && !minuteurPluie) minuteurPluie = setInterval(goutte, 400);
  if (!active && minuteurPluie) { clearInterval(minuteurPluie); minuteurPluie = null; }
}

rafraichir(afficherMachine);
