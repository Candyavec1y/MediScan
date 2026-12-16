// Page Simulation : import de photos JPEG, regroupement par objet, analyse, suivi en direct.
// Le reste (voyants, ordonnance, résultats, alertes) est dans commun.js.
let photos = [];      // [{fichier, url, dossier}]
let groupes = [];     // [[photo, …], …] : une liste de photos par objet

function regrouper() {
  const parObjet = Number($("par-objet").value);
  const dossiers = new Map();
  const libres = [];
  photos.forEach((p) => (p.dossier ? dossiers.set(p.dossier, [...(dossiers.get(p.dossier) || []), p]) : libres.push(p)));
  groupes = [...dossiers.values()];
  if (parObjet === 0 && libres.length) groupes.push(libres);
  else for (let i = 0; i < libres.length; i += parObjet) groupes.push(libres.slice(i, i + parObjet));
  afficherObjets();
}

function ajouterPhotos(fichiers, parDossier) {
  const nouvelles = [...fichiers]
    .filter((f) => /\.(jpe?g|png)$/i.test(f.name))
    .sort((a, b) => (a.webkitRelativePath || a.name).localeCompare(b.webkitRelativePath || b.name, "fr", { numeric: true }))
    .map((f) => ({ fichier: f, url: URL.createObjectURL(f),
                   dossier: parDossier ? f.webkitRelativePath.split("/").slice(0, -1).join("/") : "" }));
  photos.push(...nouvelles);
  regrouper();
}

function afficherObjets() {
  $("objets").replaceChildren(...groupes.map((groupe, i) => {
    const li = el("li", "objet-simulation");
    const tete = el("div", "tete");
    tete.append(el("strong", "", `Objet ${i + 1}`), el("span", "doux", `${groupe.length} photo(s)`));
    if (i > 0) {
      const fusion = el("button", "bouton lien", "↑ même objet que le précédent");
      fusion.addEventListener("click", () => { groupes[i - 1].push(...groupe); groupes.splice(i, 1); afficherObjets(); });
      tete.append(fusion);
    }
    const retirer = el("button", "bouton lien", "retirer");
    retirer.addEventListener("click", () => {
      photos = photos.filter((p) => !groupe.includes(p));
      groupes.splice(i, 1);
      afficherObjets();
    });
    tete.append(retirer);
    const vignettes = el("div", "vignettes");
    groupe.forEach((p) => {
      const img = el("img");
      img.src = p.url;
      img.alt = img.title = p.fichier.name;
      vignettes.append(img);
    });
    li.append(tete, vignettes);
    return li;
  }));
  $("analyser").disabled = !groupes.length;
  $("vider").hidden = !photos.length;
}

brancherDepot($("depot-photos"), $("fichiers-photos"), (fichiers) => ajouterPhotos(fichiers, false));
$("dossier-photos").addEventListener("change", (e) => ajouterPhotos(e.target.files, true));
$("par-objet").addEventListener("change", regrouper);
$("vider").addEventListener("click", () => { photos = []; groupes = []; afficherObjets(); });

async function demarrer(requete) {
  preparerSon();
  nbCritiquesVues = 0;
  $("lien-rapport").hidden = true;
  $("message").textContent = "Envoi des photos…";
  const reponse = await requete;
  if (!reponse.ok) { $("message").textContent = (await reponse.json()).erreur; return; }
  rafraichir(afficherSimulation);
}

$("analyser").addEventListener("click", () => {
  const donnees = new FormData();
  groupes.forEach((groupe, i) => groupe.forEach((p) => donnees.append(`objet-${i + 1}`, p.fichier, p.fichier.name)));
  demarrer(fetch("/api/simulation", { method: "POST", body: donnees }));
});
$("demo").addEventListener("click", () => demarrer(fetch("/api/simulation/demo", { method: "POST" })));
$("arret").addEventListener("click", () => fetch("/api/arret", { method: "POST" }).then(() => rafraichir(afficherSimulation)));

function afficherSimulation(etat, duLot) {
  const actif = duLot && etat.en_cours;
  $("analyser").disabled = etat.en_cours || !groupes.length;
  $("demo").disabled = etat.en_cours;
  $("arret").hidden = !actif;
  const p = (duLot && etat.progression) || {};
  $("barre").hidden = !actif;
  if (actif && p.objets) {
    $("barre").querySelector("span").style.width = `${(100 * p.analyses) / p.objets}%`;
    $("message").textContent = p.en_analyse
      ? `Analyse de l'objet ${p.en_analyse} sur ${p.objets} (${p.analyses} terminé(s))…` : etat.message;
  }
}

rafraichir(afficherSimulation);
