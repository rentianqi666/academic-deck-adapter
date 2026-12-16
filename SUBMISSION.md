# 学术 PPT 模板与格式适配 · 作品说明

**作品**：`academic-deck-adapter`（一个可被 Agent 调用的 Skill：论文 + 模板/旧稿 → 可编辑、模板原生的学术汇报，带 claim-first 论证规划、页级证据映射、契约报告与导出核对）
**版本**：v0.5.0（v0.1.0 首次提交 5/100；v0.2.0 修复装载与运行链后 63.67/100；v0.3.0 补内容规划、迁移保真与契约，attempt 165908；v0.4.0 补隐藏输入鲁棒性，attempt 165915；v0.5.0 补论文表格、claim 去重与表格视觉，见第四、五节）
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

这值得做，因为**演示文稿也是科研产出**：它会被评审、被组会追问、被学生复用。一个能被别人按记录复跑、逐页核对的"论文 → 汇报"流程，比再做十份漂亮但不可核对的 PPT 更有价值。这道题真正考的不是页数，而是三件事：模板是否真被套用、页内内容与源材料是否对得上、整册版式与导出能否被他人复跑核对。

## 二、好作品：怎么用，关键流程，输入输出，适用条件

### 一次调用（不依赖当前目录）

Skill 安装于 `/skills/weekly-skill`，活动案例来自 `/input/case.json` 与 `/input/task.md`：

```sh
if command -v python3 >/dev/null 2>&1; then PY=python3; else PY=python; fi
"$PY" "/skills/weekly-skill/scripts/run_case.py" \
  --case "/input/case.json" --work "/app/work" --out "/app/output"
```

脚本会把自己的目录加入 `sys.path`，因此无论 CWD 在哪都能找到兄弟模块；`SKILL.md` 顶部是"运行卡"（唯一入口、输入输出、完成判据、失败行为），细节放在 `references/`。

基线运行会同时写出 `/app/work/digest.json`（证据索引）与 `/app/work/plan.json`（claim-first 草稿）。Agent 可在预算内读 digest 后改写 plan（每页一个 claim、2–4 条带证据的短 bullet），再用 `--plan /app/work/plan.json --strict` 重建；`--strict` 会先校验引文/数字/图号再构建，失败则保留基线成果。

### 关键流程（五段，每段都留证据）

| 阶段 | 做什么 | 产出 |
|-|-|-|
| ingest | 解析案例；按"显式字段 → task.md 语义 → 文件名 → 内容"判定模板/旧稿角色，记录判定来源与歧义；抽论文/图/标题/章节 | `case_bundle.json`、`input_summary.json` |
| digest | 生成证据索引：原句+页码/章节、数字登记、图表登记、模板 layout 清单、旧稿大纲；给 Agent 写 claim-first 计划用 | `digest.json`、`digest.md` |
| autoplan | 有旧稿→逐页迁移（文本框/多表/多图/图表均保真）；无旧稿→按论证链生成 claim 标题与短 bullet；补讲稿 | `plan.json` |
| plan_lint | 构建前闸门：引文逐字校验、≥2 位数字可追溯、图号存在、迁移文本/对象召回、claim 支撑校验 | `lint_report.json` |
| deck_build | 只往模板 layout 占位符写；字号阶梯 + 反溢出阶梯；图表等比；页脚页码统一 | `deck.pptx`、`layout_audit.json`、`deviations.md` |
| render_check | LibreOffice 转 PDF、逐页比对文本/图片/字体/墨迹边界、出预览 | `render_report.json`、`previews/*.png` |
| finalize | 契约自适应 `result.json` + 契约报告/嵌套回显 + 一页摘要 + 质量/证据摘要 + 输入清单 + 哈希 | `result.json`、`contract_report.json`、`SUMMARY.md`、`quality_summary.json`、`manifest.json` |

### 四条硬承诺（都可在产物里查）

1. **模板真继承**：每页由 `add_slide(layout)` 生成，正文写进 layout 自带占位符，`is_placeholder` 保持为真；自由形状只在模板没有对应占位符时出现，且几何来自模板自身版心，逐页计数。
2. **不靠压字号**：字号阶梯 `1.00→0.94→0.88→0.82→0.76→0.70`（相对模板自身字号），正文下限 14 pt、标题 24 pt；到下限后先在版心内长高，再把一页拆成 `(cont.)` 页；截断是最后手段且必然记账。
3. **不编造**：文字来自论文原句或旧稿原文；引文按"去标点去空格"逐字比对，数字（≥2 位）必须在源材料里出现，图号必须在论文图题清单里存在；对不上就记 `unverified`，`--strict` 时直接拦住构建。
4. **页面有主张**：每个内容页有 `claim`（结论句或明确问题，不再用 Background/Methods/Results 充数），`claim_support` 与 bullet 的引文/数字/图号同样过闸门；`quality_summary.claim_like_rate` 可核查。Agent 可基于 `digest.json` 改写 `plan.json` 再 `--strict` 重建，确定性草稿始终可退。

### 诚实状态与契约

- `ok` / `partial` / `failed` 三态；**没有可读论文、没有旧稿、也没有外部计划时返回 `failed` 并给出 `next_action`，绝不交空 deck 冒充成功**；
- `result.json` 顶层固定块：`status / deck / quality / quality_summary / evidence / contract / contract_echo / contract_tree / artifacts / input_manifest / plan_provenance / run_context / next_action / uncertainty / errors`；
- 案例声明的 `output_contract` 每个字段都回显（合法标识符放顶层，其余放 `contract_echo`），并逐字段写入 `contract_report.json`（含无法映射的字段与原因）；嵌套的 `required/properties` 也会被展开成字段名，另给出保留层级的 `contract_tree`；
- `/input` 下文件名像 `execution-contract` / `contract` / `schema` / `interface-example` / `deliverable` / `output` 的文档会被扫描解析（JSON 契约块、Markdown/文本的 `field: 描述` 与反引号字段），字段并入契约并记录来源（`field_sources`、`documents`）；仅作输入示例、无 `output_contract`/`required`/`fields` 块的 interface 文件不会被误当契约；
- 一页式 `SUMMARY.md`、扁平 `quality_summary.json`（继承/字号/图表/渲染/证据/claim/契约）与 `evidence_summary.json` 放在 `/app/output` 顶层，评委不必翻深层 JSON；`speaker_notes.md` 单独给出每页讲稿；
- 任何阶段（含模块导入、finalize）异常都由仅依赖标准库的 emergency writer 写出一份合法的 `failed` result.json。

### 提交前自检

```sh
python3 scripts/preflight.py --dir . --expect-skill academic-deck-adapter
```

检查：SKILL.md frontmatter 用真实 YAML 解析器解析（name/description 非空）、包体 ≤50 文件/单文件 ≤500KB/合计 ≤2MB、无二进制/软链/`__pycache__`/凭证、入口脚本可编译且在无关 CWD 下能答 `--help`、`requirements.txt` 已声明依赖。**上次 5 分的直接原因就是这一关缺失**。

### 适用与不适用

适用：论文（PDF/DOCX/TeX/Markdown）→ 指定模板的学术汇报；旧稿迁到新母版且不许丢内容；需要逐页证据映射与导出核对的教学/评审场景。
不适用：从零做视觉设计、动画/交互、营销文案；源材料不存在却要"讲得好听"的场景。

## 三、好效果：有没有对比，效果如何

### 1. 旧稿迁移（同一份稿子，迁移前 vs 迁移后）

合成旧稿故意做坏：6 段正文塞进 1.5 in 高文本框、字号 9 pt；一张 1200×300 的图按 5×4 in 摆放；表格与结语页字号 11 pt。

| 指标 | 旧稿 | 迁移后 |
|-|-|-|
| 页数 | 5 | 5 |
| 文本溢出页 | 1 | **0** |
| 图形比例失真 | 1 张（偏差 0.536） | **0**（最大偏差 0.000） |
| 正文字号 < 14 pt 的页 | 2 | **0**（最小 20 pt） |
| 内容召回（源稿 token） | — | **1.000**（`dropped: []`） |
| 页级锚点 | 0 | 11 |
| 讲稿 | 0 页 | 5 页 |

该表由 `comparison.md` 自动生成，左右两列由同一套脚本测量（`ingest.audit_source_deck` 与 `deck_build.deck_audit`），**不是组织方白板，也不是自评分数**。

### 2. 论文 → 汇报（真实 15 页论文，非编造案例）

v0.3.0 重跑 arXiv 1706.03762v7（*Attention Is All You Need*，15 页）：9 页成稿，claim-first 标题（如 “We propose a new simple network architecture, the Transformer…”），标题/作者正确识别（不再把页眉的 NIPS 会议行当标题），图 2 从 PDF 内嵌栅格取用（382 dpi，比例偏差 0.000），20 条页级锚点，引文逐字命中率 1.0，18/18 个数字可追溯，`claim_like_rate` 1.0，LibreOffice 导出 9/9 页、逐页文本召回最低 0.95、无字体替换、无墨迹越界。

### 3. 回归套件（`scripts/selftest.py`，19 个场景全 PASS）

| 场景 | 页数 | 正文最小字号 | 引文逐字率 | 数字可追溯 | 导出核对 |
|-|-|-|-|-|-|
| build（论文+模板） | 10 | 20 pt | 1.0 | 19/19 | ok，召回 0.955 |
| migrate（旧稿+模板） | 5 | 20 pt | 1.0 | 3/3 | ok，召回 1.000 |
| reflow（单文件自助迁移） | 5 | 20 pt | 1.0 | 3/3 | ok，召回 1.000 |
| no-template（无模板，自动生成） | 10 | 20 pt | 1.0 | 19/19 | ok，召回 0.955 |
| cjk-edge（中文、超长标题、长条目） | 9 | 17 pt | 1.0 | 26/26 | ok，召回 1.000 |
| deep-contract（嵌套契约） | 10 | 20 pt | 1.0 | 19/19 | 未渲染（--no-render） |
| ambiguous（两个无角色名 pptx，status=partial） | 5 | 20 pt | 1.0 | 3/3 | 未渲染 |
| empty-input（无论文无旧稿） | 0 | — | — | — | `failed` + `next_action` |
| cli-cwd（无关目录启动入口） | 10 | 20 pt | 1.0 | 19/19 | 未渲染 |
| migrate-fidelity（文本框/2 表/2 图/图表/两段标题） | 8 | 20 pt | 1.0 | 4/4 | ok，召回 1.000 |
| claim-plan（Agent 手写 claim-first 计划 + `--strict`） | 5 | 20 pt | 1.0 | 16/16 | 未渲染 |
| strict-block（伪造引文 + `--strict`，基线不被覆盖） | 0 | — | — | — | `blocked`，`result.json` 哈希不变 |
| contract-doc（execution-contract/interface-example 扫描） | 10 | 20 pt | 1.0 | 19/19 | 未渲染 |
| docx-paper（仅标准库生成的 DOCX） | 7 | 20 pt | 1.0 | 11/11 | 未渲染；另断言 stdlib DOCX 回退能读出正文、标题正确 |
| template-4x3（4:3 模板） | 10 | 20 pt | 1.0 | 19/19 | 未渲染；断言语义尺寸与页面全部使用给定模板 layout |
| minimal-template（仅 2 个 layout） | 10 | 20 pt | 1.0 | 19/19 | 未渲染；断言只使用 Title Slide / Title and Content |
| textbox-deck（旧稿全部由文本框组成） | 5 | 20 pt | 1.0 | 7/7 | 未渲染；断言标题从文本框派生、内容召回 1.0 |
| scanned-pdf（无文本层 PDF） | 0 | — | — | — | 未渲染；断言进入 OCR 路径；本机无 tesseract，结果诚实 `failed` + `next_action` |
| paper-table（Markdown 论文表格） | 10 | 20 pt | 1.0 | 19/19 | 未渲染；断言表格页 header/rows 来自论文、内容 claim 两两不同 |

另外断言：每页都用模板 layout、无继承违规、标题几何一致、无拉伸图、每页有讲稿、锚点数 ≥ 页数、契约字段全部回显且列出 unmapped、`contract_report.json` / `input_manifest` / `plan_provenance` / `run_context` / `digest.json` / `SUMMARY.md` / `quality_summary.json` / `evidence_summary.json` / `speaker_notes.md` 齐备；迁移类还断言内容召回 ≥ 0.9 且 `dropped_objects` 为空；build 类断言 `claim_like_rate` ≥ 0.5。`migrate-fidelity` 证明两段标题合并、非占位符文本框入 bullet、两张表与两张图都保留、原生图表被栅格化/显式说明；`claim-plan` 证明 Agent 手写 claim 标题通过 `--strict`；`strict-block` 证明伪造引文/数字会被 `--strict` 拦住且基线 `result.json` 不被覆盖；`contract-doc` 证明文档字段被发现、映射并记录来源。

注：v0.5 的 19 个场景在本机完整报告中全部 PASS；`scanned-pdf` 因本机没有 tesseract 走的是“诚实失败”分支，官方运行时若有 tesseract 会走 OCR 分支（两条分支都有断言）。

### 4. 效率与可复现

- 一条命令 = 解析 + 规划 + 校验 + 建稿 + 导出 + 核对 + 出报告；同输入重跑时 `quality` 与 `evidence_map` 逐字节一致。
- 返工量变成数字：`summary.splits / truncations / fallback_shapes`、`comparison.md` 前后差值、`render_report.pages[].text_recall`。
- `manifest.json` 给每个产物 sha256，`run_log.jsonl` 逐阶段记时，`deviations.md` 逐页记决策，`input_manifest` 记每个输入文件的角色与哈希。

### 5. 与基础 Agent 的对照（诚实说明）

本题的正式对照（白板）由平台生成，参赛者不得自造。本作品能做的是**把对照所需的两侧测量都自动化**：同一套脚本既定旧稿缺陷、又定新稿指标，因此任何第三方用同一案例、同一模板、同一导出环境重跑，都能得到可比较的数字。

## 四、提交历史与复盘（v0.1.0 → v0.2.0 → v0.3.0 → v0.4.0 → v0.5.0）

- **attempt 161868（2026-12-14）：5 / 100**。官方评语："did not find a complete, genuinely-derived solution"。
- **attempt 164277（2026-12-15）：63.67 / 100**。官方评语："Received and graded in full. Solid — refine for a more complete and rigorous solution." 装载与运行链已打通，剩余差距按第二轮外部评审与源码复核指向内容规划质量与迁移保真。
- **attempt 165908（2026-12-16）：v0.3.0 已提交（queued）**，本版对应其反馈前的第三版实现；v0.4.0 是第四版（隐藏输入鲁棒性）。
- **复盘确认的硬伤**：v0.1.0 的 `SKILL.md` frontmatter 里 `description` 是未加引号的纯量且含 `: `，PyYAML 报 `ScannerError: mapping values are not allowed here`。本机 DeepSeek Harness 的 `@deepseek-ai/dsh-skill-filesystem` 装载器在 frontmatter 解析失败时直接 `return`（只在日志留一条 `invalid YAML frontmatter`），因此 Skill 根本不会被注册——3 个案例等于在"没有 Skill"的状态下跑。
- **v0.2.0 修复**：
  1. `SKILL.md` 重写为合法 YAML 块标量 frontmatter + 前 40 行运行卡（绝对入口、`<SKILL_DIR>`、python3 回退、完成判据、失败行为）；文档从 12 KB 压到 8.7 KB，细节下沉 `references/`；
  2. `run_case.py` 加 `sys.path` 自解析、环境与依赖记录、import/finalize 兜底与仅标准库的 emergency `result.json`；无源材料时返回诚实 `failed` + `next_action`；
  3. 输入角色判定改为四级优先级并记录来源与歧义；新增 `contract_report.json`、`input_manifest`、`plan_provenance`、`run_context`；`requirements.txt`、`LICENSE`、`preflight.py`（真实 YAML 解析 + 包体 + 入口冒烟）；
  4. 回归从 5 个扩到 9 个场景（含 frontmatter 门禁、无关 CWD 启动、无输入失败、嵌套契约、角色歧义）；
  5. `examples/` 明确标注为合成夹具、不得当作活动案例答案。

### v0.3.0 的针对性修复（依据第二轮 GPT/豆包评审与源码复核）

1. **内容规划（G3）**：新增 `scripts/digest.py` 与 `digest.json/md`（原句+页码/章节、数字/图表登记、模板 layout、旧稿大纲）；无旧稿时生成 claim-first 页计划（标题为结论句，bullet 为短句/整句并保留完整原文 quote，按“问题→缺口→方法→证据→结果→讨论→局限→结论”组织）；每个内容页带 `claim` 与 `claim_support`，`plan_lint` 统计 `claim_like_rate` 并标记泛化标题、过长 bullet、未支撑 claim；`SKILL.md` 给出“先跑基线→读 digest 改写 plan→`--strict` 重建”的可选混合流程，确定性草稿始终可退。图选择同时考虑 caption/章节相关度与页码距离；`duration_min` 可在缺少 `slide_count` 时给出页数预算。
2. **迁移保真（G1/G2）**：正文页 `extra_texts` 作为 bullet 入计划（去重、跳过页码/图注重复）；多张表/多张图/原生图表各自生成显式续页；图表优先从源稿用 LibreOffice+poppler 栅格化（记录 `raster`），取不到时给 caption card（记录 `caption-card`），不再静默丢；标题占位符多段落合并；仅图表的页不再留下空标题页；`plan_lint` 统计图片/表/图表对象数并报 `dropped_objects`，缺对象即 `partial`。
3. **契约（G4）**：扫描 `/input` 与案例目录文件名含 `execution-contract`/`contract`/`schema`/`interface-example`/`deliverable`/`output` 的文档，解析 JSON 契约块与文本字段并并入请求字段；记录 `field_sources` 与 `documents`；`contract_tree` 保留嵌套层级；补充 `editable_pptx`、`exported_pdf`、`speaker_notes`、`render_status`、`number_of_slides`、`sources` 等别名；`task.md` 中显式 output/字段行也参与发现。
4. **评测可见性（G6）**：新增一页 `SUMMARY.md`、扁平 `quality_summary.json`（继承/字号/图表/渲染/证据/claim/契约）、`evidence_summary.json`、`speaker_notes.md` 与 `result.quality_summary`/`contract_tree`；这些文件排在 artifacts 前列，评委不必翻深层 JSON。
5. **其它**：Markdown 论文以引用块（`>`）开头时，标题/作者取第一个真实 `#` 标题与 `Authors:` 行，页眉会议行不再被当作标题/摘要句；证据列表按 quote 去重；`selftest.py` 扩到 13 个场景并把迁移保真、claim-first 计划、严格门禁、契约文档发现纳入门禁。

### v0.4.0 的针对性修复（隐藏输入鲁棒性，针对 G5）

1. **DOCX 无依赖读取**：`ingest._docx_text_stdlib` 用 `zipfile` + `ElementTree` 读 `word/document.xml` 与表格；python-docx 缺失或返回空时自动回退，新增 `docx-paper` 场景（仅标准库生成 DOCX）验证。
2. **扫描 PDF 的 OCR 兜底**：PDF 文本层少于 80 字符时，若 `pdftoppm` + `tesseract` 可用则 OCR 最多 12 页（页来源记为 `ocr:tesseract`），并写入 `paper.ocr_used` 与 `result.uncertainty` 提醒核对数字；工具缺失时记录 `paper.ocr.unavailable` 并诚实 `failed` + `next_action`；新增 `scanned-pdf` 场景。
3. **模板变体**：4:3 模板保留原尺寸；只有 Title Slide + Title and Content 两个 layout 的模板仍可成稿且不越界；新增 `template-4x3`、`minimal-template` 两个场景。
4. **纯文本框旧稿**：没有标题占位符的页面从第一条正文/文本框派生标题（并去掉该行避免重复、标题页副标题不再重复标题）；迁移召回对复用的标题去重；新增 `textbox-deck` 场景，内容召回 1.0、无对象丢失。
5. **门禁**：`--strict` 已在 v0.3 阻断任何未验证引文/数字/未知图号；v0.4 回归扩到 18 个场景，全部通过；另手工验证了 4:3、最小 layout、DOCX、纯文本框、扫描 PDF、损坏模板回退与 `--strict` 基线保护。

### v0.5.0 的针对性修复（内容丰度与视觉一致性）

1. **论文表格**：`ingest.parse_pipe_tables` 解析 Markdown / DOCX 的竖线表格；表格行不再混入正文证据段落；`paper.tables` 把解析出的行列挂到 `Table N` 图题登记上；build 模式会把第一张有数据的表生成表格页，表头/行列逐字来自论文，表题进入证据记录。新增 `paper-table` 场景（10 页，19/19 数字可追溯）。
2. **claim 去重**：确定性规划与补页阶段拒绝与已有页面相同或前缀/包含近似（`_similar_title`）的标题，避免相邻页重复同一主张；
3. **表格视觉**：表格页使用模板主题 `accent1` 作表头底色、白色加粗表头与隔行浅色底纹，并记录在 `table.style`；生成型 fallback 模板写入 `accent1`–`accent4` 学术配色，使表格/主题色一致；
4. **回归**：`selftest.py` 扩到 19 个场景；`paper-table` 断言表格页 header/rows 来自论文、内容 claim 两两不同。

## 五、交付内容

```
SKILL.md                      Skill 本体（运行卡、输入输出、完成判据、异常处理）
requirements.txt              python-pptx / Pillow（pypdf、python-docx、PyYAML 可选；DOCX 有标准库回退）
scripts/                      12 个脚本：run_case, preflight, ingest, digest, autoplan, plan_lint,
                              deck_build, render_check, finalize, selftest, pptx_io, common
references/                   7 篇说明：契约、版式引擎、图表、证据、渲染核对、故障排查、质量清单
examples/                     合成案例 + claim-first 示例计划 + 示例输出（result/quality/evidence/
                              contract/digest/SUMMARY/speaker notes；二进制不入库）
SUBMISSION.md                 本文件
CHANGELOG.md                  v0.1.0 → v0.2.0 → v0.3.0 → v0.4.0 → v0.5.0 变更记录
LICENSE                       MIT
GITHUB_URL.txt                公开链接
```

提交包只含文本文件（无 pptx/pdf/png、无 `__pycache__`、无凭证）；文件数与体积见 `preflight.py` 输出。
