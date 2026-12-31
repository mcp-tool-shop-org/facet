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

[Observez un personnage reconstitué marcher et courir](https://mcp-tool-shop-org.github.io/facet/#crossing) · [Examinez le transfert du modèle](https://mcp-tool-shop-org.github.io/facet/handbook/crossing/)

Le style est appliqué **sur l’actif**, dans l’espace de texture, et non pas peint pour chaque vue, puis assemblé par la suite. Si vous fournissez une forme exagérée en argile comme entrée, il renvoie un maillage texturé dont la couleur provient d’une référence stylisée de ce maillage, et tout ce que la référence ne pouvait pas voir est rempli par un pinceau de retouche masqué et une dilatation tenant compte de la surface.

Nommé d’après les deux aspects du problème : les polygones et la surface qu’ils doivent couvrir.

## Installation

Le script lui-même est un ensemble de scripts locaux que vous exécutez sur des chemins que vous tapez : clonez le dépôt et lisez [comment démarrer](https://mcp-tool-shop-org.github.io/facet/handbook/getting-started/).

**Deux serveurs MCP et une interface en ligne de commande sont fournis sous forme de paquets** : l’index des enregistrements, afin qu’un assistant puisse interroger la chaîne de preuves au lieu de la lire, et le serveur de mesure 3D (ajouté dans v0.4.0 et unifié dans Python 3.11 à 3.14 dans v0.9.0), afin que deux actifs mesurés à plusieurs mois d’intervalle passent par un seul chemin de code haché en fonction de leur provenance.

```bash
npx -y @mcptoolshop/facet              # record index MCP/CLI; zero-prerequisite binary launcher
pip install "facet-mcp[measure-full]"  # facet-mcp + facet-index + all 8 facet-measure tools
pip install "facet-mcp[face]"          # direct LiteRT 478-pt FaceMesh V2, Tier 1-3 FACS & JALI FACE_PMBANK_v1
facet-measure --self-check --json      # check 8-of-8 Open3D tool readiness & SHA-256 hashes
facet-mcp --self-check --json          # check four-leg index certificate without starting stdio
```

*Note pour Linux sans interface graphique (Debian/Ubuntu) :* `open3d 0.20.0` lie les bibliothèques partagées d’exécution qui ne sont pas préinstallées dans les conteneurs minimalistes : exécutez `sudo apt-get install -y --no-install-recommends libusb-1.0-0 libgl1 libegl1 libx11-6 libidn2-0 libudev1` avant `facet-measure`.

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

`facet-mcp` est le serveur MCP stdio qui accède à l’enregistrement (six outils, dont la vérification à quatre étapes qui sert de surface de contrôle), `facet-index` est l’interface en ligne de commande unique (`build` / `verify` / `q` / `claims`), et `facet-measure` (enregistré en tant que script de console dans v0.9.0) est le serveur MCP stdio qui accède aux huit comparateurs numériques de maillage et de texture 3D. Exécutez `facet-mcp` ou `facet-index` à partir d’un répertoire de travail, ou transmettez `--db` / `$FACET_INDEX_DB`.

### `facet-mcp` — 6 outils MCP d’enregistrement de décision

Chaque paramètre comporte un schéma JSON explicite `description` (`T103`) et chaque outil déclare 4 indicateurs : `ToolAnnotations`.

| Outil | Paramètres | Mutabilité et comportement |
|---|---|---|
| `record_health` | *(aucun)* | En lecture seule. Renvoie l’état de santé du certificat (`SERVING`, `SERVING_STALE` ou `REFUSING`), l’état des quatre étapes par branche et le delta de vétusté du corpus. |
| `record_query` | `q: str`, `limit: int = 10` (`1..50`), `table: str = "all"` | En lecture seule. Recherche BM25-classée de SQLite FTS5 dans `"all"` ou dans l’un des éléments `"experiments"`, `"rulings"`, `"handoffs"`, `"claims"`, `"laws"`, `"phenomena"`, `"profile_decisions"`, `"artifacts"`. Refuse si non vérifié. |
| `record_get` | `table: str`, `key: str` | En lecture seule. Recherche d’un point dans une seule ligne indexée à l’aide d’une clé primaire ou de `id` renvoyé par `record_query`. |
| `record_claims` | *(aucun)* | En lecture seule. Analyse des affirmations de l’état actuel dans les documents gérés par rapport à la vérité terrain indexée. |
| `record_verify` | *(aucun)* | Écriture idempotente dans un fichier annexe (`<db>.cert.json`). Exécute les quatre étapes de vérification (`determinism`, `independent-count`, `no-dangling-pointers`, `seeded-questions`). |
| `record_build` | *(aucun)* | Reconstruction idempotente de la base de données dérivée (`docs/index/facet.db` + `<db>.cert.json`) à partir du corpus Markdown, suivie immédiatement de la vérification à quatre étapes. |

### `facet-measure` — 8 outils MCP de mesure 3D numériques (mis à jour dans v0.9.0)

`facet-measure` répond à la **partie numérique** d’une comparaison et n’indique jamais si la sortie est correcte. Chaque charge utile contient la version du serveur, le hachage du fichier de l’instrument et un hachage de configuration, et `measure_report` **refuse** de comparer si les éléments ne correspondent pas, ce qui est la propriété pour laquelle tout cela existe.

Vérifié en exécutant un **verbe** plutôt qu’en utilisant `--help` : un maillage de contrôle renvoie 786 432 faces avec une enveloppe d’identité complète sur une machine qui ne contient pas de répertoire de travail.

| votre Python | `pip install "facet-mcp[measure-full]"` vous donne |
|---|---|
| **3.11 / 3.12 / 3.13 / 3.14** | **les huit outils** : `open3d>=0.20.0` installe les roues officielles `cp310–cp314` à partir de PyPI |
| **3.15+** (ou `facet-mcp[measure]`) | quatre outils légers (`mesh_stats`, `mesh_topology`, `anchor_check`, `measure_report`) ; les quatre outils de lancer de rayons/UV Open3D renvoient **`4` REFUSÉ** et nomment `open3d`. |

*Mis à jour sur place dans v0.9.0 (19 décembre 2026) : via v0.8.3, `open3d 0.19.0` publie uniquement les roues `cp38–cp312` sur PyPI, de sorte que Python 3.13 utilise par défaut 4 des 8 outils, à moins qu’une URL de roue Open3D `main-devel` ne soit installée manuellement ([E31](docs/experiments/E31-ruling.md)). Les versions ultérieures de `open3d 0.20.0` incluent désormais des roues `cp310–cp314` sur PyPI, ce qui déplace le marqueur vers `python_version < '3.15'`. Notez que l’enveloppe d’identité enregistre toujours le hachage du fichier de l’instrument plutôt que les versions des bibliothèques tierces.*

| Outil | Niveau supplémentaire | Paramètres | Instrument et mesure enveloppés |
|---|---|---|---|
| `mesh_stats` | `[measure]` | `glb`, `head_band="0.78,1.00"`, `grid=256`, `curv_samples=4000`, `profile=None` | `verify/mesh_stats.py` — recensement des sommets/faces, aires de silhouette orthogonales, part des polygones de la bande frontale, courbure de la surface. |
| `mesh_topology` | `[measure]` | `mesh: list[str]` | `diagnostics/e14_topology.py` — composantes connexes, arêtes de bord/non-manifold, étanchéité, caractéristique d’Euler. |
| `anchor_check` | `[measure]` | `left`, `right`, `label="anchor"` | `verify/anchor_compare.py` — vérification de l’équivalence des octets, des pixels, des tableaux `.npy` ou des données JSON entre les fichiers ou les répertoires d’état. |
| `measure_report` | `[measure]` | `left=None`, `right=None`, `sheet=None` | Comparaison de charge utile protégée par hachage en mémoire (`left` + `right`, aucune dépendance externe) ou comparaison PNG `verify/gate1_sheet.py` (`sheet`). |
| `reach_ceiling` | `[measure-full]` | `prep`, `cameras=None`, `elevated=None`, `facing_min=0.20`, `margin=1.204`, `aspect="752,1024"`, `fit_axis="height"` | `diagnostics/e08_ceiling.py` — limite supérieure Open3D du lancer de rayons du nombre maximal de texels UV valides accessibles par un anneau de caméra. |
| `thin_extent_curve` | `[measure-full]` | `glb`, `aspect="752,1024"`, `fit_axis="height"`, `margin=1.204`, `yaws="0..315"`, `elevations="0..0"` | `diagnostics/e12_thin_curve.py` — pourcentiles de l’épaisseur des rayons avant/arrière pour `--thin-extent`. |
| `offsurface_rate` | `[measure-full]` | `prep`, `stage1` | `diagnostics/e12_offsurface.py` — part de la peinture de la première étape projetée sur les texels UV invalides ou hors surface. |
| `texel_provenance` | `[measure-full]` | `prep`, `stage1`, `final_atlas`, `final_holes=None`, `glb=None` | `diagnostics/texel_provenance.py` — parts `reference` / `brush` / `dilation` d’attribution de texels valides (+ répartition par composant). |

*Dans v0.3.1, la roue contenait deux fichiers `.py` et aucun des instruments de mesure, de sorte qu’un serveur de mesure installé n’avait rien à exécuter. Personne ne s’en est rendu compte pendant quatre versions, car ce dépôt EST le répertoire de travail : l’outil fonctionnait là où il était construit et n’avait jamais été ailleurs.*

⚠ **`pip install facet-mcp` était défectueux dans toutes les versions publiées jusqu’à v0.3.0, et est corrigé dans v0.3.1.** La roue installe `facet_index` en tant que module de premier niveau, de sorte que jusqu’à et y compris v0.3.0, il résolvait l’emplacement de l’enregistrement par rapport à `<venv>/Lib`, qui ne contient ni corpus ni index, et `build`, `claims` et `q` sans `--db` échouaient tous. **Sur v0.3.0 ou une version antérieure, utilisez le binaire `npx` ci-dessus.**

À partir de v0.3.1, la racine est résolue en **vérifiant l’existence de l’enregistrement** plutôt qu’en supposant qu’il existe : exécutez l’une ou l’autre commande à partir d’un répertoire de travail et elle le trouvera ; exécutez-la depuis n’importe quel autre endroit et elle renverra **`4` REFUSÉ**, en indiquant les deux répertoires qu’elle a essayés et les deux marqueurs qu’elle a recherchés. `$FACET_INDEX_DB` est maintenant lu par les deux commandes, et il sélectionne l’*index*, et non le *corpus*. Mesuré sur une roue construite à partir de `main` et installée dans un environnement virtuel propre : [E24](docs/experiments/E24-ruling.md).

*Ce bloc a été corrigé deux fois. Il affichait initialement `pipx install facet-mcp # or the Python package directly`, jusqu'à ce que la lecture de v0.3.0 exécute un **verbe** au lieu de `--help`.
Il indiquait ensuite que la roue « ne fonctionne que pour `q` et `claims` » — **`claims` ne fonctionnait pas non plus**, ce que E24 a découvert en la testant. Les deux corrections figurent dans
[known-defects.md](docs/known-defects.md) avec leurs mesures.*

## Où cela en est

**Quatre éléments acceptés, répartis dans quatre classes de sujets, sans coût.** Chacun a été validé
par le directeur, selon ses propres paramètres — sur le GLB ou sur des feuilles de format standard — et non en fonction d’un seuil.

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/facet/main/docs/brand/four-accepted-assets.png" alt="Four accepted 3D assets built by facet: Galleon, Dragon, Character (W3), and Garnet Longsword" width="760">
</p>

| sujet | classe | accepté | référence / brosse / dilatation |
|---|---|---|---|
| **Character (W3)** | humanoïde | [2026-08-04](docs/experiments/E08-ruling-gate0.md) | 68.8 / 4.2 / 27.0 |
| **Galleon** | véhicule, gréement fin | [2026-08-05](docs/experiments/E04-ruling.md) | 36.89 / 6.87 / 56.24 |
| **Dragon** | bête, membranes des ailes | [2026-08-07](docs/experiments/E12-ruling.md) | 44.15 / 3.07 / 52.78 |
| **Longsword** | accessoire, near-2D, gris sur gris | [2026-08-08](docs/experiments/E14-ruling.md) | 45.25 / 2.07 / 52.68 |

Les données sont constituées de texels valides, et **elles ne sont pas comparables entre les sujets** — un navire
cache la majeure partie de lui depuis le niveau des yeux et un animal en cache la moitié. Évaluez chaque élément par rapport à son propre
plafond de portée préenregistré, par rapport auquel ils atteignent **86 à 93 %** : la différence entre
les lignes est la géométrie, et non une régression. [Chiffres complets, avec leurs dénominateurs](docs/handbook/subjects.md).

**Un cinquième sujet est en cours de traitement, et c’est le premier élément construit en commençant par la référence
(2026-08-17 → 2026-08-19).** A1, « l’archiviste », a été créé à partir d’une référence contenant sa
propre recette intégrée, plutôt que d’un concept en argile, et chaque étape ultérieure a été validée en fonction de cela : le canon a été ratifié avec **16/16 surfaces** avant qu’un maillage n’existe, un maillage a été approuvé par le
directeur, un environnement a reproduit la référence **pixel par pixel, trois fois**, un
ensemble de huit vues jumelles a été accepté avec un manifeste sha256, et deux erreurs de contamination nommées ont été
mesurées pour chaque mécanisme avant que quoi que ce soit ne soit modifié. La cuisson a été approuvée
[2026-08-19](docs/experiments/E70-baked-look-report.md) — **en fonction de l’identité et de l’ensemble des vêtements, et c’est la totalité de la portée de cette approbation.**

**Ensuite, la brosse s’est ouverte et elle ne dessine que dans les trous.** La première passe a été effectuée avec un angle de lacet de 90 sur
2026-08-19 : l’invariance ANDON a affiché **0,014 lv avec la plus grande composante chaude de 0 px**
en dehors de la figure, sur 472 318 px testés, et `commit` a dessiné **3 585 texels**, comblant les trous
**2 044 423 → 2 040 838**, l’atlas source ayant été revérifié et étant identique, octet par octet. Au
niveau de zoom du directeur, le triangle pâle au niveau du col du gilet s’est assombri et la couture
semble être une seule pièce. Il n’a pas créé de visage, tourné la tête ou peint un deuxième gilet.

**Le résultat méthodologique est plus important que l’élément.** Tout au long de ce processus, la
force de ControlNet n’a jamais été modifiée — chaque correction a **supprimé une cause** plutôt que d’appliquer
une force. Deux des erreurs étaient des défauts de spécification propres à l’expert, détectés par
les postes d’exécution et par un canal d’examen externe avant qu’un coût ne soit engagé, et les deux sont nommés
dans le registre avec la mesure qui les a corrigées.

**Il s’agit d’un pipeline, et non d’un générateur à un seul caractère.** Contredisez la spécification sur
huit éléments nommés et la requête l’emporte **8/8** — ΔE médian de 46,3 contre 6,2 sur cinq
éléments de contrôle maintenus — tandis que la figure reste la même. La structure est maintenue par le maillage et
le contrôle ; les attributs nommés sont liés à la requête.

**La question du projecteur a été close le 2026-08-16** ([E45](docs/experiments/E45-warp-and-aov-kickoff.md)–[E49](docs/experiments/E49-finish-and-cap-kickoff.md)).
Les huit plaques **composent** : reconstruites à partir de l’ensemble par vue, en utilisant
des poids de bordure × de face × de visibilité, l’atlas a validé les critères d’acceptation du directeur pour la première fois sur cette voie — deux fois, sur deux arcs — à côté d’un
atlas dont la voie avait pour effet de détruire la peinture, et les plaques sont en accord. La chaîne qui a permis cela est disponible dans `tools/`
(`emit_view_aovs`, `s3_composite`, `flow_estimate`, `s3_run`, `s3_sheet`,
`atlas_from_aovs`, `twin_mesh_warp`), et a été largement réalisée par le biais d’un canal d’examen externe
dont les revendications d’étalonnage nominatives ont été maintenues **vingt fois sur vingt**, chacune étant
vérifiée ici en l’exécutant avant que quoi que ce soit ne fasse confiance à la construction.

**Le canon est une donnée, et il conditionne la dépense (2026-08-17).** La spécification d’identité
a nommé dix-sept éléments ; le flux de travail qui a généré les jumeaux en a nommé seize ; la configuration par défaut, une nouvelle exécution, en a nommé six. Rien ne les reliait, de sorte que quatre arcs
ont corrigé la composition en aval de la peinture qui était incorrecte à la source. Le canon est maintenant une
base de données indexée sur **surface** — une liste d’éléments ne peut pas vous montrer ce qui manque, et un
champ nullable transforme un trou en une ligne — et `canon_gate` s’exécute **à l’intérieur** des outils qui
créent une génération, avant que le répertoire de sortie n’existe. Une génération dont la requête ne couvre pas le canon validé est refusée et rien n’est écrit.

**Il s’agit d’un routeur, et il est configuré pour être sûr.** Il résout un sujet dans son fichier canon, couvre
une requête dans les **deux** sens et contient une portée. **Un outil qui crée une dépense et qui ne reçoit pas de canon ne procède pas en douceur — il refuse.** La solution pour un sujet qui n’en a réellement pas est basée sur un recensement et ne peut pas être utilisée par un sujet qui en a :
`--no-canon --subject GALLEON` procède et s’annonce ; `--no-canon --subject W3` est
**refusé**, car W3 a des surfaces. Cela ferme la case à cocher par construction plutôt que par convention, et cela est important car la forme précédente — `if args.canon:` — a permis au
pilote expédié PowerShell de passer la porte en silence.

**La deuxième direction est celle qui détecte un défaut réel.** Vérifier que la requête
*contient* le canon permet de trouver une requête peu précise. Vérifier que tout dans la requête *est* du canon
permet de trouver une phrase qui nomme quelque chose que le personnage n’a pas — et il y en avait une dans
la configuration active : **`gold necklace`**, que ce dépôt avait déjà mesurée comme nommant incorrectement
le médaillon de ceinture en or, *"et l’élément survit par accident."* Une requête qui inclut cette phrase renvoie maintenant `missing: 0` et refuse de toute façon, en nommant la clause.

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

`prof_hit 5/19` est un **échantillon délibérément cassé** : il s’agit de la configuration active qu’une exécution
utiliserait réellement, de sorte que le premier `--profile character.json` est censé s’arrêter. La réparation
de la chaîne supprimerait la preuve.

**Et il existe une feuille de travail, car les quatre sujets qui n’ont pas de modèle canonique ne vont pas se déplacer
d’eux-mêmes.** Elle émet pour chaque surface l’« essence » qu’implique un sujet — ainsi, un trou est une ligne avant
que quiconque ne l’ait nommé — et transforme un fichier IDENTITY.md en un inventaire, associe les éléments par paires pour
confirmer, et réserve des emplacements pour chaque vue. Elle est **structurellement incapable de remplir un
espace**, et c’est cette propriété qui est testée : une phrase toxique qui arrive alors qu’une surface a déjà été attribuée n’est pas prise en compte. La création d’un modèle canonique est une action humaine qui consiste à utiliser une référence ;
la feuille de travail ne fait que rendre cette action plus simple et complète.

**La limite de la porte est définie, plutôt que laissée à la découverte.** Elle vérifie les phrases du modèle canonique validé dans les deux sens, à une échelle donnée. Elle ne vérifie **pas** les paraphrases ou les
synonymes — une correspondance sémantique placerait un modèle à l’intérieur d’une porte, ce que ce dépôt refuse en principe — ni les éléments par vue tant qu’une échelle de vue n’est pas déclarée, ni si un matériau nommé se trouve sur la *bonne* surface. Les emplacements d’échelle existent et leurs listes de surfaces sont vides : les remplir est une action humaine, comme remplir des espaces. Quatre sujets ont un fichier IDENTITY.md et aucun fichier JSON de surfaces — ce qui est laissé inachevé plutôt que généré sans avoir utilisé la référence.

**Le nombre d’éléments qu’une requête peut contenir est mesuré, et il n’atteint pas le modèle canonique.** La documentation fixe le prix de chaque élément de requête ajouté, en fonction de la probabilité que les éléments apparaissent, sur une plage bien inférieure à la nôtre, de sorte qu’une requête Opus a demandé si les éléments déjà payés pouvaient suffire. **Ils ne peuvent pas, et la raison est structurelle** — aucun élément du corpus ne conserve sa phrase constante pendant que le nombre qui l’entoure varie *et* qu’il peut être absent. Ce qu’ils fournissent, c’est une limite unilatérale, à partir de cinq requêtes pour une caméra avec un contrôle, un masque et une graine identiques : sur une échelle d’éléments de **10 → 17**, le nombre supprimé n’a **rien** changé par rapport à ce qui était présent à 10, tandis qu’un changement d’identité à *zéro* a déplacé l’intervalle d’étalonnage complet. **Le modèle canonique de W3 demande 19 éléments, et le corpus n’y parvient jamais**
([E55](docs/experiments/E55-density-vs-identity-report.md)). Le studio affiche les trois
nombres qui sont combinés — 24 surfaces de requête, 25 vérifications requises, 19 éléments uniques — de sorte qu’un nombre de couverture n’est jamais comparé à une mesure du nombre d’éléments.

**Un sixième sujet a participé pour répondre à une question différente et a obtenu un résultat négatif (2026-09-22).** Un garde-frontière pour `ai-rpg-stage` a été reconstitué pour tester ce qui se passe
*après* l’application de la peinture — les poses et les accessoires — et il se reconstruit correctement, puis **échoue à l’auto-rigging**. Quatre causes potentielles ont été éliminées par mesure plutôt que par argument : entrée non texturée, nombre de composants, topologie du maillage et la pose. **Le discriminateur n’est pas identifié**, et [`canon/BASE-FIGURE.md`](canon/BASE-FIGURE.md) contient
le tableau de ce qui a été essayé tout en refusant de nommer une cause — car la seule cause que ce dépôt a nommée, la séparation du bras au torse, a été invalidée dans la même heure par une vraie pose en A qui a échoué avec une *plus grande* séparation qu’une pose qui a réussi.

**Ce qui en ressort, c’est un contrat de taille et deux portes.** Chaque reconstruction que cette méthode effectue est ramenée à une valeur normalisée de **1,002 sur son axe le plus long** — mesurée sur quatre éléments non liés, avec trois décimales — de sorte qu’un maillage d’accessoire n’a aucune échelle réelle et qu’un bouclier de radiateur chargé tel quel est une porte de 1,8 m. La taille réelle d’un accessoire est maintenant déclarée une seule fois en millimètres, stockée à côté du fichier et vérifiée plutôt que supposée (`tools/prop_scale.py`, unité de scène **1,0 =
1,8 m**). Un accessoire qui *touche* une figure à un seul sommet n’est pas pris en compte, de sorte que la porte de contact signale une distance minimale **et une zone de contact** (`tools/verify/prop_contact.py`) — l’élément qui a déclenché cela a touché à 0,00072 sur 97 points sur 624 510 et n’était manifestement pas en prise. Et le résultat d’un auto-rig est maintenant lu plutôt que supposé :
`tools/verify/rig_report.py` nomme les articulations, compare le maillage en tant qu’*ensemble* plutôt qu’en tant que nombre, et indique si le skinning est présent.

**Une main à six doigts a atteint une feuille acceptée après avoir franchi quatre portes qui ne pouvaient pas voir les mains.**
Le directeur l’a trouvé en regardant. La clause 7 du modèle canonique — cinq doigts par main — existe parce que la clause 2 l’a causée, et les mains sont maintenant un élément d’acceptation à son niveau de zoom plutôt qu’une chose sur laquelle les mesures étaient silencieuses.

## L’itinéraire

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

Étape par étape, avec la justification de chaque étape : **[le manuel](docs/handbook/index.md)**.

**Le saut en pointillés est nouveau et est délibérément non solide.** La première case de l’itinéraire affiche toujours *concept en argile*, et jusqu’à présent, rien ici n’en a créé : chaque argile est arrivée à la main et a été hachée en cours de route. Un outil concept→argile existe maintenant et sa première paire a été testée à pleine échelle : la pose, les bracelets de poignet, le médaillon de ceinture et l’ourlet déchiré ont été pris en compte ; la masse de la crinière n’a pas été prise en compte ; la fuite de couleur a été mesurée sur toute l’image à **C\* p99.9 = 13,15** avec un fond parfaitement achromatique. **Ce que cette paire ne peut pas montrer, c’est si le maillage revient en mieux**, ce qui est la seule question qui le favorise, il reste donc un candidat avec ses preuves enregistrées :
**[préparation du concept](docs/concept-prep.md)**.

## Ce qui le fait fonctionner

Six conclusions, chacune d’entre elles nécessitant une expérience et chacune d’entre elles s’appliquant au-delà du sujet qui l’a produite. [La version longue, avec les mesures](docs/findings.md).

- **La forme d’abord, le style ensuite.** Les outils de reconstruction interprètent le bruit de surface comme de la géométrie. Une argile propre, semblable à une sculpture, avec des plans délibérément exagérés, donne un meilleur résultat en termes de topologie qu’un sprite stylisé ; le jumeau stylisé est généré en parallèle et devient la référence de couleur.
- **Définir le visage, obtenir un visage.** Un cadrage en buste ajoute **3,1 à 4,5 fois** plus de polygones à la tête, et la différence est structurelle : paupières séparées, sillon du sourcil, cavités nasales modélisées, et non un flou plus prononcé.
- **Les jumeaux appartiennent à un maillage, et non à un personnage.** Réutilisez un jumeau sur différents maillages et la couverture se réduit de **62 % à 22,7 %**, car les bras se projettent dans l’espace vide à côté du modèle. Générez des jumeaux à partir du maillage que vous allez texturer, à chaque fois.
- **L’identité appartient à l’invite.** Un élément canonique non mentionné dans l’invite apparaît par erreur et disparaîtra de la même manière, ce qui est mesurable : on a constaté que des genouillères dorées n’apparaissaient dans l’image que par le biais du bruit dans un fichier ControlNet corrompu.
- **Demandez à la géométrie, et non à un seuil.** Le remplacement d’un masque clé par la silhouette exacte obtenue par lancer de rayons a amélioré la couverture de référence de **28,4 % à 39,1 %** de texels valides, de manière strictement additive, sans diffusion, sans utilisation du GPU. La technique de masquage basée sur la médiane des coins a échoué **quatre** fois ici et est abandonnée : un dégradé peint, un rendu d’argile en nuances de gris, un arrière-plan d’atelier éclairé d’un modèle de diffusion, et une référence de diffusion dont les propres coins s’étendent sur L\* 48,1 à 81,1. ⚠ La forme est toujours présente dans un produit, `tools/verify/gate_mesh.py`, qui échantillonne un seul coin : elle est nommée ici plutôt que gérée discrètement.
- **Supprimez ce qu’aucune caméra ne peut voir, à partir de l’atlas et jamais du maillage.** 49 % des texels de l’atlas sont invisibles de l’extérieur ; l’exclusion de ces faces réduit l’interpolation de **68 %**. L’exclusion, plutôt que la suppression, rend l’échec impossible au lieu de simplement le rendre détectable.

## Ce qui n’est pas résolu

Nommé et mesuré, sur la page d’accueil plutôt que dans une note de bas de page. [Tous, situés dans le code](docs/known-defects.md).

- **Certaines zones de la surface visible sont mappées sur l’espace de l’atlas, mais aucune n’est jamais écrite lors du processus de « bake »**, et elles sont affichées en noir par défaut, sans aucune modification. Le système de « bake » de Blender utilise un échantillonnage au centre des texels, de sorte qu’un triangle qui ne chevauche aucun centre de texel reste vide — ses propres développeurs
[ont identifié ce mécanisme et ont intégré une correction](https://projects.blender.org/blender/blender/pulls/161752)
deux semaines après la version à partir de laquelle toutes les mesures ont été effectuées. Il s’agit d’une propriété de la trajectoire,
et non d’un objet spécifique : mesurée sur un actif, **non mesurée sur les quatre autres**.
- **La bande de texture prend 0,00 % de la référence de l’étape 1** sur les huit caméras — l’acier sur un fond gris se trouve exactement au seuil défini. La combinaison permet de récupérer 55,72 %.
- **Les joints des textures ne sont pas lissés par défaut (l’option `--seam-sigma` a été ajoutée dans v0.9.0).** Sur
les rendus historiques enregistrés, une limite de provenance présente une variation de texture ordinaire de **5,5×** ; la zone que le directeur a identifiée présente une variation de **9,5×**. ⚑ **Mis à jour le v0.9.0 :**
`texpass_iter.py commit --seam-sigma <float>` fournit désormais une régularisation par île
et un décalage tonal de la limite de Shepard gaussienne sur les nouveaux texels (en conservant
`0.000000` delta sur les texels déjà stylisés et en réduisant les étapes de limite synthétiques de `>75%`
dans `T105`, tandis que `selftest` s’exécute désormais dans un répertoire temporaire isolé afin que les arbres `--state`
restent identiques en octets dans `T104`) ; les versions par défaut restent non lissées pour assurer la cohérence lors de la relecture historique.
- **Le lissage par inondation de l’atlas par défaut provoque un débordement entre les îles non liées (`--island-bounded` et
`--surface-aware` disponibles).** Dans le cadre du lissage par inondation par défaut hérité, 74,9 % des texels lissés
prennent leur couleur d’une autre île, avec une distance médiane de 0,177 sur une figure de 1,0 de hauteur. ⚠
**Cette part se trouve dans les texels de l’atlas et ne constitue pas une affirmation sur ce que voit une caméra** : le lissage
représente 26,95 % de l’atlas généré et **4,95 % des pixels de la figure rendus**, soit un rapport de 0,18×.
La peinture se trouve dans de grands graphiques, les trous se trouvent dans de petits graphiques, de sorte qu’un texel lissé est peu coûteux dans l’espace d’affichage. ⚑ **Mis à jour le v0.9.0 :** `texpass_finalize.py --island-bounded` limite le lissage de l’atlas de la phase 1
strictement à `valid & ~grown` sans chevauchement avant le lissage de 16 étapes (éliminant le débordement entre les zones dans `T105` ainsi que le remplissage 3D du voisin le plus proche dans `--surface-aware`).
- **⚑ Le défaut qui détermine l’acceptation est lié à la PEINTURE, et non à un remplissage** — les régions
qui arborent la couleur d’un autre matériau, ce que aucune statistique de « speckle » ne peut détecter. Mesuré de trois manières différentes par
trois sessions dans trois espaces : **91,05 % `reference`, avec un enrichissement de 0,99×**, ce qui correspond parfaitement
au taux de base ; la même classe dans le vert du tissu représente **68,46 % `reference`** ; et sur une fine bande, les
propres texels peints de la surface représentent **18,77 %** de contamination par rapport à **5,55 %** pour le remplissage du lissage.
Le remplissage s’effectue correctement à partir du voisin peint le plus proche, et ce voisin est déjà
incorrect. Le mélange lui-même est une division à deux bandes non documentée
(`M + gaussian_blur_σ16(B − M)`) qui mesure **la pire des quatre** alternatives sur les mêmes
points.
- **⚑ Une face peinte présente des bandes, et c’est la découverte de l’appartenance mentionnée ci-dessus qui se manifeste sur
un actif accepté.** La face jumelle de A1 est une surface continue ; le « bake » est divisé en bandes verticales de différentes nuances de pêche. `project_twins` est **le gagnant remporte tout** — une caméra remporte chaque
texel sans partage en fonction du poids de la face, l’appartenance plutôt que la moyenne — et la face est visible
depuis la vue avant et les deux quarts à 45°, ce qui entraîne une **différence de valeur de la peau de R 13,0 / G 13,9
/ B 18,3** sur l’anneau accepté. Partout où deux graphiques UV sur la face appartiennent
à des caméras différentes, la différence se manifeste sous la forme d’une étape nette, de sorte que **les bandes sont des limites d’îles, et non de la saleté** — et ce n’est pas non plus la classe des trous gris. **Le pinceau ne peut pas corriger cela structurellement** : `commit` écrit uniquement dans les texels de trou et les texels stylisés sont figés. Deux
solutions sont proposées, mais aucune n’est retenue : laisser la vue avant posséder toute la bande de la tête, ou un mélange de joints
**autorisé à réécrire la peau stylisée**, ce que aucune étape de cette trajectoire ne peut faire actuellement.
La moyenne pondérée est déjà accumulée dans l’outil et l’atlas mélangé existe déjà
sur le disque ; personne ne l’a mis à la disposition du directeur. **Cela était présent sur la feuille à partir de laquelle le « bake » a été approuvé**, et l’approbation couvrait l’identité et l’ensemble des vêtements — un défaut ouvert sur un artefact accepté n’est pas une contradiction, mais le compte rendu ne doit pas indiquer qu’une approbation couvre une propriété que personne n’a évaluée.
- **Les vues ne sont jamais indépendantes, ce qui limite toute correction de mélange.** Pour chaque groupe de défauts,
**100 % des faces avec deux caméras ou plus ont toutes ces caméras à l’intérieur d’un angle de 90°**
(médiane de 45°), et 21 % des faces présentant des défauts sont vues par une seule caméra. Les vues adjacentes soumises à un contrôle presque identique échouent ensemble, de sorte que les gains multi-vues publiés de la photogrammétrie ne se traduisent pas directement ici.
- **Chaque reconstruction sur cette trajectoire est une coquille creuse à double paroi**, les parois mesurant environ deux
voxels. Aucune condition volumétrique n’est valide sur l’une d’elles.
- **Les plaques divergent au niveau des limites de matériaux non nommés, et le canon est la clé**
(16-08-2026). La déformation intérieure de la surface vers le maillage a été mesurée à **3,5–11,1 px en médiane** sur les huit vues, par rapport aux médianes de silhouette de 1,2–3,0 ; chaque région que le directeur a encerclée — coupe de la manche, main, dessus de la botte — est un joint de matériau que l’invite de génération n’a jamais nommé. ⚠ **CORRIGÉ le 17-08-2026, et la correction affine la découverte.**
Ce texte indiquait : « l’invite enregistrée comporte six éléments », mais il s’est avéré qu’elle fusionne deux fichiers différents. Le flux de travail qui a généré les jumeaux mentionne **16/17**, ne manquant que la prise ; le *profil de pinceau par défaut* mentionne six éléments. Les deux sont vrais, et la phrase contenait une seule affirmation fausse. Ce qui est important et qui persiste : la prise, le brassard, le jambier et la main
apparaissent **zéro** fois dans l’invite de 16 phrases — car **aucun élément pour eux n’existe dans le canon**. Une invite complète ne peut toujours pas nommer une main qui n’a jamais été spécifiée.
✅ **CLÔTURÉ le 17-08-2026** — la liste des surfaces est parcourue, remplie et **24/24 est validée**, et la porte refuse désormais une invite qui ne la couvre pas.
- **4,65 à 5,57 % des texels valides sont des surfaces qu’aucune caméra à anneau plat ne peut voir** — elles ne passent pas le test de profondeur dans aucune vue, aucune trajectoire de projection ne peut les peindre, et le pipeline livré les a recouvert avec le lissage aveugle aux îles qui a créé les marques sombres. Elles ont besoin d’une politique (matériau neutre, pinceau ou acceptation), et non d’une correction
([rapport E49](docs/experiments/E49-finish-and-cap-report.md)).
- **Polygones colorés plats sur les feuilles de qualité acceptée** — la seule classe ouverte du directeur.
⚠ **L’hypothèse du passage de remplissage est RÉFUTÉE (17-08-2026).** Le remplissage orphelin est inférieur
à son propre taux de base au niveau du défaut (0,27×), les zones se trouvent à 90 à 99 % sur des texels peints ordinaires, et le même défaut est présent dans un rendu créé à partir d’un atlas qui précède la correction dont il est accusé. Il a plutôt été retracé jusqu’à sa source : le jumeau de la vue de rendu est propre à cet endroit, et une **vue différente** possède 97/115 pixels de défaut avec un angle de 0,68 par rapport à 0,60. La zone angulaire est un **artefact de diffusion** et la couleur est une réelle
différence entre les vues sur une surface déjà nommée — de sorte qu’une régénération du jumeau n’est pas justifiée par le fait que « le défaut se trouve dans les jumeaux ».
⚠ **Et la correction que cette page a proposée est également RÉFUTÉE (17-08-2026).** Il est écrit : « un
compositeur préférant la vue cible est la correction à portée de main et ne coûte rien ». Le
compositeur existait déjà et était déjà la valeur par défaut ; mesuré par rapport au classificateur plat sur les images fixes d’une exécution enregistrée, la priorité à la cible **augmente** le nombre à la
cible nommée (38 → 40) et l’augmente considérablement à deux autres (23 → 64, 36 → 110), devenant
*plus* cohérent ce faisant. Le mécanisme : **la forme est l’appartenance, la couleur ne l’est pas.**
L’olive est la propre peinture de la vue 6 d’une surface que la vue 6 peint correctement, de sorte qu’à la cible 6 —
où la priorité à la cible signifie *préférer la vue 6* — la politique maximise exactement la peinture dont le défaut est constitué. **Une politique d’appartenance ne peut pas corriger une différence de couleur entre les vues sur une surface correctement attribuée**, ce qui met fin à la famille plutôt qu’à un seul de ses membres ([E52](docs/experiments/E52-target-first-flats-ruling.md)). Ce qui reste est une question de peinture
et cela coûte une génération. *Texte remplacé, conservé conformément à la règle des corrections : « îles orphelines de la taille de simples triangles, remplies à plat à partir d’échantillons de jumeaux adjacents à la limite, pris avec la silhouette non érodée ».

- **Une reconstruction qui ne générera pas automatiquement un squelette, sans aucun discriminateur connu.** Parmi les six sujets, l’un est reconstitué correctement et échoue à la génération automatique de squelette. L’entrée n’est pas texturée, le nombre de composants, la topologie du maillage et la pose sont éliminés par mesure, et la cause pour laquelle ce dépôt *a* donné ce nom a été falsifiée dans la même heure, de sorte que le tableau reste sans indication. L’utilisation d’un squelette qui existe déjà présente une limite mesurée plutôt qu’une solution : environ 20 degrés de rotation du bras restent corrects, environ 110 degrés déforment les épaules, et la liaison rigide des plaques [ne la corrige pas](docs/tools.md) — les trois tentatives de correction ont été mesurées et les trois ont échoué.
- **Aucun accessoire n’a été monté et accepté.** Le contrat de taille et la porte de contact existent et sont testés sur des maillages synthétiques à une distance connue. Rien n’a encore été placé dans une main et validé lors du zoom du directeur, et tant que cela ne se produit pas, la porte est un instrument sans point d’ancrage sur un actif réel.

## Comment ce dépôt est utilisé

La rigueur est aussi importante que le processus, et elle existe pour une raison : une série précédente a comporté dix sessions, chacune évaluant ses propres résultats et rédigeant des conclusions que la session suivante a considérées comme des faits établis. Rien dans cette boucle n’était vérifiable.

- **Spécifications avant le travail, rapport après, décision finale** — et la session qui conçoit une expérience n’évalue jamais ses propres résultats. Soixante-dix-neuf expériences sont consignées dans [le registre](docs/experiments/).
- **Les corrections sont appliquées en place, à côté de la mesure qui les a invalidées**, et non sous forme de suppressions discrètes. Six affirmations initiales ont été falsifiées lors de la première session, et les six sont toujours lisibles à côté de ce qui les a remplacées.
- **Les échecs restent dans le dépôt avec leur raison.** [`tools/superseded/`](docs/tools.md) n’est pas une archive — n’importe qui peut exécuter ces outils et observer qu’ils échouent de la même manière.
- **Un résultat négatif est un succès total**, rapporté et clôturé plutôt que modifié pour atteindre un objectif numérique.
- **Les tests sont liés au commit qui modifie le code** — 1 639 tests collectés sur deux niveaux, avec une intégration continue basée sur les chemins pour les 1 582 tests hermétiques.
- **Le registre est consultable.** Un index SQLite + FTS5 sur l’ensemble de la série, vérifié sur quatre axes. Il a trouvé une erreur dans le nombre de décisions que le texte avait mal indiqué à trois endroits, en comptant le registre lui-même.

## Où tout se trouve

| Document | Ce qu’il couvre |
|---|---|
| **[Le manuel](docs/handbook/index.md)** | le guide — le parcours étape par étape, les sujets, le système de profil |
| **[Accessoires et squelettes](docs/handbook/props-and-rigs.md)** | l’étape suivant la peinture : le sujet qui ne générera pas automatiquement un squelette, et les deux contrats qui font d’un accessoire un accessoire |
| **[Préparation du concept](docs/concept-prep.md)** | le prototype de préparation en argile : son parcours initial, son placement et l’élément de licence qu’il ouvre |
| **[Le registre](docs/experiments/)** | soixante-dix-neuf expériences : spécifications, rapport, décision et chaque prédiction énoncée avant la mesure |
| **[Ce que le parcours a appris](docs/findings.md)** | les conclusions durables et les règles acquises avec difficulté, en intégralité |
| **[État de chaque outil](docs/tools.md)** | ce qui fonctionne, ce qui est obsolète et les preuves pour chacun |
| **[Défauts connus](docs/known-defects.md)** | tout ce qui n’a pas été résolu, mesuré et localisé dans le code |
| **[Le parcours, tel qu’il s’est déroulé](docs/arc-history.md)** | l’historique chronologique, avec les corrections intactes |
| **[CLAUDE.md](CLAUDE.md)** | comment travailler ici — les rôles, les règles et ce que chacun coûte |

## Position de la licence

Chaque étape s’exécute localement et est conforme aux exigences commerciales : Pixal3D (MIT), TRELLIS.2 (MIT), VAST-AI/UniRig (MIT), SDXL (OpenRAIL++), MV-Adapter (open source), open3d (Apache-2.0), ai-edge-litert / MediaPipe FaceLandmarker V2 (Apache-2.0), spandrel (MIT), RealESRGAN anime6B (BSD-3), Blender, numpy, scipy, trimesh. Dans v0.12.0–v0.14.0, `tools/character_backends.py` applique mécaniquement cette matrice de licences commerciales, en association avec `tools/pbr_calibrate.py` (étalonnage de la rugosité diélectrique), `tools/albedo_delight.py` (amélioration par séparation de fréquences), `tools/rigid_armor_weights.py` (peau géodésique rigide et avec décalage DC), `tools/semantic_binding.py` + `tools/face_landmarks_478.py` + `tools/face_muscle_rig.py` + `tools/semantic_asset_adapters.py` + `tools/face_mocap_bake.py` (`semantic_binding_v1`, 478 points FaceMesh V2, armature faciale/buccale de niveau 1 à 3, et JALI de 1 200 octets `FACE_PMBANK_v1`), `tools/room_compiler.py` + `tools/assemble_room.py` + `tools/verify_dual_collision.py` (collisionneurs composites préservant l’ouverture `architecture_kit`, parité de portail à cellules entières `WalkGrid`, joints de niveau de détail (LOD) de moins d’un millimètre `--border-lock-tol-m`, anneaux de capture translationnelle `~22 mm` et `charter-worlds` `room.collision.glb` de coréglage), `tools/mikktspace_tangents.py` + `tools/bake_high_to_low_warp.py` + `tools/dual_glb_pack.py` + `tools/intrinsic_svbrdf_fuse.py` + `tools/segment_3d_materials.py` + `tools/biophysical_skin_eyes.py` + `tools/compile_fur_groom.py` + `tools/microsurface_presets.py` + `tools/runtime_lod_pack.py` + `tools/godot/facet_gltf_pbr_2027_extension.gd` + `tools/unreal/facet_interchange_2027_pipeline.py` (Facet 2027 PBR Slices 1–5 : tangentes de parité C `MikkTSpace`, amélioration SVBRDF tenant compte du conducteur, segmentation de matériaux 3D en 13 classes, peau translucide protégée par des follicules + pores Nyquist RNM + yeux réfractifs à deux couches fermées `IOR = 1.376`, fourrure/cartes `90 deg` `KHR_materials_anisotropy` à transport parallèle + micro-surfaces de brillance/iridescence, `Godot 4.7` / `UE 5.5`, fonctions d’exécution, et `< 25 MB`, multi-extension 3D reprojetée `accessor.sparse` + empaquetage UASTC+Zstd KTX2), et `tools/cumesh_preflight.py` (Blackwell `sm_120` `CuMesh`, pic/VRAM, vérification statique préalable).

Exclusions délibérées, avec la raison : **nvdiffrast** (non commercial — appliqué ici par un dispositif de sécurité structurel, et non par une attestation), **Hunyuan3D-Paint** (licence non valide dans l’UE, au Royaume-Uni et en Corée du Sud), **MVPaint** et **TEXGen** (aucune licence), et **UltraSharp / SUPIR / StableSR** (améliorateurs de résolution non commerciaux).

**La limite de la revendication, indiquée plutôt que laissée à la découverte.** Elle décrit le **parcours enregistré** — les étapes du diagramme ci-dessus, à partir de image-to-3D. L’étape de préparation de l’argile candidate en amont est actuellement exécutée sur une API cloud fermée dont les conditions ce dépôt **n’a pas vérifiées**, de sorte qu’aucune revendication de licence ici ne couvre un actif créé à partir de l’un de ses argiles. Il s’agit d’un élément ouvert avec un chemin clair pour le résoudre : le modèle local conforme à la licence est **Qwen-Image-Edit (Apache-2.0)**, et **FLUX.1-Kontext [dev] est exclu pour les mêmes raisons que nvdiffrast** — poids non commerciaux. Les deux sont vérifiés par rapport au catalogue de modèles du studio plutôt que rappelés ; le raisonnement se trouve dans [la préparation du concept](docs/concept-prep.md).

## Modèle de confiance et de menace

facet fonctionne entièrement sur votre propre machine : chaque outil est un script que vous exécutez sur des chemins que vous saisissez. La question importante n’est donc pas de savoir *quelles autorisations cette application demande*, mais *ce que ces scripts font à votre machine*. La réponse est obtenue par mesure, chaque cycle pouvant être répété ; la politique complète est disponible dans [SECURITY.md](SECURITY.md) :

- **Données concernées :** maillages, textures, images et fichiers JSON sur le disque local, aux chemins que vous spécifiez dans la ligne de commande. De plus, `docs/index/facet.db`, qui est *dérivé* : il ne contient rien qui n’était pas déjà un fichier dans ce dépôt, et `facet_index.py build` le régénère à partir de zéro.
- **Données non concernées :** aucune information d’identification, jamais. Rien ici ne lit, ne stocke ni ne transmet de jeton, de clé ou de mot de passe, et rien de tel n’est présent dans l’arborescence. Une vérification est effectuée pour les clés préfixées par le fournisseur, les GitHub PAT, les jetons Slack, les ID de clé AWS, les blocs de clé privée, les jetons d’authentification et les affectations en ligne `api_key`/`password` : **zéro correspondance**, aucun fichier ressemblant à une information d’identification n’est suivi.
- **Pas de télémétrie.** Aucune donnée n’est collectée ni envoyée. Il n’y a pas d’option de désactivation, car il n’y a rien à désactiver.
- **Sortie réseau :** parmi les 191 scripts Python sous `tools/`, seuls deux ouvrent une socket : `restylize_views.py` et `texpass_brush.py`. Les deux appellent une API HTTP ComfyUI à `--host`, **par défaut `127.0.0.1:8188`** (`brush_cloud_step.py` et `e12_pair_cloud_step.py` créent localement des fichiers JSON de flux de travail sans ouvrir de sockets, et les serveurs publiés `facet-mcp`/`facet-measure` n’effectuent aucune communication réseau).
- **Autorisations :** utilisateur ordinaire. Pas d’élévation de privilèges, pas d’installation de service, pas d’écriture dans les paramètres système ou le registre.

Trois points critiques sont mis en évidence plutôt que simplement affirmés, car une note de sécurité qui ne contient que des assurances n’est pas un modèle de menace : **les opérations sur les fichiers ne sont pas exécutées dans un environnement isolé** dans les scripts de recherche non publiés (un script écrit où que ses arguments l’indiquent) ; **les scripts et transcriptions d’expériences historiques enregistrent les chemins d’accès de la station de travail** : les points d’entrée de routage actifs (`reconstruct_mesh.py`, `sr_views.py`, `diagnostics/e32_route_preprocess.py`, `texpass_loop.ps1`) résolvent désormais `$FACET_MODELS`, `$FACET_ASSETS`, `$FACET_PYTHON` et `$BLENDER`, et échouent en cas de non-définition avec le code de sortie `4` (`REFUSED`) (`T104`), tandis que les 112 occurrences historiques dans les 24 scripts de relecture sous `tools/` conservent les chemins d’accès à la provenance `E:\AI\...` ; et **les échecs inattendus se manifestent sous forme de traces Python dans les scripts de recherche non publiés**, sans `--debug`. Les arrêts intentionnels sont des messages `ANDON:` qui contiennent la mesure qui les a déclenchés. C’est le contrat de l’instrument de recherche, et [SHIP_GATE.md](SHIP_GATE.md) indique précisément quand il cesse d’être suffisant : pour les trois commandes `facet-mcp`, il *installe* (`facet-index`, `facet-mcp`, `facet-measure`) et renvoie `0` (ok) / `1` (erreur utilisateur) / `2` (erreur d’exécution). De plus, depuis [E22](docs/experiments/E22-ruling.md), **`4` REFUSÉ** en cas de déclenchement d’une porte ou d’échec d’une étape `verify`, avec un refus accompagné d’une description structurée de l’étape suivante plutôt qu’une trace ([E21](docs/experiments/E21-cli-contract-report.md)).

**De plus, les paramètres de ces trois commandes ne peuvent plus être supprimés.** Chaque signal ANDON dans…
facet installe `raise` ; une instruction `assert` minimale est une instruction `python -O` qui est supprimée silencieusement.
et 87 des portes de ce dépôt pouvaient être désactivées à l’aide d’une variable d’environnement jusqu’à E22.
les a convertis. Les mesures ont été effectuées avant et après la conversion, sur la même porte, dans quatre modes d’interprétation.
**Et puisque [E23](docs/experiments/E23-route-gates-report.md), les portes ne le sont pas non plus.
l’itinéraire qui a permis de découvrir les quatre sites retenus, avec ses 57 sites répartis dans douze
les outils, convertis en simples opérations sur les fichiers, sans qu’aucun test n’ait jamais été exécuté sur eux, chacun d’eux désormais
refusant l’exécution sous `-O` et `PYTHONOPTIMIZE=1`, ainsi que sous un interpréteur standard.
**Et comme [E25](docs/experiments/E25-ruling.md), le cours est complet.** Il compte **133 sites**.
dans 43 fichiers : il s’agit des instruments de mesure qui ont permis d’obtenir les données probantes pour les quatre…
actifs acceptés supérieurs à — convertir de la même manière, ce qui porte le total de `raise` à **278**.
Il ne reste qu’un seul et unique ANDON `assert`, sans aucun accessoire, quelque part sous `tools/` :
`superseded/texpass_thin_mask.py`, qui n’est **jamais** converti, car ces outils sont
on a garde afin que n’importe qui puisse les exécuter et constater qu’ils échouent de la même manière. Le reste est mis en évidence.
**par son nom** dans la suite de tests, de sorte qu’une future opération de nettoyage ne pourra pas le supprimer sans modifier le fichier.
tester intentionnellement.

**État du support :** ce dépôt est développé en mode ouvert, sur une seule machine, par un seul responsable et une paire de sessions d’avis et d’exécution en rotation. `main` est le seul état pris en charge. Il n’y a pas de canal de publication, pas de politique de rétroportage et pas de SLA : ce qui existe, c’est le registre : chaque affirmation est associée au code qui la produit, et [docs/experiments](docs/experiments/) contient les spécifications, le rapport et la décision pour chacun.

## Prérequis

Blender 5.x, Python 3.11+ avec `numpy`, `scipy`, `trimesh`, `open3d`, `Pillow`, `spandrel`, `torch`. Une installation locale de ComfyUI est nécessaire uniquement pour le pinceau de retouche. Développé sur une RTX 5090 ; la capacité de la VRAM est plus importante que la vitesse brute.

**Architecture de l’environnement.** La suite, les outils MCP servis (`facet-mcp` et `facet-measure`, les 8 outils via `open3d>=0.20.0` avec Python 3.11–3.14) et chaque exécution de mesure dans un environnement Python 3.11–3.14 verrouillé (`uv.lock`). Sur les stations de travail exécutant `TRELLIS.2` + `CuMesh` / `FlexGEMM` / `o_voxel` avec des extensions CUDA (telles que Python 3.13 + `torch` CUDA `sm_120`), la reconstruction s’effectue dans `$FACET_MODELS/trellis2-env` (ou un chemin explicite `-Python` / `--trellis-repo`).

CI exécute l’ensemble hermétique de la suite sur **ubuntu-latest / Python 3.12** avec des installations fixes (`.github/workflows/ci.yml`) ; la couche des artefacts a besoin des arbres enregistrés sous `E:\AI\training`, qui ne sont pas dans git, de sorte que CI les désélectionne par conception.
Localement, `python -m pytest` exécute les **1639** tests et `python -m pytest -m "not artifacts"` exécute les **1582** tests reproduits par CI.

---

<!-- mcp-name: io.github.mcp-tool-shop-org/facet -->
<p align="center">
  Built by <a href="https://mcp-tool-shop.github.io/">MCP Tool Shop</a>
</p>
