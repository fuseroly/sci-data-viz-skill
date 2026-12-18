# SUBMISSION — sci-data-viz（科研数据可视化 Skill）

> 版本：1.0.0　类型：可加载的 Agent Skill（`SKILL.md` + 可执行 Python 工具链 + 规则/词表/最小示例，全部为 UTF-8 文本）。
> 说明：本文件中的本地验证均使用**明确标注的合成示意数据**，不是官方固定案例、白板或正式评分；官方成绩以平台外部 Harbor verifier 为准，本文不编造任何 benchmark 分数。
> 公开作品仓库：<https://github.com/fuseroly/sci-data-viz-skill>（公开链接同时写入根目录 `GITHUB_URL.txt`；英文 `README.md` 开头提供 `README.zh-CN.md` 中文版链接）。

## 一、好任务：真实问题与价值

科研数据可视化的高频失败不是“不会调用 matplotlib”，而是链条上的口径与规范同时失守：缺失/重复/离群值被静默处理；图表类型与数据结构错配（连续分布画成均值柱/饼图）；柱状图截断零基线或用线性轴假装对数；误差线不说明是 SD、SEM 还是 CI；颜色是唯一分组通道，灰度打印或色觉障碍读者无法区分；图注不能独立读懂；导出的 PNG 分辨率不足/PDF 未嵌字/SVG 内嵌位图；换一台机器重跑得到另一张图；更有甚者，Agent 直接编造数字或“建议画某图”而不交付图件。

本题（Agentic Science Playground「科研数据可视化」，`challenge-9562cc8d`）要求提交一个真正能被 Agent 加载执行的 Skill，而不是预制答案。它值得做，因为可以把“从原始数据表到可投稿图件和可复核证据”的隐性经验固化为**可运行、可检查、可复用**的契约：对固定案例减少重画/试错/人工核对，同时让每个视觉元素都能回溯到源数据与统计定义。

## 二、好作品：方案、用法、输入输出、边界

### 2.1 交付内容

| 文件/目录 | 内容 |
|---|---|
| `SKILL.md` | 唯一入口契约：YAML `name`/`description`、五阶段工作流、选图硬规则、统计/图注/导出要求、异常矩阵、资源地图、边界 |
| `scripts/pubviz.py` | CLI：`doctor / inspect / profile / recommend / render / auto / qa`，零配置即可从 `/input/case.json`、`task.md` 开始 |
| `scripts/viz_data.py` | 只读加载 CSV/TSV/TXT/XLSX/XLS/JSON/SQLite/Parquet/内联记录；编码/分隔符回退；只读 SQL 守卫；画像（缺失/重复/IQR异常/角色/类型）；装饰性 UCI 词表 |
| `scripts/viz_stats.py` | 样本统计、SD/SE/95%CI、Welch t、Mann–Whitney U、单因素 ANOVA、Kruskal–Wallis、χ²、Pearson/Spearman/Kendall、效应量与假设检查、OLS+95% mean-response CI band |
| `scripts/viz_render.py` | matplotlib Agg 发表级引擎：直方图/KDE/ECDF、箱线+原始点、小提琴、均值±误差柱/计数柱/水平柱、折线误差棒、散点/分组或连续色回归、全矢量相关热图；Okabe–Ito + marker/hatch/linestyle 冗余编码；PNG 300dpi + PDF 嵌入 TrueType + SVG 路径矢量；自动图注/证据表 |
| `scripts/viz_qa.py` | 实际解码 PNG 校验 DPI、PDF 头尾与字体引用、SVG XML/纯矢量/无栅格、caption、柱图零基线、调色板审计 |
| `references/` | `chart_selection.md` 选图矩阵；`stats_and_captions.md` 误差/检验/回归/图注措辞；`export_and_qa.md` 排版导出可访问性；`spec_format.md` 完整字段；`cli_and_examples.md`；`dataset_hints.json` 仅外观标签/单位提示 |
| `examples/` | 合成示意 CSV + `minimal_spec.json` + 明确标注的示意输出说明；不是正式案例答案 |
| `requirements.txt` | 版本下限与可选依赖说明 |
| `README.md` / `README.zh-CN.md` | 面向 GitHub 访客与评委的英文主说明及简体中文版；包含项目定位、功能、使用、目录、竞赛亮点、本地合成验证与合规边界 |
| `GITHUB_URL.txt` | 竞赛要求的公开作品链接，第一行为仓库根地址 |

### 2.2 关键流程

1. `doctor` 检查 numpy/pandas/scipy/matplotlib/Pillow/字体（中文字体回退并记录缺字形警告）。
2. `inspect` 读 `/input/task.md`、`case.json`：发现真实数据、内联记录、`output_contract`、题面提到的输出文件名；无数据/无链接如实标注，不造数据。
3. `auto` 生成诚实标记 `partial` 的基线 + `work/spec.auto.json` + `profile.json/md` + `chart_selection.json/md`，raw snapshot 存 `work/raw_snapshot/`。
4. Agent 读题核对：把 `spec.auto.json` 改为 `work/spec.json`，显式指定变量角色、标题、单位、误差类型、`stats_test`、格式、精确输出名；`render` 对每图独立成功/失败，生成最终 `result.json`、`captions.md`、`figures_manifest.json`、`qa_report.json`、`evidence/*`。
5. 对照清单和目视检查 PNG；未完成项保留 `partial/failed` 并写入不确定性与异常，不静默补充。

### 2.3 一句话调用

```bash
python /skills/weekly-skill/scripts/pubviz.py auto --input /input/case.json --work /app/work --out /app/output
# 核对并编辑 /app/work/spec.json 后：
python /skills/weekly-skill/scripts/pubviz.py render --spec /app/work/spec.json --out /app/output --work /app/work --input /input/case.json --task /input/task.md
python /skills/weekly-skill/scripts/pubviz.py qa --output /app/output
```

### 2.4 输入/输出

- 输入：`/input/case.json`、`/input/task.md`、实际 CSV/TSV/Excel/JSON/SQLite 或内联 records；可选数据字典。SQLite 只读，表/查询写入 provenance。
- 输出：`/app/output/result.json`（`case_id/status/summary/figures[]/output_contract/sources/evidence/uncertainty/anomalies/change_log/reproducibility` 等，保留原合同字段名与状态）、实际 PNG/PDF/SVG、可独立读懂的 `captions.md`、`figures_manifest.json`（每图像素/DPI、导出大小、字体、encodings、error definition、n、统计、warnings）、`qa_report.json`、`evidence/` 画像/描述统计/每组或相关矩阵 CSV；可编辑 `work/spec.json`。

### 2.5 明确边界

- 只做描述性/常规独立组统计与简单 OLS；不做因果识别、实验设计、生存/混合模型/多重插补、论文写作或后期美化；遇到就说明限制并保持 partial。
- 自动意图/角色识别是透明基线，不是万能语义理解；最终 spec 必须由 Agent 按题面核对。
- Okabe–Ito + 冗余通道是设计级色觉/灰度友好，不声称做过人体可用性试验；具体期刊格式以题面/作者指南优先。
- `auto` 不输出预制正式答案；正式三案例由平台运行时提供。

## 三、好效果：本地可核验证据、异常处理与公平性

### 3.1 本地实际运行（合成数据，版本 Python 3.15.2 / numpy 2.5.5 / pandas 3.1.2 / scipy 1.18.1 / matplotlib 3.11.2）

| 本地测试（非官方） | 构造的挑战 | 实际结果 |
|---|---|---|
| Concrete 风格 CSV，241 行含 3 个缺失 Water、1 个重复行、9 个年龄组 | 缺失/重复保留、9 组>7 色时仍可辨、题目要求箱线+均值误差柱+回归+输出 `figure1.png` | 自动生成 **4 图**：`box_strip`（输出名按题面命中 `figure1.*`）、`bar_error`（mean±SD）、`regression`（95%CI band/R²/p/n）、`histogram`；**0 失败，QA pass**；图注写明 n=241、无离群删除、各误差定义 |
| Wine 风格 SQLite，178 行×14 列，含大表 `wine_measurements` 与小表 `metadata` | 多表选择、相关结构+按 cultivar 比较、14 变量热图 | 基线选最大真实数据表 **4 图**：全矢量相关热图（下三角、Pearson r 数值标注、色标固定±1、色条无栅格）、Flavanoids 分组箱线+原始点、直方图、回归；**0 失败，QA pass** |
| Iris 风格 CSV，150 行，任务是 petal length 分组分布 + petal length/width 关系 | 同时出现两个连续变量时正确分配描述目标与双变量 x/y | 自动 **3 图**：Petal length by Species 箱线点图（目标正确为 petal length，不是后文的 petal width）、Petal width~Petal length 回归、Petal length 直方图；**QA pass** |
| 中文列名/标签 + 日期字符串 + 1 缺失，24 行 | CJK 字体、日期真实间隔、趋势+误差定义+组间分布 | 检测 CJK 选已装 `Noto Sans SC`，中文标题/轴标/分组标签无缺字警告；日期转 datetime 按真实月间隔绘制；识别“趋势+均值±标准误”为 `line`+`se`、比较为 `box_strip`、缺失 1 行在 caption/manifest 报告；**3 图 QA pass** |
| 全图型回归测试：单 spec 14 图 | hist(hue overlay)、KDE、ECDF、分组/成对箱线+统计标注、小提琴、均值±SD柱、分组计数柱+χ²、水平排序柱、分组折线±SEM、分类散点、分组回归、连续色回归、Spearman 热图 | **14/14 渲染成功；PNG/PDF/SVG 全通过**，QA `pass_with_warnings` 的唯一 warning 是故意给 3 组均值柱配置 `stats_test:"welch_t"` 时报告“t-test requires exactly two groups”且不画假括号——验证诚实失败处理 |
| 自带最小示例 | 新用户可复制命令 | **1 图，QA pass**，生成 `fig1_response_by_treatment.*`；示意输出在 `examples/EXAMPLE_OUTPUT.md`/`references/cli_and_examples.md` 标明合成 |

额外手工目视检查（read_image 打开真实导出 PNG）修正过：箱线图 ANOVA 文本框遮挡最右组→增加顶部留白；直方图 hue 叠加原先过实/错误叠加低尺度 KDE→降低填充透明度并用线型区分，计数轴只显示 count；分组箱线图 hatch 与图例不一致→按 hue 索引修复；横向柱标注右侧裁切→增加余量；热图/连续色条 SVG 内嵌 raster→改 `pcolormesh` + 矢量 colorbar solids 后 QA `raster_image_elements==0`；日期行图被当等距类别→真实 datetime 位置。

### 3.2 与原始做法/基础 Agent 的增益（机制层面）

平台会按固定三案例、基础 Agent vs 加载 Skill Agent、三重复生成正式对照，本提交不预判其分数。本 Skill 相比“让通用 Agent 自由写一段 matplotlib”的确定性增量是：

- **正确性约束内建**：误差线命名与公式、柱图零基线强制、对数轴正值检查、多组检验按假设启发式并写效应量、回归 CI 为 mean-response 而非预测带、IQR 不作为均值柱误差，均在代码/QA/图注三处一致，减少“图画得漂亮但含义错”。
- **可复核性内建**：每张图自动带 `error_bar_definition`、`encodings`、`n_plotted`、排除数、统计检验原始结果、evidence CSV、manifest、spec sha256、输入 sha256；图注自动生成不是事后补写的空话。
- **可读/可访问/可发表内建**：Okabe–Ito + marker/hatch/linestyle、自动 CJK 字体回退、字号/栏宽默认、PNG DPI 元数据、PDF TrueType 嵌入、SVG 纯矢量（含热图/色条）由 QA 实测，而非只在文档声称。
- **效率与可靠性**：一条 `auto` 在数秒级完成 150–250 行数据画像+多图+QA；单图错误隔离并保留其他结果；缺失数据、无文件、不适用检验、缺字体均显式记录，不静默处理。README/SKILL/参考规则/词表/示例可被其他 Agent 或人直接复用、扩展和重测。

### 3.3 外部评分与 GitHub 附加分

- 官方 Harbor 分数由平台外部 verifier 产生，本地不虚报“超过白板”或任何具体增益百分比。
- GitHub 公开作品链接：<https://github.com/fuseroly/sci-data-viz-skill>。仓库已公开推送并包含完整作品；根目录 `GITHUB_URL.txt` 第一行即该链接，便于评审在未登录窗口查看。英文主 `README.md` 开头提供中文版 `README.zh-CN.md` 链接，两份说明均只陈述仓库事实与明确标注的本地合成验证。

## 四、提交包自检

- 仅文本文件（`.md/.py/.json/.txt/.csv`），无 PDF/PNG/Office/压缩二进制、无符号链接、无预制正式案例输出、无凭证/API token。
- 资源数量/大小满足 ≤50 个文本、单个 ≤500KB、总计 ≤2MB；`scripts/` 可编译，`doctor`、`auto`、`render`、`qa` 已本地实测。
- 正式运行只以平台提供的 `/input/case.json`/`task.md`/材料为事实依据；`auto` 的 `partial` 是诚实草稿，最终成功状态需 Agent 对照题面确认。
