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

Lo stile viene applicato **sull'asset**, nello spazio della texture, e non viene applicato per ogni vista e poi assemblato in seguito. Fornendo alla pipeline un modello in argilla con forme esagerate, questa restituirà una mesh con texture, il cui colore deriva da un riferimento stilizzato di *quella* mesh, con tutto ciò che il riferimento non poteva visualizzare riempito da un pennello di ritocco mascherato e una dilatazione consapevole della superficie.

Prende il nome da entrambe le metà del problema: i poligoni e la superficie che devono rappresentare.

## Installazione

La pipeline stessa è un insieme di script locali che vengono eseguiti su percorsi specificati: clona il repository e leggi [guida introduttiva](https://mcp-tool-shop-org.github.io/facet/handbook/getting-started/).

**Due server MCP e un CLI vengono forniti come pacchetti**: l'indice dei record, in modo che un assistente possa interrogare la traccia delle prove anziché leggerla, e il server di misurazione 3D (aggiunto in v0.4.0 e unificato in Python 3.11–3.14 in v0.9.0), in modo che due asset misurati a distanza di mesi utilizzino un unico percorso di codice con hash di provenienza.

```bash
npx -y @mcptoolshop/facet              # record index MCP/CLI; zero-prerequisite binary launcher
pip install "facet-mcp[measure-full]"  # facet-mcp + facet-index + all 8 facet-measure tools
facet-measure --self-check --json      # check 8-of-8 Open3D tool readiness & SHA-256 hashes
facet-mcp --self-check --json          # check four-leg index certificate without starting stdio
```

*Nota per Linux senza interfaccia grafica (Debian/Ubuntu):* `open3d 0.20.0` collega le librerie condivise di runtime che non sono preinstallate nei container minimi: esegui `sudo apt-get install -y --no-install-recommends libusb-1.0-0 libgl1 libegl1 libx11-6 libidn2-0 libudev1` prima di `facet-measure`.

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

`facet-mcp` è il server MCP stdio che opera sui record (sei strumenti, con la verifica a quattro punti come superficie di controllo che rifiuta), `facet-index` è la CLI monouso (`build` / `verify` / `q` / `claims`) e `facet-measure` (registrato come script della console in v0.9.0) è il server MCP stdio che opera sulle otto mesh e texture 3D numeriche. Esegui `facet-mcp` o `facet-index` all'interno di una copia del repository o passa `--db` / `$FACET_INDEX_DB`.

### `facet-mcp` — 6 strumenti MCP per la registrazione delle decisioni

Ogni parametro include uno schema JSON esplicito `description` (`T103`) e ogni strumento dichiara 4 suggerimenti `ToolAnnotations`:

| Strumento | Parametri | Mutabilità e comportamento |
|---|---|---|
| `record_health` | *(nessuno)* | Sola lettura. Restituisce lo stato di integrità del certificato (`SERVING`, `SERVING_STALE` o `REFUSING`), lo stato per ogni punto della verifica a quattro punti e la differenza di obsolescenza del corpus. |
| `record_query` | `q: str`, `limit: int = 10` (`1..50`), `table: str = "all"` | Sola lettura. Ricerca BM25-ordinata di SQLite FTS5 tra `"all"` o uno dei seguenti: `"experiments"`, `"rulings"`, `"handoffs"`, `"claims"`, `"laws"`, `"phenomena"`, `"profile_decisions"`, `"artifacts"`. Rifiuta se non verificato. |
| `record_get` | `table: str`, `key: str` | Sola lettura. Ricerca di un singolo elemento indicizzato in base alla chiave primaria o a `id` restituito da `record_query`. |
| `record_claims` | *(nessuno)* | Sola lettura. Analizza le affermazioni sullo stato corrente nei documenti gestiti rispetto alla verità di base indicizzata. |
| `record_verify` | *(nessuno)* | Scrittura idempotente in un file secondario (`<db>.cert.json`). Esegue le quattro fasi della verifica (`determinism`, `independent-count`, `no-dangling-pointers`, `seeded-questions`). |
| `record_build` | *(nessuno)* | Ricostruzione idempotente del database derivato (`docs/index/facet.db` + `<db>.cert.json`) dal corpus in formato Markdown, seguita immediatamente dalla verifica a quattro punti. |

### `facet-measure` — 8 strumenti MCP per la misurazione 3D numerica (aggiornato in v0.9.0)

`facet-measure` fornisce la risposta alla **metà numerica** di un confronto e non indica mai se l'output è valido. Ogni payload include la versione del server, l'hash del file dello strumento e un hash di configurazione, e `measure_report` **rifiuta** di effettuare confronti tra elementi non corrispondenti, che è la proprietà per cui è stato creato l'intero sistema.

Verificato eseguendo un **verbo** anziché `--help`: una mesh di controllo restituisce 786.432 facce con un inviluppo di identità completo su una macchina su cui non è presente una copia del repository.

| il tuo Python | `pip install "facet-mcp[measure-full]"` ti fornisce |
|---|---|
| **3.11 / 3.12 / 3.13 / 3.14** | **tutti e otto gli strumenti**: `open3d>=0.20.0` installa i pacchetti ufficiali `cp310–cp314` da PyPI |
| **3.15+** (o `facet-mcp[measure]`) | quattro strumenti leggeri (`mesh_stats`, `mesh_topology`, `anchor_check`, `measure_report`); i quattro strumenti Open3D per il raycast/UV restituiscono **`4` RIFIUTATO** con il nome `open3d` |

*Aggiornato in loco in v0.9.0 (2026-12-19): attraverso v0.8.3, `open3d 0.19.0` pubblica solo i pacchetti `cp38–cp312` su PyPI, quindi Python 3.13 utilizza per impostazione predefinita 4 degli 8 strumenti, a meno che non venga installato manualmente un URL del pacchetto Open3D `main-devel` ([E31](docs/experiments/E31-ruling.md)).
Attualmente, `open3d 0.20.0` include i pacchetti `cp310–cp314` su PyPI, spostando il marcatore su `python_version < '3.15'`. Tieni presente che l'inviluppo di identità registra ancora l'hash del file dello strumento anziché le versioni delle librerie di terze parti.*

| Strumento | Livello aggiuntivo | Parametri | Strumento e misurazione integrati |
|---|---|---|---|
| `mesh_stats` | `[measure]` | `glb`, `head_band="0.78,1.00"`, `grid=256`, `curv_samples=4000`, `profile=None` | `verify/mesh_stats.py` — conteggio di vertici/facce, aree della silhouette ortogonale, quota di poligoni della fascia, curvatura della superficie. |
| `mesh_topology` | `[measure]` | `mesh: list[str]` | `diagnostics/e14_topology.py` — componenti connessi, bordi/bordi non manifold, tenuta stagna, caratteristica di Eulero. |
| `anchor_check` | `[measure]` | `left`, `right`, `label="anchor"` | `verify/anchor_compare.py` — confronto di equivalenza di byte, pixel, array `.npy` o JSON tra file o directory di stato. |
| `measure_report` | `[measure]` | `left=None`, `right=None`, `sheet=None` | Confronto di payload protetto da hash in-process (`left` + `right`, zero dipendenze esterne) o confronto PNG `verify/gate1_sheet.py` (`sheet`). |
| `reach_ceiling` | `[measure-full]` | `prep`, `cameras=None`, `elevated=None`, `facing_min=0.20`, `margin=1.204`, `aspect="752,1024"`, `fit_axis="height"` | `diagnostics/e08_ceiling.py` — limite superiore del raycast Open3D di texel UV validi raggiungibili da un anello di telecamere. |
| `thin_extent_curve` | `[measure-full]` | `glb`, `aspect="752,1024"`, `fit_axis="height"`, `margin=1.204`, `yaws="0..315"`, `elevations="0..0"` | `diagnostics/e12_thin_curve.py` — percentili dello spessore del raggio di raycast anteriore/posteriore per `--thin-extent`. |
| `offsurface_rate` | `[measure-full]` | `prep`, `stage1` | `diagnostics/e12_offsurface.py` — quota di pittura di fase 1 proiettata su texel UV non validi o fuori superficie. |
| `texel_provenance` | `[measure-full]` | `prep`, `stage1`, `final_atlas`, `final_holes=None`, `glb=None` | `diagnostics/texel_provenance.py` — quote di attribuzione di texel validi `reference` / `brush` / `dilation` (+ suddivisione per componente). |

*Attraverso v0.3.1, il pacchetto conteneva due file `.py` e nessuno degli strumenti di misurazione, quindi un server di misurazione installato non aveva nulla da eseguire. Nessuno se n'è accorto per quattro versioni perché questo repository È la copia del repository: lo strumento funzionava dove veniva compilato e non era mai stato altrove.*

⚠ **`pip install facet-mcp` era difettoso in tutte le versioni rilasciate fino a v0.3.0 ed è stato corretto in v0.3.1.** Il pacchetto installa `facet_index` come modulo di primo livello, quindi fino a e compresa la versione v0.3.0, risolveva la posizione del record rispetto a `<venv>/Lib`, che non contiene né il corpus né l'indice, e `build`, `claims` e `q` senza `--db` fallivano.
**Sulla versione v0.3.0 o precedente, utilizza il binario `npx` sopra.**

A partire da v0.3.1, la radice viene risolta **verificando la presenza del record** anziché presupponendola: esegui uno dei due comandi all'interno di una copia del repository e lo troverà; eseguilo da qualsiasi altra posizione e si interromperà con il messaggio **`4` RIFIUTATO**, indicando entrambe le directory che ha provato e entrambi i marcatori che ha cercato.
`$FACET_INDEX_DB` viene ora letto da entrambi i comandi e seleziona quale *indice*, non quale *corpus*. Misurato su un pacchetto compilato da `main` e installato in un ambiente virtuale pulito: [E24](docs/experiments/E24-ruling.md).

*Questo blocco è stato corretto due volte. Inizialmente recitava `pipx install facet-mcp # or the Python package directly`, finché la verifica della v0.3.0 non ha eseguito un **verbo** invece di `--help`. Successivamente, indicava che il pacchetto "funziona solo per `q` e `claims`" — **`claims` non funzionava nemmeno**, cosa che E24 ha scoperto eseguendolo. Entrambe le correzioni sono presenti in [known-defects.md](docs/known-defects.md) con le relative misurazioni.*

## Situazione attuale

**Quattro risorse accettate, appartenenti a quattro classi di soggetti, con punteggio zero.** Ognuna è stata valutata dal Direttore in base alle proprie caratteristiche (sul GLB o su fogli di dimensioni reali), e non in base a una metrica che superi una soglia.

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/facet/main/docs/brand/four-accepted-assets.png" alt="Four accepted 3D assets built by facet: Galleon, Dragon, Character (W3), and Garnet Longsword" width="760">
</p>

| soggetto | classe | accettato | riferimento / pennello / dilatazione |
|---|---|---|---|
| **Character (W3)** | umanoide | [2026-08-04](docs/experiments/E08-ruling-gate0.md) | 68.8 / 4.2 / 27.0 |
| **Galleon** | veicolo, struttura sottile | [2026-08-05](docs/experiments/E04-ruling.md) | 36.89 / 6.87 / 56.24 |
| **Dragon** | bestia, membrane alari | [2026-08-07](docs/experiments/E12-ruling.md) | 44.15 / 3.07 / 52.78 |
| **Longsword** | oggetto di scena, near-2D, grigio su grigio | [2026-08-08](docs/experiments/E14-ruling.md) | 45.25 / 2.07 / 52.68 |

Le quote si riferiscono a texel validi e **non sono confrontabili tra diversi soggetti** – una nave
nasconde la maggior parte di sé all’altezza degli occhi e un animale ne nasconde metà. Confrontare ciascuno con il proprio
limite di portata predefinito, rispetto al quale si ottengono risultati nell’intervallo **86–93%**: la differenza tra
le righe è di geometria, non di regressione. [Valori completi, con i rispettivi denominatori](docs/handbook/subjects.md).

**Un quinto soggetto è in fase intermedia e rappresenta il primo riferimento creato partendo da un modello di riferimento (17/08/2026 → 19/08/2026).** A1, "l'archivista", è stato creato a partire da un riferimento che contiene la propria ricetta integrata, anziché da un modello in argilla, e ogni fase successiva è stata basata su questo: il canone è stato approvato su **16/16 superfici** prima che esistesse una mesh, una mesh è stata approvata dal Direttore, una scena ha riprodotto il riferimento **pixel per pixel per tre volte**, un set di otto viste gemelle con un manifesto sha256 è stato accettato e sono stati rilevati due fallimenti di contaminazione, ciascuno misurato in base a un meccanismo prima di apportare qualsiasi modifica. La fase di rendering è stata approvata il [19/08/2026](docs/experiments/E70-baked-look-report.md) — **in base all'identità e all'insieme di elementi, e questo è l'ambito completo di tale approvazione.**

**Quindi, il pennello si è aperto e ora disegna solo all'interno dei fori.** Il primo tratto è stato applicato con un angolo di 90 gradi il 19/08/2026: l'invarianza ANDON ha registrato **0,014 lv con la componente calda più grande di 0 px** al di fuori della figura, su un totale di 472.318 px testati, e `commit` ha disegnato **3.585 texel**, riempiendo i fori **da 2.044.423 a 2.040.838**, con l'atlas di origine verificato byte per byte in seguito. Alla scala del Direttore, il triangolo pallido all'altezza del colletto della giacca è diventato viola e la cucitura appare come un unico elemento. Non ha inventato un volto, ruotato la testa o dipinto una seconda giacca.

**Il risultato metodologico è più importante della risorsa.** In tutto questo processo, l'intensità di ControlNet non è mai stata modificata: ogni correzione ha **eliminato una causa** anziché applicare una forza su di essa. Due dei fallimenti erano dovuti a difetti nelle specifiche dell'advisor, rilevati dai sistemi di controllo e da una revisione esterna prima che venisse assegnato un punteggio, e entrambi sono indicati nel registro con la misurazione che li ha invalidati.

**Si tratta di una pipeline, non di un generatore di un singolo elemento.** Contraddire la specifica su otto elementi nominati fa sì che il prompt vinca con un punteggio di **8/8** — ΔE mediano di 46,3 rispetto a 6,2 su cinque controlli mantenuti — mentre la figura rimane la stessa. La struttura è mantenuta dalla mesh e dal controllo; gli attributi nominati sono gestiti dal prompt.

**La questione del proiettore è stata risolta il 16/08/2026** ([E45](docs/experiments/E45-warp-and-aov-kickoff.md)–[E49](docs/experiments/E49-finish-and-cap-kickoff.md)). Le otto immagini **compongono**: ricostruite a partire dal bundle per ogni vista, utilizzando pesi per bordo × orientamento × visibilità, l'atlas ha superato per la prima volta la soglia di accettazione del Direttore in questo percorso — due volte, su due percorsi diversi — accanto a un atlas già rilasciato il cui percorso stava distruggendo l'immagine. La catena che ha permesso di ottenere questo risultato è disponibile in `tools/` (`emit_view_aovs`, `s3_composite`, `flow_estimate`, `s3_run`, `s3_sheet`, `atlas_from_aovs`, `twin_mesh_warp`), ed è stata realizzata in gran parte attraverso un canale di revisione esterno le cui richieste di calibrazione nominate sono state mantenute **venti su venti**, ognuna verificata qui eseguendola prima di fidarsi della build.

**Il canone è un insieme di dati e determina la spesa (17/08/2026).** La specifica dell'identità ha nominato diciassette elementi; il flusso di lavoro che ha generato le copie ha nominato sedici elementi; la configurazione predefinita che verrebbe utilizzata in una nuova esecuzione ha nominato sei elementi. Nessuno di essi era collegato, quindi quattro iterazioni hanno corretto la composizione a valle di un'immagine che era errata alla fonte. Il canone è ora un database con chiave **superficie**: un elenco di elementi non può mostrare cosa manca e un elemento nullable rende un foro una riga, e `canon_gate` viene eseguito **all'interno** degli strumenti che creano una generazione, prima che esista la directory di output. Una generazione il cui prompt non copre il canone approvato viene rifiutata e non viene scritto nulla.

**Si tratta di un router ed è configurato per il fail-closed.** Risolve un soggetto nel suo file di canone, copre un prompt in **entrambe** le direzioni e gestisce un ambito. **Uno strumento che crea una spesa e a cui non viene fornito alcun canone non procede in modo silenzioso: lo rifiuta.** L'alternativa per un soggetto che non ne ha realmente è supportata da un censimento e non può essere utilizzata da un soggetto che ne ha: `--no-canon --subject GALLEON` procede e si annuncia; `--no-canon --subject W3` viene **rifiutato**, perché W3 ha delle superfici. Questo chiude la casella di controllo per costruzione anziché per convenzione, ed è importante perché la forma precedente — `if args.canon:` — ha permesso al driver PowerShell già rilasciato di superare il controllo in silenzio.

**La seconda direzione è quella che rileva un difetto reale.** Verificare che il prompt *contenga* il canone individua un prompt limitato. Verificare che tutto ciò che è presente nel prompt *sia* canone individua una frase che nomina qualcosa che il personaggio non ha, e ce n'era una presente nel valore predefinito attivo: **`gold necklace`**, che questo repository aveva già misurato come un errore di denominazione del medaglione della cintura dorata, *"e l'elemento sopravvive per caso."* Un prompt che include tale frase ora restituisce `missing: 0` e viene comunque rifiutato, nominando la clausola.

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

`prof_hit 5/19` è un **campione lasciato intenzionalmente danneggiato**: è il valore predefinito attivo che una esecuzione utilizzerebbe effettivamente, quindi la prima `--profile character.json` dovrebbe interrompersi. Riparare la stringa eliminerebbe le prove.

**Ed è presente una scheda di lavoro, perché i quattro soggetti privi di un canone non si muoveranno
da soli.** Emette da ogni superficie il *tipo* di soggetto: quindi un buco è una riga prima
che qualcuno lo abbia nominato, trasformando un file IDENTITY.md in un inventario, collegando
le giunture a coppie per confermare e riservando spazi per ogni visualizzazione. È
**strutturalmente incapace di riempire uno spazio**, ed è questa la proprietà che viene testata:
una frase "velenosa" che arriva con una superficie già assegnata non viene scritta. Generare un
canone significa far camminare un riferimento; la scheda di lavoro rende semplicemente questa
operazione più economica e completa.

**Il confine del "gate" è definito, piuttosto che lasciato alla scoperta.** Verifica le frasi del
canone convalidate in entrambe le direzioni, all'interno di un determinato ambito. Non verifica
paraphrasi o sinonimi: un abbinamento semantico inserirebbe un modello all'interno di un "gate",
cosa che questo repository rifiuta in linea di principio, né verifica gli elementi per ogni
visualizzazione finché non viene dichiarato un ambito di visualizzazione, né se un materiale
nominato è atterrato sulla *corretta* superficie. Gli spazi di ambito esistono e le loro liste di
superfici sono vuote: riempirli è un'operazione che richiede l'intervento umano, proprio come
riempire gli spazi. Quattro soggetti hanno un file IDENTITY.md e nessun file JSON delle
superfici: l'operazione è stata lasciata incompiuta, piuttosto che generata senza aver prima
esplorato il riferimento.

**Si misura quanti elementi può contenere un prompt, e non raggiunge il canone.** La letteratura
attribuisce un costo a ogni elemento aggiunto al prompt, in base alla probabilità che gli
elementi vengano effettivamente visualizzati, su una scala molto inferiore alla nostra, quindi
un posto su Opus ha chiesto se le immagini già pagate potessero risolvere il problema.
**Non possono, e il motivo è strutturale:** nessun elemento nel corpus mantiene la sua frase
costante mentre il numero di elementi circostanti varia *e* può essere assente. Ciò che offrono
è un limite unilaterale, da cinque prompt con una sola telecamera con controllo, maschera e
seme identici: su una scala di elementi da **10 → 17**, la rimozione di elementi non ha
cambiato nulla rispetto a quando c'erano 10 elementi, mentre una variazione dell'identità a
*zero* elementi ha spostato l'intero intervallo di calibrazione. **Il canone di W3 richiede 19
elementi, e il corpus non lo raggiunge mai** ([E55](docs/experiments/E55-density-vs-identity-report.md)). Lo studio stampa i tre numeri che
vengono combinati: 24 superfici di prompt, 25 controlli richiesti, 19 elementi univoci, quindi
un conteggio della copertura non viene mai confrontato con una misurazione del numero di
elementi.

**Un sesto soggetto è stato coinvolto per rispondere a una domanda diversa e ha restituito un
risultato negativo (2026-09-22).** È stata ricostruita una guardia del porto per `ai-rpg-stage` per testare
cosa succede *dopo* la verniciatura (pose e oggetti di scena), e la ricostruzione avviene in
modo pulito, ma poi **fallisce l'auto-rigging.** Quattro possibili cause sono state eliminate
tramite misurazione, piuttosto che tramite argomentazione: input non texturizzato, numero di
componenti, topologia della mesh e la posa. **Il discriminatore non è stato identificato**, e
[`canon/BASE-FIGURE.md`](canon/BASE-FIGURE.md) contiene la tabella di ciò che è stato provato, pur rifiutandosi di indicare una
causa, perché l'unica causa che questo repository ha indicato, la separazione braccio-torace, è
stata smentita nello stesso lasso di tempo da una vera posa A che è fallita con una separazione
*maggiore* rispetto a una posa che ha avuto successo.

**Il risultato è un contratto di dimensioni e due "gate".** Ogni ricostruzione che questo metodo
produce viene normalizzata a **1,002 sul suo asse più lungo**, misurata su quattro risorse
non correlate, con tre decimali, quindi una mesh di oggetti di scena non ha affatto una vera
scala e uno scudo termico caricato così com'è è una porta di 1,8 m. La dimensione reale di un
oggetto di scena viene ora dichiarata una sola volta in millimetri, archiviata accanto al file e
verificata, piuttosto che semplicemente accettata (`tools/prop_scale.py`, unità di scena **1,0 = 1,8 m**). Un
oggetto di scena che *tocca* una figura in un solo vertice non viene mantenuto, quindi il "gate"
di contatto segnala una distanza minima **e un'area di contatto** (`tools/verify/prop_contact.py`): l'asset che ha
innescato l'operazione ha toccato in 0,00072 su 97 punti su 624.510 ed era chiaramente in
contatto solo in minima parte. E il risultato di un auto-rig viene ora letto, piuttosto che
presunto: `tools/verify/rig_report.py` indica le giunture, confronta la mesh come un *insieme*, piuttosto che come un
numero, e indica se lo skinning è presente.

**Una mano con sei dita ha raggiunto una scheda accettabile superando quattro "gate" che non
potevano vedere le mani.** Il direttore l'ha trovata semplicemente guardando. La clausola 7 del
canone (cinque dita per mano) esiste perché la clausola 2 l'ha causata, e ora le mani sono un
elemento di accettazione nel suo zoom, piuttosto che qualcosa di cui le metriche tacevano.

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

**Il salto tratteggiato è nuovo ed è deliberatamente non solido.** La prima casella del percorso
ha sempre indicato *concetto in argilla*, e fino ad ora nulla di ciò ha prodotto un oggetto: ogni
argilla è arrivata manualmente ed è stata elaborata durante il processo. Ora esiste uno strumento
concetto→argilla e la sua prima coppia è stata elaborata a grandezza naturale: posa, fasce da
polso, medaglione della cintura e orlo strappato sono stati tutti inclusi; la massa della criniera
no; la perdita di colore è stata misurata sull'intero fotogramma con **C\* p99.9 = 13,15** con uno
sfondo cromaticamente uniforme. **Ciò che questa coppia non può mostrare è se la mesh torna
migliore**, che è l'unica domanda che la promuove, quindi rimane un candidato con le sue
prove registrate: **[preparazione del concetto](docs/concept-prep.md)**.

## Cosa lo fa funzionare

Sei risultati, ciascuno dei quali richiede un esperimento e ciascuno dei quali può essere generalizzato al di là
del soggetto che lo ha prodotto. [La versione estesa, con le misurazioni](docs/findings.md).

- **Prima la forma, poi lo stile.** I ricostruttori interpretano il rumore superficiale come geometria. Un modello di argilla pulito, simile a una scultura, con piani deliberatamente esagerati, produce una topologia migliore rispetto a uno sprite stilizzato; la copia stilizzata viene generata contemporaneamente e diventa il riferimento cromatico.
- **Definisci il volto, ottieni un volto.** Un ritaglio che mostra solo il busto aggiunge il **310–450%** di poligoni alla testa e la differenza è strutturale: palpebre separate, un arco sopraccigliare, cavità nasali modellate, e non semplicemente una sfocatura più accentuata.
- **Le copie appartengono a una mesh, non a un personaggio.** Riutilizza una copia su diverse mesh e la copertura si riduce del **62% → 22,7%**, perché le braccia si proiettano nello spazio vuoto accanto al modello. Genera le copie dalla mesh su cui stai per applicare le texture, ogni volta.
- **L'identità appartiene al prompt.** Un elemento canonico non menzionato nel prompt viene aggiunto per caso e scomparirà allo stesso modo: questo è stato misurato quando le ginocchiere dorate si sono rivelate visibili nell'immagine solo attraverso il rumore in un ControlNet danneggiato.
- **Chiedi alla geometria, non a una soglia.** Sostituire una maschera basata su chiave con la silhouette esatta ottenuta tramite raycast ha spostato la copertura di riferimento dal **28,4% al 39,1%** di texel validi: in modo strettamente additivo, senza diffusione, senza GPU. Il keying basato sulla mediana degli angoli ha fallito **quattro** volte qui ed è stato abbandonato: al suo posto, una sfumatura dipinta, un rendering di argilla in scala di grigi, lo sfondo illuminato di un modello di diffusione e un riferimento di diffusione i cui angoli coprono L\* 48,1–81,1. ⚠ La forma è ancora presente in un prodotto, `tools/verify/gate_mesh.py`, che campiona un singolo angolo: qui viene esplicitamente indicato, invece di essere gestito in modo silenzioso.
- **Elimina ciò che nessuna telecamera può vedere, dall'atlante e mai dalla mesh.** Il 49% dei texel dell'atlante non è visibile dall'esterno; escludendo queste facce, l'interpolazione viene ridotta del 68%. Escludere invece di eliminare rende il fallimento impossibile, anziché semplicemente rilevabile.

## Cosa non è stato risolto

Indicati e misurati, nella pagina principale anziché in una nota a piè di pagina. [Tutti, presenti nel codice](docs/known-defects.md).

- **Alcune mappe di superficie visibili corrispondono allo spazio dell'atlante, ma nessuna delle operazioni di baking le modifica**, e vengono renderizzate come il nero predefinito non modificato dell'immagine. Il sistema di baking di Blender utilizza il campionamento del centro del texel, quindi un triangolo che non si sovrappone al centro di alcun texel rimane vuoto; i suoi stessi sviluppatori
[hanno identificato il meccanismo e implementato una correzione](https://projects.blender.org/blender/blender/pulls/161752)
due settimane dopo la build su cui sono stati effettuati tutti i calcoli. Si tratta di una proprietà del percorso,
non di un singolo oggetto: misurata su un asset, **non misurata sugli altri quattro**.
- **La fascia di transizione occupa lo 0,00% del riferimento della fase 1** su tutte e otto le telecamere; l'acciaio su uno sfondo grigio si posiziona esattamente sulla soglia del riferimento. L'unione risolve il 55,72%.
- **Le giunzioni delle pennellate non sono allineate per impostazione predefinita (l'opzione `--seam-sigma` è stata aggiunta in v0.9.0).** Nelle esecuzioni storiche registrate, un confine di provenienza si discosta di **5,5 volte** dalla variazione ordinaria della texture; la regione identificata dal direttore si discosta di **9,5 volte**. ⚑ **Aggiornato in v0.9.0:**
`texpass_iter.py commit --seam-sigma <float>` ora fornisce una regolarizzazione per ogni isola e
un livellamento tonale di confine Gaussiano Shepard sulle nuove texture (mantenendo
un delta di `0.000000` sulle texture già stilizzate e riducendo le transizioni di confine sintetiche di `>75%`
in `T105`, mentre `selftest` ora viene eseguito in una directory temporanea isolata, in modo che gli alberi `--state`
rimangano identici in termini di byte in `T104`); le modifiche predefinite rimangono non allineate per garantire la coerenza durante la riproduzione storica.
- **La dilatazione predefinita dell'atlante si estende tra isole non correlate (`--island-bounded` e
`--surface-aware` disponibili).** Con la dilatazione predefinita precedente, il 74,9% dei texel dilatati
prende il colore da un'altra isola, con una distanza mediana di 0,177 su una figura alta 1,0. ⚠
**Questa percentuale si riferisce ai texel dell'atlante e non è un'affermazione su ciò che una telecamera vede**: la dilatazione
rappresenta il 26,95% dell'atlante renderizzato e il **4,95% dei pixel della figura renderizzata**, con un rapporto di 0,18.
La pittura si trova in mappe ampie, i fori in mappe piccole, quindi un texel dilatato è economico nello spazio dello schermo. ⚑ **Aggiornato in v0.9.0:** `texpass_finalize.py --island-bounded` limita la dilatazione dell'atlante della fase 1
strettamente a `valid & ~grown` senza sovrapposizioni prima della dilatazione a 16 passaggi (eliminando la sovrapposizione tra i bordi in `T105` insieme a `--surface-aware`, con un riempimento 3D del vicino più prossimo).
- **⚑ Il difetto che determina l'accettazione è legato alla PITTURA, non a nessun tipo di riempimento** — regioni che presentano il colore di un altro materiale, che nessuna statistica di macchie può rilevare. Misurato in tre modi da tre sessioni in tre spazi: **91,05% `reference`, con un aumento del 0,99**, perfettamente in linea con il valore di base; la stessa classe nel verde tessuto **68,46% `reference`**; e su una sottile fascia, i texel dipinti della superficie **18,77%** sono contaminati rispetto al **5,55%** del riempimento di dilatazione.
Il riempimento proviene correttamente dal vicino dipinto più vicino, e quel vicino è già errato. La miscela stessa è una suddivisione a due bande non documentata
(`M + gaussian_blur_σ16(B − M)`) che misura il **peggiore tra quattro** valori alternativi sugli stessi
punti.
- **⚑ Una superficie dipinta presenta delle bande e questo è il risultato dell'analisi di proprietà che porta all'accettazione dell'asset.** La superficie gemella di A1 è una singola tonalità continua; il baking è suddiviso in strisce verticali di diverse tonalità di pesca. `project_twins` è **chi vince prende tutto**: una telecamera vince in modo definitivo ogni texel in base al peso della prospettiva, alla proprietà piuttosto che alla media, e la superficie è vista dalla vista frontale e dai due quadranti a 45°, che **non concordano sul valore del colore di R 13,0 / G 13,9
/ B 18,3** lungo l'anello accettato. Ovunque due mappe UV sulla superficie siano di proprietà di
telecamere diverse, la discrepanza si manifesta come un gradino netto, quindi **le bande sono confini di isola, non sporcizia** — e nemmeno la classe del foro grigio. **Lo strumento non può correggerlo strutturalmente**: `commit` scrive solo sui texel del foro e i texel stilizzati sono bloccati. Sono state identificate due soluzioni, ma nessuna è stata implementata: lasciare che la vista frontale possieda l'intera fascia o consentire una miscela di giunzione che **riscriva la pelle stilizzata**, cosa che nessuna fase di questo percorso può fare attualmente.
La media ponderata è già accumulata nello strumento e l'atlante miscelato esiste già
sul disco; nessuno l'ha mostrato al direttore. **Questo era presente nella scheda da cui è stato approvato il baking**, e l'approvazione copriva l'identità e l'insieme degli elementi: un difetto aperto su un artefatto accettato non è una contraddizione, ma la registrazione non deve indicare che l'approvazione copra una proprietà che nessuno ha valutato.
- **Le viste non sono mai indipendenti, il che limita ogni correzione di miscelazione.** Per ogni gruppo di difetti,
**il 100% delle superfici con due o più telecamere che contribuiscono si trova all'interno di un angolo di 90°**
(mediana 45°), e il 21% delle superfici difettose è visto da una sola telecamera. Le viste adiacenti con controlli quasi identici falliscono insieme, quindi i vantaggi multi-vista pubblicati della fotogrammetria non si trasferiscono qui in modo diretto.
- **Ogni ricostruzione in questo percorso è un guscio cavo a doppia parete**, con pareti di circa due
voxel. Nessun predicato volumetrico è valido su uno di essi.
- **Le superfici presentano discrepanze a confini di materiali non identificati, e il canone è il punto cruciale**
(2026-08-16). La deformazione interna dalla superficie alla mesh misurata è **da 3,5 a 11,1 px, con una mediana**, rispetto alle mediane della silhouette da 1,2 a 3,0; ogni regione che il direttore ha evidenziato (taglio della manica, mano, parte superiore dello stivale) è una giunzione di materiali che il prompt di generazione non ha mai nominato. ⚠ **CORRETTO il 2026-08-17, e la correzione rafforza la scoperta.**
Questo testo recitava: "il prompt registrato contiene sei elementi", ma è stato riscontrato che ne unisce due diversi. Il flusso di lavoro che ha generato le superfici gemelle nomina **16/17**, mancando solo la presa; il *profilo predefinito del pennello* nomina sei elementi. Entrambi sono veri, e la frase conteneva un errore su questi. Ciò che conta di più: la presa, il bracciale, la protezione per la gamba e la mano
appaiono **zero** volte nel prompt di 16 frasi, perché **non esiste alcun elemento per essi nel canone**. Un prompt completo non può comunque nominare una mano che non è mai stata specificata.
✅ **CHIUSO il 2026-08-17** — l'elenco delle superfici viene esaminato, completato e **24/24 elementi sono stati convalidati**, e il gateway ora rifiuta un prompt che non li copre.
- **Dal 4,65 al 5,57% dei texel validi sono superfici che nessuna telecamera a anello piatto può vedere** — non superano il controllo della profondità in nessuna vista, nessuna traiettoria di proiezione può dipingerli e la pipeline fornita li ha riempiti con la dilatazione cieca rispetto all'isola che ha creato le macchie scure. Hanno bisogno di una politica (materiale neutro, pennello o accettazione), non di una correzione
([rapporto E49](docs/experiments/E49-finish-and-cap-report.md)).
- **Poligoni colorati piatti sulle schede di qualità accettabile** — l'unica classe aperta del direttore.
⚠ **L'ipotesi del passaggio di riempimento è FALSIFICATA (2026-08-17).** Il riempimento orfano misura *inferiore*
al proprio valore di base nel difetto (0,27), le aree si trovano per il 90-99% su texel dipinti ordinari e lo stesso difetto è presente in un rendering creato da un atlante che precede la correzione ritenuta responsabile. Invece, è stato rintracciato alla sua fonte: la superficie gemella della vista di rendering è pulita, e una **vista diversa** possiede 97/115 pixel difettosi con un angolo di 0,68 rispetto a 0,60. La macchia angolare è un **artefatto di dispersione** e il colore è una reale discrepanza tra le viste su una superficie che è già stata identificata, quindi una rigenerazione della superficie gemella non è giustificata dal fatto che "il difetto si trova nelle superfici gemelle".
⚠ **E anche la correzione proposta in questa pagina è FALSIFICATA (2026-08-17).** Recitava: *"un compositore che preferisce la vista di destinazione è la correzione definita e non ha costi."* Il compositore esisteva già ed era già l'impostazione predefinita; misurato rispetto al classificatore piatto sulle immagini di un'esecuzione registrata, l'impostazione "prima la vista di destinazione" **aumenta** il conteggio nella vista di destinazione (38 → 40) e lo aumenta notevolmente in altre due (23 → 64, 36 → 110), diventando *più* connesso. Il meccanismo: **la forma è proprietà, il colore non lo è.**
L'oliva è la pittura della vista 6 di una superficie che la vista 6 sta dipingendo correttamente, quindi nella vista di destinazione 6, dove "prima la vista di destinazione" significa *preferire la vista 6*, la politica massimizza esattamente la pittura di cui è composto il difetto. **Una politica di proprietà non può correggere una discrepanza di colore tra le viste su una superficie correttamente attribuita**, il che elimina la famiglia piuttosto che un solo ramo ([E52](docs/experiments/E52-target-first-flats-ruling.md)). Ciò che resta è una questione di pittura e ha un costo di generazione. *Testo sostituito, conservato in base alla regola delle correzioni: "isole orfane delle dimensioni di singoli triangoli, riempite in modo piatto da campioni adiacenti al bordo presi con la silhouette non erosa."*

- **Una ricostruzione che non eseguirà il rigging automatico, senza un discriminatore noto.** Uno dei sei soggetti viene ricostruito correttamente e il rigging automatico fallisce. Input senza texture, numero di componenti, topologia della mesh e la posa vengono eliminati ciascuno tramite misurazione, e la causa per cui questo repository *ha* indicato è stata falsificata nella stessa ora, quindi la tabella rimane senza. Porre un rig che esiste ha un limite misurato piuttosto che una soluzione: circa 20 gradi di rotazione del braccio rimangono stabili, circa 110 gradi danneggiano le spalle e il fissaggio rigido della piastra [non lo ripara](docs/tools.md) — tutti e tre i tentativi di riparazione sono stati misurati e tutti e tre sono falliti.
- **Nessun elemento di scena è stato montato e accettato.** Il contratto di dimensione e il gate di contatto esistono e vengono testati su mesh sintetiche a una distanza nota. Nulla è stato ancora posizionato in una mano e valutato durante lo zoom del Direttore, e fino a quando ciò non accade, il gate è uno strumento privo di elementi su un asset reale.

## Come funziona questo repository

La disciplina è tanto importante quanto il processo, ed esiste per un motivo: un ciclo precedente ha eseguito dieci sessioni in cui ciascuna ha valutato il proprio output e ha scritto conclusioni che la sessione successiva ha considerato come fatti stabiliti. Nulla in quel ciclo era verificabile.

- **Specifiche prima del lavoro, relazione dopo, decisione finale** — e la sessione che progetta un esperimento non valuta mai i propri risultati. Settantatré esperimenti sono presenti [nel registro](docs/experiments/).
- **Le correzioni vengono applicate al loro posto, accanto alla misurazione che le ha confutate**, mai come semplici eliminazioni. Sei affermazioni ereditate sono state falsificate nella sessione iniziale, e tutte e sei sono ancora leggibili accanto a ciò che le ha sostituite.
- **I fallimenti rimangono nel repository con la loro motivazione.** [`tools/superseded/`](docs/tools.md) non è un archivio: chiunque può eseguire questi strumenti e osservare il loro fallimento nello stesso modo.
- **Un risultato negativo è un successo completo**, segnalato e chiuso piuttosto che modificato per raggiungere un valore specifico.
- **I test sono associati al commit che tocca il codice** — 1573 superati da due persone, con CI basato sui percorsi per i 1516 elementi ermetici.
- **Il registro è consultabile.** Un indice SQLite + FTS5 sull'intero percorso, verificato su quattro livelli. Ha trovato un numero di decisioni che il testo aveva indicato in modo errato in tre siti, contando il registro stesso.

## Dove si trova tutto

| Documento | Cosa contiene |
|---|---|
| **[Il manuale](docs/handbook/index.md)** | la guida: la sequenza delle fasi, i soggetti, il sistema di profili |
| **[Elementi di scena e rig](docs/handbook/props-and-rigs.md)** | la fase successiva alla verniciatura: il soggetto che non eseguirà il rigging automatico e i due contratti che rendono un elemento di scena un elemento di scena |
| **[Preparazione del concetto](docs/concept-prep.md)** | il candidato per la modellazione in argilla: il suo percorso iniziale (Gate 0), il suo posizionamento e l'elemento di licenza che apre |
| **[Il registro](docs/experiments/)** | settantatré esperimenti: specifiche, relazione, decisione e ogni previsione indicata prima della misurazione |
| **[Cosa ha imparato il processo](docs/findings.md)** | le scoperte durature e le regole ottenute con fatica, per intero |
| **[Stato di ogni strumento](docs/tools.md)** | cosa funziona, cosa è obsoleto e le prove per ciascuno |
| **[Difetti noti](docs/known-defects.md)** | tutto ciò che non è stato risolto, misurato e localizzato nel codice |
| **[Il ciclo, come è avvenuto](docs/arc-history.md)** | la cronologia, con le correzioni intatte |
| **[CLAUDE.md](CLAUDE.md)** | come lavorare qui: i ruoli, le regole e il costo di ciascuno |

## Posizione della licenza

Ogni fase viene eseguita localmente e in modo commercialmente corretto: Pixal3D (MIT), TRELLIS.2 (MIT), VAST-AI/UniRig (MIT), SDXL (OpenRAIL++), MV-Adapter (open), open3d (Apache-2.0), spandrel (MIT), RealESRGAN anime6B (BSD-3), Blender, numpy, scipy, trimesh. In v0.12.0, `tools/character_backends.py` applica meccanicamente questa matrice di licenze commerciali, abbinata a `tools/pbr_calibrate.py` (calibrazione della rugosità dielettrica), `tools/albedo_delight.py` (miglioramento separato per frequenza), `tools/rigid_armor_weights.py` (stabilizzazione della pelle della piastra rigida) e `tools/cumesh_preflight.py` (Blackwell `sm_120` `CuMesh` picco/preflight VRAM statica).

Deliberatamente esclusi, con la motivazione: **nvdiffrast** (non commerciale — applicato qui tramite un meccanismo di sicurezza strutturale, non tramite attestazione), **Hunyuan3D-Paint** (licenza non valida nell'UE, nel Regno Unito e in Corea del Sud), **MVPaint** e **TEXGen** (nessuna licenza), e **UltraSharp / SUPIR / StableSR** (upscaler non commerciali).

**Il limite dell'affermazione, indicato piuttosto che lasciato alla scoperta.** Descrive il **percorso registrato** — le fasi nel diagramma sopra, a partire da image-to-3D. Il candidato per la modellazione in argilla a monte attualmente viene eseguito su un'API cloud chiusa i cui termini questo repository **non ha verificato**, quindi nessuna affermazione di licenza qui copre un asset creato da uno dei suoi elementi di argilla. Questo è un elemento aperto con un percorso definito per risolverlo: il modello locale con licenza corretta è **Qwen-Image-Edit (Apache-2.0)**, e **FLUX.1-Kontext [dev] è escluso per le stesse ragioni di nvdiffrast** — pesi non commerciali. Entrambi sono stati verificati rispetto al catalogo dei modelli dello studio piuttosto che richiamati; la motivazione è in [preparazione del concetto](docs/concept-prep.md).

## Modello di fiducia e di minaccia

facet viene eseguito interamente sulla tua macchina: ogni strumento è uno script che esegui su percorsi che digiti, quindi la domanda utile non è *quali autorizzazioni richiede questa app* ma *cosa fanno questi script sulla tua macchina*. Risposta fornita tramite misurazione, con ogni ciclo eseguibile di nuovo; la politica completa è in [SECURITY.md](SECURITY.md):

- **Dati interessati:** mesh, texture, immagini e file JSON sul disco locale, nei percorsi specificati nella riga di comando. Inoltre, `docs/index/facet.db`, che è *derivato*: non contiene nulla che non fosse già un file in questo repository e `facet_index.py build` lo rigenera da zero.
- **Dati NON interessati:** nessuna credenziale, mai. Nessuno di questi elementi legge, memorizza o trasmette token, chiavi o password, e nessuno di essi è presente nell'albero: è stata effettuata una scansione per chiavi con prefisso del provider, GitHub PAT, token Slack, ID chiave AWS, blocchi di chiavi private, token di autenticazione e assegnazioni inline `api_key`/`password`, **nessuna corrispondenza**, nessun file che assomigli a una credenziale è stato rilevato.
- **Nessun telemetria.** Nessun dato viene raccolto o inviato. Non è prevista alcuna opzione di esclusione, perché non c'è nulla da cui escludere.
- **Traffico di rete:** su tutti i 188 script Python presenti in `tools/`, solo due aprono una socket: `restylize_views.py` e `texpass_brush.py`, ed entrambi chiamano un'API HTTP ComfyUI all'indirizzo `--host`, **impostazione predefinita `127.0.0.1:8188`** (`brush_cloud_step.py` e `e12_pair_cloud_step.py` creano localmente file JSON per il flusso di lavoro senza aprire socket, e i server pubblicati `facet-mcp` / `facet-measure` non effettuano alcuna chiamata di rete).
- **Autorizzazioni:** utente standard. Nessun aumento di privilegi, nessuna installazione di servizi, nessuna modifica delle impostazioni di sistema o del registro di sistema.

Vengono evidenziati tre aspetti critici anziché essere semplicemente affermati, perché una nota di sicurezza che elenca solo rassicurazioni non è un modello di minaccia: **le operazioni sui file non sono eseguite in un ambiente isolato** negli script di ricerca non pubblicati (uno script scrive ovunque lo indichino i suoi argomenti); **gli script e le trascrizioni degli esperimenti storici registrano i percorsi delle workstation**: i punti di ingresso attivi (`reconstruct_mesh.py`, `sr_views.py`, `diagnostics/e32_route_preprocess.py`, `texpass_loop.ps1`) ora risolvono `$FACET_MODELS`, `$FACET_ASSETS`, `$FACET_PYTHON` e `$BLENDER` e, in caso di mancata impostazione (`T104`), si interrompono con un codice di uscita `4` (`REFUSED`), mentre 112 occorrenze storiche in 24 script di riproduzione in `tools/` conservano i percorsi di provenienza `E:\AI\...`; e **i guasti imprevisti si manifestano come tracce di errore di Python negli script di ricerca non pubblicati**, senza alcuna protezione `--debug`. Le interruzioni deliberate sono messaggi `ANDON:` che contengono la misurazione che le ha attivate. Questo è il contratto dello strumento di ricerca e [SHIP_GATE.md](SHIP_GATE.md) registra esattamente quando smette di essere sufficiente, il che, per i tre comandi `facet-mcp` che *installano* (`facet-index`, `facet-mcp`, `facet-measure`), è avvenuto: restituiscono `0` ok / `1` errore utente / `2` errore di runtime e, poiché [E22](docs/experiments/E22-ruling.md), **`4` RIFIUTATO** per una protezione attivata o per un ramo `verify` che non funziona, rifiutando con un errore strutturato che indica il passaggio successivo anziché una traccia di errore ([E21](docs/experiments/E21-cli-contract-report.md)).

**E le protezioni in questi tre comandi non sono più eliminabili.** Ogni ANDON in quale aspetto installa `raise`; un semplice `assert` è un'istruzione `python -O` che viene rimossa silenziosamente e 87 delle protezioni di questo repository potevano essere rimosse tramite una variabile d'ambiente fino a quando E22 non le ha modificate. Misurato prima e dopo sulla stessa protezione, in quattro modalità interprete.
**E poiché [E23](docs/experiments/E23-route-gates-report.md), anche le protezioni sul percorso che ha prodotto i quattro asset accettati non sono più eliminabili**: i suoi **57 siti su dodici strumenti**, convertiti come una semplice operazione sui file che non è mai stata eseguita da alcun test, ora rifiutano tutti sotto `-O` e `PYTHONOPTIMIZE=1`, nonché sotto un interprete normale.
**E poiché [E25](docs/experiments/E25-ruling.md) la classe è chiusa.** I suoi **133 siti su 43 file** (gli strumenti di misurazione che hanno prodotto le prove per i quattro asset accettati sopra) si convertono nello stesso modo, portando il totale di `raise` a **278**.
Esattamente **un** semplice ANDON `assert` rimane in qualsiasi punto sotto `tools/`: `superseded/texpass_thin_mask.py`, che **non viene mai** convertito, perché questi strumenti sono mantenuti in modo che chiunque possa eseguirli e osservare il loro fallimento nello stesso modo. Questo resto è fissato **per nome** nella suite di test, in modo che una scansione futura non possa eliminarlo senza modificare il test intenzionalmente.

**Stato del supporto:** questo repository viene sviluppato in modo aperto, su un'unica piattaforma, da un unico responsabile e da una coppia di sessioni di consulenza ed esecuzione a rotazione. `main` è l'unico stato supportato. Non esiste un canale di rilascio, una politica di backport o un SLA: ciò che esiste è la registrazione: ogni affermazione è affiancata dal codice che la produce e [docs/experiments](docs/experiments/) contiene le specifiche, il rapporto e la decisione per ciascuna di esse.

## Requisiti

Blender 5.x, Python 3.11+ con `numpy`, `scipy`, `trimesh`, `open3d`, `Pillow`, `spandrel`, `torch`. È necessaria un'installazione locale di ComfyUI solo per il pennello di inpainting. Sviluppato su un RTX 5090; la quantità di VRAM disponibile è più importante della velocità pura.

**Architettura dell'ambiente.** La suite, gli strumenti MCP serviti (`facet-mcp` e `facet-measure`, tutti gli 8 strumenti tramite `open3d>=0.20.0` in Python 3.11–3.14) e ogni esecuzione di misurazione in un ambiente Python 3.11–3.14 bloccato (`uv.lock`). Sulle workstation che eseguono `TRELLIS.2` + `CuMesh` / `FlexGEMM` / `o_voxel` estensioni CUDA (come Python 3.13 + `torch` CUDA `sm_120`), l'esecuzione della ricostruzione avviene in `$FACET_MODELS/trellis2-env` (o in un percorso esplicito `-Python` / `--trellis-repo`).

CI esegue il sottoinsieme ermetico della suite su **ubuntu-latest / Python 3.12** con installazioni bloccate (`.github/workflows/ci.yml`); il livello degli artefatti richiede gli alberi registrati in `E:\AI\training`, che non sono in git, quindi CI li esclude intenzionalmente.
Localmente, `python -m pytest` esegue tutti i **1573** test e `python -m pytest -m "not artifacts"` esegue i **1516** test riprodotti da CI.

---

<!-- mcp-name: io.github.mcp-tool-shop-org/facet -->
<p align="center">
  Built by <a href="https://mcp-tool-shop.github.io/">MCP Tool Shop</a>
</p>
