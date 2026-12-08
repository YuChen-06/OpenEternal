# OpenEternal

![OpenEternal](../../docs/assets/openeternal-lockup.svg)

[English](../../README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [Português (Brasil)](README.pt-BR.md) · **[Français](README.fr.md)** · [Русский](README.ru.md)

OpenEternal est un outil de gestion de la mémoire personnelle conçu pour fonctionner en local. Il transforme des notes, des fichiers et des exports de conversations en affirmations structurées (`Claim`), reliées à leurs sources (`Evidence`). Un graphe permet d’explorer les liens entre les affirmations. Vous pouvez retrouver vos informations depuis la ligne de commande, l’interface Web ou un serveur MCP pour assistants IA.

OpenEternal est en version alpha et destiné à un usage local par une seule personne. Le démarrage rapide ci-dessous part du code source.

![Application Web OpenEternal avec des données synthétiques](../../docs/assets/openeternal-demo.png)

La base SQLite reste sur votre machine. Si vous choisissez un fournisseur de modèles distant pour l’extraction, les éléments nécessaires à cette opération peuvent lui être transmis.

## Démarrage rapide

Prérequis pour ce parcours : Python 3.11 ou supérieur, `uv`, ainsi que Node.js 24 LTS (24.15 ou supérieur dans la branche 24) et npm pour compiler l’interface Web. Exécutez ces commandes à la racine d’une copie du dépôt à laquelle vous avez accès. Les variables ci-dessous isolent la base de démonstration de vos données habituelles :

```bash
cd web
npm ci
npm run build
cd ..
uv sync --locked --extra web --extra mcp
export OPENETERNAL_DATA_DIR="$PWD/.openeternal/demo"
export OPENETERNAL_DB_PATH="$OPENETERNAL_DATA_DIR/db/openeternal.db"
uv run openeternal init --demo
uv run openeternal claim list --json
OPENETERNAL_ENV=development uv run openeternal serve --host 127.0.0.1
```

La dernière commande désactive l’authentification pour cette démonstration uniquement. Limitez l’accès à la machine locale et n’utilisez que les données d’exemple.

Le client du navigateur ne propose pas encore de saisie de clé API. Lorsque l’authentification est activée, les téléversements et les aperçus de pièces jointes privées nécessitent un client API qui envoie un jeton Bearer.

La liste contient un objet JSON par ligne (JSON Lines). Ouvrez [l’application Web](http://127.0.0.1:8000) ou la [documentation interactive de l’API](http://127.0.0.1:8000/docs). Pour arrêter le serveur, appuyez sur `Ctrl+C`. Pour initialiser la base sans données d’exemple, utilisez `uv run openeternal init`. Seule l’option `--demo` ajoute ces données ; `--no-demo` reste disponible.

Pour consulter la base de démonstration dans un autre terminal, réexportez d’abord les deux variables ci-dessus depuis la racine du dépôt :

```bash
uv run openeternal claim list --json
uv run openeternal recall person --name Alice
```

## Données locales et MCP

Par défaut, la base est enregistrée dans `~/.openeternal/db/openeternal.db`. Vous pouvez définir `OPENETERNAL_DATA_DIR` pour choisir un dossier de données situé dans votre dossier personnel ou dans le dossier courant, et `OPENETERNAL_DB_PATH` pour sélectionner un fichier SQLite précis.

Pour lancer le serveur MCP local via STDIO depuis le dossier du dépôt :

```bash
uv run openeternal mcp serve
```

Consultez le [guide de configuration MCP](../mcp_setup.md) pour les paramètres propres à Codex, Claude Code ou Claude Desktop, ainsi que la [liste des outils MCP](../mcp_tools.md) pour les règles d’approbation des écritures.

Consultez aussi les [instructions Docker](../../README.md#docker-optional). La configuration par défaut n’expose le service que sur l’adresse locale et utilise un volume Docker distinct. Pour essayer l’interface, suivez les instructions de la démo sans authentification et n’utilisez que les données d’exemple.

## Pour aller plus loin

- [Index de la documentation](../README.md)
- [Guide d’utilisation](../USAGE.md)
- [Vue d’ensemble de l’architecture](../architecture/overview.md)
- [Historique des modifications](../CHANGELOG.md)

Projet distribué sous [licence MIT](../../LICENSE).

Composants et ressources Web tiers : [mentions légales](../../web/public/THIRD_PARTY_NOTICES.txt).
