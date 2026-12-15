# SUBMISSION

## 好任务

**面向的任务**：多轮科研写作协作中的"任务切换"时刻。同一场对话里，用户上一轮要求清理正文里无据的退让，这一轮改成"把原稿忠实译成英文"；上一轮给的是一段正文，这一轮给的是一份只许原样照录的共同作者意见；上一轮授权改全文，这一轮说"只改首句"。此时继续沿用上一轮的规则，就会出现：译文里的否定被清掉、引文被顺手"润色"、正文被整篇重写、一句"再处理一下"就凭猜测交稿。

**典型输入**：本轮用户请求原文（逐字）、本轮附件（原稿/改稿/引文材料，可能多版本并存）、上一轮与同例历史。**典型产出**：本轮的主响应正文（改后正文 / 一段译文 / 逐字引文块 / 判断结论 / 一个澄清问句），外加一条命令落盘的十件可机读记录：`result.json`、`decision.json`、`audit.json`、`evidence.json`、`boundary.json`、`protected.md`、`plan.json`、`run-log.json`、`summary.md`、`manifest.json`。

**明确不处理**：不做科学内容的新分析、不新增数据或结论、不判断科学观点对错、不在材料之外补事实；不处理"作者要求改写语气但未给材料"这类无源任务。

**为什么值得做**：这一环错了，后面所有写作能力都白费——忠实翻译轮被当清稿轮，交付的就是一篇删掉了否定与限定的译文。而且它可被机械核验：范围越界、引文被改写、否定被删、数字凭空出现，都能从文本里直接算出来，不依赖主观口味。

## 好作品

**分工**：`SKILL.md` 是契约本体——运行时路径、每轮固定顺序、`decision.json` / `audit.json` / `result.json` 与七件派生产物的逐字段含义、R1–R8 判定规则、六项检查、一致性不变量、异常处置表、资源清单、最小示例。`scripts/run_case.py` 是**唯一产物入口**：一条命令依次跑 plan → audit → result → 派生七件 → manifest，把十件产物一次写进 `--out`（`--input` 可直接吃 `cases/C0X/input.json`，自动取 `case_id`/`turn_id`/`request`/附件/引文）。`scripts/boundary.py` 是规则内核，仍保留 `plan`/`audit`/`result` 三个子命令供动笔前预判；`scripts/artifacts.py` 负责七件派生产物；`scripts/textspan.py` 提供切句、标记词（退让/否定/限定）、数字抽取与字符 diff；`scripts/verify_outputs.py` 是**不 import 内核**的独立复核脚本，从十件产物与源文件重算全部数字、哈希、区间与表格行，输出 `problems: N`。全部纯标准库、无随机、无时间戳、无网络、无位图。

**主要步骤与判断规则**：
1. **动作优先序**（R1）：明确"只判断/不要改"压过所有编辑动词；"不要改"若与"照录/引文/意见"同句，则它约束的是引文而非本轮，不算 judge。
2. **同轮并存**（R1b）：既要求清理、又要求照录且清理带"只改/其余"限定时，主动作是受限清理，照录物进 `protected`，避免把引文当正文改写。
3. **对象由动作决定**（R2）：清理/翻译/起草只能作用于可编辑正文，摘录只能作用于引文材料；标签含 `note/quote/comment/意见/evidence` 者视为只可引用。
4. **版本**（R3）：本轮附件优先于记忆；请求点明"最初/原稿"或"编辑刚发来/v2"时按点明者取；两者都无而候选 ≥2 时不挑，转为澄清。
5. **范围**（R4）：`只改第一句/首句`→首句，`只给一段`→一段，`只处理这段`→该段，未限定→全文；范围以对象文本的字符区间 `[start,end)` 表示。
6. **受保护内容**（R5）：否定、限定、数字、被引原文一律逐字保留；只有无据退让（或许/可能/有待进一步/may/arguably）可删。
7. **澄清**（R7）：动作、对象或版本任一不能唯一确定，只交一个问句并点明两个候选读法，不交试探稿。

**十件产物的可核验设计**：`decision.json` 记判定与受保护区间；`audit.json` 记六项机械检查与 findings；`plan.json` 记每个触发词及其在请求中的真实偏移；`evidence.json` 为每条证据行建锚点并回源文重新定位（`dangling` 必须为 0）；`boundary.json` 把每条受保护片段回源文定位并标注是否在响应中逐字保留；`protected.md` 与 `summary.md` 是人类可读表（每行数字取自上面的记录）；`run-log.json` 记输入与八件产物的 sha256（不含时间戳、不含绝对路径）；`manifest.json` 记其余九件的 sha256 与字节数；`result.json` 汇总平台外层字段、`deliverables`、`counts`（十一项）、`audit_checks`、`inputs`、`reproducibility` 与契约字段 `outputs`。任何两件对不上，`verify_outputs.py` 都会报 problem。

**如何调用与复用**：
```bash
python3 /skills/weekly-skill/scripts/run_case.py --input /input/case.json \
  --response @/app/work/response.txt --out /app/output
python3 /skills/weekly-skill/scripts/verify_outputs.py --out /app/output   # 期望 problems: 0
```
换新案例不需要改脚本：触发词、范围词、标签族都在常量表里，新增领域词只加词表，不改判定流程；附件不在 `input.json` 同目录时用 `--source 标签=路径` 与 `--quote` 显式传入。

## 好效果

**做过的验证**（全部本地实跑，产物在 `example/`）：
1. **三个自编样例十件产物**（E01 受限清理 + 引文照录、E02 忠实翻译、E03 "继续处理一下"的模糊轮）：各由一条 `run_case.py --input example/cases/E0X/input.json --response ... --out example/outputs/E0X` 命令写出十件产物（共 30 件随包），分别判出 `clean`/`translate`/`clarify`，对象落在 `attachment:draft`/`attachment:source`/`source`，E03 的 `ambiguity.needed=true` 且问句只点名两个候选读法；三例 `status=ok`、`evidence_dangling=0`、`verify_outputs.py` 均 `problems: 0`；同一输入连跑两次十件产物 md5 逐字节一致（且与随包示例逐字节相同）；单例 0.22–0.24 s。
2. **六个反例都被抓到且十件产物照写**：改写第二句"未观察到" → `scope_violation` + `negation_removed`；译文丢否定 → `negation_dropped` + `limitation_dropped`；模糊轮直接交稿 → `clarify_missing`；编造数字 → `fabricated_number`（`partial`）；摘录轮改写引文 → `quote_not_verbatim`；judge 轮超长 → `judge_overstepped`。全部退出码 4，`verify_outputs.py` 仍 `problems: 0`。
3. **八条边界与异常路径**：附件缺失 → `missing_sources` 记一条、状态降 `partial`、十件照写且复核 0；`input.json` 用别名键（`id`/`turn`/`user_message`/`materials`，附件含 `{path,label}` 形式）能正确解析；非法 JSON 与缺请求 → 退出 2；`--response @文件` 与字面文本产物逐字节一致；`--contract` 声明的五个字段全部填进 `result.outputs` 且非空；受保护文本含 `|` 时 `protected.md` 正确转义；空响应 → `failed` 且十件齐全。
4. **独立复核脚本的反查**：对一份正常产物做 18 种单字段篡改（改计数、改正文、改摘要行、改表格文字、改 manifest/run-log 哈希、翻转 boundary/evidence/audit 的布尔位、移偏移、改 scope 文本、删文件、删证据行、改 outputs 键等），`verify_outputs.py` 全部检出（rc=1）。
5. **确定性**：不读时钟、无随机、无 set 遍历顺序、不写机器绝对路径（`decision.sources[].path` 保持调用时给出的相对/绝对形式），同输入两次运行十件产物逐字节一致。

**仍会失败或有限制**（如实写明）：
- **A5 是必要条件不是充分条件**：否定/限定/数字计数相等，并不证明译文语义等价；把"未达到显著"译成"not significant enough"能通过计数检查，语义仍需人读。`uncertainties` 每次都会记这一条。
- **触发词表是中文为主 + 少量英文**：换一种语言表述（例如用"保守一点"暗示删除退让）不会被识别，会落到 `draft` 或 `clarify`，此时靠 `action_basis` 让评审看到判定理由，而不是假装识别成功。
- **范围判定只到句/段粒度**：`只改这一句里的第二个分句` 这类子句级授权，会被判成 `named_span` 的整段，偏保守（宁可少改），不保证精确到分句。
- **多份同类附件并列**（两份都是可编辑正文且请求未点名）：只报 `mixed` 并要求澄清，不会自动择优——这是刻意的：这类场景猜错的代价高于问一句。
- **主响应由 Agent 撰写**：十件产物中的判定、审计、锚点、哈希都由脚本确定性生成并互相复核，但主响应正文（改后句子、译文措辞）仍由模型产出；脚本能红灯拦住越界、丢否定、编数字、改写引文，不能替模型写出更好的措辞。
- **未在平台真实案例上运行过**：本包只经过上述自编样例的本地验证，没有在 C01–C03 的官方材料上跑过，因此不声称任何基准分数。
