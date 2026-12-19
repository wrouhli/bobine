/* background.js : service worker : un clic sur l'icône envoie l'adresse de
   l'onglet actif dans la boîte à liens de Bobine (page_server.py ou inbox_server.py). */
importScripts('envoi.js');

const DELAI_BADGE_MS = 2500;

async function lireConfiguration() {
  const valeurs = await chrome.storage.local.get({ serveur: '', jeton: '' });
  return {
    serveur: self.BobineEnvoi.normaliserServeur(valeurs.serveur),
    jeton: String(valeurs.jeton == null ? '' : valeurs.jeton).trim()
  };
}

async function afficherBadge(texte, couleur, titre) {
  await chrome.action.setBadgeBackgroundColor({ color: couleur });
  await chrome.action.setBadgeText({ text: texte });
  await chrome.action.setTitle({ title: titre });
}

function effacerBadgePlusTard() {
  setTimeout(function () {
    chrome.action.setBadgeText({ text: '' });
    chrome.action.setTitle({ title: self.BobineEnvoi.traduire('nom') });
  }, DELAI_BADGE_MS);
}

async function envoyer(tab) {
  const configuration = await lireConfiguration();
  if (!configuration.serveur || !configuration.jeton) {
    await afficherBadge('?', '#ca8a04', self.BobineEnvoi.traduire('badge_configuration'));
    effacerBadgePlusTard();
    await chrome.runtime.openOptionsPage();
    return { ok: false, raison: 'configuration' };
  }

  const adresse = tab && tab.url ? String(tab.url) : '';
  if (!/^https?:\/\//i.test(adresse)) {
    await afficherBadge('X', '#dc2626', self.BobineEnvoi.traduire('badge_adresse'));
    effacerBadgePlusTard();
    return { ok: false, raison: 'adresse' };
  }

  const requete = self.BobineEnvoi.construireRequete(
    configuration.serveur, configuration.jeton, adresse);

  let statut = 0;
  let message = '';
  try {
    const reponse = await fetch(requete.url, requete.options);
    statut = reponse.status;
    message = String(await reponse.text()).trim();
  } catch (erreur) {
    message = String(erreur && erreur.message ? erreur.message : erreur);
  }

  const badge = self.BobineEnvoi.badgePourStatut(statut);
  const titre = self.BobineEnvoi.traduire('badge_resultat',
    message || self.BobineEnvoi.traduire('badge_statut', statut));
  await afficherBadge(badge.texte, badge.couleur, titre);
  effacerBadgePlusTard();
  return { ok: statut === 202, statut: statut, message: message };
}

chrome.action.onClicked.addListener(function (tab) {
  envoyer(tab);
});

// Exposé pour les tests hors navigateur.
self.BobineFond = { envoyer: envoyer };
