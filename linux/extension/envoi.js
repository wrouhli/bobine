/* envoi.js : logique pure de l'extension, sans API Chrome, pour être testable
   hors navigateur. Chargé par le service worker (importScripts) et par la
   page d'options (<script src="envoi.js">). */
(function (racine) {
  'use strict';

  // Réponses du serveur (page_server.py ou inbox_server.py) ramenées à un badge court.
  const BADGES = {
    202: { texte: 'OK', couleur: '#16a34a' },   // lien(s) ajouté(s) à inbox.txt
    400: { texte: '?', couleur: '#ca8a04' },    // aucun lien reconnu sur la page
    401: { texte: '!', couleur: '#dc2626' }     // jeton manquant ou refusé
  };

  function normaliserServeur(texte) {
    let valeur = String(texte == null ? '' : texte).trim();
    if (!valeur) return '';
    if (!/^https?:\/\//i.test(valeur)) valeur = 'https://' + valeur;
    return valeur.replace(/\/+$/, '');
  }

  // Accepte l'adresse du serveur seule ou l'adresse complète d'un raccourci
  // ("https://hote/push/JETON") et en extrait le serveur et le jeton.
  function decouperAdresse(texte) {
    let valeur = String(texte == null ? '' : texte).trim();
    let jeton = '';
    const complet = valeur.match(/^(https?:\/\/[^?#]+?)\/push\/([^/?#]+)\/?(?:[?#].*)?$/i);
    if (complet) {
      valeur = complet[1];
      jeton = decodeURIComponent(complet[2]);
    }
    return { serveur: normaliserServeur(valeur), jeton: jeton };
  }

  // Requête POST vers <serveur>/push. Le jeton voyage en en-tête Bearer
  // (le serveur l'accepte ainsi) plutôt que dans l'adresse.
  function construireRequete(serveur, jeton, url) {
    const base = normaliserServeur(serveur);
    return {
      url: base + '/push',
      options: {
        method: 'POST',
        headers: {
          'Authorization': 'Bearer ' + String(jeton == null ? '' : jeton).trim(),
          'Content-Type': 'text/plain;charset=utf-8'
        },
        body: String(url == null ? '' : url)
      }
    };
  }

  // Requête de test : GET <serveur>/health avec le jeton en Bearer. Le serveur
  // (page_server.py ou inbox_server.py) répond 200 si le jeton est bon, 401 sinon.
  function construireTest(serveur, jeton) {
    return {
      url: normaliserServeur(serveur) + '/health',
      options: {
        method: 'GET',
        headers: { 'Authorization': 'Bearer ' + String(jeton == null ? '' : jeton).trim() }
      }
    };
  }

  // Résultat du test ramené à une phrase pour la page d'options.
  function messageConnexion(statut, serveur) {
    if (statut === 200) return { ok: true, texte: 'Connecté à ' + normaliserServeur(serveur) };
    if (statut === 401) return { ok: false, texte: 'Jeton refusé par le serveur' };
    if (!statut) return { ok: false, texte: 'Serveur injoignable' };
    return { ok: false, texte: 'Le serveur répond HTTP ' + statut + '.' };
  }

  // Teste la connexion avec le fetch fourni (celui du navigateur, ou un faux en test).
  async function tester(fetchFn, serveur, jeton) {
    const requete = construireTest(serveur, jeton);
    let statut = 0;
    try {
      statut = (await fetchFn(requete.url, requete.options)).status;
    } catch (erreur) {
      statut = 0;
    }
    const resultat = messageConnexion(statut, serveur);
    resultat.statut = statut;
    return resultat;
  }

  function badgePourStatut(statut) {
    return BADGES[statut] || { texte: 'X', couleur: '#dc2626' };
  }

  const api = {
    normaliserServeur: normaliserServeur,
    decouperAdresse: decouperAdresse,
    construireRequete: construireRequete,
    construireTest: construireTest,
    messageConnexion: messageConnexion,
    tester: tester,
    badgePourStatut: badgePourStatut
  };

  racine.BobineEnvoi = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof self !== 'undefined' ? self : globalThis);
