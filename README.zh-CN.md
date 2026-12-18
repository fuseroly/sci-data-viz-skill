# sci-data-viz

[English](README.md) · **简体中文**

`sci-data-viz` 是一个可复用的科研数据可视化 Agent Skill：把结构化科研数据做成**发表级图件**，并让图上的每个视觉元素都能追溯到源数据与统计定义。它把 Agent 操作契约与确定性 Python 工具链结合起来——读取任务和输入、只读画像、按数据角色与分析目的选图、渲染带标注的图件、导出发表格式，并保存可复核证据。

本项目为 Agentic Science Playground 赛题 [`challenge-9562cc8d` — 科研数据可视化](https://play.bohrium.com/#challenge/challenge-9562cc8d) 开发，也可直接作为本地命令行工具使用。

## 项目定位

科研可视化的失败往往不只是“图不好看”，而是整条推理链失守：静默处理缺失值、图型与数据结构错配、截断零基线、误差线含义不明、配色对色觉障碍或灰度打印不友好、导出件不可用，或者结果无法被他人复跑。

本仓库针对的是这条完整链条。它是**一个能实际运行的 Skill，而不是绘图建议合集，也不是预制答案库**。

项目包含：

- [`SKILL.md`](SKILL.md) 中面向 Agent 的工作流契约；
- [`scripts/`](scripts/) 中可执行的 Python CLI 与渲染引擎；
- [`references/`](references/) 与 [`examples/`](examples/) 中的明确规则、字段规范、最小示例与质量检查；
- 记录“画了什么、怎么画、不确定性是什么”的可复现流水线。

项目不做什么：

- 不替代统计咨询、因果识别、实验设计或目标期刊的文字编辑；
- 不内置官方评测案例，也不声称已获得某个官方竞赛分数。

## 核心功能

### 只读数据加载与画像

- 支持 CSV、TSV/TXT、Excel（`.xlsx`/`.xls`，需可选引擎）、JSON、SQLite、Parquet（需可用的 pandas 引擎）以及少量内联 JSON 记录。
- 自动尝试常见文本编码与分隔符；SQLite 以只读 URI（`mode=ro`）与 `PRAGMA query_only` 打开，SQL 仅允许单条 `SELECT`/`WITH`。
- 逐列记录有效类型与角色、缺失数量、完全重复行、唯一值、数值摘要和 IQR 异常值诊断。
- **不静默清洗：** 不自动插补缺失值、不自动删离群值、不自动去重；每张图因缺失而排除的行数会写入图注、manifest 与 `result.json`。
- 识别中英文日期列名、日期字符串、看似数值的文本、标识符、常量列以及离散分组编码列。

### 发表级图型

已实现的图型包括：

- 直方图（分组叠加共享同一套分箱）、高斯核密度曲线（KDE）、经验累积分布（ECDF）。
- 箱线图（可叠加确定性抖动的原始观测点）、小提琴图（带中位线）。
- 从零基线的计数柱与组均值柱、多系列分组柱（含 hatch 纹理）、误差线与水平排序柱。
- 折线图（同一 x 有重复观测时可带误差线）；数值轴按真实数值位置、日期轴按真实 datetime 间隔绘制。
- 散点图、可选标记面积编码；普通最小二乘（OLS）回归线及拟合均值响应的 95% 置信带。
- 下三角 Pearson 或 Spearman 相关热图：同时标注数值，使用固定 −1 到 +1 的发散色标。

自动规划是透明的基线，不代替阅读题目：`auto` 根据题面关键词和列角色提出草稿 spec，并把结果标为 `partial`，直到 Agent 按任务契约核对。

### 统计与诚实标注

- 描述统计：n、算术均值、样本标准差、SEM、均值的 95% t 置信区间、中位数、四分位数、IQR、最小/最大值。
- 按需组间检验：Welch t 或 Student t、Mann–Whitney U、单因素 ANOVA、Kruskal–Wallis；计数列联表用 Pearson χ² 独立性检验。
- 效应量与假设提示：Hedges' g、rank-biserial 相关、η²、ε²、Cramér's V，以及 χ² 期望频数诊断。
- 相关分析：统计模块支持 Pearson、Spearman、Kendall tau；热图支持 Pearson 与 Spearman。
- 简单线性 OLS：斜率/截距、斜率 95% CI、R²、调整 R²、残差标准差、p 值、n，以及均值响应 95% CI 带。
- 误差线类型明确：SD、SEM、95% CI 或 none。不适用或容易误导的请求（例如对三组做两组 t 检验、在均值柱上画 IQR）会被明确拒绝或记为未运行，不会伪装成有效结果。

### 编码、可读性与图注

- 默认 Okabe–Ito 色盲友好七色调色板，并叠加标记形状、线型、hatch 纹理等冗余通道；图例保持同一套映射。
- 柱形用从零开始的线性长度编码量值；对数轴柱状图以及含零/负值的非法对数变换会显式报错。
- 发表默认规格：300 dpi 且写 DPI 元数据的 PNG、TrueType 嵌入（`pdf.fonttype=42`）的 PDF、文字转矢量路径的 SVG。
- 热图与色条均为全矢量（`pcolormesh`、非栅格化 colorbar solids）；QA 会检查 SVG 是否内嵌栅格图像。
- 自动探测已安装的中文字体；缺字形或缺少 CJK 字体时记录明确警告。
- 图注由实际测量结果生成，包含：图型与对象、视觉编码、误差线/置信带定义、样本量、缺失排除数、实际运行的统计检验/效应量、数据来源及解释边界。

### 可复现证据与质量检查

- 每次渲染写出 `figures_manifest.json`、自包含的 `captions.md`、`qa_report.json`、`result.json`、数据画像、描述统计和每图可机读证据表。
- 溯源信息包括输入 SHA-256、格式/编码、软件版本、固定随机种子、可编辑 spec；自动流程还会保存原始输入快照副本。
- QA 实际解码 PNG 并校验 DPI 元数据、检查 PDF 结构与字体引用、解析 SVG 并确认无栅格图像、检查图注长度以及柱图零基线记录。
- 结构化 `result.json` 记录 `case_id`、状态、主结果、来源、证据路径、不确定性、异常、变更记录和复现信息。

## 环境要求与安装

- Python 3.10 或更高版本。
- 核心依赖：`numpy`、`pandas`、`scipy`、`matplotlib`。
- 可选依赖：`Pillow`（PNG QA 元数据）、`openpyxl`（`.xlsx`）、`xlrd`（旧版 `.xls`）。
- SQLite 支持使用 Python 标准库。

```bash
git clone https://github.com/fuseroly/sci-data-viz-skill.git
cd sci-data-viz-skill
python -m pip install -r requirements.txt
python scripts/pubviz.py doctor
```

本仓库本地验证使用的环境为 Python 3.15.2、numpy 2.5.5、pandas 3.1.2、scipy 1.18.1、matplotlib 3.11.2、Pillow 13.0.0；`requirements.txt` 给出的是版本下限，并未锁定这些精确版本。

## 快速使用

### 1. 运行仓库自带示意示例

[`examples/`](examples/) 中的文件全部是**合成示意数据**，不是官方案例数据。

```bash
python scripts/pubviz.py render \
  --spec examples/minimal_spec.json \
  --out build/example \
  --work build/example-work
```

该命令从 `synthetic_example.csv` 渲染 `fig1_response_by_treatment.png`、`.pdf`、`.svg`，生成图注与证据表，运行 QA，并写出 `build/example/result.json`。示意结果见 [`examples/EXAMPLE_OUTPUT.md`](examples/EXAMPLE_OUTPUT.md)；`build/` 已被 Git 忽略。

### 2. 在 Agent 运行时中使用 Skill

评测方把 Skill 安装在 `/skills/weekly-skill`。标准流程如下：

```bash
python /skills/weekly-skill/scripts/pubviz.py doctor
python /skills/weekly-skill/scripts/pubviz.py inspect --input /input/case.json --out /app/work

# 通用基线：画像、草拟计划、渲染、QA，并诚实标为 partial
python /skills/weekly-skill/scripts/pubviz.py auto \
  --input /input/case.json --work /app/work --out /app/output

# 阅读 task.md、output_contract、work/profile.md、work/chart_selection.md 后，
# 把 work/spec.auto.json 复制为 work/spec.json 并按题面修改，再渲染核验版本：
python /skills/weekly-skill/scripts/pubviz.py render \
  --spec /app/work/spec.json --out /app/output --work /app/work \
  --input /input/case.json --task /input/task.md

python /skills/weekly-skill/scripts/pubviz.py qa --output /app/output
```

题目给出的 `output_contract` 是精确文件名、格式与字段的最终依据。自动基线明确为 `partial`，Agent 必须先核对任务一致性，才能把结果视为最终版。

### 3. 命令概览

| 命令 | 作用 |
|---|---|
| `doctor` | 检查已安装依赖与可用字体（含中文字体候选）。 |
| `inspect` | 只读 `case.json`/`task.md`，发现数据文件、内联记录、输出合同和题面提到的输出名。 |
| `profile` | 对数据集做只读画像与描述统计，可选保存加载快照。 |
| `recommend` | 根据画像和任务文本生成选图记录与草稿 spec。 |
| `render` | 按显式 spec 渲染，写出导出件/图注/manifest/QA/`result.json`。 |
| `auto` | 端到端运行通用基线，结果状态为 `partial`。 |
| `qa` | 对输出目录重新运行结构、导出、图注与零基线检查。 |

完整字段说明见 [`references/spec_format.md`](references/spec_format.md)；CLI 细节与注意事项见 [`references/cli_and_examples.md`](references/cli_and_examples.md)。

## 目录说明

| 路径 | 内容 |
|---|---|
| [`SKILL.md`](SKILL.md) | 面向 Agent 的 Skill 契约：YAML 元数据、五阶段流程、硬性规则、异常矩阵、适用边界、资源地图。 |
| [`SUBMISSION.md`](SUBMISSION.md) | 竞赛作品说明：好任务、好作品、好效果、本地实测与诚实披露。 |
| [`scripts/pubviz.py`](scripts/pubviz.py) | 主 CLI。 |
| [`scripts/viz_data.py`](scripts/viz_data.py) | 只读加载器、SQLite 守卫、数据画像、描述统计辅助与 JSON 工具。 |
| [`scripts/viz_stats.py`](scripts/viz_stats.py) | 统计量、效应量、假设检验、相关矩阵、OLS 与置信带。 |
| [`scripts/viz_render.py`](scripts/viz_render.py) | Matplotlib 渲染引擎、主题、标注、图注与发表级导出。 |
| [`scripts/viz_qa.py`](scripts/viz_qa.py) | 导出件/图注/零基线/调色板检查。 |
| [`references/`](references/) | 选图矩阵、统计与图注、导出与 QA、spec 字段、CLI 文档；装饰性数据列标签词表。 |
| [`examples/`](examples/) | 确定性合成 CSV、最小 spec、明确标注的示意输出。 |
| [`requirements.txt`](requirements.txt) | Python 依赖下限与可选依赖。 |
| [`.gitignore`](.gitignore) | 忽略凭证、证书、虚拟环境、缓存、构建产物、运行时输出及生成类二进制文档。 |
| `README.md`、`README.zh-CN.md` | 英文与简体中文项目说明。 |

## 竞赛亮点

本题要求的是能在真实执行中提升科研可视化的可复用 Skill，而不是纯文字建议。本仓库把题目给出的五个突破方向做进了一条可运行流水线：

1. **图表选择**——按数据角色与分析目的推荐图型，并写明不推荐做法的原因。
2. **编码方式**——有原则地使用位置/长度映射、色盲友好调色板加冗余通道、明确的零基线与对数轴规则。
3. **标注与图注**——图注与实际绘图使用同一批统计结果自动生成，能够独立读懂。
4. **可读性**——可访问的默认样式、最小字号建议、中文处理、矢量与 300 dpi 导出。
5. **发表级导出与可复现性**——经过实际校验的 PNG/PDF/SVG、证据表、manifest 与保存的 spec。

相对一次性通用绘图脚本，它还提供：

- 机器可读的误差线定义与统计标注；
- 不轻信绘图调用，而是实际检查导出文件结构的 QA 层；
- 对缺失数据、不适配检验、不合适图型请求和失败图的诚实处理；
- 快速通用基线（`partial`）与经 Agent 核验最终 spec 的清晰区分。

### 本地验证摘要

以下均为**本地合成夹具**上的实测，不是官方固定案例、官方白板对照或官方竞赛得分。

| 合成夹具 / 测试 | 本地实测结果 |
|---|---|
| Concrete 风格 CSV，241 行，含缺失与 1 条重复行 | 4/4 图渲染成功，QA `pass` |
| Wine 风格 SQLite，178 行 × 14 列，多张表 | 4/4 图渲染成功，QA `pass`；热图与色条通过纯矢量 SVG 检查 |
| Iris 风格 CSV，150 行 | 3/3 图渲染成功，QA `pass` |
| 中文列名、日期字符串、1 个缺失响应 | 3/3 图渲染成功，QA `pass`、无警告；使用 `Noto Sans SC` |
| 覆盖 14 种配置的全图族矩阵 | 14/14 渲染成功；QA `pass_with_warnings` |
| 仓库内置合成示例 | 1/1 渲染成功，QA `pass` |

14 配置矩阵中唯一的警告来自故意设置的不适用请求（对三组指定 `welch_t`）：流水线如实报告未运行该检验，且不绘制显著性括号。本地 QA 证明的是结构与导出正确性，不等于对任何科学结论的适用性认证。

## 合规、隐私与适用边界

- **纯文本仓库：** 所有被跟踪内容均为 UTF-8 文本（Markdown、Python、JSON、CSV、TXT）。图片/PDF/SVG 与运行时证据在运行时生成，并由 Git 忽略。
- **不含凭证或密钥：** 未跟踪任何 API Key、令牌、口令、私钥、证书、个人邮箱、私有主机或本机用户目录路径。`.gitignore` 覆盖常见敏感/凭证文件、证书、密钥、虚拟环境、缓存、构建产物、日志、数据库、生成图件以及 Office/压缩包。
- **示例为合成数据：** `examples/synthetic_example.csv` 是确定性生成的示意数据，不含任何真实个人信息。官方固定案例由评测平台在运行时提供，本仓库不内置。
- **没有预制官方答案：** `references/dataset_hints.json` 仅包含可选的外观性列名/单位提示，用于常见 UCI 风格字段布局；不包含数据集、目标答案或官方结果，也不会改动任何数据值。
- **不虚报成绩：** 仓库只报告本地合成验证；官方评分由平台外部执行。
- **明确局限：** 统计自动化覆盖常见描述统计、独立组检验、相关与简单线性 OLS，不做因果识别、生存分析、混合模型、多重插补或复杂抽样推断。自动意图解析可能出错，必须对照题面核对。自动渲染器每次生成单面板图，复杂多面板排版不在自动路径内。仓库当前尚未包含许可证文件。

完整规则与边界请阅读 [`SKILL.md`](SKILL.md) 及 [`references/`](references/) 下的专题文档。
