<p align="center">
  <a href="README.ja.md">日本語</a> | <a href="README.zh.md">中文</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.hi.md">हिन्दी</a> | <a href="README.it.md">Italiano</a> | <a href="README.md">English</a>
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

O estilo é aplicado **no ativo**, no espaço da textura — não é aplicado em cada visualização e, posteriormente, combinado. Forneça à rota um conceito de argila com formas exageradas e ela retornará uma malha texturizada cuja cor foi obtida de uma referência estilizada *dessa* malha, com tudo o que a referência não podia ver preenchido por um pincel de preenchimento com máscara e uma dilatação que considera a superfície.

Nomeado para representar as duas partes do problema: os polígonos e a face que eles devem representar.

## Instalar

A própria rota é um conjunto de scripts locais que você invoca em caminhos que você digita — clone
o repositório e leia [primeiros passos](https://mcp-tool-shop-org.github.io/facet/handbook/getting-started/).

**Dois servidores MCP e um CLI são enviados como pacotes** — o índice de registros, para que um assistente possa
consultar o histórico de evidências em vez de lê-lo, e o servidor de medição 3D (adicionado em
v0.4.0 e unificado em Python 3.11–3.14 em v0.9.0), para que dois ativos medidos com meses de diferença
passem por um único caminho de código com hash de proveniência.

```bash
npx -y @mcptoolshop/facet              # record index MCP/CLI; zero-prerequisite binary launcher
pip install "facet-mcp[measure-full]"  # facet-mcp + facet-index + all 8 facet-measure tools
pip install "facet-mcp[face]"          # direct LiteRT 478-pt FaceMesh V2, Tier 1-3 FACS & JALI FACE_PMBANK_v1
facet-measure --self-check --json      # check 8-of-8 Open3D tool readiness & SHA-256 hashes
facet-mcp --self-check --json          # check four-leg index certificate without starting stdio
```

*Observação sobre Linux sem interface gráfica (Debian/Ubuntu):* `open3d 0.20.0` vincula as bibliotecas compartilhadas de tempo de execução que não estão pré-instaladas em contêineres mínimos — execute `sudo apt-get install -y --no-install-recommends libusb-1.0-0 libgl1 libegl1 libx11-6 libidn2-0 libudev1` antes de `facet-measure`.

Adicione os dois servidores stdio à configuração do seu cliente MCP (`claude_desktop_config.json`, `.mcp.json` ou configurações IDE):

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

`facet-mcp` é o servidor MCP stdio sobre o registro (seis ferramentas, com a verificação de quatro pontos
como uma superfície de integridade que rejeita), `facet-index` é o CLI de execução única (`build` / `verify` /
`q` / `claims`), e `facet-measure` (registrado como um script de console em v0.9.0) é o
servidor MCP stdio sobre os oito comparadores numéricos de malha e textura 3D. Execute `facet-mcp`
ou `facet-index` dentro de um diretório de checkout, ou passe `--db` / `$FACET_INDEX_DB`.

### `facet-mcp` — 6 ferramentas MCP de registro de decisão

Cada parâmetro carrega um esquema JSON explícito `description` (`T103`) e cada ferramenta
declara 4 dicas `ToolAnnotations`:

| Ferramenta | Parâmetros | Mutabilidade e Comportamento |
|---|---|---|
| `record_health` | *(nenhum)* | Somente leitura. Retorna a integridade do certificado (`SERVING`, `SERVING_STALE` ou `REFUSING`), o status de cada um dos quatro pontos e o delta de obsolescência do corpus. |
| `record_query` | `q: str`, `limit: int = 10` (`1..50`), `table: str = "all"` | Somente leitura. Pesquisa BM25-classificada de SQLite FTS5 em `"all"` ou em um dos seguintes: `"experiments"`, `"rulings"`, `"handoffs"`, `"claims"`, `"laws"`, `"phenomena"`, `"profile_decisions"`, `"artifacts"`. Rejeita se não estiver verificado. |
| `record_get` | `table: str`, `key: str` | Somente leitura. Pesquisa de um único registro indexado por chave primária ou `id` retornado de `record_query`. |
| `record_claims` | *(nenhum)* | Somente leitura. Analisa as alegações de estado atual em documentos controlados em relação à verdade fundamental indexada. |
| `record_verify` | *(nenhum)* | Escrita idempotente em um componente adicional (`<db>.cert.json`). Executa as quatro verificações (`determinism`, `independent-count`, `no-dangling-pointers`, `seeded-questions`). |
| `record_build` | *(nenhum)* | Reconstrução idempotente da base de dados derivada (`docs/index/facet.db` + `<db>.cert.json`) a partir do corpus Markdown, seguida imediatamente pela verificação de quatro pontos. |

### `facet-measure` — 8 ferramentas MCP de medição 3D numérica (atualizadas em v0.9.0)

`facet-measure` responde à **metade numérica** de uma comparação e nunca diz se a saída é boa. Cada carga útil contém a versão do servidor, o hash do arquivo do instrumento e um hash de configuração, e `measure_report` **rejeita** comparar em caso de incompatibilidade — que é a propriedade para a qual todo o sistema existe.

Verificado executando um **verbo** em vez de `--help` — uma malha de controle retorna 786.432 faces com um envelope de identidade completo em uma máquina que não tem nenhum diretório de checkout.

| seu Python | `pip install "facet-mcp[measure-full]"` oferece |
|---|---|
| **3.11 / 3.12 / 3.13 / 3.14** | **todas as oito ferramentas** — `open3d>=0.20.0` instala as rodas `cp310–cp314` oficiais de PyPI |
| **3.15+** (ou `facet-mcp[measure]`) | quatro ferramentas leves (`mesh_stats`, `mesh_topology`, `anchor_check`, `measure_report`); as quatro ferramentas Open3D de raycasting/UV retornam **`4` REJEITADO**, indicando `open3d` |

*⚑ Atualizado no local em v0.9.0 (2026-12-19): através de v0.8.3, `open3d 0.19.0` publicou apenas
`cp38–cp312` rodas em PyPI, então o Python 3.13 usou por padrão 4 de 8 ferramentas, a menos que uma URL de roda Open3D
`main-devel` fosse instalada manualmente ([E31](docs/experiments/E31-ruling.md)).
Atualmente, `open3d 0.20.0` envia `cp310–cp314` rodas em PyPI, movendo o marcador para
`python_version < '3.15'`. Observe que o envelope de identidade ainda registra o hash do arquivo de instrumento em vez das versões de bibliotecas de terceiros.*

| Ferramenta | Camada Extra | Parâmetros | Instrumento e Medição Envolvidos |
|---|---|---|---|
| `mesh_stats` | `[measure]` | `glb`, `head_band="0.78,1.00"`, `grid=256`, `curv_samples=4000`, `profile=None` | `verify/mesh_stats.py` — censo de vértices/faces, áreas de silhueta ortogonal, proporção de polígonos da faixa da cabeça, curvatura da superfície. |
| `mesh_topology` | `[measure]` | `mesh: list[str]` | `diagnostics/e14_topology.py` — componentes conectados, arestas de contorno/não-manifold, vedação, característica de Euler. |
| `anchor_check` | `[measure]` | `left`, `right`, `label="anchor"` | `verify/anchor_compare.py` — byte, pixel, matriz `.npy` ou verificação de equivalência JSON entre arquivos ou diretórios de estado. |
| `measure_report` | `[measure]` | `left=None`, `right=None`, `sheet=None` | Diferença de carga útil protegida por hash em processo (`left` + `right`, sem dependências externas) ou comparação PNG `verify/gate1_sheet.py` (`sheet`). |
| `reach_ceiling` | `[measure-full]` | `prep`, `cameras=None`, `elevated=None`, `facing_min=0.20`, `margin=1.204`, `aspect="752,1024"`, `fit_axis="height"` | `diagnostics/e08_ceiling.py` — limite superior de raycasting Open3D de texels UV válidos alcançáveis por um anel de câmera. |
| `thin_extent_curve` | `[measure-full]` | `glb`, `aspect="752,1024"`, `fit_axis="height"`, `margin=1.204`, `yaws="0..315"`, `elevations="0..0"` | `diagnostics/e12_thin_curve.py` — percentis de espessura de raio de raycasting frontal/traseiro para `--thin-extent`. |
| `offsurface_rate` | `[measure-full]` | `prep`, `stage1` | `diagnostics/e12_offsurface.py` — proporção de projeção de pintura da fase 1 em texels UV inválidos/fora da superfície. |
| `texel_provenance` | `[measure-full]` | `prep`, `stage1`, `final_atlas`, `final_holes=None`, `glb=None` | `diagnostics/texel_provenance.py` — proporções de atribuição de texels válidos `reference` / `brush` / `dilation` (+ detalhamento por componente). |

*Através de v0.3.1, a roda continha dois arquivos `.py` e nenhum dos instrumentos de medição,
então um servidor de medição instalado não tinha nada para invocar. Ninguém percebeu por quatro
lançamentos porque este repositório É o diretório de checkout: a ferramenta funcionava onde era construída e nunca havia estado em outro lugar.*

⚠ **`pip install facet-mcp` estava quebrado em todas as versões lançadas até v0.3.0 e foi corrigido em v0.3.1.** A roda instala `facet_index` como um módulo de nível superior, então até e incluindo v0.3.0, ele resolvia a localização do registro em relação a `<venv>/Lib` — que não contém corpus nem índice — e `build`, `claims` e `q` sem `--db` falhavam.
**Em v0.3.0 ou anterior, use o binário `npx` acima.**

A partir de v0.3.1, a raiz é resolvida **testando o registro** em vez de presumir que ele existe:
execute qualquer um dos comandos dentro de um diretório de checkout e ele o encontrará; execute-o de qualquer outro lugar e
ele retornará **`4` REJEITADO**, indicando ambos os diretórios que tentou e ambos os marcadores que procurou.
`$FACET_INDEX_DB` agora é lido por ambos os comandos e ele seleciona qual *índice*, nunca qual *corpus*. Medido em uma roda construída a partir de `main` e instalada em um ambiente virtual limpo —
[E24](docs/experiments/E24-ruling.md).

*Este bloco foi corrigido duas vezes. Inicialmente, dizia `pipx install facet-mcp # or the Python package directly`, até que a execução de v0.3.0 executou um **verbo** em vez de `--help`.
Em seguida, dizia que a ferramenta "funciona apenas para `q` e `claims`" — **`claims` também não funcionou**, o que E24 descobriu ao executá-la. Ambas as correções estão em
[known-defects.md](docs/known-defects.md) com suas medições.*

## Situação atual

**Quatro ativos aceitos, em quatro classes de assunto, com custo zero.** Cada um foi avaliado pelo Diretor em seu próprio zoom — no arquivo GLB ou em planilhas em tamanho real — e não por uma métrica que atinja um limite.

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/facet/main/docs/brand/four-accepted-assets.png" alt="Four accepted 3D assets built by facet: Galleon, Dragon, Character (W3), and Garnet Longsword" width="760">
</p>

| assunto | classe | aceito | referência / pincel / dilatação |
|---|---|---|---|
| **Character (W3)** | humanoide | [2026-08-04](docs/experiments/E08-ruling-gate0.md) | 68.8 / 4.2 / 27.0 |
| **Galleon** | veículo, rigging fino | [2026-08-05](docs/experiments/E04-ruling.md) | 36.89 / 6.87 / 56.24 |
| **Dragon** | animal, membranas das asas | [2026-08-07](docs/experiments/E12-ruling.md) | 44.15 / 3.07 / 52.78 |
| **Longsword** | prop, near-2D, cinza sobre cinza | [2026-08-08](docs/experiments/E14-ruling.md) | 45.25 / 2.07 / 52.68 |

Os dados são de texels válidos e **não são comparáveis entre os sujeitos** — um navio
esconde a maior parte de si mesmo do nível dos olhos e um animal esconde metade. Avalie cada um em relação ao seu próprio
limite de alcance pré-registrado, em relação ao qual eles atingem **86–93%**: a diferença entre
as linhas é geometria, não regressão. [Números completos, com seus denominadores](docs/handbook/subjects.md).

**Um quinto objeto está em fase intermediária do processo, e é a primeira referência construída
(2026-08-17 → 2026-08-19).** A1, "o arquivista", começou a partir de uma referência que continha
sua própria receita incorporada, em vez de um conceito em argila, e cada etapa desde então foi
baseada nisso: o cânone foi ratificado em **16/16 superfícies** antes que uma malha existisse,
uma malha aprovada pelo olhar do Diretor, um local que reproduziu a referência **pixel a pixel
três vezes**, um conjunto de oito vistas com um sha256 manifesto, e duas falhas de contaminação
nomeadas, cada uma medida em um mecanismo antes que qualquer alteração fosse feita. A etapa
de finalização foi aprovada em [2026-08-19](docs/experiments/E70-baked-look-report.md) — **com base na identidade e no conjunto de
elementos, e esse é todo o escopo dessa aprovação.**

**Em seguida, o pincel se abriu e começou a preencher apenas os espaços vazios.** O primeiro traço
atingiu um ângulo de 90 graus em 2026-08-19: a invariância ANDON registrou **0,014 lv com o
maior componente quente de 0 px** fora da figura, em 472.318 px testados, e `commit` escreveu
**3.585 texels**, preenchendo os espaços **2.044.423 → 2.040.838**, com o atlas de origem
reverificado, byte a byte, posteriormente. No zoom do Diretor, o triângulo pálido na gola do colete
tornou-se cor de ameixa e a costura parece ser uma única peça de roupa. Não criou um rosto, não
virou a cabeça nem pintou um segundo colete.

**O resultado metodológico é mais importante do que o ativo.** Ao longo de todo esse processo, a
força de ControlNet nunca foi alterada — cada correção **removeu uma causa** em vez de aplicar
força contra ela. Duas das falhas foram defeitos de especificação do próprio consultor, detectados
por testes e por um canal de revisão externo antes que qualquer recurso fosse gasto, e ambos estão
nomeados no registro com a medição que os invalidou.

**É um pipeline, não um gerador de um único elemento.** Contradiga a especificação em
oito elementos nomeados e o prompt vence **8/8** — ΔE mediano de 46,3 contra 6,2 em cinco
controles mantidos — enquanto a imagem permanece a mesma. A estrutura é mantida pela malha e
pelo controle; os atributos nomeados são aplicados ao prompt.

**A questão do projetor foi encerrada em 2026-08-16** ([E45](docs/experiments/E45-warp-and-aov-kickoff.md)–[E49](docs/experiments/E49-finish-and-cap-kickoff.md)).
As oito placas **são compostas**: reconstruídas a partir do conjunto por vista, sob
pesos de borda × face × visibilidade, as renderizações do atlas superaram a barreira de
aceitação do Diretor pela primeira vez nesta rota — duas vezes, em duas etapas — ao lado de
um atlas enviado cuja rota estava destruindo a pintura das placas. A cadeia que fez isso está em `tools/`
(`emit_view_aovs`, `s3_composite`, `flow_estimate`, `s3_run`, `s3_sheet`,
`atlas_from_aovs`, `twin_mesh_warp`), construída em grande parte por meio de um canal de revisão externo
cujas alegações de calibração nomeadas foram mantidas **vinte para vinte**, cada uma
verificada aqui ao executá-la antes que qualquer coisa confiasse na construção.

**O cânone é um dado e ele controla o gasto (2026-08-17).** A especificação de identidade nomeou
dezessete elementos; o fluxo de trabalho que gerou os gêmeos nomeou dezesseis; o perfil padrão,
uma nova execução usaria seis. Nada os conectava, então quatro etapas corrigiram a composição
posteriormente, em relação à pintura que estava errada na fonte. O cânone agora é um banco de
dados, com chave em **superfície** — uma lista de elementos não pode mostrar o que está faltando,
e um ocupante anulável torna um espaço vazio uma linha — e `canon_gate` é executado **dentro** das
ferramentas que criam uma geração, antes que o diretório de saída exista. Uma geração cujo prompt
não cobre o cânone ratificado é rejeitada e nada é escrito.

**É um roteador e está configurado para falhar em caso de erro.** Ele resolve um objeto para seu
arquivo de cânone, cobre um prompt em **ambas** as direções e carrega um escopo. **Uma ferramenta
que cria um gasto e não recebe um cânone não prossegue silenciosamente — ela se recusa.** A
solução para um objeto que genuinamente não tem nenhum é baseada em dados e não pode ser usada
por um objeto que tem: `--no-canon --subject GALLEON` prossegue e se anuncia; `--no-canon --subject W3` é
**rejeitado**, porque W3 tem superfícies. Isso fecha a caixa de seleção por construção, e não
por convenção, e isso é importante porque a forma anterior — `if args.canon:` — permitiu que o
PowerShell enviado passasse pelo portão em silêncio.

**A segunda direção é aquela que detecta um defeito real.** Verificar se o prompt *contém* o cânone
encontra um prompt fraco. Verificar se tudo no prompt *é* cânone encontra uma frase que nomeia
algo que o personagem não tem — e havia uma no padrão ativo: **`gold necklace`**, que este repositório já havia
medido como nomeando incorretamente o medalhão de cinto dourado, *"e o elemento sobrevive por
acaso."* Um prompt abrangente com essa frase anexada agora retorna `missing: 0` e se recusa de qualquer
forma, nomeando a cláusula.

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

`prof_hit 5/19` é um **espécime deixado deliberadamente quebrado**: é o padrão ativo que uma execução realmente
usaria, então o primeiro `--profile character.json` deve parar. Reparar a string excluiria a evidência.

**E há uma planilha, porque os quatro objetos sem cânone não vão se mover sozinhos.** Ela emite
cada superfície que o *tipo* de um objeto implica — então um espaço vazio é uma linha antes que
alguém o nomeie — transforma um arquivo IDENTITY.md em um inventário, carrega junções como pares
para confirmar e reserva espaços de escopo por vista. É **estruturalmente incapaz de preencher um
ocupante**, e essa é a propriedade que é testada: uma frase venenosa que chega com uma superfície
já atribuída não é escrita. Gerar um cânone é um humano seguindo uma referência; a planilha apenas
torna o processo mais barato e completo.

**O limite da cena, definido em vez de deixado para ser descoberto.** Ele verifica as frases do cânone aprovado em ambas as direções, dentro de um determinado escopo. Ele **não** verifica paráfrases ou sinônimos — a correspondência semântica colocaria um modelo dentro de um limite, o que este repositório rejeita por princípio — nem elementos por cena até que um escopo de cena seja declarado, nem se um material nomeado foi aplicado na superfície *correta*. Os espaços de escopo existem e suas listas de superfície estão vazias: preenchê-los é uma tarefa manual, assim como preencher os ocupantes. Quatro objetos têm um arquivo IDENTITY.md e nenhum arquivo JSON de superfície — deixado inacabado em vez de gerado sem percorrer a referência.

**Quantos elementos um prompt pode carregar é medido, e não atinge o cânone.** A
literatura avalia cada elemento de prompt adicionado com um custo para a probabilidade de os
elementos aparecerem, em uma faixa muito abaixo da nossa, então um teste do Opus perguntou se
as placas já pagas poderiam resolver isso. **Elas não podem, e a razão é estrutural** — nenhum
elemento no corpus mantém sua frase constante enquanto a contagem ao seu redor varia *e* é capaz
de estar ausente. O que eles fornecem é um limite unilateral, de cinco prompts em uma câmera com
controle, máscara e semente idênticos: em uma escala de elementos de **10 → 17**, a contagem
removeu **nada** do que estava presente em 10, enquanto uma inversão de identidade em *zero*
mudança de contagem moveu todo o intervalo de calibração. **O cânone de W3 pede 19, e o corpus
nunca o atinge** ([E55](docs/experiments/E55-density-vs-identity-report.md)). O estúdio imprime os três
números que são combinados — 24 superfícies de prompt, 25 verificações necessárias, 19
elementos exclusivos — para que uma contagem de cobertura nunca seja citada em relação a uma
medição de contagem de elementos.

**Um sexto objeto foi usado para responder a uma pergunta diferente e retornou um resultado
negativo (2026-09-22).** Um guarda de porto para `ai-rpg-stage` foi reconstruído para testar o que acontece
*depois* da pintura — poses e adereços — e ele reconstrói de forma limpa e, em seguida, **falha
no auto-rigging.** Quatro causas candidatas foram eliminadas por meio de medição, e não por
argumentação: entrada não texturizada, contagem de componentes, topologia da malha e a pose. **O
discriminador não foi identificado**, e [`canon/BASE-FIGURE.md`](canon/BASE-FIGURE.md) contém
a tabela do que foi testado, ao mesmo tempo em que se recusa a nomear uma causa — porque a
única causa que este repositório nomeou, a separação do braço ao tronco, foi refutada dentro da
mesma hora por uma pose A verdadeira que falhou em uma *separação maior* do que uma pose que
foi aprovada.

**O resultado é um contrato de tamanho e duas cenas.** Cada reconstrução que este processo realiza retorna normalizada para **1,002 em seu eixo mais longo** — medido em quatro ativos não relacionados, com três casas decimais — então, uma malha de adereço não tem uma escala real e um escudo de aquecedor carregado como está é uma porta de 1,8 m. O tamanho real de um adereço agora é declarado uma vez em milímetros, armazenado ao lado do arquivo e verificado em vez de confiado (`tools/prop_scale.py`, unidade da cena **1,0 = 1,8 m**). Um adereço que *toca* uma figura em um vértice não é mantido, então a cena de contato relata uma distância mínima **e uma área de contato** (`tools/verify/prop_contact.py`) — o ativo que o provocou tocou em 0,00072 em 97 pontos de 624.510 e claramente não estava sendo segurado. E o resultado de um auto-rig agora é lido em vez de presumido: `tools/verify/rig_report.py` lista as articulações, compara a malha como um *conjunto* em vez de uma contagem e diz se o skinning está presente.

**Uma mão com seis dedos alcançou uma imagem aceita após passar por quatro cenas que não conseguiam ver mãos.** O Diretor a encontrou olhando. A cláusula 7 do cânone — cinco dedos por mão — existe porque a cláusula 2 a causou, e as mãos agora são um item de aceitação em seu zoom, em vez de algo sobre o qual as métricas ficavam em silêncio.

## O processo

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

Etapa por etapa, com o raciocínio para cada uma: **[o manual](docs/handbook/index.md)**.

**O salto tracejado é novo e é deliberadamente não sólido.** A primeira caixa da rota sempre
exibiu *conceito em argila*, e até agora nada aqui o fez — cada argila chegou manualmente e foi
hasheada no caminho. Uma ferramenta conceito→argila agora existe e seu primeiro par foi testado em
tamanho real: pose, braceletes de pulso, medalhão de cinto e bainha rasgada, todos foram usados; a
massa da crina não; vazamento de cor medido em toda a imagem **C\* p99.9 = 13,15** com um
fundo acromático perfeito. **O que esse par não pode mostrar é se a malha retorna melhor**, que é
a única questão que o promove, então ele permanece como um candidato com sua evidência
registrada: **[preparação do conceito](docs/concept-prep.md)**.

## O que faz funcionar

Seis descobertas, cada uma das quais exige um experimento e cada uma das quais se generaliza além do
sujeito que a produziu. [A versão completa, com as medições](docs/findings.md).

- **Primeiro a forma, depois o estilo.** Os algoritmos de reconstrução interpretam o ruído da superfície como geometria. Uma argila limpa, semelhante a uma escultura, com planos deliberadamente exagerados, resulta numa topologia melhor do que um sprite estilizado; o modelo estilizado é gerado em paralelo e serve como referência de cor.
- **Defina o contorno do rosto, obtenha um rosto.** Um recorte em forma de busto coloca **3,1–4,5 vezes** mais polígonos na cabeça, e a diferença é estrutural — pálpebras separadas, uma ruga na testa, cavidades nasais modeladas — e não apenas um desfoque mais acentuado.
- **Os modelos gêmeos pertencem a uma malha, não a um personagem.** Reutilize um modelo gêmeo em várias malhas e a cobertura diminui de **62% para 22,7%**, porque os braços se projetam no espaço vazio ao lado do modelo. Gere modelos gêmeos a partir da malha que você está prestes a texturizar, sempre.
- **A identidade pertence ao prompt.** Um elemento canônico não nomeado no prompt está surgindo por acidente e desaparecerá da mesma forma — medido quando as placas douradas dos joelhos acabaram atingindo a imagem apenas através do ruído em um ControlNet defeituoso.
- **Consulte a geometria, não um limite.** Substituir uma máscara com o contorno exato do raycast moveu a cobertura de referência de **28,4% para 39,1%** de texels válidos — estritamente aditivo, sem difusão, sem GPU. O método de seleção de cores baseado no canto-mediana falhou **quatro** vezes aqui e foi descontinuado — um gradiente pintado, uma renderização de argila em tons de cinza, o fundo de estúdio iluminado de um modelo de difusão e uma referência de difusão cujos próprios cantos abrangem L\* 48,1–81,1. ⚠ A forma ainda está presente em um dos produtos, `tools/verify/gate_mesh.py`, que amostra um único canto: nomeado aqui em vez de usado silenciosamente.
- **Elimine o que nenhuma câmera pode ver, do atlas e nunca da malha.** 49% dos texels do atlas são invisíveis de fora; excluir esses elementos reduz a interpolação em **68%**. Excluir em vez de apagar torna a falha impossível, em vez de apenas detectável.

## O que não foi resolvido

Nomeado e medido, na página inicial em vez de em uma nota de rodapé. [Todos eles, localizados no código](docs/known-defects.md).

- **Algumas áreas visíveis da superfície são mapeadas para o espaço do atlas, mas nenhuma delas é escrita durante o processo de "bake"**, e são renderizadas como o preto padrão original da imagem. O "baker" do Blender usa amostragem do centro do texel, portanto, um triângulo que não se sobrepõe ao centro de nenhum texel fica vazio — seus próprios desenvolvedores
[deram um nome ao mecanismo e implementaram uma correção](https://projects.blender.org/blender/blender/pulls/161752)
duas semanas após a versão em que todos os números aqui foram medidos. É uma propriedade da rota,
não de um único objeto: medido em um ativo, **não medido nos outros quatro**.
- **A faixa da lâmina ocupa 0,00% da referência da etapa 1** em todas as oito câmeras — o aço em um fundo cinza está exatamente no limite do objeto. A união resgata 55,72%.
- **As bordas dos traços não são niveladas por padrão (a opção `--seam-sigma` foi adicionada em v0.9.0).** Nas
execuções históricas registradas, uma fronteira de proveniência apresenta **5,5×** a variação de textura
normal; a região que o Diretor nomeou apresenta **9,5×**. ⚑ **Atualizado em v0.9.0:**
`texpass_iter.py commit --seam-sigma <float>` agora fornece regularização por ilha,
nível de deslocamento tonal Gaussiano Shepard na fronteira para texels recém-adicionados (mantendo
`0.000000` delta em texels já estilizados e reduzindo as etapas sintéticas da fronteira em `>75%`
em `T105`, enquanto `selftest` agora é executado em um diretório temporário isolado para que as árvores `--state`
ativas permaneçam idênticas em `T104`); as versões padrão permanecem sem nivelamento para compatibilidade
com reproduções históricas até que seja decidido em uma folha de objeto ativo.
- **A dilatação padrão do atlas causa sangramento entre ilhas não relacionadas (`--island-bounded` e
`--surface-aware` disponíveis).** Sob a dilatação padrão legada, 74,9% dos texels dilatados
obtêm sua cor de outra ilha, com uma mediana de 0,177 de distância em uma figura de 1,0 de altura. ⚠
**Essa proporção se refere aos texels do atlas e não é uma afirmação sobre o que uma câmera vê**: a
dilatação representa 26,95% do atlas gravado e **4,95% dos pixels da figura renderizada**, uma
proporção de 0,18×. A pintura existe em gráficos grandes, os buracos existem em gráficos pequenos,
portanto, um texel dilatado é barato no espaço da tela. ⚑ **Atualizado em v0.9.0:** `texpass_finalize.py --island-bounded` restringe a
dilatação do atlas da Fase 1 estritamente a `valid & ~grown` sem repetição antes da dilatação de 16 etapas na
borda (eliminando o sangramento cruzado na borda em `T105`, juntamente com `--surface-aware`, preenchimento 3D
do vizinho mais próximo).
- **⚑ O defeito que determina a aceitação é carregado pela PINTURA, não por qualquer preenchimento** —
regiões que exibem a cor de outro material, que nenhuma estatística de manchas pode detectar. Medido
de três maneiras por três sessões em três espaços: **91,05% `reference` carregado com um enriquecimento de
0,99×**, exatamente na taxa base; a mesma classe em verde de tecido **68,46% `reference`**; e em uma
lâmina fina, os próprios texels pintados da superfície **18,77%** contaminados em relação aos
**5,55%** do preenchimento de dilatação. O preenchimento é obtido corretamente de seu vizinho
pintado mais próximo — e esse vizinho já está errado. A mistura em si é uma divisão de duas faixas
não documentada (`M + gaussian_blur_σ16(B − M)`) que mede o **pior de quatro** alternativas nos mesmos pontos.
- **⚑ Uma face pintada apresenta faixas e é a descoberta de propriedade acima que se aplica a um
ativo aceito.** A face gêmea de A1 é uma única camada contínua; o "bake" é dividido em faixas
verticais de pêssego diferente. `project_twins` é **o vencedor leva tudo** — uma câmera vence cada texel
definitivamente por peso de face, propriedade em vez de média — e a face é vista pela vista frontal
e pelos dois quartos de 45°, que **discordam do valor da pele em R 13,0 / G 13,9 / B 18,3** ao
longo do anel aceito. Onde dois gráficos UV na face são de câmeras diferentes, a discordância se
manifesta como uma etapa acentuada, portanto, **as faixas são limites de ilha, não sujeira** — e
nem a classe do buraco cinza. **O pincel estruturalmente não pode corrigi-lo**: `commit` grava apenas
em texels de buraco e os texels estilizados estão congelados. Duas soluções são nomeadas e nenhuma
é adotada — deixe a vista frontal possuir toda a faixa da cabeça ou uma mistura de borda
**permitida para reescrever a pele estilizada**, o que nenhuma etapa nesta rota pode fazer atualmente.
A média ponderada já está acumulada na ferramenta e o atlas misturado já existe no disco; ninguém o
colocou à frente do Diretor. **Isso estava presente na folha da qual o "bake" foi aprovado**, e a
aprovação cobriu a identidade e o conjunto de roupas — um defeito aberto em um artefato aceito não
é uma contradição, mas o registro não deve indicar que a aprovação cobre uma propriedade que
ninguém avaliou.
- **As vistas nunca são independentes, o que limita todas as correções de mistura.** Para cada
aglomerado de defeitos, **100% das faces com duas ou mais câmeras contribuintes têm todas elas
dentro de um intervalo de 90°** (mediana de 45°), e 21% das faces com defeitos são vistas por
apenas uma câmera. Vistas adjacentes sob controle quase idêntico falham juntas, portanto, os ganhos
publicados da fotogrametria em várias vistas não se transferem aqui em valor nominal.
- **Cada reconstrução nesta rota é uma casca oca de parede dupla**, paredes com cerca de dois voxels.
Nenhuma condição volumétrica é válida em uma delas.
- **As placas discordam em limites de material não nomeados, e o cânone é o ponto crucial**
(2026-08-16). A deformação interior para a malha medida **3,5–11,1 px mediana** em todas as oito
vistas em relação às medianas da silhueta de 1,2–3,0; cada região de resíduo que o Diretor
circulou — corte da manga, mão, parte superior da bota — é uma junção de material que o prompt
da geração nunca nomeou. ⚠ **CORRIGIDO em 2026-08-17, e a correção aprimora a descoberta.**
Isso dizia: "o prompt registrado contém seis elementos" — medido, ele une dois arquivos diferentes.
O fluxo de trabalho que gerou os gêmeos nomeia **16/17**, faltando apenas a empunhadura; o
*perfil de pincel padrão* nomeia seis. Ambos são verdadeiros, e a frase fez uma afirmação falsa
entre eles. O que se mantém e é mais importante: empunhadura, manopla, caneleira e mão aparecem
**zero** vezes no prompt de 16 frases — porque **nenhum elemento para eles existe no cânone**. Um
prompt completo ainda não pode nomear uma mão que nunca foi especificada. ✅ **FECHADO em
2026-08-17** — a lista de superfícies é percorrida, preenchida e **24/24 ratificada**, e o portão
agora rejeita um prompt que não a cobre.
- **4,65–5,57% dos texels válidos são superfícies que nenhuma câmera de anel plano pode ver** — eles
falham no portão de profundidade em todas as vistas, nenhuma rota de projeção pode pintá-los e o
pipeline enviado os preencheu com a inundação cega da ilha que criou as marcas escuras. Eles
precisam de uma política (material neutro, pincel ou aceitação), não de uma correção
([relatório E49](docs/experiments/E49-finish-and-cap-report.md)).
- **Polígonos coloridos planos nas folhas de grau aceito** — a única classe aberta do Diretor. ⚠
**A hipótese de passagem de preenchimento é FALSIFICADA (2026-08-17).** O preenchimento órfão
mede *abaixo* de sua própria taxa base no defeito (0,27×), os patches estão 90–99% em texels
pintados normais e o defeito idêntico está presente em uma renderização criada a partir de um atlas
que precede a correção pela qual ele é culpado. Em vez disso, rastreado até sua fonte: o gêmeo da
vista de renderização está limpo lá, e uma **vista diferente** possui 97/115 pixels de defeito com
uma face de 0,68 em relação a 0,60. O patch angular é um **artefato de dispersão** e a cor é uma
discordância real entre as vistas em uma superfície que já foi nomeada — portanto, uma regeneração
do gêmeo não é justificada por "o defeito está nos gêmeos". ⚠ **E a correção que esta página
propôs também é FALSIFICADA (2026-08-17).** Ela dizia: *"um compositor que prefere a vista de
destino é a correção de escopo e não custa nada."* O compositor já existia e já era o padrão;
medido em relação ao classificador plano em imagens estáticas de uma execução registrada, o
primeiro alvo **aumenta** a contagem no alvo nomeado (38 → 40) e a aumenta acentuadamente em
outros dois (23 → 64, 36 → 110), tornando-se *mais* conectado ao fazê-lo. O mecanismo:
**a forma é propriedade, a cor não é.** O azeitona é a própria pintura da vista 6 de uma superfície
que a vista 6 está pintando corretamente, portanto, no alvo 6 — onde o primeiro alvo significa
*preferir a vista 6* — a política maximiza exatamente a pintura da qual o defeito é feito. **Uma
política de propriedade não pode corrigir uma discordância de cor entre as vistas em uma superfície
corretamente atribuída**, o que aposenta a família em vez de apenas um braço dela ([E52](docs/experiments/E52-target-first-flats-ruling.md)).
O que resta é uma questão de pintura e custa uma geração. *Texto substituído, mantido de acordo com
a regra de correções: "ilhas órfãs do tamanho de triângulos únicos, preenchidas de forma plana a
partir de amostras gêmeas adjacentes à borda, obtidas com a silhueta não erodida."*

- **Uma reconstrução que não aplicará o "rigging" automático, sem nenhum discriminador conhecido.** Um dos seis
objetos é reconstruído corretamente e falha na aplicação do "rigging" automático. Entrada sem textura, contagem de componentes,
topologia da malha e a pose são eliminados individualmente por meio de medição — e a causa pela qual este repositório
*afirmou* ter sido falsificada na mesma hora, então a tabela permanece sem uma. Posicionar um "rig"
que existe tem um limite medido em vez de uma correção: aproximadamente 20 graus de rotação do braço
permanecem estáveis, aproximadamente 110 danificam os ombros e a ligação rígida da placa
[não a corrige](docs/tools.md) — todas as três tentativas de correção foram medidas e todas
as três falharam.
- **Nenhum acessório foi montado e aceito.** O contrato de tamanho e o "gate" de contato existem
e são testados em relação a malhas sintéticas em uma separação conhecida. Nada foi colocado
em uma mão e avaliado no "zoom" do Diretor, e até que isso aconteça, o "gate" é um
instrumento sem "scalp" em um ativo real.

## Como este repositório é executado

A disciplina é tão importante quanto o produto e o fluxo de trabalho, e existe por um motivo: um
ciclo anterior executou dez sessões, cada uma das quais avaliou seu próprio resultado e escreveu conclusões que
a sessão seguinte leu como um fato estabelecido. Nada naquele ciclo era verificável.

- **Especificação antes do trabalho, relatório depois, decisão final** — e a sessão que projeta um
experimento nunca avalia seus próprios resultados. Setenta e quatro experimentos estão em
[o registro](docs/experiments/).
- **As correções são aplicadas no local, ao lado da medição que as refutou**, nunca como
exclusões silenciosas. Seis alegações herdadas foram refutadas na sessão inicial, e
todas as seis ainda podem ser lidas ao lado do que as substituiu.
- **As falhas permanecem no repositório com sua razão.** [`tools/superseded/`](docs/tools.md)
não é um arquivo — qualquer pessoa pode executar essas ferramentas e observar que elas falham da mesma maneira.
- **Um resultado negativo é um sucesso total**, relatado e encerrado em vez de ajustado para um
número.
- **Os testes acompanham o commit que toca o código** — 1592 coletados em duas camadas, com
CI com restrições de caminho nos 1535 herméticos.
- **O registro pode ser consultado.** Um índice SQLite + FTS5 em todo o histórico, verificado em
quatro pontos. Ele encontrou uma contagem decisiva que a prosa havia errado em três locais, contando
o próprio registro.

## Onde tudo está

| Documento | O que ele abrange |
|---|---|
| **[O manual](docs/handbook/index.md)** | o guia — a rota passo a passo, os objetos, o sistema de perfil |
| **[Acessórios e "rigs"](docs/handbook/props-and-rigs.md)** | a etapa após a pintura: o objeto que não aplicará o "auto-rig" e os dois contratos que tornam um acessório um acessório |
| **[Preparação do conceito](docs/concept-prep.md)** | o "hop" de argila candidato: sua caminhada no "Gate 0", seu posicionamento e o item de licença que ele abre |
| **[O registro](docs/experiments/)** | setenta e quatro experimentos: especificação, relatório, decisão e cada previsão declarada antes da medição |
| **[O que a rota aprendeu](docs/findings.md)** | as descobertas duradouras e as regras conquistadas com dificuldade, na íntegra |
| **[Status de cada ferramenta](docs/tools.md)** | o que funciona, o que está obsoleto e as evidências para cada um |
| **[Defeitos conhecidos](docs/known-defects.md)** | tudo o que não foi resolvido, medido e localizado no código |
| **[O arco, como aconteceu](docs/arc-history.md)** | o histórico cronológico, com as correções intactas |
| **[CLAUDE.md](CLAUDE.md)** | como trabalhar aqui — os papéis, as regras e o custo de cada um |

## Posição da licença

Cada etapa é executada localmente e com licenças comerciais limpas: Pixal3D (MIT), TRELLIS.2 (MIT),
VAST-AI/UniRig (MIT), SDXL (OpenRAIL++), MV-Adapter (código aberto), open3d (Apache-2.0),
ai-edge-litert / MediaPipe FaceLandmarker V2 (Apache-2.0), spandrel (MIT),
RealESRGAN anime6B (BSD-3), Blender, numpy, scipy, trimesh. Em v0.12.0–v0.12.4,
`tools/character_backends.py` aplica esta matriz de licenças comerciais mecanicamente,
em conjunto com `tools/pbr_calibrate.py` (calibração da rugosidade dielétrica),
`tools/albedo_delight.py` (refinamento separado por frequência),
`tools/rigid_armor_weights.py` (placa rígida e modelagem geométrica de parede DC com sinal),
`tools/semantic_binding.py` + `tools/face_landmarks_478.py` + `tools/face_muscle_rig.py` +
`tools/semantic_asset_adapters.py` + `tools/face_mocap_bake.py` (`semantic_binding_v1`,
478 pontos FaceMesh V2, rig facial/oral de nível 1–3 e JALI de 1.200 bytes `FACE_PMBANK_v1`),
e `tools/cumesh_preflight.py` (Blackwell `sm_120` `CuMesh` spike/VRAM static preflight).

Deliberadamente excluído, com a razão: **nvdiffrast** (não comercial — imposto aqui
por um "tripwire" estrutural, não por atestado), **Hunyuan3D-Paint** (licença inválida na
UE, Reino Unido e Coreia do Sul), **MVPaint** e **TEXGen** (nenhuma licença), e
**UltraSharp / SUPIR / StableSR** (ampliadores não comerciais).

**O limite da alegação, declarado em vez de deixado para ser descoberto.** Ele descreve o
**registro da rota** — as etapas no diagrama acima, a partir de image-to-3D. A
etapa candidata de preparação de argila, anterior a ela, atualmente é executada em uma API de nuvem fechada cujos termos
este repositório **não verificou**, portanto, nenhuma alegação de licença aqui cobre um ativo feito de um de
seus materiais. Este é um item em aberto com um caminho nomeado para fechá-lo: o modelo local com licença correta é
**Qwen-Image-Edit (Apache-2.0)**, e **FLUX.1-Kontext [dev] é excluído pelos mesmos motivos de nvdiffrast** — pesos não comerciais. Ambos verificados em relação ao catálogo de modelos do estúdio, em vez de recuperados; o raciocínio está em
[preparação do conceito](docs/concept-prep.md).

## Modelo de confiança e ameaças

facet é executado inteiramente em sua própria máquina — cada ferramenta é um script que você invoca em relação a
caminhos que você digita, portanto, a pergunta útil não é *quais permissões este aplicativo solicita*, mas
*o que esses scripts fazem em sua máquina*. Respondido por meio de medição, com cada execução reexecutável; a política completa está em [SECURITY.md](SECURITY.md):

- **Dados acessados:** malhas, texturas, imagens e JSON no disco local, nos caminhos que você
passa na linha de comando. Além de `docs/index/facet.db`, que é *derivado* — ele não contém nada que já não fosse um arquivo neste repositório, e `facet_index.py build`
o regenera do zero.
- **Dados NÃO acessados:** nenhuma credencial, nunca. Nada aqui lê, armazena ou transmite
um token, chave ou senha, e nenhum está presente na árvore — verificado em busca de
chaves com prefixo de provedor, GitHub PATs, tokens do Slack, IDs de chave da AWS, blocos de chave privada,
tokens de portador e atribuições `api_key`/`password` embutidas, **zero correspondências**, nenhum
arquivo com formato de credencial rastreado.
- **Nenhuma telemetria.** Nenhuma coletada, nenhuma enviada. Não há opção de desativação porque não há
nada para desativar.
- **Egresso de rede:** em todos os 188 scripts Python em `tools/`, apenas dois abrem um "socket" —
`restylize_views.py` e `texpass_brush.py` — e ambos chamam uma API HTTP ComfyUI em
`--host`, **padrão `127.0.0.1:8188`** (`brush_cloud_step.py` e
`e12_pair_cloud_step.py` criam JSONs de fluxo de trabalho local sem abrir "sockets", e os
servidores publicados `facet-mcp` / `facet-measure` não fazem chamadas de rede).
- **Permissões:** usuário comum. Sem elevação, sem instalação de serviço, sem gravações de configurações do sistema
ou registro.

Três arestas afiadas são reveladas, em vez de descartadas, porque uma nota de segurança que apenas lista garantias não é um modelo de ameaça: **as operações de arquivo não são executadas em um ambiente isolado** nos scripts de pesquisa não publicados (um script grava onde seus argumentos indicam); **os scripts e transcrições de experimentos históricos registram os caminhos das estações de trabalho** — os pontos de entrada da rota ativa (`reconstruct_mesh.py`, `sr_views.py`, `diagnostics/e32_route_preprocess.py`, `texpass_loop.ps1`) agora resolvem `$FACET_MODELS`, `$FACET_ASSETS`, `$FACET_PYTHON` e `$BLENDER` e falham com uma saída `4` (`REFUSED`) quando não estão definidos (`T104`), enquanto 112 ocorrências históricas em 24 scripts de reprodução sob `tools/` mantêm `E:\AI\...` caminhos de origem; e **falhas inesperadas aparecem como rastreamentos do Python nos scripts de pesquisa não publicados**, sem nenhuma `--debug` barreira. As interrupções deliberadas são `ANDON:` mensagens que carregam a medição que as acionou. Esse é o contrato do instrumento de pesquisa, e [SHIP_GATE.md](SHIP_GATE.md) registra exatamente quando ele deixa de ser bom o suficiente — o que, para os três comandos `facet-mcp` *instala* (`facet-index`, `facet-mcp`, `facet-measure`): eles retornam `0` ok / `1` erro de usuário / `2` erro de tempo de execução — e, como [E22](docs/experiments/E22-ruling.md), **`4` REJEITADO** para uma barreira acionada ou um `verify` componente com falha, rejeitando com uma falha estruturada que nomeia o próximo passo, em vez de um rastreamento ([E21](docs/experiments/E21-cli-contract-report.md)).

**E os portões nesses três comandos não são mais exequíveis.** Cada ANDON no que
faceta instala `raise`; um `assert` simples é uma declaração que `python -O` remove silenciosamente,
e 87 dos portões deste repositório podiam ser removidos por uma variável de ambiente até que E22
os convertesse. Medido antes e depois no mesmo portão, em quatro modos de interpretador.
**E, como [E23](docs/experiments/E23-route-gates-report.md), os portões na
rota que produziu os quatro ativos aceitos também não são.** Seus **57 locais em doze
ferramentas**, convertidos como uma movimentação pura em arquivos que nenhum teste jamais executou, cada um agora
recusando sob `-O` e `PYTHONOPTIMIZE=1`, bem como sob um interpretador normal.
**E, como [E25](docs/experiments/E25-ruling.md), a classe está fechada.** Seus **133 locais
em 43 arquivos** — os instrumentos de medição que produziram as evidências para os quatro
ativos aceitos acima — convertem da mesma forma, elevando o total que `raise` para **278**.
Exatamente **um** ANDON simples `assert` permanece em qualquer lugar sob `tools/`:
`superseded/texpass_thin_mask.py`, que **nunca** é convertido, porque essas ferramentas são
mantidas para que qualquer pessoa possa executá-las e observar que elas falham da mesma maneira. Esse restante é fixado
**por nome** no conjunto de testes, para que uma varredura futura não possa removê-lo sem editar
o teste intencionalmente.

**Status de suporte:** este repositório é desenvolvido de forma aberta, em um único ambiente, por um diretor e um par rotativo de sessões de consultor e executor. `main` é o único estado suportado. Não há canal de lançamento, política de retrocompatibilidade e nenhum SLA — em vez disso, há o registro: cada afirmação está ao lado do código que a produz, e [docs/experiments](docs/experiments/) contém as especificações, o relatório e a decisão para cada um.

## Requisitos

Blender 5.x, Python 3.11+ com `numpy`, `scipy`, `trimesh`, `open3d`, `Pillow`, `spandrel`, `torch`. Uma instalação local de ComfyUI é necessária apenas para o pincel de preenchimento. Desenvolvido com uma RTX 5090; a capacidade da VRAM é mais importante do que a velocidade bruta.

**Arquitetura do ambiente.** A suíte, as ferramentas MCP servidas (`facet-mcp` e `facet-measure`, todas as 8 ferramentas via `open3d>=0.20.0` em Python 3.11–3.14) e cada execução de medição em um ambiente Python 3.11–3.14 bloqueado (`uv.lock`). Em estações de trabalho executando `TRELLIS.2` + `CuMesh` / `FlexGEMM` / `o_voxel` extensões CUDA (como Python 3.13 + `torch` CUDA `sm_120`), as execuções de reconstrução ocorrem em `$FACET_MODELS/trellis2-env` (ou um caminho explícito `-Python` / `--trellis-repo`).

O CI executa o subconjunto hermético do conjunto em **ubuntu-latest / Python 3.12** com
instalações fixas (`.github/workflows/ci.yml`); a camada de artefatos precisa das árvores registradas sob `E:\AI\training`, que não estão no git, então o CI as desativa por design.
Localmente, `python -m pytest` executa todos os **1592** testes e `python -m pytest -m "not artifacts"`
executa os **1535** que o CI reproduz.

---

<!-- mcp-name: io.github.mcp-tool-shop-org/facet -->
<p align="center">
  Built by <a href="https://mcp-tool-shop.github.io/">MCP Tool Shop</a>
</p>
