<p align="center">
  <a href="README.ja.md">日本語</a> | <a href="README.zh.md">中文</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.hi.md">हिन्दी</a> | <a href="README.md">English</a> | <a href="README.pt-BR.md">Português (BR)</a>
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

Lo stile viene applicato **sull'asset**, nello spazio delle texture, e non viene applicato per ogni vista e poi assemblato successivamente. Fornisci alla pipeline un modello in argilla con forme esagerate e questa restituirà una mesh con texture, il cui colore deriva da un riferimento stilizzato di *quella* mesh, con tutto ciò che il riferimento non poteva vedere riempito da un pennello di inpainting mascherato e una dilatazione consapevole della superficie.

Prende il nome da entrambe le metà del problema: i poligoni e la superficie che devono rappresentare.

## Installa

Il percorso stesso è un insieme di script locali che vengono eseguiti su percorsi che si digitano: clona il repository e leggi [come iniziare](https://mcp-tool-shop-org.github.io/facet/handbook/getting-started/).

**Due server MCP e un CLI vengono forniti come pacchetti**: l'indice dei record, in modo che un assistente possa interrogare la traccia delle prove anziché leggerla, e il server di misurazione 3D (aggiunto in v0.4.0 e unificato in Python 3.11–3.14 in v0.9.0), in modo che due asset misurati a distanza di mesi seguano un unico percorso di codice con hash di provenienza.

```bash
npx -y @mcptoolshop/facet              # record index MCP/CLI; zero-prerequisite binary launcher
pip install "facet-mcp[measure-full]"  # facet-mcp + facet-index + all 8 facet-measure tools
pip install "facet-mcp[face]"          # direct LiteRT 478-pt FaceMesh V2, Tier 1-3 FACS & JALI FACE_PMBANK_v1
facet-measure --self-check --json      # check 8-of-8 Open3D tool readiness & SHA-256 hashes
facet-mcp --self-check --json          # check four-leg index certificate without starting stdio
```

*Nota su Linux senza interfaccia grafica (Debian/Ubuntu):* `open3d 0.20.0` collega le librerie condivise utilizzate in fase di esecuzione che non sono preinstallate nei container minimi: eseguire `sudo apt-get install -y --no-install-recommends libusb-1.0-0 libgl1 libegl1 libx11-6 libidn2-0 libudev1` prima di `facet-measure`.

Aggiungi entrambi i server stdio alla configurazione del tuo client MCP (`claude_desktop_config.json`, `.mcp.json` o impostazioni IDE):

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

`facet-mcp` è il server MCP stdio che opera sui record (sei strumenti, con la verifica a quattro punti come superficie di controllo che rifiuta), `facet-index` è il CLI monouso (`build` / `verify` / `q` / `claims`) e `facet-measure` (registrato come script della console in v0.9.0) è il server MCP stdio che opera sugli otto comparatori numerici 3D di mesh e texture. Esegui `facet-mcp` o `facet-index` all'interno di una copia del codice o passa `--db` / `$FACET_INDEX_DB`.

### `facet-mcp` — 6 strumenti MCP per la registrazione delle decisioni

Ogni parametro contiene uno schema JSON esplicito `description` (`T103`) e ogni strumento dichiara 4 suggerimenti `ToolAnnotations`:

| Strumento | Parametri | Mutabilità e comportamento |
|---|---|---|
| `record_health` | *(nessuno)* | Sola lettura. Restituisce lo stato di integrità del certificato (`SERVING`, `SERVING_STALE` o `REFUSING`), lo stato dei quattro punti per ciascun punto e la differenza di obsolescenza del corpus. |
| `record_query` | `q: str`, `limit: int = 10` (`1..50`), `table: str = "all"` | Sola lettura. Ricerca BM25-ordinata di SQLite FTS5 tra `"all"` o uno dei seguenti: `"experiments"`, `"rulings"`, `"handoffs"`, `"claims"`, `"laws"`, `"phenomena"`, `"profile_decisions"`, `"artifacts"`. Rifiuta se non verificato. |
| `record_get` | `table: str`, `key: str` | Sola lettura. Ricerca di un singolo elemento indicizzato in base alla chiave primaria o a `id` restituito da `record_query`. |
| `record_claims` | *(nessuno)* | Sola lettura. Esegue una scansione delle affermazioni sullo stato corrente nei documenti gestiti rispetto alla verità di base indicizzata. |
| `record_verify` | *(nessuno)* | Scrittura idempotente in un componente aggiuntivo (`<db>.cert.json`). Esegue i quattro passaggi di verifica (`determinism`, `independent-count`, `no-dangling-pointers`, `seeded-questions`). |
| `record_build` | *(nessuno)* | Ricostruzione idempotente del database derivato (`docs/index/facet.db` + `<db>.cert.json`) dal corpus Markdown, seguita immediatamente dalla verifica a quattro punti. |

### `facet-measure` — 8 strumenti MCP per la misurazione 3D numerica (aggiornato in v0.9.0)

`facet-measure` fornisce la **parte numerica** di un confronto e non indica mai se l'output è valido. Ogni payload contiene la versione del server, l'hash del file dello strumento e un hash di configurazione, e `measure_report` **rifiuta** di effettuare confronti in caso di discrepanze, che è la proprietà per cui è stato progettato l'intero sistema.

Verificato eseguendo un **comando** anziché `--help`: una mesh di controllo restituisce 786.432 facce con un envelope di identità completo su una macchina che non ha una copia del codice.

| La tua versione di Python | `pip install "facet-mcp[measure-full]"` ti fornisce |
|---|---|
| **3.11 / 3.12 / 3.13 / 3.14** | **tutti e otto gli strumenti**: `open3d>=0.20.0` installa le ruote `cp310–cp314` ufficiali da PyPI |
| **3.15+** (o `facet-mcp[measure]`) | quattro strumenti leggeri (`mesh_stats`, `mesh_topology`, `anchor_check`, `measure_report`); i quattro strumenti Open3D per il raycast/UV restituiscono **`4` RIFIUTATO** con il nome `open3d` |

*⚑ Aggiornato in loco in v0.9.0 (2026-12-19): tramite v0.8.3, `open3d 0.19.0` pubblica solo le ruote `cp38–cp312` su PyPI, quindi Python 3.13 utilizzava per impostazione predefinita 4 degli 8 strumenti a meno che non fosse installata manualmente una ruota Open3D `main-devel` ([E31](docs/experiments/E31-ruling.md)).
A monte, `open3d 0.20.0` ora fornisce ruote `cp310–cp314` su PyPI, spostando il marcatore su `python_version < '3.15'`. Tieni presente che l'involucro di identità registra ancora l'hash del file dello strumento anziché le versioni delle librerie di terze parti.*

| Strumento | Livello aggiuntivo | Parametri | Strumento e misurazione incapsulati |
|---|---|---|---|
| `mesh_stats` | `[measure]` | `glb`, `head_band="0.78,1.00"`, `grid=256`, `curv_samples=4000`, `profile=None` | `verify/mesh_stats.py` — censimento di vertici/facce, aree di silhouette ortogonali, quota di poligoni della fascia, curvatura della superficie. |
| `mesh_topology` | `[measure]` | `mesh: list[str]` | `diagnostics/e14_topology.py` — componenti connessi, bordi/bordi non manifold, tenuta stagna, caratteristica di Eulero. |
| `anchor_check` | `[measure]` | `left`, `right`, `label="anchor"` | `verify/anchor_compare.py` — controllo di equivalenza di byte, pixel, array `.npy` o JSON tra file o directory di stato. |
| `measure_report` | `[measure]` | `left=None`, `right=None`, `sheet=None` | Differenza del payload protetta dall'hash in-process (`left` + `right`, zero dipendenze esterne) o confronto PNG `verify/gate1_sheet.py` (`sheet`). |
| `reach_ceiling` | `[measure-full]` | `prep`, `cameras=None`, `elevated=None`, `facing_min=0.20`, `margin=1.204`, `aspect="752,1024"`, `fit_axis="height"` | `diagnostics/e08_ceiling.py` — limite superiore del raycast Open3D di texel UV validi raggiungibili da un anello di telecamera. |
| `thin_extent_curve` | `[measure-full]` | `glb`, `aspect="752,1024"`, `fit_axis="height"`, `margin=1.204`, `yaws="0..315"`, `elevations="0..0"` | `diagnostics/e12_thin_curve.py` — percentili dello spessore del raggio di raycast anteriore/posteriore per `--thin-extent`. |
| `offsurface_rate` | `[measure-full]` | `prep`, `stage1` | `diagnostics/e12_offsurface.py` — quota di pittura di fase 1 proiettata su texel UV non validi o fuori superficie. |
| `texel_provenance` | `[measure-full]` | `prep`, `stage1`, `final_atlas`, `final_holes=None`, `glb=None` | `diagnostics/texel_provenance.py` — quote di attribuzione di texel validi `reference` / `brush` / `dilation` (+ suddivisione per componente). |

*Tramite v0.3.1, la ruota conteneva due file `.py` e nessuno degli strumenti di misurazione, quindi un server di misurazione installato non aveva nulla da eseguire. Nessuno se n'è accorto per quattro versioni perché questo repository È la copia del codice: lo strumento funzionava dove è stato compilato e non è mai stato altrove.*

⚠ **`pip install facet-mcp` era difettoso in ogni versione rilasciata fino a v0.3.0 ed è stato corretto in v0.3.1.** La ruota installa `facet_index` come modulo di livello superiore, quindi fino a e compresa la versione v0.3.0, risolveva la posizione del record rispetto a `<venv>/Lib`, che non contiene né il corpus né l'indice, e a `build`, `claims` e `q` senza `--db`, tutti fallivano.
**Sulla versione v0.3.0 o precedente, utilizza il binario `npx` sopra.**

A partire dalla versione v0.3.1, la radice viene risolta **testando la presenza del record** anziché presupponendola: esegui uno qualsiasi dei due comandi all'interno di una copia del codice e lo troverà; eseguilo da qualsiasi altra posizione e si interromperà con il messaggio **`4` RIFIUTATO**, indicando entrambe le directory che ha provato e entrambi i marcatori che ha cercato.
`$FACET_INDEX_DB` viene ora letto da entrambi i comandi e seleziona quale *indice*, non quale *corpus*. Misurato su una ruota creata da `main` e installata in un ambiente virtuale pulito: [E24](docs/experiments/E24-ruling.md).

*Questo blocco è stato corretto due volte. Inizialmente conteneva `pipx install facet-mcp # or the Python package directly`, fino a quando l'esecuzione di v0.3.0 non ha avviato un **verbo** invece di `--help`.
Successivamente, affermava che la "ruota funziona solo per `q` e `claims`" — **`claims` non funzionava nemmeno**, cosa che E24 ha scoperto eseguendola. Entrambe le correzioni sono presenti in [known-defects.md](docs/known-defects.md) insieme alle relative misurazioni.*

## La situazione attuale

**Quattro asset accettati, appartenenti a quattro classi di oggetti, con un punteggio di zero.** Ognuno è stato valutato dal direttore con il proprio livello di zoom: sul file GLB o su fogli di dimensioni reali, e non tramite una metrica che supera una soglia.

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/facet/main/docs/brand/four-accepted-assets.png" alt="Four accepted 3D assets built by facet: Galleon, Dragon, Character (W3), and Garnet Longsword" width="760">
</p>

| oggetto | classe | accettato | riferimento / pennello / dilatazione |
|---|---|---|---|
| **Character (W3)** | umanoide | [2026-08-04](docs/experiments/E08-ruling-gate0.md) | 68.8 / 4.2 / 27.0 |
| **Galleon** | veicolo, rigging sottile | [2026-08-05](docs/experiments/E04-ruling.md) | 36.89 / 6.87 / 56.24 |
| **Dragon** | bestia, membrane delle ali | [2026-08-07](docs/experiments/E12-ruling.md) | 44.15 / 3.07 / 52.78 |
| **Longsword** | prop, near-2D, grigio su grigio | [2026-08-08](docs/experiments/E14-ruling.md) | 45.25 / 2.07 / 52.68 |

Le condivisioni si riferiscono a texel validi e **non sono confrontabili tra diversi soggetti**: una nave
nasconde la maggior parte di sé dalla vista e un animale ne nasconde metà. Considera ciascuno rispetto al proprio
limite di copertura pre-registrato, rispetto al quale si posizionano con una percentuale dell'**86-93%**: la differenza tra
le righe è la geometria, non la regressione. [Valori completi, con i rispettivi denominatori](docs/handbook/subjects.md).

**Un quinto soggetto è a metà del ciclo e rappresenta il primo riferimento costruito
(2026-08-17 → 2026-08-19).** A1, "l'archivista", è stato avviato da un riferimento che
contiene la sua ricetta integrata, anziché da un concetto in argilla, e ogni fase successiva è
stata basata su questo: il canone è stato convalidato su **16/16 superfici** prima che esistesse
una mesh, una mesh è stata approvata dal direttore, un ambiente che ha riprodotto il
riferimento **pixel per pixel, tre volte**, un set di otto viste con un anello gemello con un
manifesto sha256 e due fallimenti di contaminazione nominati, ciascuno misurato su un
meccanismo prima che qualsiasi cosa fosse modificata. La fase di "bake" è stata approvata
[2026-08-19](docs/experiments/E70-baked-look-report.md) — **sulla base dell'identità e del set di elementi, e questo è l'ambito
completo di tale approvazione.**

**Quindi, il pennello si è aperto e disegna solo all'interno dei fori.** Il primo tratto è stato
applicato con un angolo di 90 gradi il 2026-08-19: l'invarianza ANDON ha restituito **0,014 lv
con la componente calda più grande di 0 px** al di fuori della figura, su 472.318 px testati,
e `commit` ha disegnato **3.585 texel**, riempiendo i fori **2.044.423 → 2.040.838**, con l'atlante
di origine verificato nuovamente byte per byte in seguito. All'ingrandimento del direttore, il
triangolo pallido sul colletto del gilet si è trasformato in un colore viola intenso e la cucitura
appare come un unico elemento. Non ha inventato un volto, non ha ruotato la testa né ha
dipinto un secondo gilet.

**Il risultato metodologico è più importante dell'asset.** In tutto questo processo, la
forza di ControlNet non è mai stata modificata: ogni correzione ha **eliminato una causa** anziché
applicare una forza contro di essa. Due dei fallimenti erano dovuti a difetti nelle specifiche
dell'advisor, rilevati dai sistemi di controllo e da una revisione esterna prima che venisse
convalidato qualsiasi elemento, ed entrambi sono indicati nel registro con la misurazione che
li ha confutati.

**Si tratta di una pipeline, non di un generatore di un singolo elemento.** Contraddici le
specifiche su otto elementi nominati e il prompt vince **8/8** — ΔE mediano di 46,3 contro
6,2 su cinque controlli mantenuti — mentre la figura rimane la stessa. La struttura è
mantenuta dalla mesh e dal controllo; gli attributi nominati sono legati al prompt.

**La questione del proiettore è stata risolta il 2026-08-16** ([E45](docs/experiments/E45-warp-and-aov-kickoff.md)–[E49](docs/experiments/E49-finish-and-cap-kickoff.md)).
Le otto piastre **sono composte da**: ricostruite a partire dal set di elementi per ogni
vista, utilizzando pesi di bordo × orientamento × visibilità, le texture hanno superato per la
prima volta la soglia di accettazione del direttore in questo percorso — due volte, in due
fasi — accanto a una texture già rilasciata il cui percorso stava distruggendo la vernice
sulle piastre. La catena che ha permesso di ottenere questo risultato è in `tools/`
(`emit_view_aovs`, `s3_composite`, `flow_estimate`, `s3_run`, `s3_sheet`,
`atlas_from_aovs`, `twin_mesh_warp`), costruita in gran parte attraverso un canale di revisione esterno, le cui
calibrazioni nominate hanno dato risultati positivi **in venti casi su venti**, ognuno dei
quali è stato verificato qui eseguendolo prima che qualsiasi elemento fosse considerato
affidabile.

**Il canone è un insieme di dati e determina l'utilizzo delle risorse (2026-08-17).** Le
specifiche sull'identità hanno indicato diciassette elementi; il flusso di lavoro che ha generato
le immagini gemelle ha indicato sedici; le impostazioni predefinite del profilo, che sarebbero
state utilizzate in una nuova esecuzione, hanno indicato sei. Nessuno di questi elementi era
collegato, quindi quattro fasi hanno corretto la composizione a valle di un'immagine che era
errata nella fonte. Il canone è ora un database indicizzato per **superficie** — un elenco di
elementi non può mostrare cosa manca e un elemento nullable rende un foro una riga — e `canon_gate`
funziona **all'interno** degli strumenti che creano un'immagine, prima che esista la directory
di output. Un'immagine il cui prompt non copre il canone approvato viene rifiutata e non viene
scritto nulla.

**Si tratta di un router ed è configurato per il fail-closed.** Risolve un soggetto nel suo
file di canone, copre un prompt in **entrambe** le direzioni e contiene un ambito. Uno
strumento che crea un elemento e a cui non viene fornito alcun canone non procede in modo
silenzioso: si rifiuta. La soluzione per un soggetto che non ne ha affatto è supportata da
dati statistici e non può essere utilizzata da un soggetto che ne ha: `--no-canon --subject GALLEON` procede e si
annuncia; `--no-canon --subject W3` è
**rifiutato**, perché W3 ha delle superfici. Questo chiude la casella di controllo per
costruzione, anziché per convenzione, ed è importante perché la forma precedente — `if args.canon:` —
ha permesso al driver PowerShell rilasciato di superare la soglia in silenzio.

**La seconda direzione è quella che rileva un difetto reale.** Verificare che il prompt *contenga*
il canone individua un prompt debole. Verificare che tutto nel prompt *sia* canone individua
una frase che nomina qualcosa che il personaggio non ha — e ce n'era una nell'impostazione
predefinita: **`gold necklace`**, che questo repository aveva già identificato come un errore nella
denominazione del medaglione della cintura dorata, *"e l'elemento sopravvive per caso."* Un
prompt che copre con quella frase aggiunta ora restituisce `missing: 0` e viene comunque rifiutato,
indicando la clausola.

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

`prof_hit 5/19` è un **campione lasciato intenzionalmente difettoso**: è l'impostazione predefinita che
un'esecuzione utilizzerebbe effettivamente, quindi il primo `--profile character.json` dovrebbe interrompersi.
Riparare la stringa eliminerebbe le prove.

**E c'è un foglio di calcolo, perché i quattro soggetti che non hanno un canone non si
muoveranno da soli.** Emette ogni superficie che il *tipo* di un soggetto implica — quindi un
foro è una riga prima che qualcuno lo abbia nominato — trasforma un file IDENTITY.md in un
inventario, gestisce le giunture come coppie per confermare e riserva gli slot di ambito per
ogni vista. È **strutturalmente incapace di riempire un elemento**, ed è questa la proprietà
che viene testata: una frase tossica che arriva con una superficie già assegnata non viene
scritta. Generare un canone è un essere umano che segue un riferimento; il foglio di calcolo
rende semplicemente il processo più economico e completo.

**Il confine del modello è definito esplicitamente, piuttosto che lasciato alla scoperta.** Verifica le frasi canoniche approvate in entrambe le direzioni, entro un determinato ambito. Non verifica parafrasi o sinonimi, poiché la corrispondenza semantica inserirebbe un modello all'interno di un confine, cosa che questo repository rifiuta in linea di principio, né verifica i singoli elementi fino a quando non viene dichiarato un ambito di visualizzazione, né se un materiale specifico è stato applicato alla superficie *corretta*. Gli slot di ambito esistono e le loro liste di superfici sono vuote: riempirli richiede l'intervento umano, proprio come riempire gli spazi con gli oggetti. Quattro soggetti hanno un file IDENTITY.md e nessun file JSON delle superfici, lasciati incompiuti piuttosto che generati senza aver esaminato il riferimento.

**Quanti elementi può contenere un prompt viene misurato e non raggiunge il canone.** La
letteratura valuta ogni elemento di prompt aggiunto in termini di costo, in relazione alla
possibilità che gli elementi appaiano effettivamente, in un intervallo ben inferiore al nostro,
quindi un sistema di Opus ha chiesto se le piastre già pagate potessero risolvere il problema.
**Non possono, e il motivo è strutturale:** nessun elemento nel corpus mantiene la sua frase
costante mentre il numero intorno ad esso varia *e* può essere assente. Ciò che forniscono è
un limite unilaterale, da cinque prompt in una telecamera con controllo, maschera e seme
identici: su una scala di elementi da **10 a 17**, il numero di elementi rimossi non ha
influito su quelli presenti a 10, mentre una variazione di identità a *zero* ha spostato
l'intero intervallo di calibrazione. **Il canone di W3 richiede 19, e il corpus non lo
raggiunge mai**
([E55](docs/experiments/E55-density-vs-identity-report.md)). Lo studio stampa i tre
numeri che vengono combinati: 24 superfici di prompt, 25 controlli richiesti, 19 elementi
univoci, quindi un conteggio di copertura non viene mai citato in relazione a una
misurazione del numero di elementi.

**Un sesto soggetto è stato coinvolto per rispondere a una domanda diversa e ha restituito un
risultato negativo (2026-09-22).** Una guardia portuale per `ai-rpg-stage` è stata ricostruita per
testare cosa succede *dopo* la vernice: posa e oggetti di scena, e si ricostruisce
correttamente e quindi **fallisce l'auto-rigging.** Quattro possibili cause sono state
eliminate tramite misurazione, anziché tramite argomentazione: input non texturizzato,
numero di componenti, topologia della mesh e la posa. **Il discriminatore non è stato
identificato** e [`canon/BASE-FIGURE.md`](canon/BASE-FIGURE.md) contiene
la tabella di ciò che è stato provato, pur rifiutandosi di indicare una causa, perché l'unica
causa che questo repository ha indicato, la separazione tra braccio e torso, è stata
falsificata nello stesso lasso di tempo da una vera posa A che ha fallito con una
separazione *maggiore* rispetto a una posa che ha avuto successo.

**Il risultato è un vincolo di dimensione e due confini.** Ogni ricostruzione che segue questo percorso viene normalizzata a **1,002 sul suo asse più lungo**, misurata su quattro risorse non correlate, con tre decimali, quindi una mesh di oggetti di scena non ha una vera scala e uno schermo protettivo caricato così com'è è una porta di 1,8 m. La dimensione reale di un oggetto di scena viene ora dichiarata una sola volta in millimetri, memorizzata accanto al file e verificata anziché considerata come un dato certo (`tools/prop_scale.py`, unità di scena **1,0 = 1,8 m**). Un oggetto di scena che *tocca* una figura in un singolo vertice non viene mantenuto, quindi il confine di contatto segnala una distanza minima **e un'area di contatto** (`tools/verify/prop_contact.py`): la risorsa che ha innescato questo controllo ha toccato in 0,00072 punti su 97, su un totale di 624.510, e chiaramente non era in presa. E il risultato di un auto-rig viene ora letto anziché presupposto: `tools/verify/rig_report.py` indica le giunture, confronta la mesh come un *insieme* piuttosto che come un conteggio e indica se lo skinning è presente.

**Una mano con sei dita ha raggiunto un foglio accettabile superando quattro confini che non potevano "vedere" le mani.** Il direttore l'ha trovata semplicemente guardando. La clausola 7 del canone (cinque dita per mano) esiste perché la clausola 2 l'ha resa necessaria, e ora le mani sono un elemento di accettazione durante lo zoom, piuttosto che qualcosa di cui le metriche tacevano.

## Il percorso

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

Fase per fase, con la motivazione per ciascuna: **[il manuale](docs/handbook/index.md)**.

**Il salto tratteggiato è nuovo ed è deliberatamente non solido.** La prima casella del
percorso ha sempre indicato *concetto in argilla*, e fino ad ora nulla di ciò ha portato a
qualcosa di concreto: ogni elemento in argilla è arrivato a mano ed è stato elaborato
durante il trasporto. Ora esiste uno strumento che trasforma un concetto in argilla e la sua
prima coppia è stata testata a grandezza naturale: posa, fasce da polso, medaglione sulla
cintura e orlo strappato sono stati tutti inclusi; la massa della criniera no; la perdita di
colore è stata misurata sull'intera immagine con **C\* p99.9 = 13,15** con uno sfondo
acromatico uniforme. **Ciò che questa coppia non può dimostrare è se la mesh migliora,**
che è l'unica cosa che la promuove, quindi rimane un candidato con le sue prove registrate:
**[preparazione del concetto](docs/concept-prep.md)**.

## Cosa lo rende efficace

Sei risultati, ciascuno dei quali richiede un esperimento e ciascuno dei quali si generalizza oltre
il soggetto che lo ha prodotto. [La versione estesa, con le misurazioni](docs/findings.md).

- **Prima la forma, poi lo stile.** I ricostruttori interpretano il rumore superficiale come geometria. Un modello di argilla pulito, simile a una scultura, con piani deliberatamente esagerati, produce una topologia migliore rispetto a uno sprite stilizzato; la copia stilizzata viene generata contemporaneamente e diventa il riferimento cromatico.
- **Definisci il volto, ottieni un volto.** Un ritaglio che mostra solo il busto aggiunge il **310–450%** di poligoni alla testa e la differenza è strutturale: palpebre separate, un'arcata sopraccigliare, cavità nasali modellate, e non semplicemente una sfocatura più accentuata.
- **Le copie appartengono a una mesh, non a un personaggio.** Riutilizza una copia su diverse mesh e la copertura si riduce del **62% → 22,7%**, perché le braccia si proiettano nello spazio vuoto accanto al modello. Genera le copie dalla mesh su cui stai per applicare le texture, ogni volta.
- **L'identità appartiene al prompt.** Un elemento canonico non menzionato nel prompt compare per caso e scompare allo stesso modo: questo è stato misurato quando le ginocchiere dorate sono risultate visibili nell'immagine solo a causa del rumore in un ControlNet difettoso.
- **Chiedi alla geometria, non a una soglia.** Sostituire una maschera basata su chiave con la silhouette esatta ottenuta tramite raycast ha spostato la copertura di riferimento dal **28,4% al 39,1%** di texel validi: in modo strettamente additivo, senza diffusione, senza GPU. Il keying basato sulla mediana degli angoli ha fallito **quattro** volte qui ed è stato abbandonato: al suo posto, una sfumatura dipinta, un rendering di argilla in scala di grigi, lo sfondo illuminato di un modello di diffusione e un riferimento di diffusione i cui angoli coprono L\* 48,1–81,1. ⚠ La forma è ancora presente in un prodotto, `tools/verify/gate_mesh.py`, che campiona un singolo angolo: è indicata esplicitamente invece di essere gestita in modo silenzioso.
- **Elimina ciò che nessuna telecamera può vedere, dall'atlante e mai dalla mesh.** Il 49% dei texel dell'atlante non è visibile dall'esterno; escludere questi elementi riduce l'interpolazione del 68%. Escludere invece di eliminare rende il fallimento impossibile anziché semplicemente rilevabile.

## Cosa non è stato risolto

Definiti e misurati, nella pagina principale anziché in una nota a piè di pagina. [Tutti, situati nel codice](docs/known-defects.md).

- **Alcune mappe di superficie visibili corrispondono allo spazio dell'atlante, ma nessuna delle operazioni di baking le modifica**, e vengono renderizzate come il nero predefinito non modificato dell'immagine. Il sistema di baking di Blender utilizza il campionamento del centro del texel, quindi un triangolo che non sovrappone alcun centro di texel rimane vuoto; i suoi stessi sviluppatori
[hanno identificato il meccanismo e implementato una correzione](https://projects.blender.org/blender/blender/pulls/161752)
due settimane dopo la build su cui sono stati effettuati tutti i calcoli. Si tratta di una proprietà del percorso,
non di un singolo oggetto: misurata su un asset, **non misurata sugli altri quattro**.
- **La fascia di transizione occupa lo 0,00% del riferimento della fase 1** su tutte e otto le telecamere; l'acciaio su uno sfondo grigio si posiziona esattamente sulla soglia del riferimento. L'unione risolve il 55,72%.
- **Le giunture delle pennellate non sono allineate per impostazione predefinita (l'opzione `--seam-sigma` è stata aggiunta in v0.9.0).** Nelle esecuzioni storiche registrate, un confine di provenienza si discosta di **5,5 volte** dalla variazione ordinaria della texture; la regione identificata dal direttore si discosta di **9,5 volte**. ⚑ **Aggiornato in v0.9.0:**
`texpass_iter.py commit --seam-sigma <float>` ora fornisce una regolarizzazione per ogni isola e un
allineamento tonale Gaussiano Shepard sui texel appena aggiunti (mantenendo
`0.000000` delta sui texel già stilizzati e riducendo le transizioni di confine sintetiche di `>75%`
in `T105`, mentre `selftest` ora viene eseguito in una directory temporanea isolata, in modo che gli alberi `--state`
rimangano identici in termini di byte in `T104`); le modifiche predefinite rimangono non allineate per garantire la coerenza durante la riproduzione storica.
- **La dilatazione predefinita dell'atlante si estende tra isole non correlate (`--island-bounded` e
`--surface-aware` disponibili).** Con la dilatazione predefinita precedente, il 74,9% dei texel dilatati
ottiene il proprio colore da un'altra isola, con una distanza mediana di 0,177 su una figura alta 1,0. ⚠
**Questa percentuale si riferisce ai texel dell'atlante e non è un'affermazione su ciò che una telecamera vede**: la dilatazione
rappresenta il 26,95% dell'atlante renderizzato e il **4,95% dei pixel della figura renderizzata**, con un rapporto di 0,18.
La pittura si trova in grandi mappe, i fori in mappe piccole, quindi un texel dilatato è economico nello spazio dello schermo. ⚑ **Aggiornato in v0.9.0:** `texpass_finalize.py --island-bounded` limita la dilatazione dell'atlante della fase 1
strettamente a `valid & ~grown` senza sovrapposizioni prima della dilatazione a 16 passaggi (eliminando la sovrapposizione tra le transizioni in `T105` insieme a `--surface-aware`, con un riempimento 3D del vicino più prossimo).
- **⚑ Il difetto che determina l'accettazione è legato alla PITTURA, non a nessun tipo di riempimento** — regioni che presentano il colore di un altro materiale, che nessuna statistica di macchie può rilevare. Misurato in tre modi da tre sessioni in tre spazi: **91,05% `reference`, con un aumento del 0,99**, perfettamente in linea con il valore di base; la stessa classe nel verde tessuto **68,46% `reference`**; e su una sottile fascia, i texel dipinti della superficie **18,77%** sono contaminati rispetto al **5,55%** del riempimento di dilatazione.
Il riempimento proviene correttamente dal vicino dipinto più vicino, e quel vicino è già
sbagliato. La miscela stessa è una suddivisione a due bande non documentata
(`M + gaussian_blur_σ16(B − M)`) che misura il **peggiore tra quattro** valori alternativi sugli stessi
punti.
- **⚑ Una superficie dipinta risulta a bande, ed è la scoperta di proprietà di cui sopra che si applica a un asset accettato.** La superficie gemella di A1 è una singola tonalità continua; il baking è suddiviso in strisce verticali di diverse tonalità di pesca. `project_twins` è **chi vince prende tutto**: una telecamera vince in modo definitivo ogni texel in base al peso della prospettiva, alla proprietà piuttosto che alla media, e la superficie è vista dalla vista frontale e dai due quarti a 45°, che **non concordano sul valore della pelle di R 13,0 / G 13,9
/ B 18,3** lungo l'anello accettato. Ovunque due mappe UV sulla superficie siano di proprietà
di telecamere diverse, la differenza si manifesta come una transizione netta, quindi **le bande sono confini di isola, non sporcizia** — e nemmeno la classe del foro grigio. **Lo strumento non può correggerlo strutturalmente**: `commit` scrive solo nei texel del foro e i texel stilizzati sono bloccati. Sono state identificate due soluzioni, ma nessuna è stata implementata: lasciare che la vista frontale possieda l'intera banda della testa, o una miscela di transizione **che possa riscrivere la pelle stilizzata**, cosa che nessuna fase di questo percorso può fare attualmente.
La media ponderata è già accumulata nello strumento e l'atlante miscelato esiste già
sul disco; nessuno l'ha mostrato al direttore. **Questo era presente nella scheda da cui è stato approvato il baking**, e l'approvazione copriva l'identità e l'insieme degli elementi: un difetto aperto su un artefatto accettato non è una contraddizione, ma la registrazione non deve indicare che l'approvazione copra una proprietà che nessuno ha valutato.
- **Le viste non sono mai indipendenti, il che limita ogni correzione di miscelazione.** Per ogni gruppo di difetti,
**il 100% delle superfici con due o più telecamere che contribuiscono si trova all'interno di un angolo di 90°**
(mediana 45°), e il 21% delle superfici difettose è visto da una sola telecamera. Le viste adiacenti con controlli quasi identici falliscono insieme, quindi i vantaggi multi-vista pubblicati della fotogrammetria non si trasferiscono qui in modo diretto.
- **Ogni ricostruzione in questo percorso è un guscio cavo a doppia parete**, con pareti di circa due
voxel. Nessun predicato volumetrico è valido su uno di essi.
- **Le superfici non corrispondono sui confini dei materiali non identificati, e il canone è il punto cruciale**
(2026-08-16). La deformazione interna dalla superficie alla mesh misurata **da 3,5 a 11,1 px in media** su tutte
le otto viste rispetto alle mediane della silhouette da 1,2 a 3,0; ogni regione che il direttore ha evidenziato — taglio della manica, mano, parte superiore dello stivale — è una giunzione di materiali che il prompt di generazione non ha mai nominato. ⚠ **CORRETTO il 2026-08-17, e la correzione affina la scoperta.**
Questo testo diceva: "il prompt registrato contiene sei elementi", ma è stato riscontrato che ne unisce due diversi. Il flusso di lavoro che ha generato le superfici gemelle nomina **16/17**, mancando solo la presa; il *profilo predefinito del pennello* nomina sei elementi. Entrambi sono veri, e la frase conteneva un errore su questi. Ciò che conta, e conta di più: la presa, il bracciale, la protezione per la gamba e la mano
appaiono **zero** volte nel prompt di 16 frasi, perché **non esiste alcun elemento per essi nel canone**. Un prompt completo non può comunque nominare una mano che non è mai stata specificata.
✅ **CHIUSO il 2026-08-17** — l'elenco delle superfici viene esaminato, completato e **tutti i 24 elementi sono stati convalidati**, e il gateway ora rifiuta un prompt che non li copre.
- **Dal 4,65 al 5,57% dei texel validi sono superfici che nessuna telecamera a anello piatto può vedere** — non superano
il controllo della profondità in nessuna vista, nessuna traiettoria di proiezione può dipingerli e la pipeline rilasciata li ha coperti con la dilatazione cieca dell'isola che ha creato i segni scuri. Hanno bisogno di una politica (materiale neutro, pennello o accettazione), non di una correzione
([rapporto E49](docs/experiments/E49-finish-and-cap-report.md)).
- **Poligoni colorati piatti sulle schede di qualità accettabile** — l'unica classe aperta del direttore.
⚠ **L'ipotesi del passaggio di riempimento è FALSIFICATA (2026-08-17).** Il riempimento orfano misura *al di sotto*
del proprio valore di base nel difetto (0,27), le aree si trovano per il 90-99% su texel dipinti ordinari e lo stesso difetto è presente in un rendering creato da un atlante che precede la correzione per cui è stato ritenuto responsabile. Invece, è stato individuato nella sua origine: la superficie gemella della vista di rendering è pulita, e una **vista diversa** possiede 97/115 pixel difettosi con un angolo di 0,68 rispetto a 0,60. La macchia angolare è un **artefatto di dispersione** e il colore è una reale differenza tra le viste su una superficie che è già stata identificata, quindi una rigenerazione della superficie gemella non è giustificata dal fatto che "il difetto si trova nelle superfici gemelle".
⚠ **E anche la correzione proposta in questa pagina è FALSIFICATA (2026-08-17).** Diceva: *"un compositore che preferisce la vista di destinazione è la correzione con ambito limitato e non ha costi."* Il compositore esisteva già ed era già l'impostazione predefinita; misurato rispetto al classificatore piatto su immagini statiche di un'esecuzione registrata, l'impostazione "prima la vista di destinazione" **aumenta** il numero nella vista di destinazione (38 → 40) e lo aumenta notevolmente in altre due (23 → 64, 36 → 110), diventando *più* connesso. Il meccanismo: **la forma è proprietà, il colore non lo è.**
L'oliva è la pittura della vista 6 di una superficie che la vista 6 sta dipingendo correttamente, quindi nella vista di destinazione 6, dove "prima la vista di destinazione" significa *preferire la vista 6*, la politica massimizza esattamente la pittura di cui è fatto il difetto. **Una politica di proprietà non può correggere una differenza di colore tra le viste su una superficie correttamente attribuita**, il che elimina la famiglia piuttosto che un solo ramo ([E52](docs/experiments/E52-target-first-flats-ruling.md)). Ciò che resta è una questione di pittura e ha un costo di generazione. *Testo precedente, mantenuto in base alla regola delle correzioni: "isole orfane delle dimensioni di singoli triangoli, riempite in modo piatto da campioni adiacenti al confine presi con la silhouette non erosa."*

- **Una ricostruzione che non eseguirà automaticamente il rigging, senza discriminatori noti.** Uno dei sei soggetti viene ricostruito correttamente e il rigging automatico fallisce. Input senza texture, numero di componenti, topologia della mesh e la posa vengono eliminati ciascuno tramite misurazione, e la causa per cui questo repository *ha* indicato è stata falsificata nella stessa ora, quindi la tabella rimane senza. Assegnare una posa a un rigging che esiste ha un limite misurato piuttosto che una correzione: circa 20 gradi di rotazione del braccio rimangono stabili, circa 110 gradi danneggiano le spalle e il collegamento rigido della piastra [non lo ripara](docs/tools.md) — tutti e tre i tentativi di riparazione sono stati misurati e tutti e tre sono falliti.
- **Nessun elemento di scena è stato montato e accettato.** Il contratto delle dimensioni e il gate di contatto esistono e vengono testati su mesh sintetiche a una distanza nota. Nulla è stato ancora posizionato in una mano e valutato durante lo zoom del direttore, e fino a quando ciò non accade, il gate è uno strumento privo di elementi distintivi su un asset reale.

## Come funziona questo repository

La disciplina è tanto importante quanto il processo, ed esiste per un motivo: un ciclo precedente ha eseguito dieci sessioni in cui ciascuna ha valutato il proprio output e ha scritto conclusioni che la sessione successiva ha considerato come fatti stabiliti. Nulla in quel ciclo era verificabile.

- **Specifiche prima del lavoro, relazione dopo, decisione finale**: e la sessione che progetta un
esperimento non valuta mai i propri risultati. Settantaquattro esperimenti sono presenti in
[questa documentazione](docs/experiments/).
- **Le correzioni vengono applicate al loro posto, accanto alla misurazione che le ha confutate**, mai come
semplici eliminazioni. Sei affermazioni ereditate sono state falsificate nella sessione iniziale e
tutte e sei sono ancora leggibili accanto a ciò che le ha sostituite.
- **I fallimenti rimangono nel repository con la relativa motivazione.** [`tools/superseded/`](docs/tools.md)
non è un archivio: chiunque può eseguire questi strumenti e osservare il loro fallimento nello stesso modo.
- **Un risultato negativo è un successo completo**, segnalato e chiuso anziché modificato per raggiungere un
valore specifico.
- **I test vengono eseguiti sul commit che modifica il codice**: 1592 in totale, suddivisi in due livelli, con
CI basato su percorsi per i 1535 elementi ermetici.
- **La documentazione è consultabile.** Un indice SQLite + FTS5 sull'intero percorso, verificato su
quattro livelli. Ha individuato un numero di decisioni che il testo aveva indicato in modo errato in tre punti, contando
la documentazione stessa.

## Dove si trova tutto

| Documento | Cosa contiene |
|---|---|
| **[Il manuale](docs/handbook/index.md)** | la guida: la sequenza delle fasi, i soggetti, il sistema di profili |
| **[Elementi di scena e rigging](docs/handbook/props-and-rigs.md)** | la fase successiva alla verniciatura: il soggetto che non eseguirà il rigging automatico e i due contratti che rendono un elemento di scena un elemento di scena |
| **[Preparazione del concetto](docs/concept-prep.md)** | il candidato per la modellazione in argilla: il suo percorso Gate 0, il suo posizionamento e l'elemento di licenza che apre |
| **[Il registro](docs/experiments/)** | settantaquattro esperimenti: specifiche, relazione, decisione e ogni previsione indicata prima della misurazione |
| **[Cosa ha imparato il percorso](docs/findings.md)** | i risultati duraturi e le regole ottenute con fatica, nella loro interezza |
| **[Stato di ogni strumento](docs/tools.md)** | cosa funziona, cosa è obsoleto e le prove per ciascuno |
| **[Difetti noti](docs/known-defects.md)** | tutto ciò che non è stato risolto, misurato e localizzato nel codice |
| **[L'arco, come è successo](docs/arc-history.md)** | la cronologia, con le correzioni intatte |
| **[CLAUDE.md](CLAUDE.md)** | come lavorare qui: i ruoli, le regole e il costo di ciascuno |

## Posizione della licenza

Ogni fase viene eseguita localmente e in un ambiente pulito: Pixal3D (MIT), TRELLIS.2 (MIT),
VAST-AI/UniRig (MIT), SDXL (OpenRAIL++), MV-Adapter (open), open3d (Apache-2.0),
ai-edge-litert / MediaPipe FaceLandmarker V2 (Apache-2.0), spandrel (MIT),
RealESRGAN anime6B (BSD-3), Blender, numpy, scipy, trimesh. In v0.12.0–v0.12.4,
`tools/character_backends.py` applica questa matrice di licenze commerciali in modo meccanico,
in abbinamento a `tools/pbr_calibrate.py` (calibrazione della rugosità dielettrica),
`tools/albedo_delight.py` (miglioramento basato sulla separazione delle frequenze),
`tools/rigid_armor_weights.py` (rivestimento geodetico rigido e con parete DC con segno),
`tools/semantic_binding.py` + `tools/face_landmarks_478.py` + `tools/face_muscle_rig.py` +
`tools/semantic_asset_adapters.py` + `tools/face_mocap_bake.py` (`semantic_binding_v1`,
478 punti FaceMesh V2, rig di FACS/orale di livello 1-3 e JALI di 1.200 byte `FACE_PMBANK_v1`),
e `tools/cumesh_preflight.py` (Blackwell `sm_120` `CuMesh` spike/VRAM static preflight).

Esclusi deliberatamente, con la relativa motivazione: **nvdiffrast** (non commerciale — applicato qui tramite un meccanismo di sicurezza strutturale, non tramite attestazione), **Hunyuan3D-Paint** (licenza non valida nell'UE, nel Regno Unito e in Corea del Sud), **MVPaint** e **TEXGen** (nessuna licenza), e **UltraSharp / SUPIR / StableSR** (strumenti di upscaling non commerciali).

**Il limite dell'affermazione, indicato piuttosto che lasciato alla scoperta.** Descrive il **percorso registrato** — le fasi nel diagramma sopra, a partire da image-to-3D. La fase di preparazione dell'argilla candidata a monte attualmente viene eseguita su un'API cloud chiusa i cui termini questo repository **non ha verificato**, quindi nessuna affermazione di licenza qui copre un asset creato da una delle sue argille. Si tratta di un elemento aperto con un percorso definito per risolverlo: il modello locale con licenza corretta è **Qwen-Image-Edit (Apache-2.0)** e **FLUX.1-Kontext [dev] è escluso per le stesse ragioni di nvdiffrast** — pesi non commerciali. Entrambi sono stati verificati rispetto al catalogo dei modelli dello studio piuttosto che richiamati; la motivazione è in [preparazione del concetto](docs/concept-prep.md).

## Modello di fiducia e di minaccia

facet viene eseguito interamente sulla tua macchina: ogni strumento è uno script che esegui su percorsi che digiti, quindi la domanda utile non è *quali autorizzazioni richiede questa app*, ma *cosa fanno questi script sulla tua macchina*. La risposta viene fornita tramite misurazione, con ogni esecuzione ripetibile; la politica completa è in [SECURITY.md](SECURITY.md):

- **Dati toccati:** mesh, texture, immagini e JSON su disco locale, nei percorsi che passi dalla riga di comando. Inoltre `docs/index/facet.db`, che è *derivato* — non contiene nulla che non fosse già un file in questo repository, e `facet_index.py build` lo rigenera da zero.
- **Dati NON toccati:** nessuna credenziale, mai. Nulla qui legge, memorizza o trasmette un token, una chiave o una password, e nessuno di essi è presente nell'albero: è stata eseguita una scansione per chiavi con prefisso del provider, GitHub PAT, token Slack, ID chiave AWS, blocchi di chiavi private, token bearer e assegnazioni inline `api_key`/`password`, **zero corrispondenze**, nessun file di forma credenziale tracciato.
- **Nessun telemetria.** Nessuna raccolta, nessuna trasmissione. Non esiste un'opzione di esclusione perché non c'è nulla da cui escludersi.
- **Egress di rete:** in tutti i 188 script Python sotto `tools/`, solo due aprono un socket: `restylize_views.py` e `texpass_brush.py`, ed entrambi chiamano un'API HTTP ComfyUI all'indirizzo `--host`, **predefinito `127.0.0.1:8188`** (`brush_cloud_step.py` e `e12_pair_cloud_step.py` creano JSON per il flusso di lavoro locale senza aprire socket e i server pubblicati `facet-mcp` / `facet-measure` non effettuano chiamate di rete).
- **Autorizzazioni:** utente ordinario. Nessun aumento di privilegi, nessuna installazione di servizio, nessuna scrittura nelle impostazioni di sistema o nel registro di sistema.

Tre spigoli vivi vengono evidenziati, piuttosto che esclusi, perché una nota sulla sicurezza che elenca solo delle rassicurazioni non è un modello di minaccia: **le operazioni sui file non sono eseguite in un ambiente isolato** negli script di ricerca non pubblicati (uno script scrive ovunque lo indichino i suoi argomenti); **gli script e le trascrizioni degli esperimenti storici registrano i percorsi delle workstation** — i punti di ingresso attivi del percorso (`reconstruct_mesh.py`, `sr_views.py`, `diagnostics/e32_route_preprocess.py`, `texpass_loop.ps1`) ora risolvono `$FACET_MODELS`, `$FACET_ASSETS`, `$FACET_PYTHON` e `$BLENDER` e falliscono in modo sicuro con l'uscita `4` (`REFUSED`) quando non sono impostati (`T104`), mentre 112 occorrenze storiche in 24 script di riproduzione sotto `tools/` mantengono `E:\AI\...` percorsi di provenienza; e **i fallimenti imprevisti si manifestano come tracce di Python negli script di ricerca non pubblicati**, senza alcuna `--debug` barriera. Le interruzioni deliberate sono messaggi `ANDON:` che contengono la misurazione che le ha attivate. Questo è il contratto dello strumento di ricerca e [SHIP_GATE.md](SHIP_GATE.md) registra esattamente quando smette di essere sufficiente, il che, per i tre comandi `facet-mcp`, significa che *installa* (`facet-index`, `facet-mcp`, `facet-measure`): restituiscono `0` ok / `1` errore utente / `2` errore di runtime — e, poiché [E22](docs/experiments/E22-ruling.md), **`4` RIFIUTATO** per una barriera attivata o per una `verify` sezione che fallisce, rifiutando con un errore strutturato che indica il passaggio successivo invece di una traccia ([E21](docs/experiments/E21-cli-contract-report.md)).

**E i controlli in questi tre comandi non sono più eliminabili.** Ogni ANDON in quale
aspetto installa `raise`; un semplice `assert` è un'affermazione che `python -O` rimuove silenziosamente,
e 87 dei controlli in questo repository potevano essere rimossi tramite una variabile d'ambiente fino a quando E22
non li ha convertiti. Misurato prima e dopo sullo stesso controllo, in quattro modalità interprete.
**E poiché [E23](docs/experiments/E23-route-gates-report.md), nemmeno i controlli sul percorso che ha prodotto i quattro asset accettati** — i suoi **57 siti su dodici
strumenti**, convertiti come una semplice operazione sui file che nessun test aveva mai eseguito, ciascuno dei quali ora
rifiuta anche sotto `-O` e `PYTHONOPTIMIZE=1`, oltre che sotto un interprete normale.
**E poiché [E25](docs/experiments/E25-ruling.md) la classe è chiusa.** I suoi **133 siti
su 43 file** — gli strumenti di misurazione che hanno prodotto le prove per i quattro
asset accettati sopra — si convertono allo stesso modo, portando il totale che `raise` a **278**.
Esattamente **uno** singolo ANDON `assert` rimane ovunque sotto `tools/`:
`superseded/texpass_thin_mask.py`, che **non viene mai** convertito, perché questi strumenti sono
mantenuti in modo che chiunque possa eseguirli e osservare il loro fallimento nello stesso modo. Questo resto è fissato
**per nome** nella suite di test, in modo che una scansione futura non possa eliminarlo senza modificare
il test intenzionalmente.

**Stato del supporto:** questo repository è sviluppato in modo aperto, su un'unica piattaforma, da un unico responsabile e da una coppia di sessioni di consulenza ed esecuzione a rotazione. `main` è l'unico stato supportato. Non esiste un canale di rilascio, una politica di backporting e nessun SLA: al suo posto c'è la registrazione: ogni affermazione è affiancata dal codice che la produce e [docs/experiments](docs/experiments/) contiene le specifiche, il rapporto e la decisione per ciascuna di esse.

## Requisiti

Blender 5.x, Python 3.11+ con `numpy`, `scipy`, `trimesh`, `open3d`, `Pillow`, `spandrel`, `torch`. È necessaria un'installazione locale di ComfyUI solo per il pennello di riempimento. Sviluppato su un RTX 5090; la quantità di VRAM disponibile è più importante della velocità pura.

**Architettura dell'ambiente.** La suite, gli strumenti MCP serviti (`facet-mcp` e `facet-measure`, tutti e 8 gli strumenti tramite `open3d>=0.20.0` in Python 3.11–3.14) e ogni esecuzione di misurazione in un ambiente Python 3.11–3.14 bloccato (`uv.lock`). Sulle workstation che eseguono `TRELLIS.2` + `CuMesh` / `FlexGEMM` / `o_voxel` estensioni CUDA (come Python 3.13 + `torch` CUDA `sm_120`), l'esecuzione della ricostruzione avviene in `$FACET_MODELS/trellis2-env` (o in un percorso esplicito `-Python` / `--trellis-repo`).

CI esegue il sottoinsieme ermetico della suite su **ubuntu-latest / Python 3.12** con
installazioni fisse (`.github/workflows/ci.yml`); il livello degli artefatti richiede gli alberi registrati sotto `E:\AI\training`, che non sono in git, quindi CI li esclude intenzionalmente.
Localmente, `python -m pytest` esegue tutti i **1592** test e `python -m pytest -m "not artifacts"`
esegue i **1535** test riprodotti da CI.

---

<!-- mcp-name: io.github.mcp-tool-shop-org/facet -->
<p align="center">
  Built by <a href="https://mcp-tool-shop.github.io/">MCP Tool Shop</a>
</p>
