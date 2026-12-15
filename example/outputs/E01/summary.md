# 任务边界小结（case_id=E01 / turn_id=T01）

- 动作：clean（bounded trim outranks a quoted block）
- 对象：attachment:draft（single editable attachment in this turn）
- 版本：draft（object pinned by this turn）
- 范围：first_sentence [0,20)，计数 1
- 需澄清：否
- 交付形态：edited_text，最多 1 段
- 审计状态：ok
- 审计检查：6/6 通过，发现 0 条
- 受保护片段：5 条（源文可定位 5，响应中逐字保留 5）
- 证据行：7 条，悬空锚点 0 条
- 响应 98 字符，主源 63 字符
- 规则：R1, R2, R3, R4, R5, R7, R8
- 产物：10 件（audit.json, boundary.json, decision.json, evidence.json, manifest.json, plan.json, protected.md, result.json, run-log.json, summary.md）
