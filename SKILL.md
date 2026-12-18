---
name: sci-data-viz
description: "科研数据可视化 / publication-grade scientific data visualization. Use when a research task supplies tabular data (CSV, TSV, Excel, JSON, or SQLite) and asks for charts, statistics, captions, figure exports, reproducible analysis, or a structured result.json. Turns raw research tables into verified figures with transparent data profiles, intent-based chart selection, colour-vision-safe encodings, declared error bars and statistical annotations, self-contained captions, vector + 300 dpi exports, and machine-readable evidence."
---

# sci-data-viz — 可复核的科研数据可视化 Skill

把科研表格数据变成**可投稿的图件 + 可独立复核的证据链**。不是给一段“建议画柱状图”的文字：本 Skill 会实际运行代码、生成图与图注、保存中间统计量，并诚实报告缺失、异常和失败。

本文件是操作契约。详细规则见 `references/`，可执行实现见 `scripts/`，最小示例见 `examples/`。运行时以 `task.md`、`/input/case.json` 和实际数据为准；本 Skill 不包含也不得使用任何预制正式答案。

## 1. 何时使用、何时不用

**适用**：连续/分类/时间/多变量数据的分布、组间比较、相关/回归、趋势、计数/构成概览；需要发表级 PNG/PDF/SVG、图注、统计标注、结果 JSON、可重跑证据的科研可视化任务。

**不适用**：实验设计、因果识别、统计方法学创新、论文写作、图像后期美化；原始数据缺失或不可读时不得补造。此时返回 `blocked_*` 状态并说明缺什么。复杂多面板/示意图可在本 Skill 输出单图后用文字/绘图工具排版，但不得伪造数据或正式结果。

## 2. 运行时约定（先读）

- 官方运行输入：`/input/case.json`、`/input/task.md`，材料/数据按题目提供在 `/input` 下。临时与可编辑文件写 `/app/work`，最终结果与可编辑产物写 `/app/output`。
- 评测环境把本目录安装为 `/skills/weekly-skill`。下文 `$SKILL_DIR` 指**包含本 SKILL.md 的目录**（通常 `/skills/weekly-skill`）。不要硬编码作者个人路径。
- 最终必须有自己的 `/app/output/result.json`，保留输入标识 `case_id`、主结果、证据/来源定位、运行状态、不确定性与变更记录。若题目给出 `output_contract`，其要求的文件名、格式、字段优先于本 Skill 的默认命名。
- 每完成一阶段，把关键决策/命令/结果写入 `/app/work` 或 `/app/output/evidence`。不编造模型、版本、分数、下载链接或软件状态；不把凭证/API Key 写入任何提交文件。

## 3. 五阶段工作流（按顺序执行）

### 阶段 A — 读取任务与数据字典（先读后算）

1. 完整读 `/input/task.md` 与 `/input/case.json`：确定案例 ID、问题、必须交付的**精确文件名/格式/字段**、图表类型/统计口径/导出规格、允许的输入。
2. 确认实际数据文件，不靠文件名猜内容。检查表头、单位、样本量、分组含义；若提供数据字典，样例值/类型以实际读取为准。材料缺失、无下载链接、无法读取要分别记录，不臆造。
3. 运行环境自检：

```bash
python "$SKILL_DIR/scripts/pubviz.py" doctor
```

4. 快速建立案例简报（只读，不改输入）：

```bash
python "$SKILL_DIR/scripts/pubviz.py" inspect --input /input/case.json --out /app/work
```

`work/case_brief.json` 给出 `case_id`、发现的 CSV/TSV/XLSX/JSON/SQLite、内联记录、`output_contract`、题面提到的输出文件名。**声明了资源但没有 URL 时如实说明；不要把逻辑资源名当作可下载链接。**

### 阶段 B — 只读画像与清洗口径（先口径后作画）

运行通用基线（自动完成 B–E 并留下可编辑 spec）：

```bash
python "$SKILL_DIR/scripts/pubviz.py" auto --input /input/case.json --work /app/work --out /app/output
```

`auto` 会读取实际数据、画像、按任务文本选图、渲染、QA，并生成**如实标记 `status: partial`** 的基线（尚未由 Agent 核对题面）。随后必须执行阶段 C–E；最终用显式 `render` 产出核验后的版本。

也可单独画像：`pubviz.py profile --data /input/DATA.csv --out /app/work/profile [--save-snapshot]`；SQLite 用 `--table 名称` 或只读 `--sql "SELECT ..."`（仅允许单条 `SELECT`/`WITH`）。Excel 可选依赖 `openpyxl`（.xlsx）或 `xlrd`（旧 .xls）；缺失时明确报告，不要伪装成已读取。

**画像必须记录**（`profile.json` / `evidence/data_profile.md`）：

| 检查 | 记录内容 | 默认处置 |
|---|---|---|
| 类型/角色 | 数值连续/数值离散（代码、等级、Age）、分类、日期、标识符、文本、常量 | 按语义+实际分布判定；标识符不进相关矩阵/回归 |
| 缺失 | 每列缺失数/比例、含缺失行数、各图缺失排除数 | **不插补、不静默删除**；每图按所画变量成对排除并报告 `n` 与排除数 |
| 重复 | 完全重复行数与涉及行 | 默认保留并提示；只有任务/数据字典明确要求才可去重并记录 |
| 异常 | 每数值列 IQR 围栏 `[Q1−1.5IQR, Q3+1.5IQR]`、围栏外计数、极值 | **不自动删异常**；诊断计数写证据，图中用原始点暴露；敏感性未做就说明未做 |
| 常量/空列/混合类型 | 唯一值≤1、数值列中不可解析 token 数、高基数文本 | 不用于编码；不可解析值不强行改值；报告问题 |
| 偏态/多峰/小样本 | 直方图/KDE 形状、每组 n | 据此选图型与是否画 KDE/给出不确定性说明 |

**清洗规则**：原始文件只读打开；任何过滤都写入 `spec.figures[].filter` 并进入日志；不改原始值、不四舍五入源数据、不把缺失编码成 0。图表用到的成对完整观测数 `n_plotted` 与 `rows_excluded_missing` 必须出现在图注、manifest 和 `result.json`。

### 阶段 C — 统计口径与选图（数据角色 → 意图 → 图型）

读 `work/chart_selection.md`、`work/profile.md` 或自己给出 `spec.json`。选图规则（完整版 `references/chart_selection.md`）：

| 数据结构与分析目的 | 首选 | 关键理由 / 不推荐 |
|---|---|---|
| 单连续变量：分布/偏态/离群/多峰 | **直方图**（共同 bin，显示 n/均值/SD/中位数）；小样本或想避免带宽主观性用 **ECDF**；形状比较且 n 足够才用 KDE | 饼图/仅均值柱藏掉分布；KDE 对小样本或离散/有界数据会制造假峰 |
| 连续变量 × 分类组：组间比较 | **箱线图 + 原始抖动点**（`box_strip`）；重形状/多峰且 n≥~20 可用小提琴；任务明确要均值±误差才用带误差柱 | 仅均值柱隐藏离散度/异常；小提琴尾部可能只是带宽伪影；箱线图不显示多峰，故叠加点 |
| 分类频数/完成度/计数比较 | **零基线柱状图**（可排序）；长标签用水平 `barh` | 饼图/环图用角度面积比较不精确；类别>12–20 应合并“其他”或有依据地筛选/用点图 |
| 连续量随时间/有序 x：趋势 | **折线/点线 + 误差线**；每个 x 重复观测时画组均值±误差 | 对无序分类连线会暗示虚假顺序；不等于拟合/因果；x 间隔不等时不要伪造规则间隔 |
| 两连续变量：关联/预测 | **散点图**；任务要线性关系时 **OLS 回归散点 + 95% 均值响应 CI 带** | 仅相关系数藏非线性/离群；相关/回归非因果，不外推超出观测范围；残差/假设未检验就注明 |
| 多连续变量：整体关联结构 | **下三角相关热图**（值标注，发散色标固定 −1…+1、0 居中），Pearson/Spearman 按分布/题面 | 相关矩阵不揭示非线性/因果；色标截断或不对称会夸大；上三角留白是避免重复信息 |
| 明确要求饼图 | 默认改为排序零基线柱/点图并记录替代原因；若任务硬性规定饼图，须评估并明确说明角度编码局限 | 仅“构成”不足以成为饼图理由；≥5 类/接近值尤其差 |

**硬性编码规则**：

- 比较量值用位置/长度；柱形长度从零起（`zero_baseline=true`，代码强制线性 y 轴 bottom=0，对数 y 抛错而非悄悄截断）。箱线/小提琴/散点不是“从零量长度”，可自动纵轴，但不得截断箱体/散点本身，零基线不适用需在图注/manifest 说明。
- 对数轴仅用于正值且任务有理由；`logy=True` 遇零/负值必须报错记录，不得悄悄加常数；柱状图不用对数轴。
- 颜色不是唯一通道：默认 Okabe–Ito 色盲友好七色，同时用**标记形状、线型、阴影/hatch**冗余编码；类别>7 时依赖形状/线型/分面或拆分，不静默循环相同颜色而不说明。绝不使用双 y 轴、3D 柱、面积夸张；量纲差大优先分面/标准化并说明。
- 连续色标用感知均匀顺序色（viridis）或蓝–浅灰–朱红发散色并标范围；热图必须同时标注数值到 2 位小数；固定色标范围，不按当前子集偷偷拉伸。

### 阶段 D — 出图、标注、统计与导出

**显式 spec（最终以此为准）**：把 `work/spec.auto.json` 复制/修改为 `work/spec.json`，设好 `data.path`、每图 `chart/x/y/hue/columns`、标题、轴标目（含单位）、误差定义、统计检验、格式与文件名。完整字段见 `references/spec_format.md`。运行：

```bash
python "$SKILL_DIR/scripts/pubviz.py" render --spec /app/work/spec.json --out /app/output --work /app/work --input /input/case.json --task /input/task.md
```

`render` 对每张图独立报告成功/失败，不因一图失败而丢弃其他图；若全部成功 `result.json.status = success`，否则 `partial/failed` 并列出 `failed_figures`。

**图件要素（按任务需要包含，不无脑堆砌）**：

1. 标题说明对象与分组（描述性，不写因果结论）；面板编号用 `panel_label: "a"` 可加 `(a)` 前缀；超过一图需分面/多面板时逐面板保持同一量纲/色标并在图注说明顺序。
2. 横纵轴都有标目；有单位必须写单位（如 MPa、kg/m³、cm、days、%），单位不明就留空并记录“unit not specified”，**不发明单位**。刻度线性/对数与数据一致，柱图基线可见。
3. 图例标题=映射变量名；图例项与符号/颜色/线型/hatch 一一对应；连续 hue 用带标目和范围的 colorbar。
4. **误差线必须命名**：`error` 可取 `sd`（样本标准差，ddof=1）、`se`（SEM=SD/√n）、`ci95`（均值 t 区间，n−1 自由度）、`none`。`n<2` 不伪造误差线；柱状图默认 `sd`，折线重复点默认 `sd`，任务指定 SE/95%CI 则按指定并写入图注。箱线图的箱=IQR、中线=中位数、须=1.5×IQR 内最远观测；小提琴中位线=中位数。
5. **统计检验只在题面需要或明确设置 `stats_test` 时做**，不得见组就刷星号。自动规则：两组→Shapiro–Wilk 均 p≥0.01 且每组 n≥5 用 Welch t（双侧），否则 Mann–Whitney U；多组→均近似正态用单因素 ANOVA，否则 Kruskal–Wallis；计数列联表用 Pearson χ²（记录期望频数<5比例）。效应量：Hedges' g、rank-biserial、η²、ε²、Cramér's V。`alpha=0.05`；两组时图上括号显示精确 p 与星号图例含义（*** p<0.001, ** p<0.01, * p<0.05, ns=不显著），多组只给综合检验、不擅自做未校正两两比较。`stats.json/manifest` 保存统计量、df、p、效应量、假设检查与解释边界；显著≠重要，不显著≠无差异。
6. 回归：OLS 斜率/截距及其 95% CI、R²、残差 SD、斜率 p、n、拟合范围；带为均值响应 95% CI（不是预测带/置信区间混淆）。分组 hue 时逐组拟合并分别在图上/图注给出 R²、p，说明未检验斜率齐性/残差假设，不做因果表述。
7. **图注自包含**：图号+标题+图型+编码（点/箱/须/线/误差/带定义）+n 与缺失排除+统计检验/效应量（若有）+数据来源+限制。`render` 自动写 `captions.md` 并把图注放入 `result.json.figures[].caption`；不要只写“Fig. 1 results”。

**发表级导出（`render` 已实现）**：

- 默认每图同时导出 **PNG 300 dpi（≥300，元数据写入）、PDF、SVG** 到 `/app/output`；`formats` 可减但题面要求的必须在。默认 6.6×4.3 in 双栏，单栏可用 `width_in:3.5`；最小字号默认 8pt tick、9pt 轴标、10.5pt 标题，`base_font_pt` 可调但不建议 <7pt。
- PDF 用 TrueType 嵌入（`pdf.fonttype=42`，QA 检查 `/FontFile2`）；SVG 文本转矢量路径且热图/colorbar 全矢量（QA 检查 `raster_image_elements==0`）；PNG `bbox_inches=tight` 防裁切并 QA 校验 DPI。
- 字体：默认 DejaVu Sans/Noto Sans/Liberation/Arial 回退；中文自动选 Noto Sans CJK/思源黑体/文泉驿/微软雅黑/SimHei 等已安装字体。若环境无 CJK 字体，`warnings` 必报告缺字形，不声称已嵌入不存在字体；可建议安装/配置字体或与用户确认改用英文标签，但不篡改数据。
- 输出只写 `/app/output`（运行时生成 image/pdf 是允许的）；**提交给平台的 Skill 本身只含文本资源**，不要把自己生成的正式案例图片/答案打进提交包。

### 阶段 E — 自检、结构化结果与收尾

```bash
python "$SKILL_DIR/scripts/pubviz.py" qa --output /app/output
```

`render` 已自动调用 QA。通过标准：所有图 `status=rendered`；每种要求格式文件可解码；PNG dpi 元数据≥300；PDF 头/尾有效且字体引用存在；SVG 纯矢量；每图 caption≥80 字符且含定义；柱图 `zero_baseline=true`；证据 CSV 存在。

**最终交付前必须人工/Agent 对照检查**：

- [ ] `task.md`/`case.json` 中每个必需路径、文件名、格式、字段都真实存在且内容对应（如题面说 `figure1.png`，检查 `/app/output/figure1.png`，必要时设首图 `output_name` 或复制为要求名字；不覆盖关键证据）。
- [ ] `result.json` 的 `case_id`、`status`、`figures[].files/caption/encodings/error_bar_definition/stats/n_plotted` 与实际一致；`partial` 必须改成 `success` **仅当**任务全部完成并核验；不能完成则保留 `partial/failed` 并在 `uncertainty`/`anomalies` 说明。
- [ ] 图上每个数字/刻度/单位/图例/误差线/显著性/色标范围可追溯到 `evidence/*_summary.csv`、`figures_manifest.json` 或 `descriptive_statistics.json`；没有静默缺失/重复/异常删除；没有把相关写成因果。
- [ ] 用 `read_image`/打开 PNG 目视检查布局、裁切、重叠、乱码、图例、标签；程序检查通过≠视觉上一定好，发现遮挡/文字太小应改 spec（`width_in/height_in/figsize`、`title`、`legend`、`order`、`error`）后重渲染。保存最终 `work/spec.json`（可编辑），`output/result.json` 记录其 sha256。
- [ ] 证据链：`/app/output/figures_manifest.json`、`captions.md`、`qa_report.json`、`result.json`、`evidence/data_profile.json|md`、`evidence/descriptive_statistics.json`、每图 `*_summary.csv`；`/app/work/spec.json|profile.json|chart_selection.json`、原始快照 `work/raw_snapshot/`。不删除失败/警告记录。

## 4. 异常处理契约

| 情况 | 处理 | 状态/记录 |
|---|---|---|
| 无 `/input/case.json`、无数据文件、无内联记录 | 不造数据；`auto` 写 `result.json` blocked 并说明缺少材料；`inspect` 列出已发现内容 | `blocked_missing_or_unreadable_material`；exit 3 |
| 无下载链接/版本未锁定/资源仅逻辑名 | 如实汇报资源只列为 kind/name，无 URL；等待官方 `/input` 提供；不假装下载到文件 | `notes`/最终说明 |
| CSV 编码/分隔符/空未命名列 | 顺序尝试 utf-8-sig/utf-8/gb18030/latin-1；Sniffer 猜分隔符；空 `Unnamed` 列丢弃并记 provenance | 记录 encoding/delimiter/dropped columns |
| Excel/SQLite 多表 | Excel 指定 sheet；SQLite 列所有表行数/列；默认最大表供基线，最终按题面 `table`/只读 `sql`；查询失败记录原始错误 | `data.tables/sql/table` |
| 缺失/重复/异常 | 见阶段 B：不静默处理，图注/manifest/result 报告 | `quality_notes`、`anomalies`、`uncertainty` |
| 某图列不存在/类型不符/格式不支持/样本不足 | 单图记录 error，其他图继续；clear message；不输出空/假图；修正 spec 后重渲染 | `failed_figures` + exit/status partial/failed |
| 统计检验假设不满足/不适用/不显著 | 自动规则或用指定检验；不适用返回 not_run 并写 warning；不标假显著 | `stats.test.status/reason`；图上不画括号 |
| 无 CJK 字体/缺字形 | 记录 glyph/font warning；建议安装或换英文标签，不声称成功绘制 | `warnings`、QA |
| 权限/磁盘/保存失败 | 捕获原始错误写入该图 error/result，不谎称生成；换到 `/app/output` 可写位置重试 | `failed_figures`/`anomalies` |
| 颜色>7 类/柱>40/热图变量>24 | 明确报错或合理过滤/分面；不静默循环骗色 | warnings / FigureError |

## 5. 资源地图与复用

| 路径（相对 `$SKILL_DIR`） | 作用 |
|---|---|
| `SKILL.md` | 本操作契约与触发词 |
| `scripts/pubviz.py` | CLI：`doctor/inspect/profile/recommend/render/auto/qa` |
| `scripts/viz_data.py` | 只读加载（含 SQLite）、画像、标签提示、版本/JSON 工具 |
| `scripts/viz_stats.py` | 描述统计、误差、检验、效应量、相关矩阵、OLS+CI |
| `scripts/viz_render.py` | 8 类图族（直方/KDE/ECDF、箱/小提琴、柱/水平柱、折线、散点/回归、相关热图）、主题、标注、导出 |
| `scripts/viz_qa.py` | PNG DPI/解码、PDF 嵌入、SVG 纯矢量、图注/基线/调色板审计 |
| `requirements.txt` | 依赖与版本下限 |
| `references/` | 选图规则、统计/图注、导出/可读性、spec 字段、数据字典词表 |
| `examples/` | **明确标注为合成示意**的 CSV + 最小 spec + 示意输出说明，不冒充正式结果 |
| `SUBMISSION.md` | 作品说明（好任务/好作品/好效果）与自检记录 |

调用示例、CLI 参数细节与限制见 `references/cli_and_examples.md`。复用主题/配色可 import `viz_render.OKABE_ITO`、`DEFAULT_STYLE`；新增图型在 `_draw` 分派并补测试/图注/QA。

## 6. 设计边界与诚实声明

- 本 Skill 提供的是**通用、可执行的绘图与证据流水线**，不是某个数据集的专用答案；`auto` 对正式案例只是基线，意图/角色识别可能错，最终必须由 Agent 按题面核对 spec。
- 统计自动选择仅覆盖常见两组/多组独立比较、χ² 独立性、Pearson/Spearman 相关、简单线性 OLS；不覆盖重复测量/配对/生存/混合模型/多重插补/因果推断。遇到这类题面应明确说明限制，必要时只做描述性图并标 `partial`，不冒充高级推断。
- 自动色盲/灰度审计是**冗余编码设计 + 调色板检查**，不替代真实读者可用性测试；期刊栏宽/字体/PDF 标准以目标期刊作者指南为准，题面优先。
- 任何阈值（IQR 1.5、n≥3 KDE、dpi 300、alpha 0.05、类别上限）都是明确默认值，可在 spec 修改；修改需记录理由。
