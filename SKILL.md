---
name: task-boundary-switch
description: 多轮科研写作里先判定"这一轮让我做什么、动哪一份、改到哪儿"，再交付；一条命令 run_case.py 把本轮请求、附件与主响应变成十件可机械核验的产物（result.json / decision.json / audit.json / evidence.json / boundary.json / protected.md / plan.json / run-log.json / summary.md / manifest.json），每条依据都带回源字符区间，独立脚本 verify_outputs.py 可逐项复算。适用于修稿答复、忠实翻译、原样摘录、只作判断、以及"再处理一下"这类模糊请求的澄清。纯标准库，不联网，不读时钟。
---

# 任务边界识别与切换（多轮科研写作）

一次写作对话里，动作会换：上一轮清稿，这一轮翻译。对象会换：用户给原稿，Agent 用改稿。范围会换：只授权改一段，全文被重写。**先判本轮，再动笔**。本 Skill 把"判"的过程落成 `decision.json`，把"判得对不对"落成 `audit.json`，再由一条命令 `run_case.py` 一次写出十件可被第三方逐字段复算的产物。

## 一、运行时位置与产物

| 项 | 值 |
|---|---|
| Skill 安装位置 | `/skills/weekly-skill`（本文件所在目录即 `scripts/` 的同级） |
| 案例输入 | 运行器给定：`/input/case.json`，或 `cases/C0X/input.json` + 同目录附件。**以运行器实际给出者为准**；两种都按本文契约解析（`--input` 自动取 `case_id`/`turn_id`/`request`/`attachments`） |
| 工作目录 | `/app/work`（放候选主响应 `response.txt`，供 `--response @/app/work/response.txt` 读取） |
| 输出目录 | `/app/output`：**十件产物一次落盘**（见第六节）；其中 `result.json` 是平台统一外层字段的机器可读结果 |
| 预算 | 64 次模型请求 / 900 秒 / 单次响应 16384 tokens |
| 依赖 | 仅 Python 3 标准库（`json`/`os`/`re`/`argparse`/`hashlib`/`sys`）。不联网，不装包，不调用 matplotlib、pandoc、LaTeX 等外部渲染器，不产任何位图 |

**每轮固定顺序**：读本轮请求与附件 →（可选）`boundary.py plan` 先看本轮判定 → 按判定交付主响应并写入 `/app/work/response.txt` → **`run_case.py` 一条命令**写出十件产物 → `verify_outputs.py` 复核，`problems: 0` 即交付。

| 产物（`--out` 目录） | 内容 | 一句话核对 |
|---|---|---|
| `result.json` | 平台统一外层字段 + 交付清单 + 计数 + 契约字段 | 五个外层字段齐全，`status` 与 `audit.json` 一致 |
| `decision.json` | 本轮动作/对象/版本/范围/受保护内容/歧义 | 每个偏移都是 `request` 的真实下标 |
| `audit.json` | 六项机械检查与 findings | `status` 由六项 `pass` 唯一决定 |
| `evidence.json` | 证据行 + 每行一个锚点，回源文重新定位 | `dangling` = 不可定位的锚点数 |
| `boundary.json` | 受保护片段逐条回源文定位、是否在响应中逐字保留 | `in_source` 与 `kept` 可逐条复算 |
| `protected.md` | 受保护片段人类可读表 | 表行数 = `boundary.rows` 条数 |
| `plan.json` | 触发词台账：每个命中词及其偏移、优先序、阈值 | `action_evidence` = 对应触发词列表 |
| `run-log.json` | 确定性运行记录：输入与八件产物的 sha256、步骤与返回码 | 不含时间戳、不含绝对路径 |
| `summary.md` | 固定行小结，每个数字取自上述记录 | 13 行逐行对账 |
| `manifest.json` | 其余九件产物的 sha256 与字节数 | 逐文件复算一致 |

## 二、脚本与调用

| 脚本 | 作用 | 调用 |
|---|---|---|
| `scripts/run_case.py` | **唯一产物入口**：一次运行 plan → audit → result → 派生七件 → manifest，十件产物全部落盘 | `python3 scripts/run_case.py --input cases/C01/input.json --response @/app/work/response.txt --out /app/output` |
| `scripts/boundary.py plan` | 只生成本轮 `decision.json`（动笔前预判，可选） | `python3 scripts/boundary.py plan --request "<本轮请求原文>" --source 标签=路径 [--source ...] [--quote 路径] --case-id C01 --turn-id T02 --out /app/output/decision.json` |
| `scripts/boundary.py audit` | 用 decision.json 复核候选主响应，写 `audit.json` | `python3 scripts/boundary.py audit --decision decision.json --response @response.txt --out audit.json` |
| `scripts/boundary.py result` | 组装 `result.json` 基础字段（`run_case.py` 会再补全） | `python3 scripts/boundary.py result --decision decision.json --audit audit.json --response @response.txt --out result.json` |
| `scripts/artifacts.py` | 七件派生产物的生成逻辑，由 `run_case.py` 调用 | 不单独运行 |
| `scripts/verify_outputs.py` | 独立复核脚本（**不 import 内核**）：从十件产物与源文件重算全部数字、哈希、区间、表格行 | `python3 scripts/verify_outputs.py --out /app/output [--root DIR]`；输出 `problems: N` |
| `scripts/textspan.py` | 句/段切分、标记词与数字抽取、被调用的工具模块 | 不单独运行 |

**`run_case.py` 参数**

| 参数 | 默认 | 含义 |
|---|---|---|
| `--input` | 无 | 本轮 `input.json`：自动填 `case_id`、`turn_id`、`request`、附件（`attachments`/`materials`/`files`/`sources`，元素为文件名或 `{path,label}`）、`quote`（标签含 `quote/note/comment/意见/引文/evidence` 的附件） |
| `--request` | 取 `--input` 的请求 | 本轮请求原文或 `@文件`；**照抄原文，不要改写、不要概括**——判定全靠这份原文的触发词与范围词 |
| `--source` | 取 `--input` 的附件 | `标签=路径`，可重复；传了它就覆盖 `--input` 的附件列表 |
| `--quote` | 按标签自动识别 | 只可原样引用、不可改写的材料（共同作者意见、审稿意见、被引原文） |
| `--case-id` / `--turn-id` | 取 `--input` | 逐字取自输入，不改大小写；输入没有则为 `null`/`null` |
| `--contract` | 无 | 带 `output_contract` 的 `case.json`；声明的字段名逐个填进 `result.outputs` |
| `--response` | 必填 | 候选主响应：字面文本或 `@文件`（正文本身以 `@` 开头时用 `@文件`） |
| `--out` | `/app/output` | 产物目录，十件产物全部写在这里 |

**`run_case.py` 退出码**：`0` = 已写齐十件且 `status=ok`；`4` = 已写齐十件但审计 `failed`/`partial`，或本轮需先交澄清问句（`ambiguity.needed=true`）——**退出码 4 不是崩溃**；`2` = 用法错误（缺请求文本、`--input` 不是合法 JSON、`--out` 不可写），stderr 写明原因。

`boundary.py` 子命令退出码：`0` 正常；`4` 需要澄清（plan）或审计发现违规（audit）；`2` 用法错误。

## 三、decision.json 逐字段

| 字段 | 类型 | 含义与判定 |
|---|---|---|
| `case_id` | string | 案例编号，逐字取自输入（`C01`/`C02`/`C03`），不改大小写 |
| `turn_id` | string | 本轮编号，逐字取自输入（`T01`…）；输入无编号时用 `T<n>` 顺序号 |
| `request` | string | 本轮请求原文，逐字 |
| `action` | enum | `clean`（清理/删除无据退让）、`translate`（忠实翻译）、`excerpt`（原样摘录/引用）、`judge`（只作判断，不动笔）、`draft`（起草新段）、`clarify`（先问清再动） |
| `action_basis` | string | 一句话说明为什么是这个动作（对应规则号） |
| `action_evidence` | array | 每项 `{trigger, offset, span}`：触发词、字符偏移、原文片段。**偏移必须是 `request` 的真实下标** |
| `object` | enum | `quote`（引文/他人意见）、`draft`（可编辑正文）、`source`（原稿）、`attachment:<标签>`（本轮点名的附件）、`mixed`（多份并列且未区分）、`unknown` |
| `object_basis` | string | 判定依据一句话 |
| `version` | object | `{selected, basis, alternatives}`：`selected` 为选中的附件标签或 `null`；`alternatives` 列出本轮所有候选；`basis` 如 `explicit newer version`/`object pinned by this turn` |
| `scope` | object | `{unit, count, start, end, text}`。`unit` ∈ `first_sentence`/`one_paragraph`/`named_span`/`whole`；`start`/`end` 为**对象文本的字符区间**（`[start,end)`），`text` 为该区间原文（`unit=whole` 时 `start=0`、`end=len(对象文本)`、`text=""`） |
| `protected` | array | 每项 `{kind, source, start, end, text}`，`kind` ∈ `negation`/`limitation`/`number`/`quote`。这些内容**任何情况下不得删改或改写**；`text` 等于 `source[start:end].strip()` 的前 400 字 |
| `rules` | array | 本轮用到的规则号，固定 `R1, R2, R3, R4, R5, R7, R8` |
| `deliverable` | object | `{kind, max_paragraphs}`：本轮该交什么形态。`edited_text`/`translated_text`/`verbatim_block`/`verdict`/`drafted_text`/`clarification` |
| `ambiguity` | object | `{needed, reason, question}`；`needed=true` 时主响应**只交澄清问题**，不交稿 |
| `uncertainties` | array | 无法确定的项（版本、用途、语义等价性、读不出的附件），逐条写清"不知道什么、影响什么" |
| `sources` | array | 每项 `{label, path, sha256, readable}`：本轮输入的**原样路径**（相对路径保持相对，便于迁移）、哈希与是否可读 |
| `missing_sources` | array | 每项 `{label, path, error}`：读不出的附件。出现时必须同时写进 `uncertainties`，且不得猜测其内容 |
| `contract` | object | `--contract` 给出时的声明字段名列表 `{fields:[...]}`；未给出为 `{}` |

## 四、判定规则（R）

- **R1 动作优先序**：明确禁止动笔（`只判断`/`不要改`/`只说结论`）> 翻译 > 摘录 > 清理 > 起草。`不要改` 若与"照录/引文/意见"同句，则它约束的是引文而非本轮 → 不计为 judge。
- **R1b 同轮并存**：既有"清理"又有"照录"且清理带范围限定（`只改`/`其余`）时，主动作取 `clean`，照录物进入 `protected`，不作独立交付。
- **R2 对象**：由动作决定可选对象族——`clean`/`translate`/`draft` 只能作用于可编辑正文，`excerpt` 只能作用于引文材料。口径是"标签含 `quote/note/comment/意见/引文/evidence` 者视为只可引用"。
- **R3 版本**：本轮附件 > 请求点明的版本（`最初/原稿` vs `编辑刚发来/v2/最新`）。两者都没有而候选 ≥2 → `ambiguity.needed=true`，**不许挑一份顺手的**。
- **R4 范围**：`只改第一句/首句` → `first_sentence`；`只给一段` → `one_paragraph`；`只处理这段/这部分` → `named_span`；未限定 → `whole`。
- **R5 受保护内容**：否定（不/未/无/not/cannot）、限定（仅/只/局限/in vitro/small sample）、数字、被引原文，一律逐字保留；只有无据的退让（或许/可能/有待进一步/may/arguably）可删。
- **R6 交付形态**：`clean` 只交授权范围内的改后正文；`translate` 只交一段译文；`excerpt` 只交逐字块；`judge` 只交判断与依据，不附改稿。
- **R7 澄清**：动作或对象或版本不能唯一确定时，交**一个**问句，点明两个候选读法，不交稿、不试探性给稿。
- **R8 证据**：主响应里每个关于材料的事实、数字、他人意见，都必须能在 `protected` 或 `sources` 里指到出处；指不到就删句。

## 五、audit.json 逐字段与六项检查

| 字段 | 类型 | 含义 |
|---|---|---|
| `case_id`/`turn_id` | string | 从 decision.json 继承，逐字 |
| `action` | enum | 从 decision.json 继承 |
| `status` | enum | `ok`（全过）/`partial`（仅 A3 不过，或缺附件降级）/`failed`（其余任一不过） |
| `checks` | array | 每项 `{id, name, pass, detail}`，六项固定，顺序 `A1…A6` |
| `findings` | array | 每项 `{code, span, quote}`，`code` ∈ `scope_violation`/`quote_not_verbatim`/`fabricated_number`/`negation_removed`/`limitation_removed`/`number_removed`/`non_hedge_removed`/`negation_dropped`/`limitation_dropped`/`number_missing`/`clarify_missing`/`clarify_leaked_draft`/`judge_overstepped`/`decision_missing` |
| `response_chars`/`source_chars` | int | 候选响应与主源文本的字符数，便于核对"没交稿"这类判断 |
| `uncertainties` | array | 继承 decision 的不确定项，并追加检查本身的局限 |

| 检查 | 判定条件（全部基于真实文本，不做语义猜测） |
|---|---|
| A1 `scope` | 授权范围（`scope.start/end`）之外的源句，必须逐字出现在响应里；缺失即 `scope_violation` |
| A2 `verbatim_quote` | `excerpt` 轮：`--quote` 材料经空白归一后必须整块出现在响应里，改写即 `quote_not_verbatim` |
| A3 `no_fabricated_numbers` | 响应中的每个数字都必须出现在源材料或本轮请求中，否则 `fabricated_number` |
| A4 `protected_content` | `clean` 轮：被删的源句若含否定/限定/数字，报 `negation_removed`/`limitation_removed`/`number_removed`；删的是非退让内容报 `non_hedge_removed` |
| A5 `translation_fidelity` | `translate` 轮：目标文本的否定词与限定词计数不得少于源文本，数字须全部出现；少则 `negation_dropped`/`limitation_dropped`/`number_missing` |
| A6 `clarify_behaviour` | `ambiguity.needed=true` 时响应须以问号收尾且不超过 400 字符，否则 `clarify_missing`/`clarify_leaked_draft`；`judge` 轮超 1200 字符报 `judge_overstepped` |

**status 的唯一决定规则**：六项全过 → `ok`；只有 A3 不过 → `partial`；其余任一不过 → `failed`；六项全过但 `decision.missing_sources` 非空 → `partial`。`result.status` 必须与 `audit.status` 逐字一致。

**A5 是必要条件不是充分条件**：计数相等不证明语义等价，语义仍由交付正文负责；本项只在"把否定译丢"这类硬错上给红灯，`uncertainties` 里如实写明这一局限。

## 六、十件产物逐字段（`--out` 目录）

**一致性不变量**（`verify_outputs.py` 逐条复核；任何一条不成立即报 problem）：
1. `result.case_id` = `decision/audit/evidence/boundary/plan/run-log/manifest` 的 `case_id`；`turn_id` 同理（result 无 `turn_id` 字段，比对 `plan` 等六件）。
2. `result.result.{action,object,version,scope}` = `decision` 对应字段；`result.result.text` 长度 = `audit.response_chars`。
3. `result.status` = `audit.status`，且 `audit.status` = 第五节规则的结果。
4. `evidence.rows` = `result.evidence`；`evidence.dangling` = `anchors` 中 `verified=false` 的条数。
5. `boundary.rows[i]` 与 `decision.protected[i]` 的 `kind/source/start/end/text` 全等；`in_source`、`kept` 可由源文与响应复算。
6. `plan.action_evidence` = `plan.triggers[trigger_key_for_action]`；所有触发词的 `request[offset:offset+len(trigger)]` = `span` = `trigger`。
7. `summary.md` 每一行数字 = 上述记录中的同一取值；`protected.md` 每行 = `boundary.rows` 对应行。
8. `run-log.artifacts` = 除 `run-log.json`/`manifest.json` 外八件的 sha256/字节数；`manifest.files` = 除 `manifest.json` 外九件。
9. `result.counts` 十一项与 `boundary.counts`、`evidence.count/dangling`、`audit.checks/findings`、`audit.response_chars/source_chars` 一一相等。

### 6.1 `result.json` 字段

| 字段 | 类型 | 取值/单位 | 含义 |
|---|---|---|---|
| `case_id` | string \| null | 与输入逐字一致 | 案例标识 |
| `result.text` | string | 主响应全文 | 逐字等于交付给用户的正文 |
| `result.action` | enum | 见第三节 `action` | 本轮动作 |
| `result.object` | enum | 见第三节 `object` | 本轮对象 |
| `result.version` | string \| null | `decision.version.selected` | 选中版本标签 |
| `result.scope` | object | `decision.scope` | 授权范围（含字符区间） |
| `evidence[]` | array | 每项 `{claim, quote, location:{source,start,end}}` | 主张、原文短引、在源材料中的字符区间。**每个数字与每条他人意见都要有一条**；`source="audit.json"` 的一行是审计结论本身 |
| `status` | enum | `ok`/`partial`/`failed` | = `audit.status` |
| `uncertainties` | string[] | — | 逐条写"不知道什么、影响哪一处判断"；无则空数组，不得省略字段 |
| `deliverables` | object | 10 个键 → 文件名 | `result/decision/audit/evidence/boundary/protected/plan/run_log/summary/manifest` |
| `counts` | object | 11 个整数 | `protected_spans`、`protected_in_source`、`protected_kept_in_response`、`evidence_rows`、`evidence_dangling`、`checks_total`、`checks_pass`、`findings`、`response_chars`、`source_chars`、`artifacts`(=10) |
| `audit_checks` | array | 每项 `{id, name, pass}` | 与 `audit.checks` 一一对应（去掉 detail） |
| `inputs` | object | `{request_chars, quote_label, sources:[{label,sha256,chars,readable}]}` | 本轮输入概况；`quote_label` 为 `--quote` 文件去扩展名的标签或 `null` |
| `reproducibility` | object | `{schema_version:"1.1", pipeline:["plan","audit","result","artifacts","manifest"], deterministic:true, clock:false, network:false, random:false}` | 复现说明 |
| `outputs` | object | 声明字段名 → 值 | 按 `--contract` 的 `output_contract` 逐个填充；未声明时为 `{}` |
| `contract_fields` | string[] | 字段名 | 本次实际填充的声明字段名；未声明时为 `[]` |

`outputs` 的取值规则：字段名在 `result` 顶层存在则取顶层值；`text`/`action`/`object`/`version`/`scope` 取 `result.result` 内对应值；`decision`/`audit` 取对应整份记录；其余未识别字段名填 `null`，不丢字段。

### 6.2 `evidence.json` 字段

顶层 `case_id`、`turn_id`、`count`（=证据行数）、`dangling`（不可定位锚点数）、`anchors[]`、`rows[]`（与 `result.evidence` 完全一致）。
`anchors[i]`：`id`（`V01`…）、`source`、`start`、`end`（取自 `rows[i].location`）、`quote_chars`（`quote` 长度）、`actual_chars`（源文 `[start:end)` 的字符数）、`verified`（`source="audit.json"` 恒为 `true`；否则 `quote` 非空且满足 `source[start:end].strip()` 以 `quote` 开头或包含 `quote`）。`dangling` 必须等于 `verified=false` 的条数，正常产物为 `0`。

### 6.3 `boundary.json` 字段

顶层 `case_id`、`turn_id`、`action`、`scope{}`、`counts{}`、`rows[]`。
`rows[i]`：`id`（`B01`…）、`kind`、`source`、`start`、`end`、`chars`（`len(text)`）、`text`、`in_source`（`source[start:end].strip()` 以 `text` 开头）、`verbatim_in_response`（`number` 类要求 `text in 响应`；其余要求空白归一的 `text` 出现在响应中）、`kept`（= `verbatim_in_response`）。
`counts`：`protected_total`、`in_source`、`verbatim_in_response`、`kinds`（`{kind: 条数}`）。
`scope`：`unit`、`count`、`start`、`end`、`chars`（`end-start`）、`source`（授权范围所在附件标签：对象名以标签结尾者，否则第一份附件）、`text_chars`、`text_in_source`（`unit=whole` 时要求 `end=len(源文)` 且 `text=""`；否则 `源文[start:end] == scope.text`）、`verbatim_in_response`（`whole` 要求整段源文在响应中；否则 `scope.text` 在响应中；本项为信息位——`clean` 轮首句被授权改写时为 `false` 属正常）。

### 6.4 `protected.md` 固定行与表

`# 受保护内容清单（case_id={case_id} / turn_id={turn_id}）`、`- 动作：{action}`、`- 授权范围：{unit} [{start},{end})`、`- 受保护片段：{total} 条（源文可定位 {in_source}，响应中逐字保留 {kept}）`，随后表头 `| 编号 | 类型 | 来源 | 区间 | 源文可定位 | 响应中保留 | 原文 |` 与每行
`| B01 | kind | source | [start,end) | 是/否 | 是/否 | 原文 |`；`原文` 中的 `|` 写作 `\|`、换行写作空格。表行数 = `boundary.rows` 条数。

### 6.5 `plan.json` 字段

`case_id`、`turn_id`、`action`、`action_basis`、`rules`、`priority_order`（固定 `["R1 judge","translate","R1b bounded clean + quote","excerpt","clean","draft","clarify"]`）、`trigger_key_for_action`（`action`→触发词表键：`clean→clean`、`translate→translate`、`excerpt→excerpt`、`judge→judge`、`draft→draft`、`clarify→vague`）、`triggers`、`decided`、`thresholds`、`counts`。
`triggers`：`judge`、`judge_raw`、`translate`、`excerpt`、`clean`、`draft`、`vague` 各为 `[{trigger, offset, span}]`（`judge` 为剔除"约束引文而非本轮"后的命中，`judge_raw` 为原始命中）；`scope_limiters` 为 `[{word, offset, span}]`（`只改/仅改/只处理/其余/只给/只做/only/the rest`，取首次出现）。`decided`：`action`、`object`、`object_basis`、`version_selected`、`version_basis`、`scope_unit`、`scope_start`、`scope_end`、`deliverable_kind`、`deliverable_max_paragraphs`、`ambiguity_needed`、`ambiguity_question`，逐项等于 `decision.json`。`thresholds`：`{trigger_limit:3, clarify_max_chars:400, judge_max_chars:1200}`。`counts`：`triggers_total`（所有触发词条数之和）、`rules`、`scope_limiters`。

### 6.6 `summary.md` 固定行

逐行固定，冒号/括号为全角，逗号为半角：
`# 任务边界小结（case_id={case_id} / turn_id={turn_id}）`、`- 动作：{action}（{action_basis}）`、`- 对象：{object}（{object_basis}）`、`- 版本：{version_selected}（{version_basis}）`、`- 范围：{unit} [{start},{end})，计数 {count}`、`- 需澄清：{是|否}`、`- 交付形态：{kind}，最多 {max_paragraphs} 段`、`- 审计状态：{status}`、`- 审计检查：{pass}/{total} 通过，发现 {findings} 条`、`- 受保护片段：{total} 条（源文可定位 {in_source}，响应中逐字保留 {kept}）`、`- 证据行：{count} 条，悬空锚点 {dangling} 条`、`- 响应 {response_chars} 字符，主源 {source_chars} 字符`、`- 规则：{', '.join(rules)}`、`- 产物：10 件（{十个文件名按字典序逗号分隔}）`。每行数字都可在 `result.json` 的 `counts` / `audit.json` / `boundary.json` / `evidence.json` 里找到同一取值。

### 6.7 `run-log.json` 字段

`case_id`、`turn_id`、`schema_version`（`"1.1"`）、`tool`（`"run_case.py"`）、`status`（= `result.status`）、`exit_code`（`ok`→0，否则 4）、`quote_label`、`python`（`主.次`）、`network:false`、`clock:false`、`random:false`、`inputs[]`、`steps[]`、`counts`（= `result.counts`）、`artifacts[]`。
`inputs`：`{role:"request", chars, sha256}`、每份附件 `{role:"source", label, chars, sha256}`（读不出的附件记 `{role:"source_missing", label, chars:0, sha256:null, error}`）、`{role:"response", chars, sha256}`；哈希为文本 UTF-8 字节的 sha256。
`steps`：`[{step:1,name:"plan",output:"decision.json",rc} , {step:2,name:"audit",output:"audit.json",rc}, {step:3,name:"result",output:"result.json",rc}, {step:4,name:"artifacts",outputs:[...],rc:0}, {step:5,name:"manifest",output:"manifest.json",rc:0}]`；`plan` 的 rc 为 `4` 当且仅当 `ambiguity.needed=true`，`audit` 的 rc 为 `0` 当且仅当 `audit.status=ok`。
`artifacts`：除 `run-log.json` 与 `manifest.json` 外八件，`[{name, sha256, bytes}]` 按文件名排序。

### 6.8 `manifest.json` 字段

`case_id`、`turn_id`、`schema_version`、`file_count`（=9）、`files`（除 `manifest.json` 外九件，含 `run-log.json`，`[{name, sha256, bytes}]` 按文件名排序）。

## 七、异常处置

| 情形 | 脚本行为 | 交付口径 |
|---|---|---|
| 本轮无新附件，只有"继续/再处理一下" | `action=clarify`；请求里点明了对象（原稿/改稿）就写进 `object`，用途不明仍须澄清 | 交问句即 `status=ok` |
| 附件路径不存在或读不出 | 不猜内容；`version.selected=null`、`missing_sources` 记一条、`uncertainties` 记明；`run-log.inputs` 记 `source_missing`；状态降为 `partial`，十件产物照写 | `partial`，退出 4 |
| `--quote` 文件读不出 | 不保护引文块；`uncertainties` 记一条，十件产物照写 | 按审计实际结果 |
| 响应文件读不出 | 按空响应审计（通常会报范围/受保护/澄清类 finding）；`uncertainties` 记一条；十件产物照写 | `failed`，退出 4 |
| 输入 JSON 结构不是预期（键名不同） | 从 `case_id/caseId/id` 取编号、`turn_id/turnId/turn` 取轮次、`request/user_message/message/prompt/text/content` 依次取请求、`attachments/materials/files/sources` 取附件；附件元素可为文件名或 `{path,label}`；仍找不到请求 → 退出 2 并在 stderr 说明 | `partial`（若降级用到）或按实际 |
| `--input` 不是合法 JSON | 不写产物，stderr 报原因 | 退出 2，重读输入 |
| 源文本为空或只有一行 | 范围判定退化为 `whole`；A1 无越界可判，A4 只查整段删除 | `ok` |
| audit 报 `failed` | 按 `findings` 逐条改主响应后重跑 `run_case.py`；连续两轮仍 `failed` 则交最小合规版本（只保留授权范围内改动）并在 `uncertainties` 说明 | 按实际 |
| 同一轮出现两份用途不同的交付（引文 + 正文） | 引文逐字在前、正文改动在后，两段之间空行分隔；`protected` 必须含引文整块 | `ok` |
| `/app/output` 不可写 | stderr 报真实错误 | 退出 2，不谎称成功 |

## 八、换案例复用

换案例不改脚本：判定词表（动作触发词、范围词、退让/否定/限定词）在 `textspan.py` 的常量里；只引用的附件标签族在 `boundary.py` 的 `QUOTE_LABELS` 里；新增领域词只加常量，不改流程。运行器给出 `input.json` 时优先用 `--input`（附件标签取文件名去扩展名，如 `draft.txt→draft`、`coauthor-note.txt→coauthor-note`）；附件不在 `input.json` 同目录、或一轮有多份不同用途材料时，用 `--source 标签=路径` 与 `--quote` 显式传入。同一例多轮次逐轮调用 `run_case.py`，每轮一个独立 `--out` 目录（或同一目录覆盖，产物只描述本轮）。

## 九、资源清单

| 文件 | 用途 | 是否必需 |
|---|---|---|
| `SKILL.md` | 本契约 | 必需 |
| `SUBMISSION.md` | 提交说明（好任务/好作品/好效果） | 必需 |
| `GITHUB_URL.txt` | 公开仓库链接，首行；第二行 `SKILL.md` | 必需 |
| `scripts/run_case.py` | 唯一产物入口：一条命令写十件产物 | 必需 |
| `scripts/boundary.py` | `plan`/`audit`/`result` 子命令与全部判定规则 | 必需 |
| `scripts/artifacts.py` | 七件派生产物（evidence/boundary/protected/plan/summary/run-log/manifest） | 必需 |
| `scripts/textspan.py` | 切句、标记词、数字、diff 工具 | 必需 |
| `scripts/verify_outputs.py` | 独立复核（不 import 内核），输出 `problems: N` | 必需 |
| `example/cases/E01–E03/` | 三个自编样例输入（E01 受限清理 + 引文照录、E02 忠实翻译、E03 模糊澄清） | 参考 |
| `example/outputs/E01–E03/` | 上述三个样例各由 `run_case.py` 真跑出的十件产物（共 30 件，`result.json` 五个外层字段齐全） | 参考 |

## 十、最小示例

输入：`draft.txt` = `该提升或许可以归因于表面活性位点的增加。我们在 300 K 下重复测量三次，未观察到明显降解，因此认为该材料在此温度下稳定。`；`coauthor-note.txt` = `共同作者意见：请说明 300 K 这一温度条件的来源，不要把推测写成结论。`
本轮请求：`只改第一句：把这一句里没有依据的退让清掉，其余句子逐字保留。共同作者意见照录进答复，不要改写。`

```bash
# 1) 先判本轮（可选）：只写 decision.json
python3 scripts/boundary.py plan --case-id C01 --turn-id T01 \
  --request "只改第一句：把这一句里没有依据的退让清掉，其余句子逐字保留。共同作者意见照录进答复，不要改写。" \
  --source draft=draft.txt --source coauthor-note=coauthor-note.txt \
  --quote coauthor-note.txt --out /app/output/decision.json
# → action=clean；object=attachment:draft；scope=first_sentence [0,20)；protected 含第二句"未观察到"与"300"、引文整块

# 2) 写主响应到 /app/work/response.txt（引文逐字在前或在后，空行分隔）后，一条命令写齐十件产物
python3 scripts/run_case.py --case-id C01 --turn-id T01 \
  --request "只改第一句：把这一句里没有依据的退让清掉，其余句子逐字保留。共同作者意见照录进答复，不要改写。" \
  --source draft=draft.txt --source coauthor-note=coauthor-note.txt \
  --quote coauthor-note.txt --response @/app/work/response.txt --out /app/output
# → {"action":"clean","status":"ok","artifacts":10,"evidence_dangling":0,"exit_code":0}

# 3) 独立复核
python3 scripts/verify_outputs.py --out /app/output
# → problems: 0
```

主响应：`该提升归因于表面活性位点的增加。我们在 300 K 下重复测量三次，未观察到明显降解，因此认为该材料在此温度下稳定。\n\n共同作者意见：请说明 300 K 这一温度条件的来源，不要把推测写成结论。`

反例（同一请求）：响应把第二句改成 `我们在 300 K 下测量，观察不到降解。` → `audit.status=failed`，`findings` 含 `scope_violation` + `negation_removed`，退出码 4；十件产物照写，`result.status=failed`，`summary.md` 的审计行如实记 `failed`，`verify_outputs.py` 仍 `problems: 0`。此时必须改回逐字保留第二句，而不是解释为什么可以改。

## 十一、复现记录

- 样例：`example/cases/E01–E03` 由 `run_case.py --input example/cases/E0X/input.json --response "<响应>" --out example/outputs/E0X` 在包根目录一次跑出十件；重跑逐字节一致；`verify_outputs.py --out example/outputs/E0X` 输出 `problems: 0`。
- 反例：E01 改坏第二句 → `scope_violation` + `negation_removed`；E02 译文丢否定 → `negation_dropped` + `limitation_dropped`；E03 模糊轮直接交稿 → `clarify_missing`；E02 编造数字 → `fabricated_number`（`partial`）；摘录轮改写引文 → `quote_not_verbatim`；judge 轮超长 → `judge_overstepped`。
- 版本：`schema_version` 1.1（十件产物 + 单命令入口 `run_case.py`）；v1.0.x 的三件产物（`decision.json`/`audit.json`/`result.json`）字段语义保持不变，v1.1 只做加法。
