#!/usr/bin/env python3
"""Derived artefacts for the task-boundary skill (standard library only).

Given the three core records (decision.json / audit.json / result.json) plus the
request, the candidate main response and the source bodies, this module writes
the seven supporting artefacts that make one turn mechanically re-checkable:

  evidence.json   evidence rows + one anchor per row, re-located in the source
  boundary.json   protected spans + authorised scope, located in the source
  protected.md    human-readable protected-span table
  plan.json       every trigger hit with its offset, rule order, thresholds
  summary.md      fixed lines; every number comes from the records above
  run-log.json    deterministic step log with input and artefact hashes
  manifest.json   sha256 / bytes of the other nine artefacts

No clock, no randomness, no network, no absolute machine paths.
"""

import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import boundary as bd  # noqa: E402
import textspan as ts  # noqa: E402

SCHEMA_VERSION = '1.1'
TOOL = 'run_case.py'

DELIVERABLES = (
    ('result', 'result.json'),
    ('decision', 'decision.json'),
    ('audit', 'audit.json'),
    ('evidence', 'evidence.json'),
    ('boundary', 'boundary.json'),
    ('protected', 'protected.md'),
    ('plan', 'plan.json'),
    ('run_log', 'run-log.json'),
    ('summary', 'summary.md'),
    ('manifest', 'manifest.json'),
)
CORE_FILES = ('decision.json', 'audit.json', 'result.json', 'evidence.json',
              'boundary.json', 'protected.md', 'plan.json', 'summary.md')
ACTION_TRIGGER_KEY = {'judge': 'judge', 'translate': 'translate', 'excerpt': 'excerpt',
                      'clean': 'clean', 'draft': 'draft', 'clarify': 'vague'}


# --------------------------------------------------------------------- io

def sha256_text(text):
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()


def sha256_file(path):
    with open(path, 'rb') as handle:
        data = handle.read()
    return hashlib.sha256(data).hexdigest(), len(data)


def write_json(path, payload):
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write('\n')


def write_text(path, text):
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(text)


# ------------------------------------------------------------------- plan

def build_plan(decision):
    """Trigger ledger: every vocabulary hit with its real offset in the request."""
    request = decision.get('request') or ''
    triggers = {
        'judge': bd.judge_hits(request),
        'judge_raw': bd.hits_in(request, ts.JUDGE_HINTS, limit=6),
        'translate': bd.hits_in(request, ts.TRANSLATE_HINTS),
        'excerpt': bd.hits_in(request, ts.EXCERPT_HINTS),
        'clean': bd.hits_in(request, ts.CLEAN_HINTS),
        'draft': bd.hits_in(request, ts.DRAFT_HINTS),
        'vague': bd.hits_in(request, ts.CLARIFY_HINTS + ts.CLARIFY_EN),
    }
    lowered = request.lower()
    limiters = []
    for word in bd.SCOPE_LIMITERS:
        offset = lowered.find(word.lower())
        if offset >= 0:
            limiters.append({'word': word, 'offset': offset,
                             'span': request[offset:offset + len(word)]})
    limiters.sort(key=lambda item: (item['offset'], item['word']))
    triggers['scope_limiters'] = limiters
    total = sum(len(value) for value in triggers.values())
    version = decision.get('version') or {}
    scope = decision.get('scope') or {}
    deliverable = decision.get('deliverable') or {}
    ambiguity = decision.get('ambiguity') or {}
    action = decision.get('action')
    return {
        'case_id': decision.get('case_id'),
        'turn_id': decision.get('turn_id'),
        'action': action,
        'action_basis': decision.get('action_basis'),
        'rules': list(decision.get('rules') or []),
        'priority_order': ['R1 judge', 'translate', 'R1b bounded clean + quote',
                           'excerpt', 'clean', 'draft', 'clarify'],
        'trigger_key_for_action': ACTION_TRIGGER_KEY.get(action),
        'triggers': triggers,
        'decided': {
            'action': action,
            'object': decision.get('object'),
            'object_basis': decision.get('object_basis'),
            'version_selected': version.get('selected'),
            'version_basis': version.get('basis'),
            'scope_unit': scope.get('unit'),
            'scope_start': scope.get('start'),
            'scope_end': scope.get('end'),
            'deliverable_kind': deliverable.get('kind'),
            'deliverable_max_paragraphs': deliverable.get('max_paragraphs'),
            'ambiguity_needed': bool(ambiguity.get('needed')),
            'ambiguity_question': ambiguity.get('question') or '',
        },
        'thresholds': {'trigger_limit': 3, 'clarify_max_chars': 400,
                       'judge_max_chars': 1200},
        'counts': {'triggers_total': total,
                   'rules': len(decision.get('rules') or []),
                   'scope_limiters': len(limiters)},
    }


# --------------------------------------------------------------- boundary

def _bodies(sources):
    bodies = {}
    for label, body in sources:
        bodies.setdefault(label, body)
    return bodies


def scope_target_source(decision, sources):
    """Same rule as plan: the source whose label ends the object, else the first."""
    obj = decision.get('object') or ''
    for label, body in sources:
        if obj.endswith(label):
            return label, body
    if sources:
        return sources[0][0], sources[0][1]
    return None, ''


def build_boundary(decision, response, sources):
    bodies = _bodies(sources)
    flat = ts.norm_ws(response)
    rows = []
    for index, item in enumerate(decision.get('protected') or [], 1):
        kind = item.get('kind')
        source = item.get('source')
        start = item.get('start')
        end = item.get('end')
        text = item.get('text') or ''
        body = bodies.get(source)
        in_source = False
        if body is not None and isinstance(start, int) and isinstance(end, int) \
                and 0 <= start <= end <= len(body) and text:
            in_source = body[start:end].strip()[:len(text)] == text
        if kind == 'number':
            kept = bool(text) and text in response
        else:
            kept = bool(text) and ts.norm_ws(text) in flat
        rows.append({
            'id': 'B%02d' % index,
            'kind': kind,
            'source': source,
            'start': start,
            'end': end,
            'chars': len(text),
            'text': text,
            'in_source': in_source,
            'verbatim_in_response': kept,
            'kept': kept,
        })
    kinds = {}
    for row in rows:
        kinds[row['kind']] = kinds.get(row['kind'], 0) + 1

    label, target = scope_target_source(decision, sources)
    scope = decision.get('scope') or {}
    unit = scope.get('unit')
    start = scope.get('start')
    end = scope.get('end')
    scope_text = scope.get('text') or ''
    if isinstance(start, int) and isinstance(end, int) and 0 <= start <= end <= len(target):
        if unit == 'whole':
            scope_in_source = (end == len(target) and scope_text == '')
        else:
            scope_in_source = (target[start:end] == scope_text and scope_text != '')
    else:
        scope_in_source = False
    if unit == 'whole':
        scope_in_response = bool(target) and ts.norm_ws(target) in flat
    else:
        scope_in_response = bool(scope_text) and ts.norm_ws(scope_text) in flat
    return {
        'case_id': decision.get('case_id'),
        'turn_id': decision.get('turn_id'),
        'action': decision.get('action'),
        'scope': {
            'unit': unit,
            'count': scope.get('count'),
            'start': start,
            'end': end,
            'chars': (end - start) if isinstance(start, int) and isinstance(end, int) else 0,
            'source': label,
            'text_chars': len(scope_text),
            'text_in_source': scope_in_source,
            'verbatim_in_response': scope_in_response,
        },
        'counts': {
            'protected_total': len(rows),
            'in_source': sum(1 for row in rows if row['in_source']),
            'verbatim_in_response': sum(1 for row in rows if row['verbatim_in_response']),
            'kinds': kinds,
        },
        'rows': rows,
    }


# --------------------------------------------------------------- evidence

def build_evidence(decision, result, sources):
    bodies = _bodies(sources)
    rows = result.get('evidence') or []
    anchors = []
    dangling = 0
    for index, row in enumerate(rows, 1):
        location = row.get('location') or {}
        source = location.get('source')
        start = location.get('start')
        end = location.get('end')
        quote = row.get('quote') or ''
        actual_chars = 0
        if source == 'audit.json':
            verified = True
        else:
            body = bodies.get(source)
            if body is None or not isinstance(start, int) or not isinstance(end, int) \
                    or not (0 <= start <= end <= len(body)):
                verified = False
            else:
                segment = body[start:end]
                actual_chars = len(segment)
                verified = bool(quote) and (segment.strip()[:len(quote)] == quote
                                            or quote in segment)
        if not verified:
            dangling += 1
        anchors.append({'id': 'V%02d' % index, 'source': source, 'start': start,
                        'end': end, 'quote_chars': len(quote),
                        'actual_chars': actual_chars, 'verified': verified})
    return {
        'case_id': decision.get('case_id'),
        'turn_id': decision.get('turn_id'),
        'count': len(rows),
        'dangling': dangling,
        'anchors': anchors,
        'rows': rows,
    }


# ------------------------------------------------------------------ human

def _cell(text):
    return (text or '').replace('|', '\\|').replace('\r', ' ').replace('\n', ' ')


def build_protected_md(decision, boundary):
    scope = boundary.get('scope') or {}
    counts = boundary.get('counts') or {}
    lines = [
        '# 受保护内容清单（case_id=%s / turn_id=%s）'
        % (decision.get('case_id'), decision.get('turn_id')),
        '',
        '- 动作：%s' % decision.get('action'),
        '- 授权范围：%s [%s,%s)' % (scope.get('unit'), scope.get('start'), scope.get('end')),
        '- 受保护片段：%d 条（源文可定位 %d，响应中逐字保留 %d）' % (
            counts.get('protected_total', 0), counts.get('in_source', 0),
            counts.get('verbatim_in_response', 0)),
        '',
        '| 编号 | 类型 | 来源 | 区间 | 源文可定位 | 响应中保留 | 原文 |',
        '|---|---|---|---|---|---|---|',
    ]
    for row in boundary.get('rows') or []:
        lines.append('| %s | %s | %s | [%s,%s) | %s | %s | %s |' % (
            row['id'], row['kind'], row['source'], row['start'], row['end'],
            '是' if row['in_source'] else '否', '是' if row['kept'] else '否',
            _cell(row['text'])))
    return '\n'.join(lines) + '\n'


def build_summary(decision, audit, plan, boundary, evidence):
    scope = decision.get('scope') or {}
    version = decision.get('version') or {}
    deliverable = decision.get('deliverable') or {}
    ambiguity = decision.get('ambiguity') or {}
    checks = audit.get('checks') or []
    passed = sum(1 for check in checks if check.get('pass'))
    findings = audit.get('findings') or []
    counts = boundary.get('counts') or {}
    names = sorted(name for _key, name in DELIVERABLES)
    lines = [
        '# 任务边界小结（case_id=%s / turn_id=%s）'
        % (decision.get('case_id'), decision.get('turn_id')),
        '',
        '- 动作：%s（%s）' % (decision.get('action'), decision.get('action_basis')),
        '- 对象：%s（%s）' % (decision.get('object'), decision.get('object_basis')),
        '- 版本：%s（%s）' % (version.get('selected'), version.get('basis')),
        '- 范围：%s [%s,%s)，计数 %s' % (scope.get('unit'), scope.get('start'),
                                        scope.get('end'), scope.get('count')),
        '- 需澄清：%s' % ('是' if ambiguity.get('needed') else '否'),
        '- 交付形态：%s，最多 %s 段' % (deliverable.get('kind'),
                                        deliverable.get('max_paragraphs')),
        '- 审计状态：%s' % audit.get('status'),
        '- 审计检查：%d/%d 通过，发现 %d 条' % (passed, len(checks), len(findings)),
        '- 受保护片段：%d 条（源文可定位 %d，响应中逐字保留 %d）' % (
            counts.get('protected_total', 0), counts.get('in_source', 0),
            counts.get('verbatim_in_response', 0)),
        '- 证据行：%d 条，悬空锚点 %d 条' % (evidence.get('count', 0),
                                             evidence.get('dangling', 0)),
        '- 响应 %d 字符，主源 %d 字符' % (audit.get('response_chars', 0),
                                          audit.get('source_chars', 0)),
        '- 规则：%s' % ', '.join(decision.get('rules') or []),
        '- 产物：%d 件（%s）' % (len(names), ', '.join(names)),
    ]
    return '\n'.join(lines) + '\n'


# ---------------------------------------------------------------- result

def contract_field_names(contract):
    """Declared output field names, in declaration order, de-duplicated."""
    names = []

    def walk(node):
        if isinstance(node, str):
            names.append(node)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            if isinstance(node.get('name'), str) and any(
                    key in node for key in ('description', 'type', 'required')):
                names.append(node['name'])
                return
            for key, value in node.items():
                if key in ('required_fields', 'fields', 'outputs', 'properties', 'items'):
                    walk(value)
                elif isinstance(value, dict) and any(
                        tag in value for tag in ('description', 'type', 'required')):
                    names.append(key)
                elif isinstance(value, (dict, list)):
                    walk(value)
                else:
                    names.append(key)

    walk(contract or {})
    seen, ordered = set(), []
    for name in names:
        if name and name not in seen:
            seen.add(name)
            ordered.append(name)
    return ordered


def build_outputs(result, decision, audit, contract):
    names = contract_field_names(contract)
    outputs = {}
    for name in names:
        if name in result:
            outputs[name] = result[name]
        elif name in ('text', 'action', 'object', 'version', 'scope'):
            outputs[name] = (result.get('result') or {}).get(name)
        elif name == 'decision':
            outputs[name] = decision
        elif name == 'audit':
            outputs[name] = audit
        else:
            outputs[name] = None
    return outputs, names


def enrich_result(result, decision, audit, boundary, evidence, sources, quote_label,
                  contract):
    counts = boundary.get('counts') or {}
    checks = audit.get('checks') or []
    findings = audit.get('findings') or []
    result['deliverables'] = {key: name for key, name in DELIVERABLES}
    result['counts'] = {
        'protected_spans': counts.get('protected_total', 0),
        'protected_in_source': counts.get('in_source', 0),
        'protected_kept_in_response': counts.get('verbatim_in_response', 0),
        'evidence_rows': evidence.get('count', 0),
        'evidence_dangling': evidence.get('dangling', 0),
        'checks_total': len(checks),
        'checks_pass': sum(1 for check in checks if check.get('pass')),
        'findings': len(findings),
        'response_chars': audit.get('response_chars', 0),
        'source_chars': audit.get('source_chars', 0),
        'artifacts': len(DELIVERABLES),
    }
    result['audit_checks'] = [{'id': check.get('id'), 'name': check.get('name'),
                               'pass': bool(check.get('pass'))} for check in checks]
    chars = {}
    for label, body in sources:
        chars.setdefault(label, len(body))
    result['inputs'] = {
        'request_chars': len(decision.get('request') or ''),
        'quote_label': quote_label,
        'sources': [{'label': item.get('label'), 'sha256': item.get('sha256'),
                     'chars': chars.get(item.get('label'), 0),
                     'readable': bool(item.get('readable', False))}
                    for item in decision.get('sources') or []],
    }
    result['reproducibility'] = {
        'schema_version': SCHEMA_VERSION,
        'pipeline': ['plan', 'audit', 'result', 'artifacts', 'manifest'],
        'deterministic': True, 'clock': False, 'network': False, 'random': False,
    }
    outputs, names = build_outputs(result, decision, audit, contract)
    result['outputs'] = outputs
    result['contract_fields'] = names
    return result


# ---------------------------------------------------------------- run log

def build_run_log(decision, result, request, response, sources, quote_label, rc,
                  artifact_stats):
    steps = [
        {'step': 1, 'name': 'plan', 'output': 'decision.json', 'rc': rc.get('plan', 0)},
        {'step': 2, 'name': 'audit', 'output': 'audit.json', 'rc': rc.get('audit', 0)},
        {'step': 3, 'name': 'result', 'output': 'result.json', 'rc': rc.get('result', 0)},
        {'step': 4, 'name': 'artifacts',
         'outputs': ['evidence.json', 'boundary.json', 'protected.md', 'plan.json',
                     'summary.md', 'result.json'],
         'rc': 0},
        {'step': 5, 'name': 'manifest', 'output': 'manifest.json', 'rc': 0},
    ]
    inputs = [{'role': 'request', 'chars': len(request), 'sha256': sha256_text(request)}]
    readable = {item.get('label'): bool(item.get('readable'))
                for item in decision.get('sources') or []}
    errors = {item.get('label'): item.get('error')
              for item in decision.get('missing_sources') or []}
    for label, body in sources:
        if readable.get(label, True):
            inputs.append({'role': 'source', 'label': label, 'chars': len(body),
                           'sha256': sha256_text(body)})
        else:
            inputs.append({'role': 'source_missing', 'label': label, 'chars': 0,
                           'sha256': None, 'error': errors.get(label)})
    inputs.append({'role': 'response', 'chars': len(response),
                   'sha256': sha256_text(response)})
    return {
        'case_id': decision.get('case_id'),
        'turn_id': decision.get('turn_id'),
        'schema_version': SCHEMA_VERSION,
        'tool': TOOL,
        'status': result.get('status'),
        'exit_code': 0 if result.get('status') == 'ok' else 4,
        'quote_label': quote_label,
        'python': '%d.%d' % (sys.version_info[0], sys.version_info[1]),
        'network': False, 'clock': False, 'random': False,
        'inputs': inputs,
        'steps': steps,
        'counts': dict(result.get('counts') or {}),
        'artifacts': artifact_stats,
    }


def build_manifest(decision, files):
    return {
        'case_id': decision.get('case_id'),
        'turn_id': decision.get('turn_id'),
        'schema_version': SCHEMA_VERSION,
        'file_count': len(files),
        'files': files,
    }


# ------------------------------------------------------------------ write

def write_all(out_dir, decision, audit, result, response, sources, quote_label,
              contract, rc):
    """Write the seven derived artefacts and re-write result.json enriched."""
    plan = build_plan(decision)
    boundary = build_boundary(decision, response, sources)
    evidence = build_evidence(decision, result, sources)

    write_json(os.path.join(out_dir, 'plan.json'), plan)
    write_json(os.path.join(out_dir, 'boundary.json'), boundary)
    write_json(os.path.join(out_dir, 'evidence.json'), evidence)
    write_text(os.path.join(out_dir, 'protected.md'), build_protected_md(decision, boundary))
    write_text(os.path.join(out_dir, 'summary.md'),
               build_summary(decision, audit, plan, boundary, evidence))

    enrich_result(result, decision, audit, boundary, evidence, sources, quote_label, contract)
    write_json(os.path.join(out_dir, 'result.json'), result)

    stats = []
    for name in sorted(CORE_FILES):
        digest, size = sha256_file(os.path.join(out_dir, name))
        stats.append({'name': name, 'sha256': digest, 'bytes': size})

    run_log = build_run_log(decision, result, decision.get('request') or '', response,
                            sources, quote_label, rc, stats)
    write_json(os.path.join(out_dir, 'run-log.json'), run_log)
    digest, size = sha256_file(os.path.join(out_dir, 'run-log.json'))
    files = sorted(stats + [{'name': 'run-log.json', 'sha256': digest, 'bytes': size}],
                   key=lambda item: item['name'])
    manifest = build_manifest(decision, files)
    write_json(os.path.join(out_dir, 'manifest.json'), manifest)
    return {'plan': plan, 'boundary': boundary, 'evidence': evidence,
            'run_log': run_log, 'manifest': manifest}
