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

  const traduire = self.BobineEnvoi.traduire;

  // Textes de la page : l'anglais écrit dans options.html sert de repli ; quand le
  // navigateur fournit une autre langue (_locales), chaque élément marqué est remplacé.
  function traduirePage() {
    const api = self.chrome && self.chrome.i18n;
    if (!api) return;
    document.documentElement.lang = api.getUILanguage ? api.getUILanguage() : 'en';
    document.title = traduire('titre_options');
    document.querySelectorAll('[data-i18n]').forEach(function (element) {
      element.textContent = traduire(element.getAttribute('data-i18n'));
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach(function (element) {
      element.setAttribute('placeholder', traduire(element.getAttribute('data-i18n-placeholder')));
    });
  }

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
        afficherEtat(traduire('deja_couple', valeurs.serveur), 'ok');
      }
    });
  }

  // Retourne un message d'erreur, ou '' si le formulaire est exploitable.
  function problemeFormulaire(valeurs) {
    if (!valeurs.serveur || !/^https?:\/\/[^\s/]+/i.test(valeurs.serveur)) {
      return traduire('ligne_manquante');
    }
    if (!valeurs.jeton) {
      return traduire('jeton_manquant');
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
    afficherEtat(traduire('test_en_cours'), '');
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
      afficherEtat(traduire('enregistre'), 'ok');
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
  function demarrer() {
    traduirePage();
    charger();
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', demarrer);
  } else {
    demarrer();
  }
})();
