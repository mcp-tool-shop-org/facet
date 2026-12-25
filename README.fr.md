<p align="center">
  <a href="README.ja.md">日本語</a> | <a href="README.zh.md">中文</a> | <a href="README.es.md">Español</a> | <a href="README.md">English</a> | <a href="README.hi.md">हिन्दी</a> | <a href="README.it.md">Italiano</a> | <a href="README.pt-BR.md">Português (BR)</a>
</p>

<!-- mcp-name: io.github.mcp-tool-shop-org/facet -->

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/brand/main/logos/facet/readme.png" alt="facet" width="400">
</p>

<p align="center">
  <a href="https://github.com/mcp-tool-shop-org/facet/actions/workflows/ci.yml"><img src="https://github.com/mcp-tool-shop-org/facet/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT License"></a>
  <a href="docs/experiments/"><img src="https://img.shields.io/badge/record-spec%20%E2%86%92%20report%20%E2%86%92%20ruling-8a6f3f" alt="The record"></a>
  <a href="https://mcp-tool-shop-org.github.io/facet/"><img src="https://img.shields.io/badge/landing%20page-live-2ea043" alt="Landing page"></a>
  <a href="https://m8ven.ai/mcp/mcp-tool-shop-org/facet?s=readme"><img src="https://m8ven.ai/badge/mcp/mcp-tool-shop-org/facet" alt="M8ven Score"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/mcp-tool-shop-org/facet"><img src="https://api.scorecard.dev/projects/github.com/mcp-tool-shop-org/facet/badge" alt="OpenSSF Scorecard"></a>
  <a href="https://www.bestpractices.dev/projects/17748"><img src="https://www.bestpractices.dev/projects/17748/badge" alt="OpenSSF Best Practices"></a>
</p>

<p align="center">
  <strong>A styled 2D concept goes in. A textured 3D asset comes out.</strong><br>
  Local-first — your own GPU, with a metered cloud step where it will not fit<br>
  No non-commercial licence anywhere in the chain
</p>

---

Le style est appliqué **sur l’élément**, dans l’espace de texture, et non pas peint pour chaque vue, puis assemblé par la suite. Fournissez à la séquence une représentation en argile aux formes exagérées, et elle renverra un maillage texturé dont la couleur provient d’une référence stylisée de *ce* maillage, chaque élément que la référence ne pouvait pas voir étant rempli par un pinceau de retouche masqué et une dilatation tenant compte de la surface.

Nommé d’après les deux aspects du problème : les polygones et la surface qu’ils doivent représenter.

## Installation

La route elle-même est un ensemble de scripts locaux que vous exécutez sur les chemins que vous saisissez : clonez le dépôt et lisez [pour commencer](https://mcp-tool-shop-org.github.io/facet/handbook/getting-started/).

**Deux serveurs MCP et une interface en ligne de commande sont fournis sous forme de paquets** : l’index des enregistrements, de sorte qu’un assistant puisse interroger la trace des preuves au lieu de la lire, et le serveur de mesure 3D (ajouté dans v0.4.0 et unifié dans Python 3.11 à 3.14 dans v0.9.0), de sorte que deux éléments mesurés à plusieurs mois d’intervalle passent par un seul chemin de code haché pour la traçabilité.

```bash
npx -y @mcptoolshop/facet              # record index MCP/CLI; zero-prerequisite binary launcher
pip install "facet-mcp[measure-full]"  # facet-mcp + facet-index + all 8 facet-measure tools
pip install "facet-mcp[face]"          # direct LiteRT 478-pt FaceMesh V2, Tier 1-3 FACS & JALI FACE_PMBANK_v1
facet-measure --self-check --json      # check 8-of-8 Open3D tool readiness & SHA-256 hashes
facet-mcp --self-check --json          # check four-leg index certificate without starting stdio
```

*Note sur Linux sans interface graphique (Debian/Ubuntu) :* `open3d 0.20.0` lie les bibliothèques partagées d’exécution qui ne sont pas préinstallées sur les conteneurs minimales — exécutez `sudo apt-get install -y --no-install-recommends libusb-1.0-0 libgl1 libegl1 libx11-6 libidn2-0 libudev1` avant `facet-measure`.

Ajoutez les deux serveurs stdio à la configuration de votre client MCP (`claude_desktop_config.json`, `.mcp.json` ou paramètres de l’IDE) :

```json
{
  "mcpServers": {
    "facet-record": {
      "command": "npx",
      "args": ["-y", "@mcptoolshop/facet"],
      "env": { "FACET_INDEX_DB": "/path/to/facet/docs/index/facet.db" }
    },
    "facet-measure": {
      "command": "facet-measure"
    }
  }
}
```

`facet-mcp` est le serveur MCP stdio qui fonctionne sur l’enregistrement (six outils, avec la vérification à quatre étapes comme surface de santé qui refuse), `facet-index` est l’interface en ligne de commande unique (`build` / `verify` / `q` / `claims`), et `facet-measure` (enregistré comme un script de console dans v0.9.0) est le serveur MCP stdio qui fonctionne sur les huit comparateurs numériques de maillage et de texture 3D. Exécutez `facet-mcp` ou `facet-index` à partir d’un répertoire de travail, ou passez `--db` / `$FACET_INDEX_DB`.

### `facet-mcp` — 6 outils MCP d’enregistrement de décision

Chaque paramètre contient un schéma JSON explicite `description` (`T103`) et chaque outil déclare 4 indices : `ToolAnnotations`.

| Outil | Paramètres | Mutabilité et comportement |
|---|---|---|
| `record_health` | *(aucun)* | En lecture seule. Renvoie l’état de santé du certificat (`SERVING`, `SERVING_STALE` ou `REFUSING`), l’état à quatre étapes par étape et la différence de fraîcheur du corpus. |
| `record_query` | `q: str`, `limit: int = 10` (`1..50`), `table: str = "all"` | En lecture seule. Recherche BM25-classée de SQLite FTS5 dans `"all"` ou dans l’un des éléments `"experiments"`, `"rulings"`, `"handoffs"`, `"claims"`, `"laws"`, `"phenomena"`, `"profile_decisions"`, `"artifacts"`. Refuse si non vérifié. |
| `record_get` | `table: str`, `key: str` | En lecture seule. Recherche d’un seul enregistrement indexé par clé primaire ou `id` renvoyé par `record_query`. |
| `record_claims` | *(aucun)* | En lecture seule. Analyse des affirmations d’état actuelles dans les documents gérés par rapport à la vérité terrain indexée. |
| `record_verify` | *(aucun)* | Écriture idempotente dans un fichier annexe (`<db>.cert.json`). Exécute les quatre étapes de vérification (`determinism`, `independent-count`, `no-dangling-pointers`, `seeded-questions`). |
| `record_build` | *(aucun)* | Reconstruction idempotente de la base de données dérivée (`docs/index/facet.db` + `<db>.cert.json`) à partir du corpus Markdown, suivie immédiatement de la vérification à quatre étapes. |

### `facet-measure` — 8 outils MCP de mesure 3D numérique (mis à jour dans v0.9.0)

`facet-measure` répond à la **partie numérique** d’une comparaison et n’indique jamais si la sortie est correcte. Chaque charge utile contient la version du serveur, le hachage du fichier de l’instrument et un hachage de configuration, et `measure_report` **refuse** de comparer des éléments qui ne correspondent pas, ce qui est la propriété pour laquelle l’ensemble a été conçu.

Vérifié en exécutant une **commande** plutôt que `--help` : un maillage de contrôle renvoie 786 432 faces avec une enveloppe d’identité complète sur une machine qui ne contient pas de répertoire de travail.

| votre Python | `pip install "facet-mcp[measure-full]"` vous donne |
|---|---|
| **3.11 / 3.12 / 3.13 / 3.14** | **Les huit outils** : `open3d>=0.20.0` installe les roues `cp310–cp314` officielles à partir de PyPI |
| **3.15+** (ou `facet-mcp[measure]`) | quatre outils légers (`mesh_stats`, `mesh_topology`, `anchor_check`, `measure_report`) ; les quatre outils Open3D de lancer de rayons/UV renvoient **`4` REFUSÉ** en indiquant `open3d`. |

*⚑ Mis à jour sur place à v0.9.0 (2026-12-19) : via v0.8.3, `open3d 0.19.0` publie uniquement les roues `cp38–cp312` sur PyPI, de sorte que Python 3.13 utilise par défaut 4 des 8 outils, à moins qu’une URL de roue Open3D `main-devel` ne soit installée manuellement ([E31](docs/experiments/E31-ruling.md)).
Les versions ultérieures de `open3d 0.20.0` incluent désormais des roues `cp310–cp314` sur PyPI, ce qui déplace le marqueur vers `python_version < '3.15'`. Notez que l’enveloppe d’identité enregistre toujours le hachage du fichier d’instrument plutôt que les versions des bibliothèques tierces.*

| Outil | Niveau supplémentaire | Paramètres | Instrument et mesure enveloppés |
|---|---|---|---|
| `mesh_stats` | `[measure]` | `glb`, `head_band="0.78,1.00"`, `grid=256`, `curv_samples=4000`, `profile=None` | `verify/mesh_stats.py` — recensement des sommets/faces, aires de silhouette orthogonales, part de polygones de la bande frontale, courbure de la surface. |
| `mesh_topology` | `[measure]` | `mesh: list[str]` | `diagnostics/e14_topology.py` — composants connectés, arêtes de bord/non-manifold, étanchéité, caractéristique d’Euler. |
| `anchor_check` | `[measure]` | `left`, `right`, `label="anchor"` | `verify/anchor_compare.py` — vérification de l’équivalence des octets, des pixels, des tableaux `.npy` ou des données JSON entre les fichiers ou les répertoires d’état. |
| `measure_report` | `[measure]` | `left=None`, `right=None`, `sheet=None` | Différentiel de charge protégé par hachage en mémoire (`left` + `right`, aucune dépendance externe) ou comparaison PNG `verify/gate1_sheet.py` (`sheet`). |
| `reach_ceiling` | `[measure-full]` | `prep`, `cameras=None`, `elevated=None`, `facing_min=0.20`, `margin=1.204`, `aspect="752,1024"`, `fit_axis="height"` | `diagnostics/e08_ceiling.py` — Open3D limite supérieure du lancer de rayons du nombre maximal de texels UV valides accessibles par un anneau de caméra. |
| `thin_extent_curve` | `[measure-full]` | `glb`, `aspect="752,1024"`, `fit_axis="height"`, `margin=1.204`, `yaws="0..315"`, `elevations="0..0"` | `diagnostics/e12_thin_curve.py` — pourcentiles de l’épaisseur des rayons avant/arrière pour `--thin-extent`. |
| `offsurface_rate` | `[measure-full]` | `prep`, `stage1` | `diagnostics/e12_offsurface.py` — part de la peinture de la première étape projetée sur les texels UV invalides ou hors surface. |
| `texel_provenance` | `[measure-full]` | `prep`, `stage1`, `final_atlas`, `final_holes=None`, `glb=None` | `diagnostics/texel_provenance.py` — parts de l’attribution des texels valides `reference` / `brush` / `dilation` (+ répartition par composant). |

*Dans v0.3.1, la roue contenait deux fichiers `.py` et aucun des instruments de mesure, de sorte qu’un serveur de mesure installé n’avait rien à exécuter. Personne ne l’a remarqué pendant quatre versions, car ce dépôt EST le répertoire de travail : l’outil fonctionnait là où il était compilé et n’avait jamais été ailleurs.*

⚠ **`pip install facet-mcp` était défectueux dans toutes les versions publiées jusqu’à v0.3.0, et est corrigé dans v0.3.1.** La roue installe `facet_index` comme un module de premier niveau, de sorte que jusqu’à et y compris v0.3.0, il résolvait l’emplacement de l’enregistrement par rapport à `<venv>/Lib`, qui ne contient ni corpus ni index, et `build`, `claims` et `q` sans `--db` échouaient tous.
**À partir de v0.3.0 ou antérieurement, utilisez le binaire `npx` ci-dessus.**

À partir de v0.3.1, la racine est résolue en **testant l’existence de l’enregistrement** plutôt qu’en supposant qu’il existe : exécutez l’une ou l’autre commande à partir d’un répertoire de travail et elle le trouve ; exécutez-la depuis n’importe quel autre endroit et elle se termine avec **`4` REFUSÉ**, en indiquant les deux répertoires qu’elle a essayés et les deux marqueurs qu’elle a recherchés. `$FACET_INDEX_DB` est maintenant lu par les deux commandes, et il sélectionne l’*index*, et non le *corpus*. Mesuré sur une roue construite à partir de `main` et installée dans un environnement virtuel propre : [E24](docs/experiments/E24-ruling.md).

*Ce bloc a été corrigé deux fois. Il affichait d’abord `pipx install facet-mcp # or the Python package directly`, jusqu’à ce que la relecture de v0.3.0 exécute un **verbe** au lieu de `--help`.
Il indiquait ensuite que la roue « ne fonctionne que pour `q` et `claims` » — **`claims` ne fonctionnait pas non plus**, ce que E24 a découvert en l’exécutant. Les deux corrections figurent dans
[known-defects.md](docs/known-defects.md) avec leurs mesures.*

## État actuel

**Quatre éléments acceptés, répartis dans quatre classes de sujets, sans coût.** Chacun a été validé par le directeur à son propre niveau de zoom — sur le fichier GLB ou sur des feuilles de taille réelle — et non par une métrique qui dépasse un seuil.

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/facet/main/docs/brand/four-accepted-assets.png" alt="Four accepted 3D assets built by facet: Galleon, Dragon, Character (W3), and Garnet Longsword" width="760">
</p>

| sujet | classe | accepté | référence / pinceau / dilatation |
|---|---|---|---|
| **Character (W3)** | humanoïde | [2026-08-04](docs/experiments/E08-ruling-gate0.md) | 68.8 / 4.2 / 27.0 |
| **Galleon** | véhicule, gréement fin | [2026-08-05](docs/experiments/E04-ruling.md) | 36.89 / 6.87 / 56.24 |
| **Dragon** | bête, membranes des ailes | [2026-08-07](docs/experiments/E12-ruling.md) | 44.15 / 3.07 / 52.78 |
| **Longsword** | prop, near-2D, gris sur gris | [2026-08-08](docs/experiments/E14-ruling.md) | 45.25 / 2.07 / 52.68 |

Les données sont constituées de texels valides, et **elles ne sont pas comparables entre les sujets** — un navire
cache la majeure partie de lui-même depuis le niveau des yeux et un animal en cache la moitié. Analysez chaque donnée par rapport à son propre
plafond de portée préenregistré, par rapport auquel elles se situent à **86 à 93 %** : la différence entre
les lignes est géométrique, et non une régression. [Chiffres complets, avec leurs dénominateurs](docs/handbook/subjects.md).

**Un cinquième sujet est en cours de traitement, et il s’agit de la première référence construite en partant de la référence elle-même
(17/08/2026 → 19/08/2026).** A1, « l’archiviste », a été créé à partir d’une référence contenant sa propre recette intégrée, plutôt que d’un concept en argile, et chaque étape depuis lors a été conditionnée par cela : le canon a été validé à **16/16 surfaces** avant même qu’un maillage n’existe, un maillage a été approuvé par le directeur, un lieu a reproduit la référence **pixel pour pixel, trois fois**, un ensemble de huit vues jumelles avec un manifeste sha256 a été accepté, et deux erreurs de contamination nommées ont été mesurées sur un mécanisme avant que quoi que ce soit ne soit modifié. La cuisson a été approuvée le [19/08/2026](docs/experiments/E70-baked-look-report.md) — **en fonction de l’identité et de l’ensemble des éléments, et c’est là toute l’étendue de cette approbation.**

**Ensuite, le pinceau s’est ouvert et il ne dessine que dans les trous.** La première passe a été effectuée avec un angle de lacet de 90 degrés le 19 août 2026 : l’invariance ANDON a affiché **0,014 lv avec la plus grande composante chaude de 0 px** en dehors de la figure, sur les 472 318 px testés, et `commit` a dessiné **3 585 texels**, en remplissant les trous **2 044 423 → 2 040 838**, l’atlas source ayant été revérifié et étant identique, octet par octet. Au niveau du zoom du directeur, le triangle pâle au niveau du col du gilet s’est transformé en prune et la couture apparaît comme un seul vêtement. Il n’a pas inventé un visage, tourné la tête ou peint un deuxième gilet.

**Le résultat méthodologique est plus important que l’actif.** Tout au long de ce processus, la force de ControlNet n’a jamais été modifiée — chaque correction a **éliminé une cause** plutôt que d’exercer une force contre elle. Deux des erreurs étaient des défauts de spécification propres à l’expert, détectés par les équipes d’exécution et par un processus d’examen externe avant qu’un crédit ne soit dépensé, et les deux sont mentionnés dans le rapport avec la mesure qui les a invalidées.

**Il s’agit d’un processus, et non d’un générateur à un seul élément.** Contredisez la spécification sur huit éléments nommés et l’invite gagne **8/8** — ΔE médian de 46,3 contre 6,2 sur cinq éléments de contrôle — tandis que la figure reste la même. La structure est maintenue par le maillage et le contrôle ; les attributs nommés sont liés à l’invite.

**La question du projecteur a été résolue le 16/08/2026** ([E45](docs/experiments/E45-warp-and-aov-kickoff.md)–[E49](docs/experiments/E49-finish-and-cap-kickoff.md)).
Les huit plaques **sont composées** : reconstruites à partir de l’ensemble par vue, en utilisant les poids de bordure × orientation × visibilité, les rendus de l’atlas ont satisfait pour la première fois aux exigences du directeur sur cette voie — deux fois, sur deux processus — à côté d’un atlas dont la voie avait pour effet de détériorer la peinture des plaques. La chaîne qui a permis cela se trouve dans `tools/`
(`emit_view_aovs`, `s3_composite`, `flow_estimate`, `s3_run`, `s3_sheet`,
`atlas_from_aovs`, `twin_mesh_warp`), et a été largement réalisée par le biais d’un processus d’examen externe dont les revendications de calibration nominatives ont été maintenues **vingt fois sur vingt**, chaque élément étant vérifié ici en étant exécuté avant que quoi que ce soit ne valide la construction.

**Le canon est une donnée, et il contrôle la dépense (17 août 2026).** La spécification d’identité a nommé dix-sept éléments ; le flux de travail qui a généré les jumeaux a nommé seize éléments ; la valeur par défaut du profil, une nouvelle exécution, a nommé six éléments. Rien ne les reliait, de sorte que quatre arcs ont corrigé la composition en aval de la peinture qui était incorrecte à la source. Le canon est maintenant une base de données indexée sur la **surface** — une liste d’éléments ne peut pas vous montrer ce qui manque, et un occupant nullable transforme un trou en une ligne — et `canon_gate` s’exécute **à l’intérieur** des outils qui créent une génération, avant que le répertoire de sortie n’existe. Une génération dont l’invite ne couvre pas le canon approuvé est refusée et rien n’est écrit.

**Il s’agit d’un routeur, et il est configuré pour être sécurisé.** Il associe un sujet à son fichier canonique, couvre une invite dans les **deux** sens et contient une portée. **Un outil qui crée une dépense et qui ne dispose d’aucun canon ne fonctionne pas en douceur — il refuse.** La solution pour un sujet qui n’en a réellement pas est basée sur un recensement et ne peut pas être utilisée par un sujet qui en a : `--no-canon --subject GALLEON` procède et s’annonce ; `--no-canon --subject W3` est
**refusé**, car W3 a des surfaces. Cela ferme la case à cocher par construction plutôt que par convention, et cela est important car la forme précédente — `if args.canon:` — a permis au PowerShell expédié de passer la barrière en silence.

**La deuxième direction est celle qui détecte un défaut réel.** Vérifier que l’invite *contient* le canon permet de trouver une invite peu précise. Vérifier que tout dans l’invite *est* du canon permet de trouver une phrase qui nomme quelque chose que le personnage n’a pas — et il y en avait une dans la valeur par défaut en direct : **`gold necklace`**, que ce dépôt avait déjà mesurée comme nommant incorrectement la médaille en or de la ceinture, *"et l’élément survit par accident."* Une invite qui couvre cette phrase et qui y est ajoutée renvoie maintenant `missing: 0` et refuse de toute façon, en nommant la clause.

```
canon_gate 1.0.0  census  (occupancy is not ratification)
subject      named   occupancy   ratified   prof_hit surfaces
W3              19       24/24      24/24       5/19 canon/w3.surfaces.json
GALLEON         13           -          -      11/13 NONE
DRAGON          11           -          -      10/11 NONE
LONGSWORD        5         5/5        5/5        4/5 canon/longsword.surfaces.json
E10-LAYER        1           -          -          - NONE
LOGO             0           -          -          - NONE
A1              10       16/16      16/16      10/10 canon/a1.surfaces.json
```

`prof_hit 5/19` est un **échantillon délibérément laissé cassé** : il s’agit de la valeur par défaut en direct qu’une exécution utiliserait réellement, de sorte que la première `--profile character.json` est censée s’arrêter. La réparation de la chaîne supprimerait la preuve.

**Et il existe une feuille de calcul, car les quatre sujets qui n’ont pas de canon ne vont pas se déplacer tout seuls.** Elle émet chaque surface qu’un sujet *implique* — donc un trou est une ligne avant que quiconque ne l’ait nommé — transforme un fichier IDENTITY.md en un inventaire, transporte les joints par paires pour confirmer et réserve des emplacements de portée par vue. Il est **structurellement incapable de remplir un occupant**, et c’est la propriété pour laquelle il est testé : une phrase toxique qui arrive avec une surface déjà attribuée n’est pas écrite. La génération d’un canon est un humain qui suit une référence ; la feuille de calcul ne fait que rendre cette démarche moins coûteuse et plus complète.

**La limite de la scène est définie, plutôt que laissée à la découverte.** Elle vérifie les phrases du canon validé dans les deux sens, dans une certaine mesure. Elle ne vérifie pas les paraphrases ou les synonymes — une correspondance sémantique placerait un modèle à l’intérieur d’une scène, ce que ce dépôt refuse en principe — ni les éléments par vue tant qu’une portée de vue n’est pas déclarée, ni si un matériau nommé se trouve sur la surface *correcte*. Des emplacements de portée existent et leurs listes de surfaces sont vides : les remplir est une tâche humaine, comme remplir les emplacements. Quatre sujets ont un fichier IDENTITY.md et aucun fichier JSON de surfaces — ce qui a été laissé inachevé plutôt que généré sans parcourir la référence.

**Le nombre d’éléments qu’une invite peut contenir est mesuré, et il n’atteint pas le canon.** La documentation évalue chaque élément d’invite supplémentaire en fonction de son impact sur la présence des éléments, sur une plage bien inférieure à la nôtre, de sorte qu’une équipe Opus a demandé si les plaques déjà payées pouvaient le déterminer. **Elles ne le peuvent pas, et la raison est structurelle** — aucun élément du corpus ne maintient sa phrase constante alors que le nombre qui l’entoure varie *et* qu’il est possible qu’il soit absent. Ce qu’elles donnent, c’est une limite unilatérale, à partir de cinq invites sur une caméra avec un contrôle, un masque et une graine identiques : sur une échelle d’éléments de **10 → 17**, le nombre supprimé n’a **rien** enlevé à ce qui était présent à 10, tandis qu’un changement d’identité à *zéro* a déplacé l’intervalle de calibration complet. **Le canon de W3 demande 19, et le corpus n’y parvient jamais**
([E55](docs/experiments/E55-density-vs-identity-report.md)). Le studio imprime les trois
nombres qui sont combinés — 24 surfaces d’invite, 25 vérifications requises, 19 éléments uniques — de sorte qu’un nombre de couverture n’est jamais cité par rapport à une mesure du nombre d’éléments.

**Un sixième sujet a été utilisé pour répondre à une question différente, et il a renvoyé un résultat négatif (22/09/2026).** Un garde-corps pour `ai-rpg-stage` a été reconstruit pour tester ce qui se passe *après* la peinture — pose et accessoires — et il se reconstruit correctement, puis **échoue à l’auto-rigging.** Quatre causes potentielles ont été éliminées par mesure plutôt que par argument : entrée non texturée, nombre de composants, topologie du maillage et la pose. **Le discriminateur n’est pas identifié**, et [`canon/BASE-FIGURE.md`](canon/BASE-FIGURE.md) contient
le tableau de ce qui a été essayé tout en refusant de nommer une cause — car la seule cause que ce dépôt a nommée, la séparation du bras au torse, a été invalidée dans la même heure par une vraie pose en A qui a échoué à une *plus grande* séparation qu’une pose qui a réussi.

**Ce qui en ressort, c’est un contrat de taille et deux scènes.** Chaque reconstruction que ce processus effectue est ramenée à une valeur normalisée de **1,002 sur son axe le plus long** — mesurée sur quatre éléments non liés, avec trois décimales — de sorte qu’un maillage d’accessoire n’a aucune échelle réelle et qu’un bouclier de radiateur chargé tel quel est une porte de 1,8 m. La taille réelle d’un accessoire est désormais déclarée une seule fois en millimètres, stockée à côté du fichier et vérifiée plutôt que supposée (`tools/prop_scale.py`, unité de scène **1,0 = 1,8 m**). Un accessoire qui *touche* une figure à un seul sommet n’est pas conservé, de sorte que la scène de contact signale une distance minimale **et une zone de contact** (`tools/verify/prop_contact.py`) — l’élément qui a déclenché cela a touché à 0,00072 sur 97 points sur 624 510 et n’était manifestement pas en prise. Et le résultat d’un auto-rig est désormais lu plutôt que supposé : `tools/verify/rig_report.py` nomme les articulations, compare le maillage en tant qu’*ensemble* plutôt qu’en tant que nombre, et indique si le skinning est présent.

**Une main à six doigts a atteint une feuille acceptée après avoir traversé quatre scènes qui ne pouvaient pas voir les mains.** Le directeur l’a trouvé en regardant. La clause 7 du canon — cinq doigts par main — existe parce que la clause 2 l’a causée, et les mains sont désormais un élément d’acceptation lors de son zoom, plutôt qu’une chose sur laquelle les métriques étaient silencieuses.

## Le processus

```
  styled 2D concept ╌╌► clay prep ╌╌╮   ← CANDIDATE hop, walked once. Not a route
                                    ╎     stage. Everything below it is the route.
                                    ▼
form-exaggerated clay concept ──► image-to-3D ──► weld ──► density allocation
                                                             │
                    cull what no camera can see ◄────────────┘
                                 │
                                 ▼
       twins, generated from THIS mesh ──► project ──► brush the holes ──► fill
```

Étape par étape, avec la justification de chaque étape : **[le manuel](docs/handbook/index.md).**

**Le saut en pointillés est nouveau et est délibérément non solide.** La première case de la voie a toujours affiché *concept en argile*, et jusqu’à présent, rien ici n’en a créé un — chaque argile est arrivée à la main et a été hachée en cours de route. Un outil concept→argile existe maintenant et sa première paire a été testée à pleine échelle : la pose, les bracelets de poignet, le médaillon de ceinture et l’ourlet déchiré ont tous été pris en compte ; la masse de la crinière n’a pas été prise en compte ; la fuite de couleur a été mesurée sur toute la trame à **C\* p99.9 = 13,15** avec un fond parfaitement achromatique. **Ce que cette paire ne peut pas montrer, c’est si le maillage revient meilleur**, ce qui est la seule question qui le favorise, il reste donc un candidat avec ses preuves enregistrées : **[préparation du concept](docs/concept-prep.md).**

## Ce qui le fait fonctionner

Six observations, chacune nécessitant une expérience et chacune généralisant au-delà du
sujet qui l’a produite. [La version longue, avec les mesures](docs/findings.md).

- **La forme d’abord, le style ensuite.** Les outils de reconstruction interprètent le bruit de surface comme de la géométrie. Une argile propre, semblable à une sculpture, avec des plans délibérément exagérés, donne un meilleur résultat en termes de topologie qu’un sprite stylisé ; le jumeau stylisé est généré en parallèle et sert de référence de couleur.
- **Définissez le visage, obtenez un visage.** Un cadrage en buste ajoute **3,1 à 4,5 fois** plus de polygones à la tête, et la différence est structurelle : paupières séparées, sillon du sourcil, cavités nasales modélisées, et non un flou plus prononcé.
- **Les jumeaux appartiennent à un maillage, et non à un personnage.** Réutilisez un jumeau sur différents maillages et la couverture se réduit de **62 % à 22,7 %**, car les bras se projettent dans l’espace vide à côté du modèle. Générez des jumeaux à partir du maillage que vous allez texturer, à chaque fois.
- **L’identité appartient à l’invite.** Un élément canonique non mentionné dans l’invite apparaît par erreur et disparaîtra de la même manière, ce qui est mesurable : on a constaté que des genouillères dorées n’apparaissaient dans l’image que par le biais du bruit dans un fichier ControlNet corrompu.
- **Demandez à la géométrie, et non à un seuil.** Le remplacement d’un masque clé par la silhouette exacte du lancer de rayons a amélioré la couverture de référence de **28,4 % à 39,1 %** de texels valides, de manière strictement additive, sans diffusion, sans utilisation du GPU. La technique de masquage basée sur la médiane des coins a échoué **quatre** fois ici et est abandonnée : un dégradé peint, un rendu d’argile en nuances de gris, un arrière-plan d’atelier éclairé d’un modèle de diffusion, et une référence de diffusion dont les propres coins s’étendent sur L\* 48,1 à 81,1. ⚠ La forme est toujours présente dans un produit, `tools/verify/gate_mesh.py`, qui échantillonne un seul coin : elle est nommée ici plutôt que gérée discrètement.
- **Supprimez ce qu’aucune caméra ne peut voir, à partir de l’atlas et jamais du maillage.** 49 % des texels de l’atlas sont invisibles de l’extérieur ; l’exclusion de ces faces réduit l’interpolation de **68 %**. L’exclusion plutôt que la suppression rend l’échec impossible au lieu de simplement détectable.

## Ce qui n’est pas résolu

Nommées et mesurées, en première page plutôt que dans une note de bas de page. [Toutes, situées dans le code](docs/known-defects.md).

- **Certaines zones de surface visibles sont mappées à l’espace de l’atlas, mais aucune n’est jamais écrite lors du processus de « bake »**, et elles sont affichées en noir par défaut, sans aucune modification. Le système de « bake » de Blender utilise un échantillonnage au centre des texels. Par conséquent, un triangle qui ne chevauche aucun centre de texel reste vide. Ses propres développeurs
[ont identifié ce mécanisme et ont intégré une correction](https://projects.blender.org/blender/blender/pulls/161752)
deux semaines après la version à partir de laquelle toutes les mesures ont été effectuées. Il s’agit d’une propriété de la trajectoire, et non d’un objet spécifique : mesurée sur un actif, **non mesurée sur les quatre autres**.
- **La bande de bordure représente 0,00 % de la référence de l’étape 1** sur les huit caméras. L’acier sur un fond gris se trouve exactement au seuil défini. La combinaison permet de récupérer 55,72 %.
- **Les joints des motifs ne sont pas uniformisés par défaut (l’option `--seam-sigma` a été ajoutée dans v0.9.0).** Sur les rendus historiques enregistrés, une limite de provenance présente une variation de texture **5,5 fois** supérieure à la normale ; la zone que le directeur a identifiée présente une variation de **9,5 fois** supérieure. ⚑ **Mis à jour le v0.9.0 :**
`texpass_iter.py commit --seam-sigma <float>` fournit désormais une uniformisation régulière par île
en utilisant une interpolation gaussienne de Shepard pour l’offset tonal sur les nouveaux texels (en conservant
`0.000000` delta sur les texels déjà stylisés et en réduisant les variations de bordure synthétiques de `>75%`
dans `T105`, tandis que `selftest` s’exécute désormais dans un répertoire temporaire isolé afin que les arbres `--state`
restent identiques en termes d’octets dans `T104`) ; les versions par défaut restent non uniformisées pour assurer la cohérence lors de la relecture historique.
- **L’uniformisation par défaut de l’atlas se propage entre les îles non liées (`--island-bounded` et
`--surface-aware` disponibles).** Dans le cadre de l’uniformisation par défaut héritée, 74,9 % des texels uniformisés
prennent leur couleur d’une autre île, avec une distance médiane de 0,177 sur une figure de 1,0 de hauteur. ⚠
**Cette part se trouve dans les texels de l’atlas et ne constitue pas une affirmation sur ce qu’une caméra voit** : l’uniformisation représente 26,95 % de l’atlas et **4,95 % des pixels de la figure rendus**, soit un rapport de 0,18.
Les motifs sont présents dans de grands graphiques, les trous dans de petits, de sorte qu’un texel uniformisé est peu coûteux en termes d’espace d’affichage. ⚑ **Mis à jour le v0.9.0 :** `texpass_finalize.py --island-bounded` limite l’uniformisation de l’atlas à l’étape 1
strictement à `valid & ~grown` sans chevauchement avant l’uniformisation à 16 étapes (éliminant ainsi le débordement entre les zones dans `T105`, ainsi que `--surface-aware`, en utilisant un remplissage 3D du voisin le plus proche).
- **⚑ Le défaut qui détermine l’acceptation est lié au MOTIF, et non à un remplissage** — les zones
qui affichent la couleur d’un autre matériau, ce que les statistiques de « speckle » ne peuvent pas détecter. Mesuré de trois manières différentes, lors de trois sessions dans trois espaces : **91,05 % `reference`, avec un enrichissement de 0,99**, ce qui correspond exactement au taux de base ; la même classe, dans le vert du tissu, **68,46 % `reference`** ; et sur une fine bande, les propres texels peints de la surface, **18,77 %**, sont contaminés par rapport à **5,55 %** de son remplissage d’uniformisation.
Le remplissage s’effectue correctement à partir du voisin peint le plus proche, et ce voisin est déjà incorrect. Le mélange lui-même est une division en deux bandes non documentée
(`M + gaussian_blur_σ16(B − M)`) qui mesure **la pire des quatre** alternatives sur les mêmes points.
- **⚑ Une face peinte présente des bandes, et c’est cette propriété qui est prise en compte pour l’acceptation de l’actif.** La face jumelle de A1 est une surface continue ; le « bake » est divisé en bandes verticales de différentes nuances de pêche. `project_twins` est **le gagnant remporte tout** : une caméra remporte chaque texel sans partage en fonction du poids de la face, en tenant compte de la propriété plutôt qu’en faisant une moyenne, et la face est visible depuis la vue avant et les deux quarts à 45°, ce qui **présente une différence de valeur de peau de R 13,0 / G 13,9 / B 18,3** sur la zone acceptée. Partout où deux graphiques UV sur la face sont la propriété de caméras différentes, la différence se manifeste sous la forme d’une démarcation nette, de sorte que **les bandes sont des limites d’îles, et non de la saleté** — et pas non plus de la classe des trous gris. **Le pinceau ne peut pas corriger cela structurellement** : `commit` écrit uniquement dans les texels de trou et les texels stylisés sont figés. Deux solutions sont proposées, mais aucune n’est retenue : laisser la vue avant posséder toute la bande de la tête, ou un mélange de joints **autorisé à réécrire la peau stylisée**, ce que aucune étape de cette trajectoire ne peut faire actuellement.
La moyenne pondérée est déjà accumulée dans l’outil et l’atlas mélangé existe déjà sur le disque ; personne ne l’a mis à la disposition du directeur. **Cela était présent sur la feuille à partir de laquelle le « bake » a été approuvé**, et l’approbation couvrait l’identité et l’ensemble des vêtements — un défaut ouvert sur un artefact accepté n’est pas une contradiction, mais le compte rendu ne doit pas indiquer qu’une approbation couvre une propriété qui n’a pas été évaluée.
- **Les vues ne sont jamais indépendantes, ce qui limite toute correction de mélange.** Pour chaque groupe de défauts, **100 % des faces avec deux caméras ou plus ont toutes ces caméras dans un angle de 90°** (médiane de 45°), et 21 % des faces présentant des défauts sont vues par une seule caméra. Les vues adjacentes, soumises à des contrôles presque identiques, échouent ensemble, de sorte que les gains multi-vues publiés par la photogrammétrie ne se traduisent pas directement ici.
- **Chaque reconstruction sur cette trajectoire est une coquille creuse à double paroi**, les parois mesurant environ deux voxels. Aucune condition volumétrique n’est valide sur l’une d’elles.
- **Les plaques présentent des différences aux limites des matériaux non nommés, et le canon est l’élément clé** (16-08-2026). La déformation intérieure de la surface vers le maillage a été mesurée à **3,5–11,1 px en médiane** sur les huit vues, par rapport aux médianes de silhouette de 1,2–3,0 ; chaque région que le directeur a encerclée — coupe de la manche, main, dessus de la botte — est un joint de matériau que l’invite de génération n’a jamais nommé. ⚠ **CORRIGÉ le 17-08-2026, et la correction affine la conclusion.**
Il était écrit : « l’invite enregistrée contient six éléments », mais il s’est avéré qu’elle fusionne deux fichiers différents. Le flux de travail qui a généré les jumeaux mentionne **16/17**, ne manquant que la prise ; le *profil par défaut du pinceau* en mentionne six. Les deux sont vrais, et la phrase contenait une seule affirmation fausse. Ce qui est important et qui reste valable : la prise, le gantelet, le jambier et la main apparaissent **zéro** fois dans l’invite de 16 phrases, car **aucun élément pour eux n’existe dans le canon**. Une invite complète ne peut toujours pas nommer une main qui n’a jamais été spécifiée.
✅ **CLÔTURÉ le 17-08-2026** — la liste des surfaces est parcourue, remplie et **24/24 sont validées**, et la porte refuse désormais une invite qui ne la couvre pas.
- **4,65 à 5,57 % des texels valides sont des surfaces qu’aucune caméra à anneau plat ne peut voir** — elles ne passent pas le test de profondeur dans aucune vue, aucune trajectoire de projection ne peut les peindre, et le pipeline livré les a recouvert avec l’uniformisation aveugle aux îles qui a créé les marques sombres. Elles ont besoin d’une politique (matériau neutre, pinceau ou acceptation), et non d’une correction ([rapport E49](docs/experiments/E49-finish-and-cap-report.md)).
- **Polygones colorés plats sur les feuilles de qualité acceptée** — la seule classe ouverte du directeur. ⚠ **L’hypothèse du passage de remplissage est RÉFUTÉE (17-08-2026).** Le remplissage orphelin est inférieur à son propre taux de base au niveau du défaut (0,27), les zones se trouvent à 90 à 99 % sur des texels peints ordinaires, et le même défaut est présent dans un rendu construit à partir d’un atlas qui précède la correction dont il est accusé. Il a plutôt été retracé jusqu’à sa source : le jumeau de la vue de rendu est propre à cet endroit, et une **vue différente** possède 97/115 pixels de défaut avec un angle de 0,68 contre 0,60. La zone angulaire est un **artefact de diffusion** et la couleur est une réelle différence de vue sur une surface qui a déjà été nommée, de sorte qu’une régénération du jumeau n’est pas justifiée par le fait que « le défaut se trouve dans les jumeaux ».
⚠ **Et la correction que cette page proposait est également RÉFUTÉE (17-08-2026).** Il était écrit : « un compositeur préférant la vue cible est la correction à portée de main et ne coûte rien. » Le compositeur existait déjà et était déjà la valeur par défaut ; mesuré par rapport au classificateur plat sur les images fixes d’une exécution enregistrée, la priorité à la cible **augmente** le nombre à la cible nommée (38 → 40) et l’augmente considérablement à deux autres (23 → 64, 36 → 110), devenant ainsi *plus* cohérent. Le mécanisme : **la forme est la propriété, la couleur ne l’est pas.** L’olive est la propre peinture de la vue 6 d’une surface que la vue 6 peint correctement, de sorte qu’à la cible 6 — où la priorité à la cible signifie *préférer la vue 6* — la politique maximise exactement la peinture dont le défaut est constitué. **Une politique de propriété ne peut pas corriger une différence de couleur entre les vues sur une surface correctement attribuée**, ce qui retire la famille plutôt qu’un seul de ses membres ([E52](docs/experiments/E52-target-first-flats-ruling.md)). Ce qui reste est une question de peinture, et cela coûte une génération. *Texte supprimé, conservé conformément à la règle des corrections : « îles orphelines de la taille de simples triangles, remplies à plat à partir d’échantillons de jumeaux adjacents à la limite, pris avec la silhouette non érodée ».

- **Une reconstruction qui ne générera pas automatiquement un squelette, sans aucun discriminateur connu.** Parmi les six sujets, l’un se reconstruit correctement et échoue à la génération automatique du squelette. L’entrée est sans texture, le nombre de composants, la topologie du maillage et la pose sont éliminés par mesure, et la cause pour laquelle ce dépôt *a* donné ce nom a été falsifiée dans la même heure, de sorte que le tableau reste sans indication. L’utilisation d’un squelette qui existe déjà présente une limite mesurée plutôt qu’une solution : environ 20 degrés de rotation du bras restent corrects, environ 110 degrés déforment les épaules, et la fixation rigide de la plaque [ne la répare pas](docs/tools.md) — les trois tentatives de réparation ont été mesurées et les trois ont échoué.
- **Aucun accessoire n’a été monté et accepté.** Le contrat de taille et la porte de contact existent et sont testés sur des maillages synthétiques à une distance connue. Rien n’a encore été placé dans une main et validé lors du zoom du réalisateur, et tant que cela ne se produit pas, la porte est un instrument sans point d’ancrage sur un actif réel.

## Comment ce dépôt est utilisé

La rigueur est aussi importante que le processus, et elle existe pour une raison : une série précédente a comporté dix sessions, chacune évaluant ses propres résultats et rédigeant des conclusions que la session suivante a considérées comme des faits établis. Rien dans cette boucle n’était vérifiable.

- **Spécifications avant le travail, rapport après, conclusion en dernier** — et la session qui conçoit une
expérience n’évalue jamais ses propres résultats. Soixante-quatorze expériences sont disponibles dans
[les archives](docs/experiments/).
- **Les corrections sont appliquées en place, à côté de la mesure qui les a invalidées**, et non sous forme de
suppressions discrètes. Six affirmations héritées ont été invalidées lors de la session initiale, et
les six sont toujours lisibles à côté de ce qui les a remplacées.
- **Les échecs restent dans le dépôt avec leur raison.** [`tools/superseded/`](docs/tools.md)
n’est pas une archive — n’importe qui peut exécuter ces outils et les voir échouer de la même manière.
- **Un résultat négatif est un succès total**, rapporté et clôturé plutôt que modifié pour atteindre un
chiffre.
- **Les tests sont liés au commit qui touche le code** — 1 592 tests collectés sur deux niveaux, avec
une intégration continue basée sur les chemins pour les 1 535 tests hermétiques.
- **Les archives sont consultables.** Un index SQLite + FTS5 sur l’ensemble de la série, vérifié sur
quatre axes. Il a trouvé un nombre de conclusions erroné dans le texte à trois endroits, en comptant
les archives elles-mêmes.

## Où tout se trouve

| Document | Ce qu’il couvre |
|---|---|
| **[Le manuel](docs/handbook/index.md)** | le guide — le parcours étape par étape, les sujets, le système de profil |
| **[Accessoires et squelettes](docs/handbook/props-and-rigs.md)** | l’étape suivant la peinture : le sujet qui ne procédera pas automatiquement à la création d’un squelette, et les deux contrats qui font d’un accessoire un accessoire |
| **[Préparation du concept](docs/concept-prep.md)** | le prototype de préparation en argile : son parcours de test 0, son placement et l’élément de licence qu’il ouvre |
| **[Le registre](docs/experiments/)** | soixante-quatorze expériences : spécifications, rapport, conclusions et chaque prédiction énoncée avant la mesure |
| **[Ce que le parcours a appris](docs/findings.md)** | les conclusions durables et les règles durement acquises, en intégralité |
| **[État de chaque outil](docs/tools.md)** | ce qui fonctionne, ce qui est obsolète et les preuves pour chacun |
| **[Défauts connus](docs/known-defects.md)** | tout ce qui n’a pas été résolu, mesuré et localisé dans le code |
| **[Le déroulement, tel qu’il s’est produit](docs/arc-history.md)** | l’historique chronologique, avec les corrections intactes |
| **[CLAUDE.md](CLAUDE.md)** | comment travailler ici — les rôles, les règles et ce que chacun coûte |

## Position concernant la licence

Chaque étape s’exécute localement et est compatible avec les licences commerciales : Pixal3D (MIT), TRELLIS.2 (MIT),
VAST-AI/UniRig (MIT), SDXL (OpenRAIL++), MV-Adapter (open), open3d (Apache-2.0),
ai-edge-litert / MediaPipe FaceLandmarker V2 (Apache-2.0), spandrel (MIT),
RealESRGAN anime6B (BSD-3), Blender, numpy, scipy, trimesh. Dans v0.12.0–v0.12.4,
`tools/character_backends.py` applique cette matrice de licences commerciales mécaniquement,
en association avec `tools/pbr_calibrate.py` (étalonnage de la rugosité diélectrique),
`tools/albedo_delight.py` (amélioration par séparation de fréquences),
`tools/rigid_armor_weights.py` (peau géodésique rigide et à paroi DC signée),
`tools/semantic_binding.py` + `tools/face_landmarks_478.py` + `tools/face_muscle_rig.py` +
`tools/semantic_asset_adapters.py` + `tools/face_mocap_bake.py` (`semantic_binding_v1`,
478 points FaceMesh V2, rig facial/oral de niveau 1 à 3 et JALI de 1 200 octets `FACE_PMBANK_v1`),
et `tools/cumesh_preflight.py` (Blackwell `sm_120` `CuMesh` spike/VRAM static preflight).

Exclu délibérément, avec la raison : **nvdiffrast** (non commercial — appliqué ici par un mécanisme de sécurité structurel, et non par une attestation), **Hunyuan3D-Paint** (licence invalide dans l’UE, le Royaume-Uni et la Corée du Sud), **MVPaint** et **TEXGen** (aucune licence), et **UltraSharp / SUPIR / StableSR** (améliorateurs non commerciaux).

**La limite de l’affirmation, indiquée plutôt que laissée à la découverte.** Elle décrit le **parcours enregistré** — les étapes du diagramme ci-dessus, à partir de image-to-3D. L’étape candidate de préparation de la forme en amont exécute actuellement une API cloud fermée dont les conditions, ce dépôt **n’a pas vérifiées**, de sorte qu’aucune affirmation de licence ici ne couvre un actif créé à partir de l’une de ses formes. Il s’agit d’un élément ouvert avec un chemin nommé pour le résoudre : le modèle local correct en termes de licence est **Qwen-Image-Edit (Apache-2.0)**, et **FLUX.1-Kontext [dev] est exclu pour les mêmes raisons que nvdiffrast** — poids non commerciaux. Les deux sont vérifiés par rapport au catalogue de modèles du studio plutôt que rappelés ; le raisonnement se trouve dans [la préparation du concept](docs/concept-prep.md).

## Modèle de confiance et de menace

facet s’exécute entièrement sur votre propre machine — chaque outil est un script que vous exécutez sur des chemins que vous tapez, de sorte que la question pertinente n’est pas *quelles sont les autorisations demandées par cette application*, mais *que font ces scripts sur votre machine*. La réponse est fournie par la mesure, chaque cycle pouvant être réexécuté ; la politique complète se trouve dans [SECURITY.md](SECURITY.md) :

- **Données concernées :** maillages, textures, images et JSON sur le disque local, aux chemins que vous indiquez dans la ligne de commande. De plus, `docs/index/facet.db`, qui est *dérivé* — il ne contient rien qui n’était pas déjà un fichier dans ce dépôt, et `facet_index.py build` le régénère à partir de zéro.
- **Données NON concernées :** aucune information d’identification, jamais. Rien ici ne lit, ne stocke ou ne transmet de jeton, de clé ou de mot de passe, et rien de tel n’est présent dans l’arborescence — recherche effectuée pour les clés préfixées par le fournisseur, les PAT GitHub, les jetons Slack, les ID de clé AWS, les blocs de clé privée, les jetons porteurs et les affectations `api_key`/`password` en ligne, **zéro correspondance**, aucun fichier de type information d’identification suivi.
- **Pas de télémétrie.** Aucune donnée n’est collectée ni envoyée. Il n’y a pas d’option de désactivation car il n’y a rien à désactiver.
- **Échange réseau :** parmi les 188 scripts Python sous `tools/`, seuls deux ouvrent un socket — `restylize_views.py` et `texpass_brush.py` — et les deux appellent une API HTTP ComfyUI à `--host`, **par défaut `127.0.0.1:8188`** (`brush_cloud_step.py` et `e12_pair_cloud_step.py` créent des JSON de flux de travail local sans ouvrir de sockets, et les serveurs publiés `facet-mcp` / `facet-measure` ne font aucune communication réseau).
- **Autorisations :** utilisateur ordinaire. Pas d’élévation, pas d’installation de service, pas d’écriture dans les paramètres système ou le registre.

Trois arêtes vives sont mises en évidence plutôt que niées, car une note de sécurité qui se contente d’énumérer des garanties n’est pas un modèle de menace : les **opérations sur les fichiers ne sont pas exécutées dans un environnement isolé** dans les scripts de recherche non publiés (un script écrit où que ses arguments l’indiquent) ; les **scripts et transcriptions d’expériences historiques enregistrent les chemins d’accès aux postes de travail** — les points d’entrée de routage actifs (`reconstruct_mesh.py`, `sr_views.py`, `diagnostics/e32_route_preprocess.py`, `texpass_loop.ps1`) résolvent désormais `$FACET_MODELS`, `$FACET_ASSETS`, `$FACET_PYTHON` et `$BLENDER` et échouent en cas d’absence de définition (`T104`), avec une sortie `4` (`REFUSED`), tandis que 112 occurrences historiques dans 24 scripts de relecture sous `tools/` conservent les chemins d’accès à la provenance `E:\AI\...` ; et les **défaillances inattendues se manifestent sous forme de traces Python dans les scripts de recherche non publiés**, sans passerelle `--debug`. Les arrêts intentionnels sont des messages `ANDON:` qui contiennent la mesure qui les a déclenchés. C’est le contrat de l’instrument de recherche, et [SHIP_GATE.md](SHIP_GATE.md) enregistre précisément le moment où il cesse d’être suffisant — ce qui est le cas pour les trois commandes `facet-mcp` qui *installent* (`facet-index`, `facet-mcp`, `facet-measure`) : elles renvoient `0` (ok) / `1` (erreur utilisateur) / `2` (erreur d’exécution) — et, puisque [E22](docs/experiments/E22-ruling.md), **`4` REFUSÉ** pour une passerelle déclenchée ou une branche défaillante `verify`, avec un refus accompagné d’une description structurée de l’échec, indiquant l’étape suivante plutôt qu’une trace ([E21](docs/experiments/E21-cli-contract-report.md)).

**De plus, les paramètres de ces trois commandes ne peuvent plus être supprimés.** Chaque signal ANDON dans…
facet installe `raise` ; une instruction `assert` minimale est une instruction `python -O` qui est supprimée silencieusement.
et 87 des portes de ce dépôt pouvaient être désactivées à l’aide d’une variable d’environnement jusqu’à E22.
les a convertis. Les mesures ont été effectuées avant et après la conversion, sur la même porte, dans quatre modes d’interprétation.
**Et puisque [E23](docs/experiments/E23-route-gates-report.md), les portes ne le sont pas non plus.
l’itinéraire qui a permis de découvrir les quatre sites retenus, avec ses 57 sites répartis dans douze
les outils, convertis en simples opérations sur les fichiers, sans qu’aucun test n’ait jamais été exécuté sur eux, chacun d’eux désormais
refusant l’exécution sous `-O` et `PYTHONOPTIMIZE=1`, ainsi que sous un interpréteur standard.
**De plus, comme [E25](docs/experiments/E25-ruling.md), la classe est fermée.** Elle compte **133 sites**.
dans 43 fichiers : il s’agit des instruments de mesure qui ont permis d’obtenir les données probantes pour les quatre…
actifs acceptés supérieurs à — convertir de la même manière, ce qui porte le total de `raise` à **278**.
Il ne reste qu’un seul et unique ANDON `assert`, sans aucun accessoire, quelque part sous `tools/` :
`superseded/texpass_thin_mask.py`, qui n’est **jamais** converti, car ces outils sont
on a garde afin que n’importe qui puisse les exécuter et constater qu’ils échouent de la même manière. Le reste est enregistré.
**par son nom** dans la suite de tests, de sorte qu’une future opération de nettoyage ne pourra pas le supprimer sans modifier le fichier.
tester intentionnellement.

**État du support :** ce dépôt est développé en mode ouvert, sur une seule plateforme, par un seul responsable et une paire d’experts et d’exécutants qui se relaient. `main` est le seul état pris en charge. Il n’y a pas de canal de publication, pas de politique de rétroportage et pas de SLA — à la place, il y a le registre : chaque affirmation est placée à côté du code qui la produit, et [docs/experiments](docs/experiments/) contient les spécifications, le rapport et la décision pour chacun.

## Exigences

Blender 5.x, Python 3.11+ avec `numpy`, `scipy`, `trimesh`, `open3d`, `Pillow`, `spandrel`, `torch`. Une installation locale de ComfyUI n’est nécessaire que pour le pinceau de retouche. Développé avec un RTX 5090 ; la marge de VRAM est plus importante que la vitesse brute.

**Architecture de l’environnement.** La suite, les outils MCP servis (`facet-mcp` et `facet-measure`, les 8 outils via `open3d>=0.20.0` avec Python 3.11–3.14) et chaque exécution de mesure dans un environnement Python 3.11–3.14 verrouillé (`uv.lock`). Sur les postes de travail exécutant `TRELLIS.2` + `CuMesh` / `FlexGEMM` / `o_voxel` extensions CUDA (telles que Python 3.13 + `torch` CUDA `sm_120`), les reconstructions s’exécutent dans `$FACET_MODELS/trellis2-env` (ou un chemin explicite `-Python` / `--trellis-repo`).

L’intégration continue exécute le sous-ensemble hermétique de la suite sur **ubuntu-latest / Python 3.12** avec
des installations fixes (`.github/workflows/ci.yml`) ; le niveau des artefacts nécessite les arbres enregistrés sous `E:\AI\training`, qui ne sont pas dans git, de sorte que l’intégration continue les désélectionne par conception.
Localement, `python -m pytest` exécute les **1 592** tests et `python -m pytest -m "not artifacts"`
exécute les **1 535** tests reproduits par l’intégration continue.

---

<!-- mcp-name: io.github.mcp-tool-shop-org/facet -->
<p align="center">
  Built by <a href="https://mcp-tool-shop.github.io/">MCP Tool Shop</a>
</p>
