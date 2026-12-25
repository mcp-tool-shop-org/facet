<p align="center">
  <a href="README.ja.md">日本語</a> | <a href="README.md">English</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.hi.md">हिन्दी</a> | <a href="README.it.md">Italiano</a> | <a href="README.pt-BR.md">Português (BR)</a>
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

该风格应用于**资源**，在纹理空间中——而不是针对每个视图进行绘制，然后将它们组合在一起。将一个具有夸张外形的粘土概念输入，它会返回一个纹理网格，该网格的颜色来自对该网格的风格化参考，所有参考无法看到的部分都通过蒙版绘制和表面感知的膨胀来填充。

名称源于问题的两个方面：多边形和它们需要呈现的表面。

## 安装

该工具本身是一组本地脚本，您可以在键入的路径上调用它们——克隆仓库并阅读[入门指南](https://mcp-tool-shop-org.github.io/facet/handbook/getting-started/)。

**两个 MCP 服务器和一个 CLI 以软件包形式提供**——记录索引，因此助手可以查询证据链，而不是读取它，以及 3D 测量服务器（在 v0.4.0 中添加，并在 Python 3.11–3.14 中统一，见 v0.9.0），因此两个相隔几个月测量的资源将通过一个基于来源哈希的代码路径进行处理。

```bash
npx -y @mcptoolshop/facet              # record index MCP/CLI; zero-prerequisite binary launcher
pip install "facet-mcp[measure-full]"  # facet-mcp + facet-index + all 8 facet-measure tools
facet-measure --self-check --json      # check 8-of-8 Open3D tool readiness & SHA-256 hashes
facet-mcp --self-check --json          # check four-leg index certificate without starting stdio
```

*无头 Linux（Debian/Ubuntu）说明：* `open3d 0.20.0` 链接运行时共享库，这些库未预安装在最小容器中——在运行 `facet-measure` 之前，先运行 `sudo apt-get install -y --no-install-recommends libusb-1.0-0 libgl1 libegl1 libx11-6 libidn2-0 libudev1`。

将两个 stdio 服务器添加到您的 MCP 客户端配置中（`claude_desktop_config.json`、`.mcp.json` 或 IDE 设置）：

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

`facet-mcp` 是基于记录的 stdio MCP 服务器（六个工具，其中四边形验证作为拒绝的健康表面），`facet-index` 是一次性 CLI（`build` / `verify` / `q` / `claims`），`facet-measure`（在 v0.9.0 中注册为控制台脚本）是基于八个数值 3D 网格和纹理比较器的 stdio MCP 服务器。从检出目录中运行 `facet-mcp` 或 `facet-index`，或者传递 `--db` / `$FACET_INDEX_DB`。

### `facet-mcp` — 6 个决策记录 MCP 工具

每个参数都包含一个明确的 JSON 模式 `description`（`T103`），并且每个工具都声明了 4 个提示 `ToolAnnotations`：

| 工具 | 参数 | 可变性和行为 |
|---|---|---|
| `record_health` | *(无)* | 只读。返回证书健康状况（`SERVING`、`SERVING_STALE` 或 `REFUSING`）、每条边的四边形状态以及语料库的陈旧度差异。 |
| `record_query` | `q: str`, `limit: int = 10` (`1..50`), `table: str = "all"` | 只读。对 `"all"` 或 `"experiments"`、`"rulings"`、`"handoffs"`、`"claims"`、`"laws"`、`"phenomena"`、`"profile_decisions"`、`"artifacts"` 中的一个进行 BM25 排序的 SQLite FTS5 搜索。如果未验证，则拒绝。 |
| `record_get` | `table: str`, `key: str` | 只读。通过主键或从 `record_query` 返回的 `id` 查找单个索引行。 |
| `record_claims` | *(无)* | 只读。将当前状态的文本声明与受控文档中的索引的真实数据进行比较。 |
| `record_verify` | *(无)* | 幂等的辅助写入（`<db>.cert.json`）。执行四个验证步骤（`determinism`、`independent-count`、`no-dangling-pointers`、`seeded-questions`）。 |
| `record_build` | *(无)* | 幂等的派生数据库重建（`docs/index/facet.db` + `<db>.cert.json`），从 Markdown 语料库重建，然后立即进行四边形验证。 |

### `facet-measure` — 8 个数值 3D 测量 MCP 工具（在 v0.9.0 中更新）

`facet-measure` 回答了比较的**数值部分**，并且不会说明输出是否良好。每个负载都包含服务器版本、仪器的文件哈希和一个配置哈希，并且 `measure_report` **拒绝**跨不匹配进行比较——这是整个工具存在的目的。

通过运行一个**动词**而不是 `--help` 来验证——一个控制网格返回 786,432 个面，并且在没有任何检出目录的机器上具有完整的身份包围。

| 您的 Python | `pip install "facet-mcp[measure-full]"` 提供了 |
|---|---|
| **3.11 / 3.12 / 3.13 / 3.14** | **所有八个工具**——`open3d>=0.20.0` 从 PyPI 安装官方 `cp310–cp314` wheel |
| **3.15+**（或 `facet-mcp[measure]`） | 四个轻量级工具（`mesh_stats`、`mesh_topology`、`anchor_check`、`measure_report`）；四个 Open3D 光线投射/UV 工具输出 **`4` REFUSED**，命名 `open3d` |

*⚑ 在 v0.9.0（2026-12-19）中进行了更新：通过 v0.8.3，`open3d 0.19.0` 仅在 PyPI 上发布 `cp38–cp312` wheel，因此 Python 3.13 默认使用 8 个工具中的 4 个，除非手动安装了 Open3D `main-devel` wheel URL（[E31](docs/experiments/E31-ruling.md)]）。
上游 `open3d 0.20.0` 现在在 PyPI 上提供 `cp310–cp314` wheel，将标记移动到 `python_version < '3.15'`。请注意，身份包围仍然记录仪器文件哈希，而不是第三方库版本。*

| 工具 | 额外层级 | 参数 | 封装的仪器和测量 |
|---|---|---|---|
| `mesh_stats` | `[measure]` | `glb`, `head_band="0.78,1.00"`, `grid=256`, `curv_samples=4000`, `profile=None` | `verify/mesh_stats.py` — 顶点/面数、正交轮廓面积、头部带多边形共享、表面曲率。 |
| `mesh_topology` | `[measure]` | `mesh: list[str]` | `diagnostics/e14_topology.py` — 连通分量、边界/非流形边缘、水密性、欧拉特征。 |
| `anchor_check` | `[measure]` | `left`, `right`, `label="anchor"` | `verify/anchor_compare.py` — 字节、像素、`.npy` 数组或 JSON 等效性检查，用于比较文件或状态目录。 |
| `measure_report` | `[measure]` | `left=None`, `right=None`, `sheet=None` | 进程内哈希保护的负载差异（`left` + `right`，无外部依赖）或 `verify/gate1_sheet.py` 比较 PNG（`sheet`）。 |
| `reach_ceiling` | `[measure-full]` | `prep`, `cameras=None`, `elevated=None`, `facing_min=0.20`, `margin=1.204`, `aspect="752,1024"`, `fit_axis="height"` | `diagnostics/e08_ceiling.py` — Open3D 光线投射，计算相机环可达的有效 UV 像素的上限。 |
| `thin_extent_curve` | `[measure-full]` | `glb`, `aspect="752,1024"`, `fit_axis="height"`, `margin=1.204`, `yaws="0..315"`, `elevations="0..0"` | `diagnostics/e12_thin_curve.py` — `--thin-extent` 的前/后光线投射视线光线厚度百分位数。 |
| `offsurface_rate` | `[measure-full]` | `prep`, `stage1` | `diagnostics/e12_offsurface.py` — 投射到第 1 阶段的绘制落在无效/超出表面的 UV 像素上的比例。 |
| `texel_provenance` | `[measure-full]` | `prep`, `stage1`, `final_atlas`, `final_holes=None`, `glb=None` | `diagnostics/texel_provenance.py` — `reference` / `brush` / `dilation` 有效像素归因比例（+ 每个组件的细分）。 |

*通过 v0.3.1，wheel 包含两个 `.py` 文件，但不包含任何测量仪器，因此安装的测量服务器没有任何可以调用的内容。没有人注意到这一点，因为这个仓库就是检出目录：该工具在构建的地方工作，并且从未在其他地方使用过。*

⚠ **从`pip install facet-mcp`到v0.3.0的所有已发布版本中，存在一个问题，该问题已在v0.3.1中得到修复。** 该软件包会将`facet_index`作为顶级模块进行安装，因此，在包括v0.3.0在内的所有版本中，它都会根据`<venv>/Lib`（该模块既不包含语料库也不包含索引）以及`build`、`claims`和`q`来确定记录的位置，并且在没有`--db`的情况下，所有这些操作都会失败。**在v0.3.0或更早的版本中，请使用上面提供的`npx`二进制文件。**

从 v0.3.1 开始，通过**测试记录**而不是假设它来确定根目录：从检出目录中运行任一命令，它会找到它；从其他任何位置运行，它会输出 **`4` REFUSED**，并命名它尝试过的两个目录以及它查找的两个标记。`$FACET_INDEX_DB` 现在由这两个命令读取，并且它选择哪个*索引*，而不是哪个*语料库*。在一个从 `main` 构建并安装到干净虚拟环境中的 wheel 上进行测量——[E24](docs/experiments/E24-ruling.md)]。

*此部分已更正两次。最初写为 `pipx install facet-mcp # or the Python package directly`，直到 v0.3.0 的回读测试运行了**子命令动词**而不是 `--help`。
随后写道该 wheel 包“仅适用于 `q` 和 `claims`”——**`claims` 同样无法运行**，这是 E24 通过实际运行发现的。两处更正均连同测量数据记录在 [known-defects.md](docs/known-defects.md) 中。*

## 当前状态

**四个已接受的素材，涵盖四个主题类别，无需任何积分。** 每个素材都由总监在自己的缩放级别下进行评估——在 GLB 上，或在全尺寸图纸上——而不是通过一个指标来确定是否达到阈值。

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/facet/main/docs/brand/four-accepted-assets.png" alt="Four accepted 3D assets built by facet: Galleon, Dragon, Character (W3), and Garnet Longsword" width="760">
</p>

| 主题 | 类别 | 已接受 | 参考/笔触/膨胀 |
|---|---|---|---|
| **Character (W3)** | 人形 | [2026-08-04](docs/experiments/E08-ruling-gate0.md) | 68.8 / 4.2 / 27.0 |
| **Galleon** | 车辆，细致的结构 | [2026-08-05](docs/experiments/E04-ruling.md) | 36.89 / 6.87 / 56.24 |
| **Dragon** | 野兽，翅膀膜 | [2026-08-07](docs/experiments/E12-ruling.md) | 44.15 / 3.07 / 52.78 |
| **Longsword** | 道具，near-2D，灰色调 | [2026-08-08](docs/experiments/E14-ruling.md) | 45.25 / 2.07 / 52.68 |

素材的有效像素数量是相同的，并且**它们不能跨主题进行比较**——一艘船在视线高度隐藏了大部分自身，而动物则隐藏了一半。将每个素材与其预先注册的上限进行比较，结果显示它们达到了 **86–93%**：不同行之间的差异在于几何形状，而不是回归。 [完整数据，包括分母](docs/handbook/subjects.md)。

**第五个主题正在进行中，并且它是第一个采用“先参考，后构建”方法（2026-08-17 → 2026-08-19）。** A1，“档案管理员”，是从一个包含其自身嵌入配方的参考模型开始的，而不是从一个粘土概念开始，此后每个阶段都以该参考模型为基础：在存在网格之前，规范在 **16/16 个表面** 上得到确认；网格在总监的视角下获得批准；一个场景以像素级的精度**三次**重现了参考模型；一个包含 sha256 清单的八视图双环模型被接受；以及两个命名的污染失败，每个失败都经过测量，并在进行任何更改之前确定了其机制。烘焙过程于 [2026-08-19](docs/experiments/E70-baked-look-report.md) 获得批准——**基于身份和服装，这就是该批准的全部范围。**

**然后，笔触开始工作，它只在孔洞中绘制。** 第一笔在 2026-08-19 绘制，偏航角为 90 度：不变性 ANDON 读数为 **0.014 lv，最大的热分量为 0 px**，在 472,318 个像素的测试中，该值位于图形之外，并且 `commit` 绘制了 **3,585 个像素**，将孔洞从 **2,044,423 减少到 2,040,838**，之后重新验证了源贴图，确认其字节完全相同。在总监的缩放级别下，背心领口到肩膀处的浅色三角形变为深红色，缝线看起来像一件完整的服装。它没有创造出脸部，也没有转动头部，也没有绘制第二件背心。

**方法论结果比素材本身更重要。** 在整个过程中，ControlNet 强度从未被触及——每个修复都**消除了一个原因**，而不是对一个原因施加力量。其中两个失败是顾问自己的规范缺陷，在执行过程中和外部审查渠道中被发现，并且在记录中都标明了导致这些缺陷的测量数据。

**这是一个流水线，而不是一个单角色生成器。** 如果在八个命名的元素上与规范相矛盾，则提示将获胜，结果为 **8/8**——中值为 46.3，而五个控制组的中值为 6.2——而图形仍然是同一个人。结构由网格和控制来保持；命名的属性则由提示来控制。

**投影问题于 2026-08-16 结束** ([E45](docs/experiments/E45-warp-and-aov-kickoff.md)–[E49](docs/experiments/E49-finish-and-cap-kickoff.md))。
这八个图块**构成**：从每个视角的捆绑包中重建，并根据边缘 × 面向 × 可见性权重进行渲染，贴图渲染首次通过了总监的接受标准——两次，跨越两个阶段——与一个已发布的贴图形成对比，该贴图的流程一直在破坏绘制的图块，而这些图块是相同的。完成此过程的链条记录在 `tools/` 中（`emit_view_aovs`、`s3_composite`、`flow_estimate`、`s3_run`、`s3_sheet`、`atlas_from_aovs`、`twin_mesh_warp`），并且主要通过一个外部审查渠道完成，该渠道的指定的校准声明一直保持**二十次成功，每次都得到验证**，并且每次都通过运行它来验证，然后再信任构建过程。

**规范是数据，它决定了支出（2026-08-17）。** 身份规范命名了十七个元素；生成双胞胎的工作流程命名了十六个元素；默认配置文件命名了六个元素。没有任何东西将它们联系起来，因此四个阶段修复了在绘制时出现错误的源头的下游组成部分。规范现在是一个数据库，其键是**表面**——一个元素列表无法显示缺少的内容，并且一个可为空的占位符会使孔洞成为一行——并且 `canon_gate` 运行在**工具内部**，这些工具用于创建生成内容，在输出目录存在之前。如果一个生成内容的提示没有涵盖已批准的规范，则该生成内容将被拒绝，并且不会写入任何内容。

**这是一个路由器，并且它是“失败安全”的。** 它将一个主题解析到其规范文件中，从**两个**方向覆盖一个提示，并携带一个范围。**一个用于创建支出并且没有被提供规范的工具不会安静地进行——它会拒绝。** 对于一个实际上没有规范的主题，存在一个基于普查的例外情况，并且一个具有规范的主题不能使用它：`--no-canon --subject GALLEON` 继续进行并宣布其存在；`--no-canon --subject W3` 被**拒绝**，因为 W3 具有表面。这通过构造而不是通过约定来关闭复选框，这很重要，因为之前的形状——`if args.canon:`——允许已发布的 PowerShell 驱动程序在没有发出任何警告的情况下通过关卡。

**第二个方向是检测到实际缺陷的方法。** 检查提示是否*包含*规范可以找到一个简单的提示。检查提示中的*所有内容*是否都是规范可以找到一个命名了角色没有的东西的短语——并且有一个短语存在于活动默认设置中：**`gold necklace`**，这个仓库已经测量出该短语错误地命名了金腰带吊坠，*“并且该元素是偶然幸存下来的。”* 附加了该短语的覆盖提示现在返回 `missing: 0` 并且仍然被拒绝，并命名了该短语。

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

`prof_hit 5/19` 是一个**故意留下的缺陷样本**：它是运行过程中实际会使用的活动默认设置，因此第一个 `--profile character.json` 应该会停止。修复该字符串会删除证据。

**这里有一张工作表，因为四个没有明确规范的主题不能自行完成。** 它会呈现出每个主题所暗示的每一个表面——因此，在有人命名之前，一个孔就是一个行，从而形成一个身份标识。它将 IDENTITY.md 转换为一个清单，将关节作为成对的元素进行确认，并保留每个视角的范围插槽。它在结构上无法填充一个对象，而这正是它所测试的属性：一个带有已分配表面的有害短语不会被写入。生成规范是一个人类对参考的探索；工作表只是让这个探索变得更简单和完整。

**边界的定义是明确的，而不是让其自行发现。** 它会检查两个方向上已批准的规范短语，并限定在一个范围内。它不会检查释义或同义词——语义匹配会将一个模型置于边界内，而这个仓库原则上拒绝这样做——也不会检查每个视角的起始点，直到声明了视角范围，也不会检查命名材质是否着陆在*正确*的表面上。范围插槽存在，并且它们的表面列表是空的：填充它们是一个人类的探索，就像填充对象一样。四个主题都有一个 IDENTITY.md，但没有表面 JSON——这是因为没有进行探索就直接生成，而不是先进行探索。

**衡量提示可以包含多少元素，但它并没有达到规范。** 文献资料对每个添加的提示元素都设定了一个成本，这会影响元素是否会实际出现，而且范围远低于我们的范围，因此 Opus 座位询问，是否已经支付的板子可以解决这个问题。**它们不能，原因在于结构——**语料库中的任何元素都不会在周围的计数发生变化时保持其短语不变，并且能够不存在。它们提供的是单方面的限制，即在一个摄像头上最多有五个提示，并且字节完全相同，包括控制、遮罩和种子：在一个元素梯子上，从 **10 → 17**，减少的计数不会改变任何在 10 时存在的内容，而一个在*零*计数变化时的身份切换会移动整个校准间隔。**W3 的规范要求 19 个，而语料库从未达到这个数量**（[E55](docs/experiments/E55-density-vs-identity-report.md)）。工作室会打印出三个将被合并的数字——24 个提示表面、25 个必需的检查、19 个唯一的元素——因此，永远不会将覆盖率计数与元素计数进行比较。

**第六个主题参与进来，以回答一个不同的问题，并返回了一个否定结果（2026-09-22）。** 重新构建了 `ai-rpg-stage` 的港口守卫，以测试在*涂装之后*会发生什么——包括姿势和道具——它会干净地重建，然后**无法进行自动绑定。** 通过测量而不是通过论证，消除了四个可能的因素：未添加纹理的输入、组件数量、网格拓扑和姿势。**判别器尚未确定**，并且 [`canon/BASE-FIGURE.md`](canon/BASE-FIGURE.md) 包含了尝试过的内容的表格，但没有说明原因——因为这个仓库所指出的唯一原因，即手臂到躯干的分离，在同一小时内被一个真实的 A 姿势所证伪，该姿势在*更大的*分离距离下失败，而一个通过的姿势则不然。

**结果是一个尺寸约束和两个边界。** 通过这条路径进行的所有重建都会被归一化到**其最长轴上的 1.002**——在四个不相关的资源上进行测量，精确到小数点后三位——因此，一个道具网格根本没有真实的比例，并且以原样加载的加热器护罩是一个 1.8 米高的门。道具的实际尺寸现在以毫米为单位声明一次，存储在文件旁边并进行检查，而不是信任（`tools/prop_scale.py`，场景单位 **1.0 = 1.8 米**）。如果一个道具*接触*一个人物的一个顶点，则不会保留它，因此接触边界会报告最小距离**和一个接触区域**（`tools/verify/prop_contact.py`）——触发它的资源在 624,510 个点中接触了 0.00072 个点，显然没有被抓住。并且现在会读取自动绑定的结果，而不是假设：`tools/verify/rig_report.py` 会命名关节，将网格作为一个*集合*而不是一个计数进行比较，并说明是否存在蒙皮。

**一只长着六根手指的手触及了一张通过了四个无法识别手的边界。** 导演通过观察发现了它。规范条款 7——每只手五根手指——存在是因为条款 2 导致了它的出现，现在手是他的缩放视图中的一个验收项目，而不是指标默默无语的事物。

## 该路径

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

分阶段进行，并说明了每个阶段的原因：**[手册](docs/handbook/index.md)**。

**虚线跳跃是新的，并且故意不是实线。** 该路径的第一个框一直显示*粘土概念*，到目前为止，这里没有任何东西可以创建它——每个粘土都是手工制作的，并且在输入时进行了哈希处理。现在存在一个概念→粘土工具，并且它的第一个配对已经以完整尺寸进行了探索：姿势、手腕绑带、腰带吊坠和撕裂的下摆都已包含；鬃毛质量没有包含；在整个帧中测量的颜色泄漏为 **C\* p99.9 = 13.15**，背景为无缝的非彩色。**这个配对无法显示的是网格是否会返回更好**，这是唯一可以推广它的问题，因此它仍然是一个候选对象，并且其证据已被记录：**[概念准备](docs/concept-prep.md)**。

## 是什么让它起作用

六个发现，每个发现都需要一次实验，并且每个发现都超出了产生它的主题的范围。[完整的形式，包括测量结果](docs/findings.md)。

- **先关注形状，再考虑风格。** 重建工具会将表面噪点解读为几何形状。一个干净、雕塑感十足的粘土模型，其平面经过有意的夸张处理，最终会呈现出比风格化的精灵图像更好的拓扑结构；风格化的孪生模型会同时生成，并作为颜色参考。
- **突出面部轮廓，塑造面部特征。** 将图像裁剪为半身像，会在头部增加 **3.1–4.5 倍** 的多边形数量，而且这种差异是结构性的——例如，分离的眼睑、眉毛皱纹、建模的鼻孔等，而不是仅仅是更清晰的模糊效果。
- **孪生模型属于网格，而不是角色。** 在不同的网格中重复使用孪生模型，可以使覆盖率降低 **62% → 22.7%**，因为手臂会投射到模型旁边的空白区域。每次都要从即将进行纹理处理的网格中生成孪生模型。
- **身份信息取决于提示词。** 如果提示词中没有提及的规范元素意外出现，它也会以同样的方式消失——例如，当金色膝盖护甲最终只通过损坏的 ControlNet 中的噪点出现在图像中时。
- **询问几何形状，而不是阈值。** 将关键遮罩替换为精确的光线投射轮廓，可以将参考覆盖率提高 **28.4% → 39.1%** 的有效纹素——完全是累加式的，没有扩散，也不需要 GPU。角点中值关键帧技术在这里已经失败了 **四** 次，因此不再使用——取而代之的是绘制的渐变、灰色调的粘土渲染、扩散模型中带有光照的背景，以及一个扩散参考，其自身的角点跨度为 L\* 48.1–81.1。⚠ 该形状仍然包含在一个消费者产品中，即 `tools/verify/gate_mesh.py`，它只采样一个角点：这里明确指出，而不是默默地进行。
- **剔除任何相机都无法看到的区域，从图集中剔除，而不是从网格中删除。** 49% 的图集纹素从外部是不可见的；排除这些面可以减少 68% 的插值。与其删除，不如排除，这样可以使失败变得不可能，而不是仅仅可以检测到。

## 尚未解决的问题

已命名并测量，放在首页而不是脚注中。[全部位于代码中](docs/known-defects.md)。

- **某些可见表面映射到图集空间，但没有任何烘焙过程会写入这些表面**，渲染时会显示为图像未修改的默认黑色。Blender 的烘焙工具使用纹素中心采样，因此没有纹素中心的三角形区域将保持空白——其开发者已经[命名了这种机制并合并了一个修复补丁](https://projects.blender.org/blender/blender/pulls/161752)（在构建完成后的两周内）。这是一个与路径相关的属性，而不是与单个对象相关的属性：在一个资源上进行测量，**而在其他四个资源上未进行测量**。
- **刀片带在所有八个摄像机上占据 0.00% 的第一阶段参考**——在灰色背景上的钢制刀片带正好位于关键阈值上。该组合修复了 55.72%。
- **默认情况下，笔触缝隙不会被平滑处理（在 v0.9.0 中添加了可选功能 `--seam-sigma`）。** 在记录的历史运行中，一个来源边界会产生 **5.5 倍** 于普通纹理的变化；导演命名的区域会产生 **9.5 倍** 的变化。⚑ **于 v0.9.0 更新：** `texpass_iter.py commit --seam-sigma <float>` 现在为每个岛屿提供正则化的高斯谢帕德边界色调偏移平滑处理，应用于新提交的纹素（保留已着色的纹素上的 `0.000000` 差异，并在 `T105` 中通过 `>75%` 减少合成边界步骤，同时 `selftest` 现在在一个隔离的临时目录中运行，以确保实时 `--state` 树在 `T104` 中保持字节级的完全一致；默认提交在历史回放中保持未平滑状态，直到对实时对象表进行评估）。
- **默认图集泛洪扩张会在不相关的岛屿之间产生溢出（可用 `--island-bounded` 和 `--surface-aware`）。** 在旧版默认泛洪模式下，74.9% 的扩张纹素会从另一个岛屿获取颜色，在 1.0 高度的图像中，中值为 0.177。⚠ **这个比例是在图集纹素中计算的，不能作为摄像机所见内容的依据**：扩张占已写入图集的 26.95%，占**渲染图像像素的 4.95%**，比例为 0.18。绘画存在于大型图表中，孔洞存在于小型图表中，因此扩张的纹素在屏幕空间中是廉价的。⚑ **于 v0.9.0 更新：** `texpass_finalize.py --island-bounded` 将第一阶段图集泛洪严格限制在 `valid & ~grown` 范围内，且不进行环绕，然后再进行 16 步 mip 沟槽扩张（消除 `T105` 以及 `--surface-aware` 3D 最近邻填充中的交叉沟槽溢出）。
- **⚑ 决定是否接受的缺陷是由绘画造成的，而不是由任何填充造成的**——某些区域呈现出另一种材质的颜色，而任何斑点统计都无法检测到。通过在三个空间中进行三次会话测量：**91.05% `reference` 携带，富集度为 0.99，与基准率基本一致；相同类别的绿色布料为 68.46% `reference`；在薄刀片上，表面自身的绘制纹素为 18.77%，而与其扩张填充的 5.55% 相比，存在污染**。填充会正确地从其最近的绘制邻居获取颜色——而该邻居本身已经存在问题。混合本身是一种未记录的二分带拆分（`M + gaussian_blur_σ16(B − M)`），它会测量相同点上**四个替代方案中最差的一个**。
- **⚑ 绘制的表面呈现出条带状，并且上述所有权发现会影响到已接受的资源。** A1 的双面是连续的色调；烘焙被切割成不同色调的垂直条纹。`project_twins` 是**胜者全得**——每个纹素由一个摄像机根据其朝向权重完全决定，而不是平均，并且该表面由正面视图和两个 45° 象限视图看到，这些视图在接受环上**在 R 13.0 / G 13.9 / B 18.3 方面对皮肤值的看法存在分歧**。只要在表面上，两个 UV 图表由不同的摄像机拥有，这种分歧就会表现为明显的步骤，因此**条带是岛屿边界，而不是污垢**——也不是灰色孔洞类别。**画笔在结构上无法修复它**：`commit` 仅写入孔洞纹素，并且已着色的纹素被冻结。已经命名了两种补救措施，但都没有采用——让正面视图拥有整个头部条带，或者允许进行缝隙混合，**以重写已着色的皮肤**，而当前路径中的任何阶段都无法做到这一点。加权平均值已经累积在工具中，并且混合图集已经存在于磁盘上；没有人将其呈现在导演面前。**这在烘焙被批准的表格中已经存在，并且批准涵盖了身份和服装套装——已接受的工件上的公开缺陷不是矛盾，但记录不应将批准视为涵盖了没有人评估的属性。**
- **各个视图永远不会是独立的，这限制了所有混合修复。** 对于每个缺陷斑块，**100% 的具有两个或多个贡献摄像机的表面，所有摄像机都位于 90° 范围内**（中值为 45°），并且 21% 的缺陷表面仅由一个摄像机看到。在接近相同的控制下，相邻视图会同时失败，因此摄影测量学中发布的多元视图优势不能在此处直接应用。
- **此路径上的每个重建都是一个空心双层外壳**，壁厚约为两个体素。其中一个体素上没有任何体积谓词是有效的。
- **各个图块在未命名的材质边界处存在差异，而规范是关键**（2026-08-16）。内部双面到网格的扭曲，在所有八个视图中，与轮廓的中值 1.2–3.0 相比，中值为 **3.5–11.1 像素**；导演圈出的每个残余区域——袖口、手、靴子顶部——都是材质连接，而生成提示中没有命名。⚠ **已于 2026-08-17 更正，并且更正结果更加明确。** 此处写道“记录的提示包含六个元素”——经过测量，它将两个不同的文件焊接在一起。生成双面的工作流程命名了 **16/17**，仅缺少握持部分；*画笔配置文件默认* 命名了六个。两者都是正确的，并且该句子在其中做出了一个错误的声明。重要的是，握持、护手、护胫和手在 16 短语的提示中**出现 0 次**——因为**规范中根本不存在这些元素**。即使是完整的提示也无法命名一个从未指定的“手”。✅ **已于 2026-08-17 关闭**——表面列表已被遍历、填充，并且**24/24 已得到确认**，并且网关现在会拒绝不包含该列表的提示。
- **已接受等级的表格中，5.57% 的有效纹素是任何平面环摄像机都无法看到的表面**——它们在每个视图中都未能通过深度门，没有任何投影路径可以绘制它们，并且已发布的流水线使用岛屿盲区泛洪来填充这些区域，从而产生了深色标记。它们需要一个策略（中性材质、画笔或接受），而不是一个修复（[E49 报告](docs/experiments/E49-finish-and-cap-report.md)）。
- **已接受等级的表格中，存在平面彩色多边形——这是导演唯一公开的类别。** ⚠ **填充通道假设已被证伪（2026-08-17）。** 孤立填充的测量值低于其自身的基准率（0.27 倍），这些补丁位于 90–99% 的普通绘制纹素上，并且在从被指责导致该问题的图集中构建的渲染中也存在相同的缺陷。相反，其来源是：渲染视图的双面在该处是干净的，并且**不同的**视图拥有 97/115 个缺陷像素，其朝向为 0.68，而另一个视图的朝向为 0.60。角度补丁是一种**散射伪像**，颜色是已命名表面上真实的跨视图差异——因此，“缺陷存在于双面中”并不能证明需要进行双面再生。
⚠ **并且本页提出的修复方案也被证伪（2026-08-17）。** 其中写道“*更喜欢目标视图的合成器是范围内的修复，并且成本为零。*”该合成器已经存在，并且已经是默认设置；与从一个记录的运行中提取的静态图像上的平面分类器进行比较，首先选择目标视图会**增加**命名目标上的计数（38 → 40），并且会大幅增加其他两个视图上的计数（23 → 64，36 → 110），并且会变得*更加*一致。机制：**形状是所有权，颜色不是。** 橄榄色是视图 6 绘制的表面，而视图 6 正确地绘制了该表面，因此在目标 6 上——其中首先选择目标意味着*更喜欢视图 6*——该策略会最大化构成缺陷的颜色。**所有权策略无法修复正确归因的表面上的跨视图颜色差异**，这会使整个系列失效，而不是仅使其中一个分支失效（[E52](docs/experiments/E52-target-first-flats-ruling.md)）。剩下的只是一个绘画问题，并且需要进行一次生成。*已过时的文本，但根据更正规则保留：“孤立岛屿的大小与单个三角形相同，从边界相邻的双面样本中进行平面填充，并且使用未侵蚀的轮廓。”*

- **一种不会自动绑定骨骼的重建方法，并且没有已知的区分器。** 六个测试对象中，有一个可以干净地重建，但无法进行自动绑定骨骼。未添加纹理的输入、组件数量、网格拓扑和姿势都通过测量进行消除——并且导致此仓库中提出的问题，在同一小时内被证明是虚假的，因此表格中没有该问题。对已存在的绑定骨骼进行调整，其结果是有明确的上限，而不是一个解决方案：大约 20 度的手臂旋转仍然可以正常工作，大约 110 度会破坏肩部，并且刚性板绑定[无法修复](docs/tools.md)——所有三个尝试的修复都经过了测量，并且全部失败。
- **没有道具被安装并接受。** 尺寸约束和接触闸门都存在，并且针对已知间距的合成网格进行了测试。目前还没有任何东西被放置在模型中，并且在导演的视角下进行了评估，在这一点发生之前，该闸门只是一个没有实际资产的工具。

## 此仓库的运行方式

这种方法既是产品，也是流程的一部分，并且它存在是有原因的：之前的流程进行了十次测试，每次都对自己的输出进行评估，并在下一次测试中将结论作为既定事实进行记录。该流程中的任何环节都无法进行验证。

- **先进行规范定义，然后进行工作，最后进行评估**——并且设计实验的环节不会对自己的结果进行评分。七十三项实验都记录在[记录](docs/experiments/)中。
- **修正会保留在相应的位置，与导致其被推翻的测量结果并列**，而不是以静默删除的方式进行。仅在最初的测试环节中，就有六个继承的声明被证明是虚假的，并且这六个声明仍然可以与替代它们的内容并列查看。
- **失败的结果会保留在仓库中，并附带其原因。** [`tools/superseded/`](docs/tools.md)不是一个存档——任何人都可以运行这些工具，并观察它们以相同的方式失败。
- **负面结果就是完全的成功**，它会被记录并关闭，而不是调整到某个数值。
- **测试会与修改代码的提交相关联**——在两个测试人员的测试中，有 1588 个测试通过，并且在 1531 个经过验证的测试中，使用了路径门控的 CI。
- **记录是可以查询的。** 通过 SQLite + FTS5 索引对整个流程进行验证，验证了四个环节。它发现评估结果与文本描述在三个位置不一致，这是通过统计记录本身得出的。

## 所有内容的位置

| 文档 | 涵盖的内容 |
|---|---|
| **[手册](docs/handbook/index.md)** | 指南——分阶段的流程、测试对象、配置文件系统 |
| **[道具和绑定骨骼](docs/handbook/props-and-rigs.md)** | 在添加纹理之后的阶段：不会自动绑定骨骼的测试对象，以及使道具成为道具的两个约束。 |
| **[概念准备](docs/concept-prep.md)** | 候选粘土测试：其闸门 0 阶段、放置方式以及它所打开的许可证项目。 |
| **[记录](docs/experiments/)** | 七十三项实验：规范定义、报告、评估以及在测量之前声明的每个预测。 |
| **[流程中学到的内容](docs/findings.md)** | 持久的发现和来之不易的规则，完整呈现。 |
| **[每个工具的状态](docs/tools.md)** | 哪些有效，哪些已被取代，以及每个工具的证据。 |
| **[已知缺陷](docs/known-defects.md)** | 所有未解决的问题，已进行测量并在代码中定位。 |
| **[流程的实际过程](docs/arc-history.md)** | 按时间顺序排列的历史记录，保留了所有修正。 |
| **[CLAUDE.md](CLAUDE.md)** | 如何在此处工作——角色、规则以及每个角色所付出的代价。 |

## 许可证状态

每个阶段都在本地运行，并且在商业上是安全的：Pixal3D (MIT)、TRELLIS.2 (MIT)、VAST-AI/UniRig (MIT)、SDXL (OpenRAIL++)、MV-Adapter (开放)、open3d (Apache-2.0)、spandrel (MIT)、RealESRGAN anime6B (BSD-3)、Blender、numpy、scipy、trimesh。在 v0.12.0 中，`tools/character_backends.py` 会以机械方式强制执行此商业许可证矩阵，并与 `tools/pbr_calibrate.py`（介电粗糙度校准）、`tools/albedo_delight.py`（频率分离的优化）、`tools/rigid_armor_weights.py`（刚性板皮肤稳定化）和 `tools/cumesh_preflight.py`（Blackwell `sm_120` `CuMesh` 峰值/VRAM 静态预检）配对。

故意排除，并说明原因：**nvdiffrast**（非商业用途——在此处通过结构性触发器强制执行，而不是通过证明）、**Hunyuan3D-Paint**（许可证在欧盟、英国和韩国无效）、**MVPaint** 和 **TEXGen**（根本没有许可证），以及 **UltraSharp / SUPIR / StableSR**（非商业用途的图像增强）。

**声明的边界，而不是让其自行发现。** 它描述了**记录的流程**——图表中从 image-to-3D 开始的各个阶段。目前，在其上游的候选粘土准备测试在封闭的云 API 上运行，该 API 的条款此仓库**尚未验证**，因此此处没有任何许可证声明涵盖了由其粘土制成的资产。这是一个开放的项目，并且有明确的路径可以解决它：符合许可证要求的本地模型是**Qwen-Image-Edit (Apache-2.0)**，并且**FLUX.1-Kontext [dev] 因与 nvdiffrast 相同的原因而被排除**——非商业用途的权重。两者都与工作室的模型目录进行了检查，而不是重新调用；其原因在[概念准备](docs/concept-prep.md)中。

## 信任和威胁模型

facet 完全在您自己的机器上运行——每个工具都是您在您键入的路径上调用的脚本，因此有用的问题不是*此应用程序请求了哪些权限*，而是*这些脚本对您的机器做了什么*。通过测量来回答，并且每次测试都可以重新运行；完整的策略在 [SECURITY.md](SECURITY.md) 中：

- **涉及的数据：** 本地磁盘上的网格、纹理、图像和 JSON 文件，路径由您在命令行中提供。此外还有 `docs/index/facet.db`，它是*派生*出来的——它不包含任何尚未存在于此仓库中的文件，并且 `facet_index.py build` 会从头开始重新生成它。
- **未涉及的数据：** 绝不会涉及任何凭据。这里没有任何代码会读取、存储或传输令牌、密钥或密码，并且这些内容都不存在于树中——已检查是否存在以提供程序为前缀的密钥、GitHub PAT、Slack 令牌、AWS 密钥 ID、私钥块、Bearer 令牌和内联 `api_key`/`password` 赋值，**零个匹配项**，没有可识别为凭据的文件被跟踪。
- **没有遥测数据。** 不收集，也不发送。由于没有任何内容需要选择退出，因此不需要提供退出选项。
- **网络出口：** 在 `tools/` 下的所有 188 个 Python 脚本中，只有两个脚本会打开套接字——`restylize_views.py` 和 `texpass_brush.py`——并且两者都会调用 ComfyUI HTTP API，地址为 `--host`，**默认 `127.0.0.1:8188`**（`brush_cloud_step.py` 和 `e12_pair_cloud_step.py` 编写本地工作流 JSON，而无需打开套接字，并且已发布的 `facet-mcp` / `facet-measure` 服务器不会进行任何网络调用）。
- **权限：** 普通用户。没有权限提升、没有服务安装、没有系统设置或注册表写入。

公开了三个关键点，而不是声称它们已被消除，因为仅列出保证的安全说明并不是一个威胁模型：**文件操作在未发布的实验脚本中没有受到沙箱保护**（一个脚本会在其参数指示的位置写入）；**历史实验脚本和记录会记录工作站路径**——活动路由入口点（`reconstruct_mesh.py`、`sr_views.py`、`diagnostics/e32_route_preprocess.py`、`texpass_loop.ps1`）现在会解析 `$FACET_MODELS`、`$FACET_ASSETS`、`$FACET_PYTHON` 和 `$BLENDER`，并在未设置时（`T104`）失败并以退出代码 `4`（`REFUSED`）退出（在 `tools/` 下的 24 个重放脚本中的 112 个历史记录中保留 `E:\AI\...` 的来源路径）；并且**意外的故障会以未发布的实验脚本中的 Python 堆栈跟踪形式出现**，没有 `--debug` 门控。有意的停止是 `ANDON:` 消息，其中包含触发它们的测量结果。这就是研究工具的契约，并且 [SHIP_GATE.md](SHIP_GATE.md) 记录了它何时不再适用——对于三个命令 `facet-mcp` *安装*（`facet-index`、`facet-mcp`、`facet-measure`）的情况是：它们返回 `0` 正常 / `1` 用户错误 / `2` 运行时错误——并且，自从 [E22](docs/experiments/E22-ruling.md) 之后，对于触发的门控或失败的 `verify` 环节，会返回 **`4` 拒绝**，并以结构化的失败形式拒绝，说明下一步，而不是返回堆栈跟踪 ([E21](docs/experiments/E21-cli-contract-report.md))。

**并且这三个命令中的门控不再可删除。** 在安装 `raise` 的任何 ANDON 中，都存在一个；一个简单的 `assert` 是一个 `python -O` 会静默删除的语句，并且直到 E22 将它们转换为不可删除状态之前，此仓库中有 87 个门控可以通过环境变量删除。在相同的门控上，在四种解释器模式下进行了测量。
**并且，自从 [E23](docs/experiments/E23-route-gates-report.md) 之后，生成四个已接受资产的路径上的门控也不可删除**——其 **跨越十二个工具的 57 个站点**，转换为对从未执行过的测试的文件进行纯粹的移动，现在每个站点都将在 `-O` 和 `PYTHONOPTIMIZE=1` 以及在正常解释器下拒绝。
**并且，自从 [E25](docs/experiments/E25-ruling.md) 之后，该类已关闭。** 其 **跨越 43 个文件的 133 个站点**——用于生成上述四个已接受资产的证据的测量工具——以相同的方式进行转换，使总数达到 `raise`，总数为 **278**。
在 `tools/` 下，仅剩 **一个** 简单的 ANDON `assert`：
`superseded/texpass_thin_mask.py`，它**永远**不会被转换，因为这些工具被保留，以便任何人都可以运行它们并观察它们以相同的方式失败。该剩余部分按名称固定在测试套件中，因此未来的扫描无法在不有意编辑测试的情况下将其删除。

**支持状态：** 此仓库在一个配置中由一位主管和一对轮换的顾问和执行者会话进行开发。`main` 是唯一受支持的状态。没有发布渠道、没有回溯策略，也没有 SLA——相反，这里有记录：每个声明都与其生成代码相邻，并且 [docs/experiments](docs/experiments/) 包含每个声明的规范、报告和裁决。

## 要求

Blender 5.x、Python 3.11+，以及 `numpy`、`scipy`、`trimesh`、`open3d`、`Pillow`、`spandrel`、`torch`。仅需要本地安装 ComfyUI 才能使用绘画笔刷。
在 RTX 5090 上进行开发；VRAM 空间比原始速度更重要。

**环境架构。** 套件、提供的 MCP 工具（`facet-mcp` 和 `facet-measure`，所有 8 个工具通过 `open3d>=0.20.0`，Python 3.11–3.14），以及在锁定的 Python 3.11–3.14 环境下运行的每个测量（`uv.lock`）。在运行 `TRELLIS.2` + `CuMesh` / `FlexGEMM` / `o_voxel` CUDA 扩展的工作站上（例如 Python 3.13 + `torch` CUDA `sm_120`），重建将在 `$FACET_MODELS/trellis2-env` 中运行（或在显式 `-Python` / `--trellis-repo` 路径中运行）。

CI 在 **ubuntu-latest / Python 3.12** 上运行套件的隔离子集，并使用固定的安装（`.github/workflows/ci.yml`）；工件层需要记录在 `E:\AI\training` 下的树，这些树不在 git 中，因此 CI 会按设计选择不使用它们。
在本地，`python -m pytest` 运行所有 **1588** 个测试，并且 `python -m pytest -m "not artifacts"` 运行 **1531** 个 CI 重现的测试。

---

<!-- mcp-name: io.github.mcp-tool-shop-org/facet -->
<p align="center">
  Built by <a href="https://mcp-tool-shop.github.io/">MCP Tool Shop</a>
</p>
