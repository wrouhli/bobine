/* options.js : page d'options. Un champ (la ligne de couplage) et un bouton
   (Connecter) suffisent ; les réglages manuels restent disponibles dessous.
   Serveur et jeton sont stockés dans chrome.storage.local. */
(function () {
  'use strict';

  const champLigne = document.getElementById('ligne');
  const champServeur = document.getElementById('serveur');
  const champJeton = document.getElementById('jeton');
  const boutonConnecter = document.getElementById('connecter');
  const boutonEnregistrer = document.getElementById('enregistrer');
  const boutonTester = document.getElementById('tester');
  const zoneEtat = document.getElementById('etat');

  function afficherEtat(texte, genre) {
    zoneEtat.textContent = texte;
    zoneEtat.className = genre || '';
  }

  // La ligne de couplage prime si elle est remplie ; sinon les réglages manuels.
  // Un domaine nu dans la ligne est complété par le jeton des réglages manuels.
  function lireFormulaire() {
    const ligne = self.BobineEnvoi.decouperAdresse(champLigne.value);
    const manuel = self.BobineEnvoi.decouperAdresse(champServeur.value);
    const serveur = ligne.serveur || manuel.serveur;
    const jetonManuel = champJeton.value.trim();
    return {
      serveur: serveur,
      jeton: ligne.jeton || (ligne.serveur ? jetonManuel : (jetonManuel || manuel.jeton))
    };
  }

  function charger() {
    chrome.storage.local.get({ serveur: '', jeton: '' }, function (valeurs) {
      champServeur.value = valeurs.serveur || '';
      champJeton.value = valeurs.jeton || '';
      if (valeurs.serveur && valeurs.jeton) {
        afficherEtat('Déjà couplé à ' + valeurs.serveur + '. Colle une nouvelle ligne pour changer.', 'ok');
      }
    });
  }

  // Retourne un message d'erreur, ou '' si le formulaire est exploitable.
  function problemeFormulaire(valeurs) {
    if (!valeurs.serveur || !/^https?:\/\/[^\s/]+/i.test(valeurs.serveur)) {
      return 'Colle la ligne de couplage affichée par activer-page-web.sh.';
    }
    if (!valeurs.jeton) {
      return 'Il manque le jeton : colle la ligne complète (https://.../push/JETON).';
    }
    return '';
  }

  function enregistrerValeurs(valeurs, apres) {
    chrome.storage.local.set({ serveur: valeurs.serveur, jeton: valeurs.jeton }, function () {
      champLigne.value = '';
      champServeur.value = valeurs.serveur;
      champJeton.value = valeurs.jeton;
      apres();
    });
  }

  async function tester(valeurs) {
    afficherEtat('Test en cours...', '');
    const resultat = await self.BobineEnvoi.tester(self.fetch.bind(self), valeurs.serveur, valeurs.jeton);
    afficherEtat(resultat.texte, resultat.ok ? 'ok' : 'erreur');
    return resultat;
  }

  function connecter() {
    const valeurs = lireFormulaire();
    const probleme = problemeFormulaire(valeurs);
    if (probleme) {
      afficherEtat(probleme, 'erreur');
      return;
    }
    enregistrerValeurs(valeurs, function () { tester(valeurs); });
  }

  function enregistrer() {
    const valeurs = lireFormulaire();
    const probleme = problemeFormulaire(valeurs);
    if (probleme) {
      afficherEtat(probleme, 'erreur');
      return;
    }
    enregistrerValeurs(valeurs, function () {
      afficherEtat('Enregistré. Un clic sur l\'icône enverra la page courante.', 'ok');
    });
  }

  function testerConnexion() {
    const valeurs = lireFormulaire();
    const probleme = problemeFormulaire(valeurs);
    if (probleme) {
      afficherEtat(probleme, 'erreur');
      return;
    }
    tester(valeurs);
  }

  boutonConnecter.addEventListener('click', connecter);
  boutonEnregistrer.addEventListener('click', enregistrer);
  boutonTester.addEventListener('click', testerConnexion);
  champLigne.addEventListener('keydown', function (evenement) {
    if (evenement.key === 'Enter') connecter();
  });
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', charger);
  } else {
    charger();
  }
})();
