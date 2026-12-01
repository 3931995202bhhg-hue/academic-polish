---
name: academic-polish
description: "Verifiable academic language editing: returns the complete polished manuscript plus a sentence-level change log (original fragment, revised fragment, type, reason) that a third party can audit. Deterministic scripts enforce what a model cannot see in its own output — glossary-driven term consistency, claim-strength conservation (hedges, quantifiers, causal vs correlational framing), exact preservation of numbers, citations and float references, and a diff that fails on any change the editor did not declare. Trigger on 润色, 语言润色, 学术润色, 论文润色, polish this paper/abstract, 修改英文表达, 术语统一, 改写成期刊风格, 中译英后润色, 回复审稿意见的措辞, or when a case provides /input/case.json with a manuscript and expects a revised text with a change log under /app/output. Do NOT trigger for pure content questions (what does this paper claim, summarise this, is this method sound) — those need an answer, not a rewrite — and do not silently rewrite text the user only asked you to read."
---

# academic-polish

把一份学术稿件改成**可核验的润色稿**：既要改对，也要证明没改坏。

核心主张只有一句：

> 润色里最危险的三件事——**整段重写后限定词消失**、**术语在章节间漂移**、
> **数字/引用被顺手改掉**——不靠提示词保证，靠**可执行的检查**拦住。
> 模型负责判断与写作，脚本负责定位、守恒与判卷。

基座 Agent 直接改稿时，这三类错误它自己看不见：它记得自己"润色了"，但记不住
第 3 节里那个 `may` 是什么时候变成 `demonstrates` 的。本 Skill 把这件事变成
**机器可判**：先冻结不可改动的事实，再让改动逐条登记，最后做字符级对账。

---

## 何时使用

**该触发**：给一段摘要/章节/申请书/审稿回复，要求润色、统一术语、改成期刊语气、
消除直译腔、修语法；或平台给了 `/input/case.json` 且要求输出"润色稿 + 修改说明"。

**不该触发**（重要，避免越权改写）：

| 请求 | 正确反应 |
|---|---|
| "这篇论文讲了什么" / "总结一下" | 直接回答，不要改稿 |
| "这段写得好不好" | 给评价与建议，改稿前先问 |
| "帮我把这段翻译成中文" | 用翻译能力，不要套用润色流程 |
| "这个实验设计合理吗" | 科学判断，与语言无关 |

判断依据：**用户要的是"一份可以交出去的稿子"还是"一个回答"**。只有前者才走本流程。

## 输入与输出

**输入**（平台约定）

| 路径 | 说明 |
|---|---|
| `/input/case.json` | 案例定义。稿件路径字段可任意命名；脚本递归发现 `.pdf/.docx/.md/.txt`；`output_contract` 被原样尊重 |
| `/input/task.md` | 任务说明（可选）。前 6000 字用于判定体裁与改写强度 |
| 稿件 | PDF / DOCX / **LaTeX（.tex）** / Markdown / 纯文本。PDF 无文本层则如实报 partial；没有 python-docx 时用 stdlib 直接解析 `word/document.xml` |
| 术语表（可选） | `--glossary table.tsv`：`canonical<TAB>alts(;)<TAB>domain` |

**输出**（默认写 `/app/output/`）

| 文件 | 内容 | 谁看 |
|---|---|---|
| `REPORT.md` | **单文件自包含报告**：润色全文 + 逐句说明 + 术语表 + 门禁结论 + 需人工确认 + 复现命令 | 评审（先看这个） |
| `result.json` | 结构化结果：`case_id`、`status`、计数、门禁结论、`needs_human`、不确定性、`output_contract` 逐字段填充 | 机器/评审 |
| `polished.md` | 完整润色稿，可直接继续编辑 | 作者 |
| `polished.docx` | 同上 Word 版（有 python-docx 时产出，否则 `result.json` 明写缺失） | 作者 |
| `changes.tsv` | **逐句**台账：`sid, section, changed, edit_types, orig, new, reason, needs_human, edit_ratio` | 复核者 |
| `changes.md` | 同一台账的可读版，按章节分组 | 复核者 |
| `bilingual.md` | 原文—改文逐句对照；**仅当案例明确要求换语言时**产出 | 复核者 |
| `glossary.tsv` | 真正被执行的术语表 | 复核者 |
| `qa_report.json` | 每道门禁的通过情况与违规条目 | 复核者 |
| `preview.html` | 无依赖预览（PNG 需 LibreOffice，缺失时如实说明） | 任何人 |

`changes.tsv` **包含未改动的句子**（`changed=False`, `edit_types=unchanged`）。
"逐句说明"意味着复核者必须能看出某句被看过并判定无需修改，否则沉默与遗漏无法区分。

## 调用流程（6 条命令）

```bash
S=/skills/weekly-skill/scripts/polish.py

python3 $S doctor                                        # 1. 探测运行时（缺什么会明说）
python3 $S prepare --case /input/case.json --work /app/work   # 2. 抽取+分句+审计+术语表
python3 $S pack    --work /app/work                      # 3. 生成改写批次
#    4. 逐批改写：读 work/batches/batch_NNN.json，写 work/edits/batch_NNN.json
#       紧凑格式 {"sid","revised","types":[...],"reason"}，碎片由脚本从真实 diff 推导
python3 $S finalize --work /app/work --out /app/output   # 5. 收尾：补声明 → 判卷 → 出稿
```

**`finalize` 是默认收尾方式**：它先补全台账（只补声明，不动正文），再跑全部门禁让报告
如实反映结论，最后出稿。无论门禁是否全过，产物一定齐全 —— 不存在"检查没跑完、结果没落地"
的状态。要严格逐轮打磨时，可以拆成 `check` → 修 → `adopt` → `render` 手动执行。

第 4 步是**唯一**需要模型的地方，也是唯一需要判断力的地方。其余全部确定性，
同样的输入必然得到同样的结论，任何人可以重跑复现。

**循环规则**：`check` 失败 → 读 `work/repairs.json`（每条违规都带可直接套用的修复对象）
→ 只改被点名的 `sid` → 重跑 `check`。
改不动的项写进 `needs_human` / `uncertain`，状态降为 `partial`。**不要为了让门禁通过
而伪造一条修改记录** —— 那正是本 Skill 要防的事。

**预算兜底**：若 `check` 仍因"声明形状"而非正文质量失败（漏声明、碎片过粗、缺理由），
且请求预算将尽，用 `adopt`：它**不动正文**，只按已验证的 diff 补出声明，把每一行标成
`auto_derived` 并在 `needs_human` 里点名。这样交付是完整的、可复核的，且明确告诉复核者
哪些行不是逐条解释的 —— 比交一个空结果诚实得多。

### 预算与批次

平台每案例给 64 次模型请求、900 秒、单次回复 16384 token。一批大约
「1 次读批次 + 1 次写改写」= 2 次请求：

| 稿件规模 | 批次（默认 6 句/批） | 请求估算 | 建议 |
|---|---|---|---|
| 摘要 ≤ 10 句 | 1–2 | 4–6 | 一次做完 |
| 一节 10–30 句 | 2–6 | 8–16 | 正常 |
| 全文 30–80 句 | 6–14 | 16–30 | 正常，别加别的工具调用 |
| > 80 句 | 14+ | 30–50 | 优先摘要/引言/方法/结果/结论，其余标 `unresolved` |

**不要**把整节塞进一批硬扛 16k 输出上限：截断会在 `coverage` 门禁上暴露，
而且截断的批次等于没做。宁可多几批。参数：`pack --batch-size 8 --batch-chars 12000`。

## 关键方法

**编辑深度**：修错别字不算润色。一个句子若冗长、名词化堆叠、语域不符、逻辑连接错位，
就要真的改到位（`concision` / `register` / `clarity` / `transition`），同时保住数字、引用与
限定强度。`result.json → edit_summary.style_gain` 记录"深度编辑句 / 已改句"的比例——只改语法
的运行会在评审面前暴露为低增益。`minimal_edit` 的上限已放宽到 0.65 / 0.92，足以容纳真正的
重写，而不是"尽量少改"。

### 1. 先冻结，再改写（audit 先行）

`prepare` 在动笔前为每个句子记下"不可改动清单"（`work/audit.json`）：
数字、引用、图表指向、公式占位符、主张强度层级、量词、因果/相关关系、否定、强度副词、
本地术语形。这份清单**同时**用于两件事：作为约束发给模型，作为判据回收结果。
写与判用同一份事实，才谈得上可核验。

### 2. 主张强度守恒（本 Skill 的核心）

`resources/modality_lexicon.tsv` 把英文与中文的断言词映射到 0–4 级：

| 级 | 含义 | 词例 |
|---|---|---|
| 4 | 断言/证明 | demonstrate, prove, establish / 证明, 证实 |
| 3 | 证据报告 | show, find, report, indicate / 表明, 显示, 发现 |
| 2 | 提示/倾向 | suggest, appear, likely / 提示, 暗示, 很可能 |
| 1 | 可能 | may, might, could, possibly / 可能, 或许, 不排除 |

`tier_eff` = 最强断言词与该句任一模糊限制词的**较弱者**：
"we demonstrate that X may cause Y" 的强度是 1，不是 4。
改写前后 `tier_eff` 不同即判违规，除非该处**显式**声明 `modality_change` 并给出理由
—— 此时它不通过，而是进入 `needs_human` 交给人确认。

同一机制覆盖三件相关的坏事：

- **量词**：`some → all`、`most → every`、`仅 → 所有` 都是改结论，不是改文风；
- **因果/相关**：`associated with → causes`、`相关 → 导致` 是最常见的暗中升级，
  `resources/relation_lexicon.tsv` 分开建模 causal / correlational / conditional；
- **否定**：`not all A are B` ≠ `No A is B`，否定词计数变化必须声明。

### 3. 术语表驱动全篇回扫

术语表是**一份**，不是每节一份。`glossary.tsv` 从全文构建（种子表 + 全文候选），
锁定 `locked=1` 的条目在 `check` 中逐句强制：

- 用了变体（`Sparse Attention`、`sparse-attention`）而 canonical 是 `sparse attention` → 违规；
- 缩写：`全称（ABC）` 必须首次出现即定义，之后裸用；重复定义、先裸用后定义、同缩写
  不同全称，都报违规；
- canonical 被替换掉且没有等价替代 → `locked_term_dropped`。

**锁定条件是有意的**：种子表里的大多数变体是风格选择（英式/美式拼写、某刊偏好的连字符），
不是错误。所以种子行**只有在稿件里同时出现 canonical 与某个变体时才锁定**；作者如果
自始至终只用一种写法，该行保持 `locked=0`（可查、不强制），避免工具凭空制造"缺陷"。
从全文自动检出的变体组（两侧确实都出现）一律锁定。

变体归并用「小写 + 连字符/空格归并」的键；**句首大写不算变体**（`Sparse attention`
出现在句首不是漂移），标题式大写与连字符差异算。

### 4. 声明变更 vs 实际变更（对账）

声明有两种写法，**默认用紧凑式**：

```json
{"sid": "s0007", "revised": "完整改后句", "types": ["agreement"], "reason": "主谓一致"}
```

脚本按真实字符级 diff 把 `types`/`reason` 落到具体碎片上。好处是双重的：模型只写判断
（改什么类型、为什么），机械的碎片边界由脚本算，因此不可能因为"声明跨度过大"而失败；
同时**每一处改动必然被覆盖**，因为声明就是 diff 本身。

代价是"沉默改写"的防线从"这一处有没有登记"移到"这句话有没有给出类型与理由"——
`edit_reasons` 会在**无类型或无理由**时失败。要逐碎片精确控制时，仍可用显式式
`{"type","orig","new","reason"}`；此时 `edits.py` 要求**每一个非平凡 hunk 都被某条声明
覆盖**：

- `declared_vs_actual`：改了但没登记 → 违规（沉默改写的入口之一）；
- `phantom_edits`：登记了但原文/新文里找不到 → 违规；
- `edit_granularity`：把整句声明成"一处语法修改" → 违规，必须给碎片级片段；
- 跨度超过整句 80% 的声明会被改判为 `rewrite` 并标 `inferred_type` ——
  把"整句替换"如实记成替换，而不是伪装成语法修正。

### 5. 最小编辑 ≠ 不编辑

`minimal_edit` 守的是**信息量**，不是字数：作者的事实、限定、结构与信息顺序要留住；
冗词、堆叠的名词化、含糊的连接词必须改掉。字符编辑距离 > 0.65 需声明 `rewrite` 并给理由，
> 0.92 才判为"换了另一句话"。一条只把 `the the` 改成 `the` 的"润色"是失败的交付——
它没有让文本更像同行写的。

### 6. 跨语言案例（中→英 / 英→中）

默认是**同语言润色**：改稿换了语言就是硬错误（`language_preserved`）。但题面里确实存在
"中译英后满是直译腔的申请书"这类案例，所以只有在案例**明确**声明目标语言时才切换到翻译模式：

- 触发条件只有两个：`case.json` 的 `target_language` / `targetLang` / `target_lang` /
  `output_language`，或 `task.md` 里的明确指令（`译成英文`、`translate into English`、
  `英文版` 等）。没声明就不切，绝不擅自翻译。
- 切换后 `language_preserved` 变成 `language_target`（要求译文确实落在目标语言），
  `length_band` 放宽到 0.2–6.0 倍（中英字符数本就不同），
  `minimal_edit` 与 `edit_granularity` 标为不适用（译文按定义就是新句子）。
- 术语表按语言过滤：源语言行的 `locked_term_dropped` 在译文上不成立，不会误报；
  术语仍以 `glossary_subset` 形式给到改写批次，保证同一概念全篇译法一致。
- 产出多一份 `bilingual.md`（`原文` / `改文` 逐句对照），这就是跨语言案例的交付物。

这条模式是**负向可测的**：`tests/robustness.py` 会构造一个 `target_language: en` 的中文案例，
若交回中文，`language_target` 必须失败。

## 四问 → 门禁对照

| 题目问的 | 对应门禁 |
|---|---|
| **改得对**（真改掉，不是换个说法掩盖） | `known_errors_fixed`、`no_new_errors`、`coverage` |
| **说得像**（文体、术语统一、像同行写的） | `terms`、`edit_granularity`、`minimal_edit`、风格档案 |
| **没改坏**（原意/强度/数据/引用/图表） | `numbers`、`citations`、`floats`、`math`、`claim_strength`、`quantifiers`、`causal_framing`、`negation`、`language_preserved`、`duplicates` |
| **讲得清**（原文/改文/类型/理由） | `declared_vs_actual`、`phantom_edits`、`edit_reasons`、`changes.tsv` |

## 异常处理（明确写出，不假装成功）

| 情况 | 行为 |
|---|---|
| 无文本层 / 纯扫描 PDF | `prepare` 报 `no_text_layer`，`result.status=partial`，不 OCR 就不猜内容 |
| LaTeX 稿件 | 剥注释、`\section` 作标题、行间公式整块锁定原样保留、`\cite/\ref/\eqref/\label` 计入引用门禁 |
| 无 python-docx | 用 stdlib 解析 `word/document.xml`；再失败才按纯文本读，并在 `result` 标注引擎 |
| 找不到稿件 | 写 `work/BLOCKED.json` 并以退出码 2 结束，不生成空稿 |
| `case.json` 无 `output_contract` | 仍输出固定字段；`output_contract.declared` 为空表 |
| 术语表内部冲突（同形不同义） | 报 `term_variant_*` 并进入 `needs_human`，不擅自选一个 |
| 目标文体不明 | 按 `task.md` 判；判不出用 `generic`，并在 `result.style.evidence` 写 `default` |
| 中英混排 / 编码混乱 | `detect_lang` 按比例判语言；不匹配语言的行按原样保留并标注 |
| 超长输入 | 分批；未处理的句子在 `coverage` 里可见，不静默丢弃 |
| 缺 python-docx / LibreOffice | 仍出 `polished.md` 与 `changes.tsv`，`result` 里写明缺哪个引擎 |
| 材料不足无法判断 | 写入 `uncertainty`，不补造数据、不补造引用 |

## 自查

```bash
python3 $S doctor                              # 依赖与资源能力
python3 $S selftest                            # 离线跑通 prepare→pack→check→render
python3 tests/adversarial.py                   # 13 项注入测试：每道门禁是否真的抓得住
python3 tests/robustness.py                    # PDF 输入、多批次、只答一半、无输入
```

`selftest` 通过只说明**管线可用**；它的输出在文件名与内容里标注为示例，
**不是**案例结果。`adversarial.py` 是本 Skill 的验收测试：逐个注入
"删模糊词 / 改数字 / 删引用 / 相关改因果 / 量词放宽 / 沉默改写 / 整句声明 / 已知错误未修 /
术语变体残留"，断言对应门禁必然失败。注入漏掉任何一个，测试就红。
`robustness.py` 覆盖真实输入的形状：PDF 抽取、6 批次切分、只答一部分时 coverage 必须失败、
全答（含"无需修改"）时通过、无输入时以退出码 2 报告而不是产出空稿。

## 目录结构

```
SKILL.md
scripts/polish.py              CLI：doctor / prepare / pack / check / render / selftest
scripts/pllib/ingest.py        PDF/DOCX/MD/TXT → 带 bbox 的视觉块
scripts/pllib/segment.py       块 → 带锚点段落（跨栏/跨页合并）
scripts/pllib/sentences.py     段落 → 稳定 sid 的句子（缩写、小数、公式不误切）
scripts/pllib/lexicon.py       强度分层、量词、因果、否定、机械错误检测
scripts/pllib/glossary.py      术语表构建、变体归并、缩写规范、回扫
scripts/pllib/audit.py         改写前冻结清单、风格档案、批次打包
scripts/pllib/edits.py         变更税则、字符级对账、最小编辑
scripts/pllib/qa.py            23 道门禁
scripts/pllib/render.py        润色稿、台账、术语表、result.json、预览
resources/                    风格档案、编辑类型税则、强度/量词/因果词表、领域术语种子
tests/adversarial.py          注入式验收测试（13 项，每道门禁一项）
tests/robustness.py           PDF/多批次/半量作答/无输入 的端到端检查
examples/mini_case/           最小示例（示例输出，非正式案例结果）
docs/                         USAGE / METHOD / LIMITS / CHANGELOG
```

## 最小调用示例

> **以下为示例，用于说明接口与输出形状，不是任何正式案例的结果。**

输入 `abstract.md`（节选，含若干刻意保留的缺陷）：

```text
Prior work show that retrieval quality degrade once the context exceeds the length
seen during training (Smith et al, 2020). Our results suggest that Sparse Attention
may reduce the cost of long-context inference.
```

调用：

```bash
python3 $S prepare --case /input/case.json --work /app/work
python3 $S pack    --work /app/work
# 写 /app/work/edits/batch_001.json
python3 $S check   --work /app/work && python3 $S render --work /app/work --out /app/output
```

`changes.tsv` 中对应的两行：

| sid | changed | edit_types | orig | new | reason |
|---|---|---|---|---|---|
| s0004 | True | agreement;citation | `work show that` | `work shows that` | singular subject requires the singular verb |
| s0006 | True | term_unify | `Sparse Attention` | `sparse attention` | title-case variant of the locked term |

而这一条**必须被拦住**——把 `may reduce` 改成 `reduces` 会得到：

```text
[FAIL] claim_strength  1 sentence(s) changed hedging tier without a declared, reasoned change
       s0006: source_tier=1 revised_tier=2 direction=strengthened
```

## 限制

1. **不做 OCR**：扫描件只报 `partial` 并列出页码，不猜内容。
2. **机械错误检测是规则集，不是语法引擎**：覆盖冠词/一致/标点/重复词等可客观判定的项；
   语义层面的搭配错误仍靠模型判断，只是不再无据可查。
3. **纯空格的差异对账不可见**：`_norm` 会折叠空白，因此"把两个空格改成一个"不会出现在
   `changes.tsv` 里（它仍会被 `doctor`/lint 修掉）。文本输入在载入时即已折叠。
4. **变体归并基于字符串键**：跨语言的同义（`机器学习` vs `machine learning`）不被自动归并，
   需要术语表显式给出。
5. **强度分层是词表驱动**：领域特有措辞需要补 `resources/modality_lexicon.tsv`，
   否则该处强度变化不会被判出（但也不会被误判）。
6. **不判断科学正确性**：本 Skill 保证"没改坏"，不保证"原文结论是对的"。

## 维护

- 版本：`1.1.0`（见 `docs/CHANGELOG.md`）
- 扩展词表：向 `resources/*.tsv` 追加行即可，运行时**叠加**在内置表上，不会覆盖。
- 调整强度：`pllib/qa.py` 顶部 `MIN_EDIT_WARN / MIN_EDIT_HARD / LENGTH_LO / LENGTH_HI`
  集中声明并写进报告，便于评审不同意时改一处。
- 新增编辑类型：`pllib/edits.py` 的 `TAXONOMY` 与 `resources/edit_taxonomy.md` 同步加。
