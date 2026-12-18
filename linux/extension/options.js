/* options.js : page d'options : serveur + jeton stockés dans chrome.storage.local. */
(function () {
  'use strict';

  const champServeur = document.getElementById('serveur');
  const champJeton = document.getElementById('jeton');
  const boutonEnregistrer = document.getElementById('enregistrer');
  const boutonTester = document.getElementById('tester');
  const zoneEtat = document.getElementById('etat');

  function afficherEtat(texte, genre) {
    zoneEtat.textContent = texte;
    zoneEtat.className = genre || '';
  }

  // Lit les deux champs, accepte une adresse /push/JETON collée dans le champ serveur.
  function lireFormulaire() {
    const brut = self.BobineEnvoi.decouperAdresse(champServeur.value);
    const jetonSaisi = champJeton.value.trim();
    return {
      serveur: brut.serveur,
      jeton: jetonSaisi || brut.jeton
    };
  }

  function charger() {
    chrome.storage.local.get({ serveur: '', jeton: '' }, function (valeurs) {
      champServeur.value = valeurs.serveur || '';
      champJeton.value = valeurs.jeton || '';
    });
  }

  function enregistrer() {
    const valeurs = lireFormulaire();
    if (!valeurs.serveur) {
      afficherEtat('Renseigne l\'adresse du serveur.', 'erreur');
      return;
    }
    if (!/^https?:\/\/[^\s/]+/i.test(valeurs.serveur)) {
      afficherEtat('Adresse de serveur invalide.', 'erreur');
      return;
    }
    if (!valeurs.jeton) {
      afficherEtat('Renseigne le jeton INBOX_TOKEN (ou colle l\'adresse complète du raccourci).', 'erreur');
      return;
    }
    chrome.storage.local.set({ serveur: valeurs.serveur, jeton: valeurs.jeton }, function () {
      champServeur.value = valeurs.serveur;
      champJeton.value = valeurs.jeton;
      afficherEtat('Enregistré. Un clic sur l\'icône enverra la page courante.', 'ok');
    });
  }

  async function tester() {
    const valeurs = lireFormulaire();
    if (!valeurs.serveur) {
      afficherEtat('Renseigne d\'abord l\'adresse du serveur.', 'erreur');
      return;
    }
    afficherEtat('Test en cours...', '');
    try {
      const reponse = await fetch(valeurs.serveur + '/health');
      if (reponse.ok) {
        afficherEtat('Serveur joignable (HTTP ' + reponse.status + ').', 'ok');
      } else {
        afficherEtat('Le serveur répond HTTP ' + reponse.status + '.', 'erreur');
      }
    } catch (erreur) {
      afficherEtat('Serveur injoignable : ' + (erreur && erreur.message ? erreur.message : erreur), 'erreur');
    }
  }

  boutonEnregistrer.addEventListener('click', enregistrer);
  boutonTester.addEventListener('click', tester);
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', charger);
  } else {
    charger();
  }
})();
