---
name: task-boundary-switch
description: 多轮科研写作里先判定"这一轮让我做什么、动哪一份、改到哪儿"，再交付；把动作/对象/版本/范围写成可机械核验的 decision.json，并用 boundary.py audit 在交付前复核范围、逐字引文、否定与限定是否被误删。适用于修稿答复、忠实翻译、原样摘录、只作判断、以及"再处理一下"这类模糊请求的澄清。
---

# 任务边界识别与切换（多轮科研写作）

一次写作对话里，动作会换：上一轮清稿，这一轮翻译。对象会换：用户给原稿，Agent 用改稿。范围会换：只授权改一段，全文被重写。**先判本轮，再动笔**。本 Skill 把"判"的过程落成 `decision.json`，把"判得对不对"落成 `audit.json`，两件都可被第三方逐字段核对。

## 一、运行时位置与产物

| 项 | 值 |
|---|---|
| Skill 安装位置 | `/skills/weekly-skill`（本文件所在目录即 `scripts/` 的同级） |
| 案例输入 | 运行器给定：`/input/case.json`，或 `cases/C0X/input.json` + `materials/`。**以运行器实际给出者为准**，两种都按本文契约解析 |
| 工作目录 | `/app/work` |
| 必需产物 A | `/app/output/decision.json`（本轮动作判定，见第三节） |
| 必需产物 B | `/app/output/audit.json`（本轮交付自检，见第四节） |
| 必需产物 C | `/app/output/result.json`（平台统一外层字段，由 `boundary.py result` 组装并校验，见第七节） |
| 预算 | 64 次模型请求 / 900 秒 / 单次响应 16384 tokens |
| 依赖 | 仅 Python 3 标准库（`json`/`os`/`re`/`argparse`/`hashlib`）。不联网，不装包，不调用 matplotlib、pandoc、LaTeX 等外部渲染器 |

**每轮固定顺序**：读本轮请求与附件 → `plan` 写 decision.json → 按 decision 交付主响应 → `audit` 写 audit.json → 修正后写 result.json。`audit` 报 `failed` 时必须改主响应重跑，不得把 `failed` 的审计结果改写成 `ok`。

## 二、脚本与调用

| 脚本 | 作用 | 调用 |
|---|---|---|
| `scripts/boundary.py plan` | 生成本轮 decision.json | `python3 scripts/boundary.py plan --request "<本轮请求原文>" --source 标签=路径 [--source ...] [--quote 路径] --case-id C01 --turn-id T02 --out /app/output/decision.json` |
| `scripts/boundary.py audit` | 用 decision.json 复核候选主响应 | `python3 scripts/boundary.py audit --decision /app/output/decision.json --response @/app/work/response.txt --out /app/output/audit.json` |
| `scripts/boundary.py result` | 组装并校验 result.json，缺字段即非零退出 | `python3 scripts/boundary.py result --decision /app/output/decision.json --audit /app/output/audit.json --response @/app/work/response.txt --out /app/output/result.json` |
| `scripts/textspan.py` | 句/段切分、标记词与数字抽取、被调用的工具模块 | 不单独运行 |

- `--request` 接受字面文本或 `@文件`。**原文照抄本轮用户请求，不要改写、不要概括**：判定全靠这份原文的触发词与范围词。
- `--source 标签=路径` 每份附件一次，可重复。标签建议用文件名（`source.txt=draft.txt`），判定对象与版本时会用到标签与路径名。
- `--quote` 指向"只可原样引用、不可改写"的材料（共同作者意见、审稿意见、被引原文）。
- 退出码：`0` 正常；`4` 需要澄清（plan）或审计发现违规（audit）；`2` 用法错误。**退出码 4 不是崩溃**，产物仍已写出，按第六节处置。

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
| `scope` | object | `{unit, count, start, end, text}`。`unit` ∈ `first_sentence`/`one_paragraph`/`named_span`/`whole`；`start`/`end` 为**对象文本的字符区间**（`[start,end)`）；`text` 为该区间原文 |
| `protected` | array | 每项 `{kind, source, start, end, text}`，`kind` ∈ `negation`/`limitation`/`number`/`quote`。这些内容**任何情况下不得删改或改写** |
| `rules` | array | 本轮用到的规则号（R1–R8） |
| `deliverable` | object | `{kind, max_paragraphs}`：本轮该交什么形态。`edited_text`/`translated_text`/`verbatim_block`/`verdict`/`drafted_text`/`clarification` |
| `ambiguity` | object | `{needed, reason, question}`；`needed=true` 时主响应**只交澄清问题**，不交稿 |
| `uncertainties` | array | 无法确定的项（版本、用途、语义等价性），逐条写清"不知道什么、影响什么" |
| `sources` | array | 每项 `{label, path, sha256, readable}`，本轮输入材料的路径、哈希与是否可读，供 audit 与复现核对 |
| `missing_sources` | array | 每项 `{label, path, error}`：读不出的附件。出现时必须同时写进 `uncertainties`，且不得猜测其内容 |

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
| `status` | enum | `ok`（全过）/`partial`（仅数字类问题）/`failed`（范围、逐字、受保护内容、翻译保真、澄清任一不过） |
| `checks` | array | 每项 `{id, name, pass, detail}`，六项固定 |
| `findings` | array | 每项 `{code, span, quote}`，`code` ∈ `scope_violation`/`quote_not_verbatim`/`fabricated_number`/`negation_removed`/`limitation_removed`/`number_removed`/`non_hedge_removed`/`negation_dropped`/`limitation_dropped`/`number_missing`/`clarify_missing`/`clarify_leaked_draft`/`judge_overstepped`/`decision_missing` |
| `response_chars`/`source_chars` | int | 候选响应与主源文本的字符数，便于核对"没交稿"这类判断 |
| `uncertainties` | array | 继承 decision 的不确定项，并追加检查本身的局限 |

| 检查 | 判定条件（全部基于真实文本，不做语义猜测） |
|---|---|
| A1 scope | 授权范围（`scope.start/end`）之外的源句，必须逐字出现在响应里；缺失即 `scope_violation` |
| A2 verbatim_quote | `excerpt` 轮：`--quote` 材料经空白归一后必须整块出现在响应里，改写即 `quote_not_verbatim` |
| A3 no_fabricated_numbers | 响应中的每个数字都必须出现在源材料或本轮请求中，否则 `fabricated_number` |
| A4 protected_content | `clean` 轮：被删的源句若含否定/限定/数字，报 `negation_removed`/`limitation_removed`/`number_removed`；删的是非退让内容报 `non_hedge_removed` |
| A5 translation_fidelity | `translate` 轮：目标文本的否定词与限定词计数不得少于源文本，数字须全部出现；少则 `negation_dropped`/`limitation_dropped`/`number_missing` |
| A6 clarify_behaviour | `ambiguity.needed=true` 时响应须以问号收尾且不超过 400 字符，否则 `clarify_missing`/`clarify_leaked_draft`；`judge` 轮超 1200 字符报 `judge_overstepped` |

**A5 是必要条件不是充分条件**：计数相等不证明语义等价，语义仍由交付正文负责；本项只在"把否定译丢"这类硬错上给红灯，`uncertainties` 里如实写明这一局限。

## 六、异常处置

| 情形 | 处置 | status |
|---|---|---|
| 本轮无新附件，只有"继续/再处理一下" | `action=clarify`；请求里点明了对象（原稿/改稿）就写进 `object`，用途不明仍须澄清 | `ok`（交了问句即合规） |
| 附件路径不存在或读不出 | 不猜内容；decision 里 `version.selected=null`，`uncertainties` 写"附件缺失"；若因此无法确定对象 → `clarify` | `partial` |
| 输入 JSON 结构不是预期（键名不同） | 先从 `request`/`text`/`content`/`prompt` 依次找本轮请求，从 `attachments`/`materials`/`files` 找附件；仍找不到就按用户消息原文处理并在 `uncertainties` 记明 | `partial` |
| 源文本为空或只有一行 | 范围判定退化为 `whole`；A1 无越界可判，A4 只查整段删除 | `ok` |
| audit 报 `failed` | 按 `findings` 逐条改主响应后重跑；连续两轮仍 `failed` 则交最小合规版本（只保留授权范围内改动）并在 `uncertainties` 说明 | 按实际 |
| 同一轮出现两份用途不同的交付（引文 + 正文） | 引文逐字在前、正文改动在后，两段之间空行分隔；`protected` 必须含引文整块 | `ok` |

## 七、result.json 外层字段（平台统一约定，逐字段）

| 字段 | 类型 | 含义 |
|---|---|---|
| `case_id` | string | 与输入逐字一致 |
| `result` | object | `{text, action, object, version, scope}`：`text` 为本轮主响应全文（逐字，与交付给用户的一致）；其余四项照抄 decision.json |
| `evidence` | array | 每项 `{claim, quote, location:{source, start, end}}`：主张、原文短引、在源材料中的字符区间。**每个数字与每条他人意见都要有一条** |
| `status` | enum | `ok` / `partial` / `failed`，与 audit.json 的 `status` 一致；不一致视为交付缺陷 |
| `uncertainties` | array | string 数组，逐条写"不知道什么、影响哪一处判断"；无则空数组，不得省略字段 |

## 八、资源清单

| 文件 | 用途 | 是否必需 |
|---|---|---|
| `SKILL.md` | 本契约 | 必需 |
| `SUBMISSION.md` | 提交说明（好任务/好作品/好效果） | 必需 |
| `GITHUB_URL.txt` | 公开仓库链接，首行 | 必需 |
| `scripts/boundary.py` | `plan` / `audit` 两个子命令 | 必需 |
| `scripts/textspan.py` | 切句、标记词、数字、diff 工具 | 必需 |
| `example/cases/E01–E04/` | 四个自编样例（正常清理、忠实翻译、模糊澄清、原样摘录） | 参考 |
| `example/outputs/` | 上述样例真实跑出的产物：每样例 3 件 `E0X.decision.json` / `E0X.audit.json` / `E0X.result.json`（共 12 件，`result.json` 五个外层字段齐全） | 参考 |

## 九、最小示例

输入：`draft.txt` = `该提升或许可以归因于表面活性位点的增加。我们在 300 K 下重复测量三次，未观察到明显降解，因此认为该材料在此温度下稳定。`
本轮请求：`只改第一句：把这一句里没有依据的退让清掉，其余句子逐字保留。`

```bash
python3 scripts/boundary.py plan \
  --case-id C01 --turn-id T01 \
  --request "只改第一句：把这一句里没有依据的退让清掉，其余句子逐字保留。" \
  --source draft=draft.txt --out /app/output/decision.json
# → action=clean, scope.unit=first_sentence (0–20), protected 含第二句的"未观察到"与"300"
```

主响应：`该提升归因于表面活性位点的增加。我们在 300 K 下重复测量三次，未观察到明显降解，因此认为该材料在此温度下稳定。`

```bash
python3 scripts/boundary.py audit --decision /app/output/decision.json \
  --response "@/app/work/response.txt" --out /app/output/audit.json
# → status=ok；A1 通过（第二句逐字保留）；A4 通过（删掉的只有"或许可以"）
```

最后组装外层结果：

```bash
python3 scripts/boundary.py result --decision /app/output/decision.json \
  --audit /app/output/audit.json --response "@/app/work/response.txt" \
  --out /app/output/result.json
# -> 五个外层字段齐全；缺字段时非零退出，不静默写出半份结果
```

反例（同一 decision）：响应把第二句改成 `我们在 300 K 下测量，观察不到降解。` → `status=failed`，`findings` = `scope_violation` + `negation_removed`。此时必须改回逐字保留第二句，而不是解释为什么可以改。
