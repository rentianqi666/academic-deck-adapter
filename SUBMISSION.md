# 学术 PPT 模板与格式适配 · 作品说明

**作品**：`academic-deck-adapter`（一个可被 Agent 调用的 Skill：论文 + 模板/旧稿 → 可编辑、模板原生的学术汇报，带页级证据映射与导出核对）
**公开链接**：见同目录 `GITHUB_URL.txt`

---

## 一、好任务：这道题解决什么真实问题

学术汇报的失败很少是"没有 PPT"，而是**做完了却不能进真实科研流程**：

1. **模板是假的**：论文整段贴进默认模板，母版、版式、占位符都没真正继承，换回单位模板就散架；
2. **版式靠压字号**：文本框溢出后把字号压到 8–10 pt 硬塞，投影和打印都读不清；
3. **图表被拉变形**：图片按容器尺寸强行拉伸，横纵比失真，图号与正文引用错位；
4. **只修前十页**：封面和前三页很精致，其余页面还是旧模板，整册不一致；
5. **导出不可信**：PDF 里字体被替换、图片丢失、备注错位，而作者不知道；
6. **证据断了**：讲稿里的数字、图号、结论找不到论文页码/章节，审阅者无法复核。

这值得做，因为**演示文稿也是科研产出**：它会被评审、被组会追问、被学生复用。一个能被别人按记录复跑、逐页核对的"论文 → 汇报"流程，比再做十份漂亮但不可核对的 PPT 更有价值。这道题真正考的不是页数，而是三件事：模板是否真被套用、页内内容与源材料是否对得上、整册版式与导出能否被他人复跑核对。作品就围绕这三件事构建。

## 二、好作品：怎么用，关键流程，输入输出，适用条件

### 一次调用

```bash
python scripts/run_case.py --case /input/case.json --work /app/work --out /app/output
```

无参数依赖、无网络、纯标准库 + `python-pptx`（导出检查可选依赖 LibreOffice 与 poppler）。`case.json` 的字段名不固定也能跑：`ingest.py` 会把 JSON 拍平、按路径解析、再按**文件名 + 文件内容**判定角色（模板 / 旧稿 / 论文 / 图）。

### 关键流程（五段，每段都留证据）

| 阶段 | 做什么 | 产出 |
|-|-|-|
| ingest | 解析案例、选文本引擎（`pdftotext` 与 `pypdf` 按实测质量择优）、抽图、抽标题/作者、抽章节与图表清单 | `case_bundle.json`、`input_summary.json` |
| autoplan | 有旧稿→逐页迁移；无旧稿→按论文骨架生成；两样本标定式地生成讲稿 | `plan.json` |
| plan_lint | **构建前闸门**：每条主张带锚点、引文逐字校验、图号存在性、数字可追溯、迁移内容召回率 | `lint_report.json` |
| deck_build | 只往模板 layout 的占位符里写；字号阶梯 + 反溢出阶梯；图表等比；页脚页码统一；逐页审计 | `deck.pptx`、`layout_audit.json`、`deviations.md` |
| render_check | LibreOffice 转 PDF、逐页比对文本/图片/字体/墨迹边界、出预览图 | `render_report.json`、`previews/*.png` |
| finalize | 组装契约自适应的 `result.json`、证据映射、清单哈希 | `result.json`、`evidence_map.json`、`manifest.json` |

### 三条硬承诺（都可在产物里查）

1. **模板真继承**：每页由 `add_slide(layout)` 生成，正文写进 layout 自带的占位符，`is_placeholder` 保持为真；自由形状只在模板没有对应占位符时出现，且几何来自模板自身版心，逐页计数。
2. **不靠压字号**：字号阶梯 `1.00→0.94→0.88→0.82→0.76→0.70`（相对模板自身字号），正文下限 14 pt、标题 24 pt；到下限后先在版心内长高，再把一页拆成 `(cont.)` 页；截断是最后手段且必然记账。
3. **不编造**：文字来自论文原句或旧稿原文；引文按"去标点去空格"逐字比对，数字（≥2 位）必须在源材料里出现，图号必须在论文图题清单里存在；对不上就记 `unverified`，`--strict` 时直接拦住构建。

### 输出字段（契约自适应）

`result.json` 顶层固定块：`status / deck / quality{inheritance,fit,figures,rendering,evidence} / evidence / contract / artifacts / uncertainty / limitations / changes / errors`。若案例声明了 `output_contract`，其每个字段都会被回显三次：顶层（合法标识符时）、`contract_echo`（含 `mapped`）、`contract.satisfied_fields` / `unmapped_fields`。字段对不上就显式 `null`，绝不省略。

### 适用与不适用

适用：论文（PDF/DOCX/TeX/Markdown）→ 指定模板的学术汇报；旧稿迁到新母版且不许丢内容；需要逐页证据映射与导出核对的教学/评审场景。
不适用：从零做视觉设计、动画/交互、营销文案；源材料不存在却要"讲得好听"的场景。
已知限制写进 `result.limitations` 与 `references/troubleshooting.md`：矢量图以约 200 dpi 裁切、字体替换只检测不修复、表格只做原生表、讲稿是结构化的证据指引而非脱稿演讲词。

## 三、好效果：有没有对比，效果如何

### 1. 旧稿迁移（最能体现"批量返工"）：同一份稿子，迁移前 vs 迁移后

合成旧稿故意做坏了：6 段正文塞进 1.5 in 高的文本框、字号 9 pt；一张 1200×300 的图按 5×4 in 摆放（比例 1.25 vs 3.99）；表格与结语页字号 11 pt。

| 指标 | 旧稿 | 迁移后 |
|-|-|-|
| 页数 | 5 | 5 |
| 文本溢出页 | 1 | **0** |
| 图形比例失真 | 1 张（偏差 0.69） | **0**（最大偏差 0.000） |
| 正文字号 < 14 pt 的页 | 2 | **0**（最小 20 pt） |
| 内容召回（源稿 token） | — | **1.000**（`dropped: []`） |
| 页级锚点 | 0 | 9 |
| 讲稿 | 0 页 | 5 页 |

这张表由 `comparison.md` 自动生成，左右两列由同一套脚本测量（`ingest.audit_source_deck` 与 `deck_build.deck_audit`），**不是组织方白板，也不是自评分数**。

### 2. 论文 → 汇报（真实 15 页论文，非我编造的案例）

用 arXiv 1706.03762v7（*Attention Is All You Need*，15 页）实测：9 页成稿，标题/作者正确识别，图 2 从 PDF 内嵌栅格取用（262 dpi，比例偏差 0.000），22 条页级锚点，引文逐字命中率 1.0，20/20 个数字可追溯到原文，LibreOffice 导出 9/9 页、逐页文本召回最低 0.943、无字体替换、无墨迹越界。

### 3. 回归套件（`scripts/selftest.py`，5 个场景全 PASS）

| 场景 | 页数 | 正文最小字号 | 引文逐字率 | 数字可追溯 | 导出核对 |
|-|-|-|-|-|-|
| build（论文+模板） | 9 | 20 pt | 1.0 | 40/40 | ok，召回 0.963 |
| migrate（旧稿+模板） | 5 | 20 pt | 1.0 | 3/3 | ok，召回 1.000 |
| reflow（单文件自助迁移） | 5 | 20 pt | 1.0 | 3/3 | ok，召回 1.000 |
| no-template（无模板，自动生成） | 9 | 20 pt | 1.0 | 40/40 | ok，召回 0.963 |
| cjk-edge（中文、超长标题、长条目） | 9 | 17 pt | 1.0 | 28/28 | ok，召回 1.000 |

每个场景还断言：每页都用模板 layout、无继承违规、标题几何一致、无拉伸图、每页有讲稿、锚点数 ≥ 页数、契约字段全部回显且无未映射项。

### 4. 效率与可复现

- 一条命令 = 解析 + 规划 + 校验 + 建稿 + 导出 + 核对 + 出报告；重新跑一次同样的输入，`quality` 与 `evidence_map` **逐字节一致**（已实测）。
- 返工量变成数字：`summary.splits / truncations / fallback_shapes`、`comparison.md` 的前后差值、`render_report.pages[].text_recall`。
- `manifest.json` 给每个产物的 sha256，`run_log.jsonl` 逐阶段记时，`deviations.md` 逐页记决策。

### 5. 与基础 Agent 的对照（诚实说明）

本题的正式对照（白板）由平台生成，参赛者不得自造。本作品能做的是**把对照所需的两侧测量都自动化**：同一套脚本既定旧稿缺陷、又定新稿指标，因此任何第三方用同一案例、同一模板、同一导出环境重跑，都能得到可比较的数字，而不是一句"效果更好"。

## 四、交付内容

```
SKILL.md                      Skill 本体（用途/调用/输入输出/异常处理）
scripts/                      10 个脚本：ingest, autoplan, plan_lint, deck_build,
                              render_check, finalize, run_case, selftest, pptx_io, common
references/                   7 篇说明：契约、版式引擎、图表、证据、渲染核对、故障排查、质量清单
examples/                     合成案例 + 示例计划 + 示例输出（文本；二进制不入库）
SUBMISSION.md                 本文件
GITHUB_URL.txt                公开链接
```

提交包只含文本文件（无 pptx/pdf/png、无 `__pycache__`、无凭证），文件数与体积见 `check_package` 输出。
