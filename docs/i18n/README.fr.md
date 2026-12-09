# OpenEternal

![OpenEternal](../../docs/assets/openeternal-lockup.svg)

[English](../../README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [Português (Brasil)](README.pt-BR.md) · **Français** · [Русский](README.ru.md)

OpenEternal est un outil de gestion de la mémoire personnelle conçu pour fonctionner en local. Il transforme des notes, des fichiers et des exports de conversations en affirmations structurées (`Claim`), reliées à leurs sources (`Evidence`). Un graphe permet d’explorer les liens entre les affirmations. Vous pouvez retrouver vos informations depuis la ligne de commande, l’interface Web ou un serveur MCP pour assistants IA.

OpenEternal est en version alpha et destiné à un usage local par une seule personne. Le démarrage rapide ci-dessous part du code source.

![Application Web OpenEternal avec des données synthétiques](../../docs/assets/openeternal-demo.png)

La base SQLite reste sur votre machine. Si vous choisissez un fournisseur de modèles distant pour l’extraction, les éléments nécessaires à cette opération peuvent lui être transmis.

## Démarrage rapide

### Installer la version Alpha

Téléchargez le [wheel](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/openeternal-0.2.0-py3-none-any.whl) et le fichier [SHA256SUMS](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/SHA256SUMS) depuis la [préversion immuable v0.2.0 Alpha sur GitHub](https://github.com/YuChen-06/OpenEternal/releases/tag/v0.2.0). Dans le répertoire de téléchargement, activez un nouvel environnement virtuel avec Python 3.11 ou supérieur et calculez l’empreinte du wheel.

```sh
python -m pip hash openeternal-0.2.0-py3-none-any.whl
```

Une fois que le SHA-256 correspond à l’entrée du wheel dans `SHA256SUMS` (`cbcccdc8687734e1ca8412f67e94abeb0da76658f40e84dca2dfedddbcde891a`), installez le wheel local.

```sh
python -m pip install "./openeternal-0.2.0-py3-none-any.whl[web,mcp]"
openeternal --help
```

Pour utiliser uniquement la CLI, omettez `[web,mcp]`. L’option `web` permet de lancer l’application Web fournie avec `openeternal serve`. L’option `mcp` permet de lancer le serveur STDIO local avec `openeternal mcp serve`.

### Installer depuis les sources pour le développement

Pour ce parcours, installez Python 3.11 ou supérieur et `uv`, ainsi que Node.js 24 LTS (24.15 ou supérieur dans la branche 24) et npm pour compiler l’interface Web. Exécutez ces commandes à la racine d’une copie neuve du dépôt, dans un shell dédié à la démonstration.

```bash
cd web
npm ci
npm run build
cd ..
uv sync --locked --extra web --extra mcp
DEMO_DIR="$(mktemp -d "$PWD/.openeternal-demo.XXXXXX")" || exit 1
trap 'rm -rf "$DEMO_DIR"' EXIT
mkdir "$DEMO_DIR/home" || exit 1
export HOME="$DEMO_DIR/home"
unset OPENETERNAL_QDRANT_PATH OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH OPENETERNAL_MCP_CONFIG_PATH
export OPENETERNAL_DATA_DIR="$DEMO_DIR"
export OPENETERNAL_DB_PATH="$DEMO_DIR/db/openeternal.db"
uv run openeternal init --demo
uv run openeternal claim list --json
OPENETERNAL_ENV=development uv run openeternal serve --host 127.0.0.1
```

En mode développement, les routes ordinaires de l’API ignorent l’authentification Bearer. Limitez la démonstration à l’adresse de bouclage et utilisez uniquement les données d’exemple. Le répertoire temporaire est supprimé à la fermeture du shell de démonstration.

Les téléversements et l’accès aux fichiers privés exigent un jeton Bearer valide en développement comme en production. L’application Web ne permet pas de saisir une clé API. Utilisez un client API qui envoie le jeton Bearer pour ces routes de fichiers dans les deux modes, ainsi que pour toutes les routes protégées de l’API en production.

La liste contient un objet JSON par ligne (JSON Lines). Ouvrez [l’application Web](http://127.0.0.1:8000) ou la [documentation interactive de l’API](http://127.0.0.1:8000/docs). Pour arrêter le serveur, appuyez sur `Ctrl+C`. Pour initialiser la base sans données d’exemple, utilisez `uv run openeternal init`. Seule l’option `--demo` ajoute ces données ; `--no-demo` reste disponible.

Une fois le serveur arrêté, vous pouvez consulter la base dans le même shell de démonstration.

```bash
uv run openeternal claim list --json
uv run openeternal recall person --name Alice
```

## Données locales et MCP

Par défaut, la base est enregistrée dans `~/.openeternal/db/openeternal.db`. Vous pouvez définir `OPENETERNAL_DATA_DIR` pour choisir un dossier de données situé dans votre dossier personnel ou dans le dossier courant, et `OPENETERNAL_DB_PATH` pour sélectionner un fichier SQLite précis.

Pour utiliser les données d’exemple dans Codex, Claude Code ou Claude Desktop, suivez le [guide de configuration MCP](../mcp_setup.md) pour que le client lance `openeternal mcp serve` via STDIO. Définissez `OPENETERNAL_DATA_DIR` et `OPENETERNAL_DB_PATH` pour le serveur avec les mêmes chemins de démonstration et gardez le shell de démonstration ouvert pendant l’utilisation. La [liste des outils MCP](../mcp_tools.md) détaille les règles d’approbation des écritures.

Consultez aussi les [instructions Docker](../../README.md#docker-optional). La configuration par défaut n’expose le service que sur l’adresse de bouclage et utilise un volume Docker distinct. Pour essayer l’interface, suivez les instructions de la démonstration en mode développement et utilisez uniquement les données d’exemple.

## Pour aller plus loin

- [Index de la documentation](../README.md)
- [Guide d’utilisation](../USAGE.md)
- [Vue d’ensemble de l’architecture](../architecture/overview.md)
- [Historique des modifications](../CHANGELOG.md)

Projet distribué sous [licence MIT](../../LICENSE).

Composants et ressources Web tiers : [mentions légales](../../web/public/THIRD_PARTY_NOTICES.txt).
