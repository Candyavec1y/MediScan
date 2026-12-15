// MediScan : programme de départ pour l'Arduino de la machine (à adapter par le pôle conception).
//
// Protocole avec le Mac (USB, 115 200 bauds, une ligne par message) :
//   Mac -> Arduino : MARCHE | ARRET | LED
//   Arduino -> Mac : PRET | DEBUT n | FIN n | FIN_LOT | ARRET_URGENCE
//
// Câblage supposé (à adapter) :
//   - moteur de la roue à pales commandé par un relais ou un driver sur MOTEUR ;
//   - capteur (fourche optique) sur CAPTEUR_PALE : il voit passer chaque pale à l'entrée
//     de la zone de lecture. Chaque passage de pale = l'objet précédent sort, le suivant entre ;
//   - bouton d'arrêt d'urgence (contact normalement fermé) sur ARRET_PHYSIQUE : il coupe le
//     moteur directement, puis prévient le Mac ;
//   - LED visible dans le champ de la caméra sur LED_SYNCHRO (mesure du décalage du flux).
//
// Le bouton physique doit AUSSI couper l'alimentation du moteur électriquement : ce
// programme n'est qu'une sécurité supplémentaire.

const int MOTEUR = 8;
const int CAPTEUR_PALE = 2;
const int ARRET_PHYSIQUE = 3;
const int LED_SYNCHRO = 6;
const int NB_OBJETS_MAX = 50;          // fin de lot après ce nombre de pales (ou capteur de fin à ajouter)

bool enMarche = false;
int objet = 0;                         // numéro de l'objet dans la zone de lecture (0 = aucun)
unsigned long dernierePale = 0;
String ligne = "";

void setup() {
  pinMode(MOTEUR, OUTPUT);
  pinMode(LED_SYNCHRO, OUTPUT);
  pinMode(CAPTEUR_PALE, INPUT_PULLUP);
  pinMode(ARRET_PHYSIQUE, INPUT_PULLUP);
  digitalWrite(MOTEUR, LOW);
  Serial.begin(115200);
  Serial.println("PRET");
}

void arreterMoteur() {
  digitalWrite(MOTEUR, LOW);
  enMarche = false;
}

void commande(String c) {
  c.trim();
  if (c == "MARCHE") {
    objet = 0;
    enMarche = true;
    digitalWrite(MOTEUR, HIGH);
  } else if (c == "ARRET") {
    arreterMoteur();
  } else if (c == "LED") {
    digitalWrite(LED_SYNCHRO, HIGH);
    delay(300);
    digitalWrite(LED_SYNCHRO, LOW);
  }
}

void loop() {
  // Commandes du Mac
  while (Serial.available()) {
    char car = Serial.read();
    if (car == '\n') { commande(ligne); ligne = ""; }
    else ligne += car;
  }

  // Bouton d'arrêt d'urgence (contact ouvert = arrêt)
  if (digitalRead(ARRET_PHYSIQUE) == HIGH && enMarche) {
    arreterMoteur();
    Serial.println("ARRET_URGENCE");
  }

  // Passage d'une pale devant le capteur (front descendant, anti-rebond 200 ms)
  static int precedent = HIGH;
  int etat = digitalRead(CAPTEUR_PALE);
  if (enMarche && precedent == HIGH && etat == LOW && millis() - dernierePale > 200) {
    dernierePale = millis();
    if (objet > 0) { Serial.print("FIN "); Serial.println(objet); }
    if (objet >= NB_OBJETS_MAX) {
      arreterMoteur();
      Serial.println("FIN_LOT");
    } else {
      objet++;
      Serial.print("DEBUT "); Serial.println(objet);
    }
  }
  precedent = etat;
}
