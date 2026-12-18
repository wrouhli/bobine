/* harnais_extension.js : vérifie l'extension sans navigateur.
   Lancé par test_extension.py avec node. Affiche un JSON sur stdout :
   { total, reussis, echecs: [{ nom, detail }] }. Code de sortie 1 si échec. */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const DOSSIER = path.resolve(__dirname, '..', 'extension');
const envoiSource = fs.readFileSync(path.join(DOSSIER, 'envoi.js'), 'utf8');
const fondSource = fs.readFileSync(path.join(DOSSIER, 'background.js'), 'utf8');

let total = 0;
const echecs = [];

function verifier(nom, condition, detail) {
  total += 1;
  if (!condition) echecs.push({ nom: nom, detail: detail || '' });
}

function egal(nom, recu, attendu) {
  verifier(nom, JSON.stringify(recu) === JSON.stringify(attendu),
    'reçu ' + JSON.stringify(recu) + ' attendu ' + JSON.stringify(attendu));
}

// --- envoi.js : logique pure -------------------------------------------------
const contextePur = {};
vm.createContext(contextePur);
vm.runInContext('globalThis.self = globalThis;', contextePur);
vm.runInContext(envoiSource, contextePur);
const E = contextePur.BobineEnvoi;

egal('normaliserServeur: sans schema ajoute https',
  E.normaliserServeur('bobine.exemple'), 'https://bobine.exemple');
egal('normaliserServeur: espaces et slash final retires',
  E.normaliserServeur('  https://bobine.exemple///  '), 'https://bobine.exemple');
egal('normaliserServeur: conserve http local',
  E.normaliserServeur('http://127.0.0.1:8785'), 'http://127.0.0.1:8785');
egal('normaliserServeur: vide reste vide', E.normaliserServeur('   '), '');
egal('normaliserServeur: null tolere', E.normaliserServeur(null), '');

egal('decouperAdresse: adresse complete /push/JETON',
  E.decouperAdresse('https://bobine.exemple/push/abc123'),
  { serveur: 'https://bobine.exemple', jeton: 'abc123' });
egal('decouperAdresse: adresse complete avec parametres et slash final',
  E.decouperAdresse('https://bobine.exemple/push/abc123/?token=abc123'),
  { serveur: 'https://bobine.exemple', jeton: 'abc123' });
egal('decouperAdresse: jeton encode pourcent',
  E.decouperAdresse('https://bobine.exemple/push/a%2Fb'),
  { serveur: 'https://bobine.exemple', jeton: 'a/b' });
egal('decouperAdresse: serveur seul sans jeton',
  E.decouperAdresse('https://bobine.exemple/'),
  { serveur: 'https://bobine.exemple', jeton: '' });
egal('decouperAdresse: hote nu sans schema',
  E.decouperAdresse('bobine.exemple'),
  { serveur: 'https://bobine.exemple', jeton: '' });

const requete = E.construireRequete('https://bobine.exemple/', ' jetonsecret ', 'https://www.instagram.com/reel/AAA/');
egal('construireRequete: URL du serveur', requete.url, 'https://bobine.exemple/push');
egal('construireRequete: methode POST', requete.options.method, 'POST');
egal('construireRequete: jeton en en-tete Bearer',
  requete.options.headers.Authorization, 'Bearer jetonsecret');
egal('construireRequete: contenu texte simple',
  requete.options.headers['Content-Type'], 'text/plain;charset=utf-8');
egal('construireRequete: corps = adresse de la page',
  requete.options.body, 'https://www.instagram.com/reel/AAA/');

egal('badge 202 = OK vert', E.badgePourStatut(202), { texte: 'OK', couleur: '#16a34a' });
egal('badge 400 = ? orange', E.badgePourStatut(400), { texte: '?', couleur: '#ca8a04' });
egal('badge 401 = ! rouge', E.badgePourStatut(401), { texte: '!', couleur: '#dc2626' });
egal('badge 500 = X rouge', E.badgePourStatut(500), { texte: 'X', couleur: '#dc2626' });
egal('badge 0 (reseau) = X rouge', E.badgePourStatut(0), { texte: 'X', couleur: '#dc2626' });

// Test de connexion : GET /health avec Bearer.
const test = E.construireTest('https://bobine.exemple/', ' jetonsecret ');
egal('construireTest: URL /health', test.url, 'https://bobine.exemple/health');
egal('construireTest: methode GET', test.options.method, 'GET');
egal('construireTest: jeton en Bearer', test.options.headers.Authorization, 'Bearer jetonsecret');
egal('messageConnexion 200', E.messageConnexion(200, 'bobine.exemple'),
  { ok: true, texte: 'Connecté à https://bobine.exemple' });
egal('messageConnexion 401', E.messageConnexion(401, 'https://bobine.exemple'),
  { ok: false, texte: 'Jeton refusé par le serveur' });
egal('messageConnexion reseau', E.messageConnexion(0, 'https://bobine.exemple'),
  { ok: false, texte: 'Serveur injoignable' });
egal('messageConnexion autre', E.messageConnexion(503, 'https://bobine.exemple'),
  { ok: false, texte: 'Le serveur répond HTTP 503.' });

// --- background.js : service worker avec chrome et fetch simules ------------
function creerContexte(etat) {
  const journal = { badges: [], titres: [], ouvertures: 0, requetes: [], minuteurs: [] };

  const chrome = {
    storage: {
      local: {
        get: function (defauts) {
          const valeurs = Object.assign({}, defauts);
          Object.keys(etat.stockage).forEach(function (cle) { valeurs[cle] = etat.stockage[cle]; });
          return Promise.resolve(valeurs);
        }
      }
    },
    action: {
      setBadgeBackgroundColor: function (arg) { journal.badges.push('couleur:' + arg.color); return Promise.resolve(); },
      setBadgeText: function (arg) { journal.badges.push('texte:' + arg.text); return Promise.resolve(); },
      setTitle: function (arg) { journal.titres.push(arg.title); return Promise.resolve(); },
      onClicked: { addListener: function (ecouteur) { journal.ecouteur = ecouteur; } }
    },
    runtime: {
      openOptionsPage: function () { journal.ouvertures += 1; return Promise.resolve(); }
    }
  };

  const contexte = {
    chrome: chrome,
    console: console,
    fetch: function (url, options) {
      journal.requetes.push({ url: url, options: options });
      return etat.repondre(url, options);
    },
    setTimeout: function (fn, ms) { journal.minuteurs.push({ fn: fn, ms: ms }); return journal.minuteurs.length; },
    clearTimeout: function () {}
  };
  vm.createContext(contexte);
  vm.runInContext('globalThis.self = globalThis;', contexte);
  contexte.importScripts = function (nom) {
    vm.runInContext(fs.readFileSync(path.join(DOSSIER, nom), 'utf8'), contexte);
  };
  vm.runInContext(fondSource, contexte);
  return { contexte: contexte, journal: journal };
}

function dernierBadge(journal) {
  return journal.badges[journal.badges.length - 1];
}

async function scenarioConnexion() {
  const appels = [];
  function faux(statut) {
    return function (url, options) {
      appels.push({ url: url, options: options });
      return statut === 'reseau' ? Promise.reject(new Error('down')) : Promise.resolve({ status: statut });
    };
  }
  let r = await E.tester(faux(200), 'https://bobine.exemple', 'bon');
  egal('connexion 200: message', r.texte, 'Connecté à https://bobine.exemple');
  verifier('connexion 200: ok', r.ok === true && r.statut === 200);
  egal('connexion: URL appelee', appels[0].url, 'https://bobine.exemple/health');
  egal('connexion: Bearer envoye', appels[0].options.headers.Authorization, 'Bearer bon');
  r = await E.tester(faux(401), 'https://bobine.exemple', 'faux');
  egal('connexion 401: message', r.texte, 'Jeton refusé par le serveur');
  verifier('connexion 401: pas ok', r.ok === false && r.statut === 401);
  r = await E.tester(faux('reseau'), 'bobine.exemple', 'bon');
  egal('connexion reseau: message', r.texte, 'Serveur injoignable');
  verifier('connexion reseau: pas ok', r.ok === false && r.statut === 0);
}

async function scenarios() {
  await scenarioConnexion();
  // 1. Sans configuration : ouvre les options, n'envoie rien.
  let etat = { stockage: {}, repondre: function () { throw new Error('fetch ne doit pas partir'); } };
  let { contexte, journal } = creerContexte(etat);
  let resultat = await contexte.BobineFond.envoyer({ url: 'https://www.instagram.com/reel/AAA/' });
  verifier('sans config: pas ok', resultat.ok === false && resultat.raison === 'configuration');
  verifier('sans config: options ouvertes', journal.ouvertures === 1);
  verifier('sans config: aucun appel reseau', journal.requetes.length === 0);
  verifier('sans config: badge ?', journal.badges.indexOf('texte:?') !== -1);
  verifier('sans config: minuteur 2500 ms', journal.minuteurs.length === 1 && journal.minuteurs[0].ms === 2500);

  // 2. Jeton seul sans serveur : configuration incomplete.
  etat = { stockage: { serveur: '', jeton: 'secret' }, repondre: function () { throw new Error('fetch ne doit pas partir'); } };
  ({ contexte, journal } = creerContexte(etat));
  resultat = await contexte.BobineFond.envoyer({ url: 'https://www.instagram.com/reel/AAA/' });
  verifier('serveur vide: configuration incomplete', resultat.ok === false && resultat.raison === 'configuration');

  // 3. Envoi nominal : 202, requete exacte, badge OK.
  etat = {
    stockage: { serveur: 'https://bobine.exemple/', jeton: 'secret' },
    repondre: function () { return Promise.resolve({ status: 202, text: function () { return Promise.resolve('1 lien(s) ajoute(s) a la boite'); } }); }
  };
  ({ contexte, journal } = creerContexte(etat));
  resultat = await contexte.BobineFond.envoyer({ url: 'https://www.facebook.com/watch?v=123' });
  verifier('202: resultat ok', resultat.ok === true && resultat.statut === 202);
  verifier('202: une requete', journal.requetes.length === 1);
  egal('202: URL appelee', journal.requetes[0].url, 'https://bobine.exemple/push');
  egal('202: methode', journal.requetes[0].options.method, 'POST');
  egal('202: en-tete Authorization', journal.requetes[0].options.headers.Authorization, 'Bearer secret');
  egal('202: corps', journal.requetes[0].options.body, 'https://www.facebook.com/watch?v=123');
  egal('202: badge final', dernierBadge(journal), 'texte:OK');
  verifier('202: infobulle avec reponse serveur',
    journal.titres[journal.titres.length - 1].indexOf('1 lien(s) ajoute(s) a la boite') !== -1);
  // Le minuteur efface le badge et remet le titre par defaut.
  journal.minuteurs[journal.minuteurs.length - 1].fn();
  egal('202: badge efface par le minuteur', dernierBadge(journal), 'texte:');
  egal('202: titre remis', journal.titres[journal.titres.length - 1], 'Envoyer à Bobine');

  // 4. 401 : jeton refuse.
  etat = {
    stockage: { serveur: 'https://bobine.exemple', jeton: 'mauvais' },
    repondre: function () { return Promise.resolve({ status: 401, text: function () { return Promise.resolve('jeton manquant ou invalide'); } }); }
  };
  ({ contexte, journal } = creerContexte(etat));
  resultat = await contexte.BobineFond.envoyer({ url: 'https://youtu.be/AAA' });
  verifier('401: pas ok', resultat.ok === false && resultat.statut === 401);
  egal('401: badge !', dernierBadge(journal), 'texte:!');

  // 5. 400 : aucun lien reconnu.
  etat = {
    stockage: { serveur: 'https://bobine.exemple', jeton: 'secret' },
    repondre: function () { return Promise.resolve({ status: 400, text: function () { return Promise.resolve('aucun lien reconnu'); } }); }
  };
  ({ contexte, journal } = creerContexte(etat));
  resultat = await contexte.BobineFond.envoyer({ url: 'https://bobine.exemple/page-sans-video' });
  verifier('400: pas ok', resultat.ok === false && resultat.statut === 400);
  egal('400: badge ?', dernierBadge(journal), 'texte:?');

  // 6. Erreur reseau.
  etat = {
    stockage: { serveur: 'https://bobine.exemple', jeton: 'secret' },
    repondre: function () { return Promise.reject(new Error('Could not resolve host')); }
  };
  ({ contexte, journal } = creerContexte(etat));
  resultat = await contexte.BobineFond.envoyer({ url: 'https://youtu.be/AAA' });
  verifier('reseau: pas ok', resultat.ok === false && resultat.statut === 0);
  egal('reseau: badge X', dernierBadge(journal), 'texte:X');
  verifier('reseau: message dans le titre',
    journal.titres[journal.titres.length - 1].indexOf('Could not resolve host') !== -1);

  // 7. Page interne du navigateur : jamais envoyee.
  etat = { stockage: { serveur: 'https://bobine.exemple', jeton: 'secret' }, repondre: function () { throw new Error('fetch ne doit pas partir'); } };
  ({ contexte, journal } = creerContexte(etat));
  resultat = await contexte.BobineFond.envoyer({ url: 'chrome://extensions' });
  verifier('chrome://: refusee', resultat.ok === false && resultat.raison === 'adresse');
  verifier('chrome://: aucun appel reseau', journal.requetes.length === 0);
  egal('chrome://: badge X', dernierBadge(journal), 'texte:X');

  // 8. L'ecouteur du clic est bien enregistre et transmet l'onglet.
  etat = {
    stockage: { serveur: 'https://bobine.exemple', jeton: 'secret' },
    repondre: function () { return Promise.resolve({ status: 202, text: function () { return Promise.resolve('ok'); } }); }
  };
  ({ contexte, journal } = creerContexte(etat));
  verifier('clic: ecouteur enregistre', typeof journal.ecouteur === 'function');
  journal.ecouteur({ url: 'https://www.tiktok.com/@x/video/1' });
  await new Promise(function (resoudre) { setTimeout(resoudre, 10); });
  verifier('clic: appel declenche', journal.requetes.length === 1);
  egal('clic: corps transmis', journal.requetes[0].options.body, 'https://www.tiktok.com/@x/video/1');
}

scenarios().then(function () {
  const resultat = { total: total, reussis: total - echecs.length, echecs: echecs };
  console.log(JSON.stringify(resultat, null, 2));
  process.exit(echecs.length ? 1 : 0);
}).catch(function (erreur) {
  console.log(JSON.stringify({ total: total, reussis: 0, echecs: [{ nom: 'exception', detail: String(erreur && erreur.stack || erreur) }] }));
  process.exit(1);
});
