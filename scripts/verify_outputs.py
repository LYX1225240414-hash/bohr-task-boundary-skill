#!/usr/bin/env python3
"""Independent checker for the ten artefacts written by scripts/run_case.py.

This file deliberately imports nothing from the kernel (no boundary, textspan
or artifacts): every number, hash, span and sentence is re-derived here from
the artefacts themselves and from the source files, so that a disagreement
between two artefacts, or between an artefact and the source text, is reported.

    python3 scripts/verify_outputs.py --out /app/output [--root DIR]

Output: one line per problem, then `problems: N`. Exit 0 only when N == 0.
"""

import argparse
import hashlib
import json
import os
import re
import sys

DELIVERABLES = ('result.json', 'decision.json', 'audit.json', 'evidence.json',
                'boundary.json', 'protected.md', 'plan.json', 'run-log.json',
                'summary.md', 'manifest.json')
CORE = ('decision.json', 'audit.json', 'result.json', 'evidence.json',
        'boundary.json', 'protected.md', 'plan.json', 'summary.md')
CHECK_IDS = ('A1', 'A2', 'A3', 'A4', 'A5', 'A6')
CHECK_NAMES = ('scope', 'verbatim_quote', 'no_fabricated_numbers',
               'protected_content', 'translation_fidelity', 'clarify_behaviour')
FINDING_CODES = ('scope_violation', 'quote_not_verbatim', 'fabricated_number',
                 'negation_removed', 'limitation_removed', 'number_removed',
                 'non_hedge_removed', 'negation_dropped', 'limitation_dropped',
                 'number_missing', 'clarify_missing', 'clarify_leaked_draft',
                 'judge_overstepped', 'decision_missing')
ACTIONS = ('clean', 'translate', 'excerpt', 'judge', 'draft', 'clarify')
ACTION_KEY = {'judge': 'judge', 'translate': 'translate', 'excerpt': 'excerpt',
              'clean': 'clean', 'draft': 'draft', 'clarify': 'vague'}
DELIVERABLE_KIND = {'clean': 'edited_text', 'translate': 'translated_text',
                    'excerpt': 'verbatim_block', 'judge': 'verdict',
                    'draft': 'drafted_text', 'clarify': 'clarification'}
SCOPE_UNITS = ('first_sentence', 'one_paragraph', 'named_span', 'whole')
PROTECT_KINDS = ('negation', 'limitation', 'number', 'quote')
PLAN_RULES = ['R1', 'R2', 'R3', 'R4', 'R5', 'R7', 'R8']
COUNT_KEYS = ('protected_spans', 'protected_in_source', 'protected_kept_in_response',
              'evidence_rows', 'evidence_dangling', 'checks_total', 'checks_pass',
              'findings', 'response_chars', 'source_chars', 'artifacts')


def norm_ws(text):
    return re.sub(r'\s+', ' ', text or '').strip()


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_text(text):
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()


class Checker(object):
    def __init__(self, out_dir, root):
        self.out = out_dir
        self.root = root
        self.problems = []
        self._body_cache = {}

    # ------------------------------------------------------------ helpers
    def fail(self, message):
        self.problems.append(message)

    def path(self, name):
        return os.path.join(self.out, name)

    def load_json(self, name):
        path = self.path(name)
        if not os.path.isfile(path):
            self.fail('missing artifact: %s' % name)
            return None
        try:
            with open(path, 'r', encoding='utf-8') as handle:
                return json.load(handle)
        except ValueError as exc:
            self.fail('%s is not valid JSON: %s' % (name, exc))
            return None

    def load_text(self, name):
        path = self.path(name)
        if not os.path.isfile(path):
            self.fail('missing artifact: %s' % name)
            return None
        with open(path, 'r', encoding='utf-8') as handle:
            return handle.read()

    def resolve(self, path):
        """(real_path, raw_bytes, text) for a path recorded in decision.sources."""
        if not path:
            return None
        if path in self._body_cache:
            return self._body_cache[path]
        candidates = [path] if os.path.isabs(path) else [path, os.path.join(self.root, path)]
        result = None
        for candidate in candidates:
            if os.path.isfile(candidate):
                with open(candidate, 'rb') as handle:
                    raw = handle.read()
                text = raw.decode('utf-8-sig', errors='replace')
                result = (candidate, raw, text)
                break
        self._body_cache[path] = result
        return result


def check_chain(ctx, decision, audit, result, evidence, boundary, plan, run_log, manifest):
    """Cross-artefact identity and the result.json outer contract."""
    if not isinstance(result, dict):
        return
    for key in ('case_id', 'result', 'evidence', 'status', 'uncertainties'):
        if key not in result:
            ctx.fail('result.json missing outer field: %s' % key)
    inner = result.get('result')
    if not isinstance(inner, dict):
        ctx.fail('result.result is not an object')
        return
    for key in ('text', 'action', 'object', 'version', 'scope'):
        if key not in inner:
            ctx.fail('result.result missing field: %s' % key)
    for name, obj in (('audit', audit), ('evidence', evidence), ('boundary', boundary),
                      ('plan', plan), ('run-log', run_log), ('manifest', manifest)):
        if isinstance(obj, dict) and obj.get('case_id') != decision.get('case_id'):
            ctx.fail('%s.case_id=%r != decision.case_id=%r'
                     % (name, obj.get('case_id'), decision.get('case_id')))
    for name, obj in (('plan', plan), ('evidence', evidence), ('boundary', boundary),
                      ('run-log', run_log), ('manifest', manifest)):
        if isinstance(obj, dict) and obj.get('turn_id') != decision.get('turn_id'):
            ctx.fail('%s.turn_id=%r != decision.turn_id=%r'
                     % (name, obj.get('turn_id'), decision.get('turn_id')))
    if inner.get('action') != decision.get('action'):
        ctx.fail('result.result.action != decision.action')
    if isinstance(audit, dict) and audit.get('action') != decision.get('action'):
        ctx.fail('audit.action != decision.action')
    if inner.get('object') != decision.get('object'):
        ctx.fail('result.result.object != decision.object')
    if inner.get('version') != (decision.get('version') or {}).get('selected'):
        ctx.fail('result.result.version != decision.version.selected')
    if inner.get('scope') != decision.get('scope'):
        ctx.fail('result.result.scope != decision.scope')
    if isinstance(audit, dict):
        if audit.get('case_id') != decision.get('case_id') \
                or audit.get('turn_id') != decision.get('turn_id'):
            ctx.fail('audit case_id/turn_id differ from decision')
        text = inner.get('text') if isinstance(inner.get('text'), str) else ''
        if audit.get('response_chars') != len(text):
            ctx.fail('audit.response_chars=%r != len(result.result.text)=%d'
                     % (audit.get('response_chars'), len(text)))
        primary = ''
        sources = decision.get('sources') or []
        if sources:
            first = sources[0]
            if first.get('readable'):
                resolved = ctx.resolve(first.get('path'))
                primary = resolved[2] if resolved else ''
        if audit.get('source_chars') != len(primary):
            ctx.fail('audit.source_chars=%r != len(primary source)=%d'
                     % (audit.get('source_chars'), len(primary)))


def check_status(ctx, decision, audit, result):
    checks = audit.get('checks') or []
    ids = [c.get('id') for c in checks]
    names = [c.get('name') for c in checks]
    if tuple(ids) != CHECK_IDS:
        ctx.fail('audit.checks ids=%r != %r' % (ids, list(CHECK_IDS)))
    if tuple(names) != CHECK_NAMES:
        ctx.fail('audit.checks names=%r != %r' % (names, list(CHECK_NAMES)))
    for item in checks:
        if not isinstance(item.get('pass'), bool):
            ctx.fail('audit check %s pass is not boolean' % item.get('id'))
    findings = audit.get('findings') or []
    for item in findings:
        if item.get('code') not in FINDING_CODES:
            ctx.fail('unknown finding code: %r' % item.get('code'))
    all_pass = all(bool(c.get('pass')) for c in checks) if checks else False
    if all_pass and findings:
        ctx.fail('findings present although every check passes')
    if not all_pass and not findings:
        ctx.fail('a check failed but findings is empty')
    if all_pass:
        expected = 'ok'
    elif all(c.get('pass') for c in checks if c.get('id') != 'A3'):
        expected = 'partial'
    else:
        expected = 'failed'
    if expected == 'ok' and (decision.get('missing_sources') or []):
        expected = 'partial'
    if audit.get('status') != expected:
        ctx.fail('audit.status=%r but checks imply %r' % (audit.get('status'), expected))
    if result.get('status') != audit.get('status'):
        ctx.fail('result.status=%r != audit.status=%r'
                 % (result.get('status'), audit.get('status')))
    if result.get('status') not in ('ok', 'partial', 'failed'):
        ctx.fail('result.status not in ok|partial|failed: %r' % result.get('status'))


def check_decision(ctx, decision):
    request = decision.get('request')
    if not isinstance(request, str) or not request.strip():
        ctx.fail('decision.request is empty')
        request = ''
    action = decision.get('action')
    if action not in ACTIONS:
        ctx.fail('decision.action=%r not in %r' % (action, list(ACTIONS)))
    if decision.get('rules') != PLAN_RULES:
        ctx.fail('decision.rules=%r != %r' % (decision.get('rules'), PLAN_RULES))
    for item in decision.get('action_evidence') or []:
        trigger = item.get('trigger') or ''
        offset = item.get('offset')
        if not trigger or not isinstance(offset, int) or offset < 0 \
                or request[offset:offset + len(trigger)] != trigger \
                or item.get('span') != trigger:
            ctx.fail('action_evidence anchor invalid: %r' % (item,))
    deliverable = decision.get('deliverable') or {}
    if deliverable.get('kind') != DELIVERABLE_KIND.get(action):
        ctx.fail('deliverable.kind=%r inconsistent with action=%r'
                 % (deliverable.get('kind'), action))
    if not isinstance(deliverable.get('max_paragraphs'), int) \
            or deliverable.get('max_paragraphs') < 1:
        ctx.fail('deliverable.max_paragraphs invalid: %r'
                 % (deliverable.get('max_paragraphs'),))
    ambiguity = decision.get('ambiguity') or {}
    if not isinstance(ambiguity.get('needed'), bool):
        ctx.fail('ambiguity.needed is not boolean')
    if ambiguity.get('needed') and not (ambiguity.get('question') or '').strip():
        ctx.fail('ambiguity.needed=true but question is empty')
    if not ambiguity.get('needed') and (ambiguity.get('question') or '').strip():
        ctx.fail('ambiguity.needed=false but question is non-empty')

    sources = decision.get('sources') or []
    labels = []
    for item in sources:
        label = item.get('label')
        labels.append(label)
        resolved = ctx.resolve(item.get('path'))
        if item.get('readable'):
            if resolved is None:
                ctx.fail('source %r readable=true but file not found: %r'
                         % (label, item.get('path')))
            elif sha_bytes(resolved[1]) != item.get('sha256'):
                ctx.fail('source %r sha256 does not match file bytes' % label)
        elif resolved is not None:
            ctx.fail('source %r readable=false but file exists' % label)
    if len(set(labels)) != len(labels):
        ctx.fail('duplicate source labels: %r' % labels)
    bodies = {}
    for item in sources:
        resolved = ctx.resolve(item.get('path'))
        if resolved is not None and item.get('readable'):
            bodies.setdefault(item.get('label'), resolved[2])

    scope = decision.get('scope') or {}
    if scope.get('unit') not in SCOPE_UNITS:
        ctx.fail('scope.unit=%r not in %r' % (scope.get('unit'), list(SCOPE_UNITS)))
    obj = decision.get('object') or ''
    target = None
    for label in labels:
        if obj.endswith(label):
            target = bodies.get(label)
            break
    if target is None and labels:
        target = bodies.get(labels[0], '')
    if target is None:
        target = ''
    start, end = scope.get('start'), scope.get('end')
    if not isinstance(start, int) or not isinstance(end, int) \
            or not (0 <= start <= end <= len(target)):
        ctx.fail('scope range [%r,%r) outside object text (len %d)' % (start, end, len(target)))
    elif scope.get('unit') == 'whole':
        if end != len(target) or (scope.get('text') or '') != '':
            ctx.fail('scope unit=whole must span the whole object with text=""')
    elif target[start:end] != (scope.get('text') or '') or not scope.get('text'):
        ctx.fail('scope.text != object[start:end]')
    if not isinstance(scope.get('count'), int) or scope.get('count') < 1:
        ctx.fail('scope.count invalid: %r' % (scope.get('count'),))

    for index, item in enumerate(decision.get('protected') or [], 1):
        kind = item.get('kind')
        label = item.get('source')
        text = item.get('text') or ''
        start, end = item.get('start'), item.get('end')
        if kind not in PROTECT_KINDS:
            ctx.fail('protected[%d].kind=%r invalid' % (index, kind))
        if label not in labels:
            ctx.fail('protected[%d].source=%r not among sources' % (index, label))
            continue
        body = bodies.get(label)
        if body is None:
            ctx.fail('protected[%d].source=%r is not a readable source' % (index, label))
            continue
        if not isinstance(start, int) or not isinstance(end, int) \
                or not (0 <= start <= end <= len(body)):
            ctx.fail('protected[%d] range [%r,%r) outside %r (len %d)'
                     % (index, start, end, label, len(body)))
            continue
        if not text or body[start:end].strip()[:len(text)] != text:
            ctx.fail('protected[%d].text is not the source excerpt at [%d,%d)'
                     % (index, start, end))


def check_plan(ctx, decision, plan):
    request = decision.get('request') or ''
    if plan.get('action') != decision.get('action'):
        ctx.fail('plan.action != decision.action')
    if plan.get('action_basis') != decision.get('action_basis'):
        ctx.fail('plan.action_basis != decision.action_basis')
    if plan.get('rules') != decision.get('rules'):
        ctx.fail('plan.rules != decision.rules')
    action = decision.get('action')
    key = ACTION_KEY.get(action)
    if plan.get('trigger_key_for_action') != key:
        ctx.fail('plan.trigger_key_for_action=%r != %r'
                 % (plan.get('trigger_key_for_action'), key))
    triggers = plan.get('triggers') or {}
    for name, items in triggers.items():
        if name == 'scope_limiters':
            for item in items:
                word = item.get('word') or ''
                offset = item.get('offset')
                lowered = request.lower()
                if not word or not isinstance(offset, int) \
                        or lowered.find(word.lower()) != offset \
                        or request[offset:offset + len(word)] != item.get('span') \
                        or item.get('span') != word:
                    ctx.fail('plan scope_limiter invalid: %r' % (item,))
            continue
        for item in items:
            trigger = item.get('trigger') or ''
            offset = item.get('offset')
            if not trigger or not isinstance(offset, int) or offset < 0 \
                    or request[offset:offset + len(trigger)] != trigger \
                    or item.get('span') != trigger:
                ctx.fail('plan trigger anchor invalid in %s: %r' % (name, item))
    chosen = triggers.get(key) if key else None
    if chosen != (decision.get('action_evidence') or []):
        ctx.fail('plan.triggers.%s != decision.action_evidence' % key)
    total = sum(len(items) for items in triggers.values())
    counts = plan.get('counts') or {}
    if counts.get('triggers_total') != total:
        ctx.fail('plan.counts.triggers_total=%r != %d' % (counts.get('triggers_total'), total))
    if counts.get('rules') != len(decision.get('rules') or []):
        ctx.fail('plan.counts.rules mismatch')
    if counts.get('scope_limiters') != len(triggers.get('scope_limiters') or []):
        ctx.fail('plan.counts.scope_limiters mismatch')
    decided = plan.get('decided') or {}
    version = decision.get('version') or {}
    scope = decision.get('scope') or {}
    deliverable = decision.get('deliverable') or {}
    ambiguity = decision.get('ambiguity') or {}
    pairs = (('action', decision.get('action')), ('object', decision.get('object')),
             ('object_basis', decision.get('object_basis')),
             ('version_selected', version.get('selected')),
             ('version_basis', version.get('basis')),
             ('scope_unit', scope.get('unit')), ('scope_start', scope.get('start')),
             ('scope_end', scope.get('end')),
             ('deliverable_kind', deliverable.get('kind')),
             ('deliverable_max_paragraphs', deliverable.get('max_paragraphs')),
             ('ambiguity_needed', bool(ambiguity.get('needed'))),
             ('ambiguity_question', ambiguity.get('question') or ''))
    for name, value in pairs:
        if decided.get(name) != value:
            ctx.fail('plan.decided.%s=%r != decision %r' % (name, decided.get(name), value))


def check_boundary(ctx, decision, boundary, response):
    sources = decision.get('sources') or []
    bodies = {}
    for item in sources:
        resolved = ctx.resolve(item.get('path'))
        if resolved is not None and item.get('readable'):
            bodies.setdefault(item.get('label'), resolved[2])
    flat = norm_ws(response)
    protected = decision.get('protected') or []
    rows = boundary.get('rows') or []
    if len(rows) != len(protected):
        ctx.fail('boundary.rows=%d != decision.protected=%d' % (len(rows), len(protected)))
    expected_kinds = {}
    expected_in = expected_kept = 0
    for index, (row, item) in enumerate(zip(rows, protected), 1):
        kind = item.get('kind')
        source = item.get('source')
        text = item.get('text') or ''
        start, end = item.get('start'), item.get('end')
        for name, value in (('kind', kind), ('source', source), ('start', start),
                            ('end', end), ('text', text)):
            if row.get(name) != value:
                ctx.fail('boundary.rows[%d].%s differs from decision.protected' % (index, name))
        body = bodies.get(source)
        in_source = bool(body is not None and isinstance(start, int)
                         and isinstance(end, int) and 0 <= start <= end <= len(body)
                         and text and body[start:end].strip()[:len(text)] == text)
        if kind == 'number':
            kept = bool(text) and text in response
        else:
            kept = bool(text) and norm_ws(text) in flat
        if row.get('in_source') != in_source:
            ctx.fail('boundary.rows[%d].in_source=%r != recomputed %r'
                     % (index, row.get('in_source'), in_source))
        if row.get('verbatim_in_response') != kept or row.get('kept') != kept:
            ctx.fail('boundary.rows[%d] kept flags != recomputed %r' % (index, kept))
        if row.get('chars') != len(text):
            ctx.fail('boundary.rows[%d].chars=%r != %d' % (index, row.get('chars'), len(text)))
        if row.get('id') != 'B%02d' % index:
            ctx.fail('boundary.rows[%d].id=%r != B%02d' % (index, row.get('id'), index))
        expected_kinds[kind] = expected_kinds.get(kind, 0) + 1
        expected_in += 1 if in_source else 0
        expected_kept += 1 if kept else 0
    counts = boundary.get('counts') or {}
    if counts.get('protected_total') != len(rows):
        ctx.fail('boundary.counts.protected_total mismatch')
    if counts.get('in_source') != expected_in:
        ctx.fail('boundary.counts.in_source=%r != recomputed %d'
                 % (counts.get('in_source'), expected_in))
    if counts.get('verbatim_in_response') != expected_kept:
        ctx.fail('boundary.counts.verbatim_in_response=%r != recomputed %d'
                 % (counts.get('verbatim_in_response'), expected_kept))
    if counts.get('kinds') != expected_kinds:
        ctx.fail('boundary.counts.kinds=%r != recomputed %r'
                 % (counts.get('kinds'), expected_kinds))

    scope = decision.get('scope') or {}
    block = boundary.get('scope') or {}
    obj = decision.get('object') or ''
    labels = [item.get('label') for item in sources]
    label, target = None, ''
    for item_label in labels:
        if obj.endswith(item_label):
            label, target = item_label, bodies.get(item_label, '')
            break
    if label is None and labels:
        label, target = labels[0], bodies.get(labels[0], '')
    start, end = scope.get('start'), scope.get('end')
    scope_text = scope.get('text') or ''
    if isinstance(start, int) and isinstance(end, int) and 0 <= start <= end <= len(target):
        if scope.get('unit') == 'whole':
            in_source = (end == len(target) and scope_text == '')
            in_resp = bool(target) and norm_ws(target) in flat
        else:
            in_source = (target[start:end] == scope_text and scope_text != '')
            in_resp = bool(scope_text) and norm_ws(scope_text) in flat
    else:
        in_source = in_resp = False
    expected_scope = {
        'unit': scope.get('unit'), 'count': scope.get('count'), 'start': start,
        'end': end, 'chars': (end - start) if isinstance(start, int) and isinstance(end, int) else 0,
        'source': label, 'text_chars': len(scope_text), 'text_in_source': in_source,
        'verbatim_in_response': in_resp,
    }
    for name, value in expected_scope.items():
        if block.get(name) != value:
            ctx.fail('boundary.scope.%s=%r != recomputed %r' % (name, block.get(name), value))


def check_evidence(ctx, decision, result, evidence):
    sources = decision.get('sources') or []
    bodies = {}
    for item in sources:
        resolved = ctx.resolve(item.get('path'))
        if resolved is not None and item.get('readable'):
            bodies.setdefault(item.get('label'), resolved[2])
    rows = result.get('evidence') or []
    if evidence.get('rows') != rows:
        ctx.fail('evidence.rows != result.evidence')
    anchors = evidence.get('anchors') or []
    if evidence.get('count') != len(rows):
        ctx.fail('evidence.count=%r != len(rows)=%d' % (evidence.get('count'), len(rows)))
    if len(anchors) != len(rows):
        ctx.fail('evidence.anchors=%d != len(rows)=%d' % (len(anchors), len(rows)))
    dangling = 0
    for index, (row, anchor) in enumerate(zip(rows, anchors), 1):
        location = row.get('location') or {}
        source = location.get('source')
        start, end = location.get('start'), location.get('end')
        quote = row.get('quote') or ''
        if anchor.get('id') != 'V%02d' % index:
            ctx.fail('evidence.anchors[%d].id=%r' % (index, anchor.get('id')))
        for name, value in (('source', source), ('start', start), ('end', end)):
            if anchor.get(name) != value:
                ctx.fail('evidence.anchors[%d].%s differs from rows[%d]' % (index, name, index))
        if anchor.get('quote_chars') != len(quote):
            ctx.fail('evidence.anchors[%d].quote_chars=%r != %d'
                     % (index, anchor.get('quote_chars'), len(quote)))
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
        if anchor.get('verified') != verified:
            ctx.fail('evidence.anchors[%d].verified=%r != recomputed %r'
                     % (index, anchor.get('verified'), verified))
        if anchor.get('actual_chars') != actual_chars:
            ctx.fail('evidence.anchors[%d].actual_chars=%r != %d'
                     % (index, anchor.get('actual_chars'), actual_chars))
        if not verified:
            dangling += 1
    if evidence.get('dangling') != dangling:
        ctx.fail('evidence.dangling=%r != recomputed %d' % (evidence.get('dangling'), dangling))


def check_result_extras(ctx, decision, audit, result, evidence, boundary):
    deliverables = result.get('deliverables')
    if not isinstance(deliverables, dict) or len(deliverables) != 10 \
            or sorted(deliverables.values()) != sorted(DELIVERABLES):
        ctx.fail('result.deliverables does not map ten keys to the ten artifact names')
    checks = audit.get('checks') or []
    findings = audit.get('findings') or []
    counts = boundary.get('counts') or {}
    expected = {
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
        'artifacts': 10,
    }
    got = result.get('counts') or {}
    if sorted(got.keys()) != sorted(COUNT_KEYS):
        ctx.fail('result.counts keys=%r' % sorted(got.keys()))
    for name in COUNT_KEYS:
        if got.get(name) != expected[name]:
            ctx.fail('result.counts.%s=%r != recomputed %r' % (name, got.get(name), expected[name]))
    expected_checks = [{'id': check.get('id'), 'name': check.get('name'),
                        'pass': bool(check.get('pass'))} for check in checks]
    if result.get('audit_checks') != expected_checks:
        ctx.fail('result.audit_checks != audit.checks')
    repro = result.get('reproducibility') or {}
    if repro.get('deterministic') is not True or repro.get('clock') is not False \
            or repro.get('network') is not False or repro.get('random') is not False:
        ctx.fail('result.reproducibility flags unexpected: %r' % (repro,))
    inputs = result.get('inputs') or {}
    if inputs.get('request_chars') != len(decision.get('request') or ''):
        ctx.fail('result.inputs.request_chars mismatch')
    decl = decision.get('sources') or []
    listed = inputs.get('sources') or []
    if [item.get('label') for item in listed] != [item.get('label') for item in decl]:
        ctx.fail('result.inputs.sources labels differ from decision.sources')
    else:
        for a, b in zip(listed, decl):
            if a.get('sha256') != b.get('sha256') or bool(a.get('readable')) != bool(b.get('readable')):
                ctx.fail('result.inputs.sources entry for %r differs from decision' % a.get('label'))
            resolved = ctx.resolve(b.get('path'))
            if b.get('readable') and resolved is not None:
                if a.get('chars') != len(resolved[2]):
                    ctx.fail('result.inputs.sources chars for %r mismatch' % a.get('label'))
    fields = result.get('contract_fields')
    outputs = result.get('outputs')
    if not isinstance(fields, list) or not isinstance(outputs, dict) \
            or sorted(outputs.keys()) != sorted(fields):
        ctx.fail('result.outputs / contract_fields inconsistent')


def check_summary(ctx, decision, audit, result, evidence, boundary, summary):
    inner = result.get('result') or {}
    scope = decision.get('scope') or {}
    version = decision.get('version') or {}
    deliverable = decision.get('deliverable') or {}
    ambiguity = decision.get('ambiguity') or {}
    counts = boundary.get('counts') or {}
    checks = audit.get('checks') or []
    passed = sum(1 for check in checks if check.get('pass'))
    names = sorted(DELIVERABLES)
    lines = [line.rstrip('\n') for line in (summary or '').splitlines()]
    first = '# 任务边界小结（case_id=%s / turn_id=%s）' % (
        decision.get('case_id'), decision.get('turn_id'))
    if not lines or lines[0] != first:
        ctx.fail('summary.md header mismatch')
    expected = {
        '- 动作：%s（%s）' % (inner.get('action'), decision.get('action_basis')): 'action',
        '- 对象：%s（%s）' % (inner.get('object'), decision.get('object_basis')): 'object',
        '- 版本：%s（%s）' % (version.get('selected'), version.get('basis')): 'version',
        '- 范围：%s [%s,%s)，计数 %s' % (scope.get('unit'), scope.get('start'),
                                        scope.get('end'), scope.get('count')): 'scope',
        '- 需澄清：%s' % ('是' if ambiguity.get('needed') else '否'): 'clarify',
        '- 交付形态：%s，最多 %s 段' % (deliverable.get('kind'),
                                        deliverable.get('max_paragraphs')): 'deliverable',
        '- 审计状态：%s' % audit.get('status'): 'status',
        '- 审计检查：%d/%d 通过，发现 %d 条' % (passed, len(checks),
                                                  len(audit.get('findings') or [])): 'checks',
        '- 受保护片段：%d 条（源文可定位 %d，响应中逐字保留 %d）' % (
            counts.get('protected_total', 0), counts.get('in_source', 0),
            counts.get('verbatim_in_response', 0)): 'protected',
        '- 证据行：%d 条，悬空锚点 %d 条' % (evidence.get('count', 0),
                                             evidence.get('dangling', 0)): 'evidence',
        '- 规则：%s' % ', '.join(decision.get('rules') or []): 'rules',
        '- 产物：%d 件（%s）' % (len(names), ', '.join(names)): 'artifacts',
    }
    for line in lines:
        if line.startswith('- 响应 '):
            match = re.match(r'^- 响应 (\d+) 字符，主源 (\d+) 字符$', line)
            if not match:
                ctx.fail('summary.md response line malformed: %r' % line)
            elif int(match.group(1)) != audit.get('response_chars') \
                    or int(match.group(2)) != audit.get('source_chars'):
                ctx.fail('summary.md response/source chars != audit')
            elif len((inner.get('text') or '')) != int(match.group(1)):
                ctx.fail('summary.md response chars != len(result.result.text)')
    present = set()
    for line in lines:
        for key, tag in expected.items():
            if line == key:
                present.add(tag)
    missing = sorted(set(expected.values()) - present)
    if missing:
        ctx.fail('summary.md lines missing or not matching: %s' % ', '.join(missing))


def check_protected_md(ctx, decision, boundary, protected_md):
    lines = [line.rstrip('\n') for line in (protected_md or '').splitlines()]
    scope = (boundary.get('scope') or {})
    counts = (boundary.get('counts') or {})
    head = '# 受保护内容清单（case_id=%s / turn_id=%s）' % (
        decision.get('case_id'), decision.get('turn_id'))
    if not lines or lines[0] != head:
        ctx.fail('protected.md header mismatch')
    want = ['- 动作：%s' % decision.get('action'),
            '- 授权范围：%s [%s,%s)' % (scope.get('unit'), scope.get('start'), scope.get('end')),
            '- 受保护片段：%d 条（源文可定位 %d，响应中逐字保留 %d）' % (
                counts.get('protected_total', 0), counts.get('in_source', 0),
                counts.get('verbatim_in_response', 0))]
    for item in want:
        if item not in lines:
            ctx.fail('protected.md missing line: %r' % item)
    rows = boundary.get('rows') or []
    table = [line for line in lines if line.startswith('| B')]
    if len(table) != len(rows):
        ctx.fail('protected.md table rows=%d != boundary.rows=%d' % (len(table), len(rows)))
    for row, line in zip(rows, table):
        cell = (row.get('text') or '').replace('|', '\\|').replace('\r', ' ').replace('\n', ' ')
        expected = '| %s | %s | %s | [%s,%s) | %s | %s | %s |' % (
            row.get('id'), row.get('kind'), row.get('source'), row.get('start'),
            row.get('end'), '是' if row.get('in_source') else '否',
            '是' if row.get('kept') else '否', cell)
        if line != expected:
            ctx.fail('protected.md row differs from boundary for %s' % row.get('id'))


def check_run_log(ctx, decision, audit, result, run_log):
    if run_log.get('status') != result.get('status'):
        ctx.fail('run-log.status != result.status')
    want_exit = 0 if result.get('status') == 'ok' else 4
    if run_log.get('exit_code') != want_exit:
        ctx.fail('run-log.exit_code=%r != %r' % (run_log.get('exit_code'), want_exit))
    if run_log.get('schema_version') != '1.1':
        ctx.fail('run-log.schema_version=%r' % run_log.get('schema_version'))
    if run_log.get('network') is not False or run_log.get('clock') is not False \
            or run_log.get('random') is not False:
        ctx.fail('run-log flags network/clock/random must all be false')
    steps = run_log.get('steps') or []
    names = [step.get('name') for step in steps]
    if names != ['plan', 'audit', 'result', 'artifacts', 'manifest']:
        ctx.fail('run-log.steps names=%r' % names)
    else:
        want_plan = 4 if (decision.get('ambiguity') or {}).get('needed') else 0
        want_audit = 0 if audit.get('status') == 'ok' else 4
        if steps[0].get('rc') != want_plan:
            ctx.fail('run-log plan rc=%r != %r' % (steps[0].get('rc'), want_plan))
        if steps[1].get('rc') != want_audit:
            ctx.fail('run-log audit rc=%r != %r' % (steps[1].get('rc'), want_audit))
        if steps[2].get('rc') != 0:
            ctx.fail('run-log result rc=%r != 0' % steps[2].get('rc'))
        if steps[3].get('rc') != 0 or steps[4].get('rc') != 0:
            ctx.fail('run-log artifacts/manifest rc must be 0')
        if steps[0].get('output') != 'decision.json' or steps[1].get('output') != 'audit.json' \
                or steps[2].get('output') != 'result.json' \
                or steps[4].get('output') != 'manifest.json':
            ctx.fail('run-log step output names mismatch')
    if run_log.get('counts') != (result.get('counts') or {}):
        ctx.fail('run-log.counts != result.counts')
    inputs = run_log.get('inputs') or []
    roles = [item.get('role') for item in inputs]
    if roles.count('request') != 1 or roles.count('response') != 1:
        ctx.fail('run-log.inputs must hold exactly one request and one response')
    decl_sources = decision.get('sources') or []
    for item in inputs:
        role = item.get('role')
        if role == 'request':
            text = decision.get('request') or ''
            if item.get('chars') != len(text) or item.get('sha256') != sha_text(text):
                ctx.fail('run-log request input hash/chars mismatch')
        elif role == 'response':
            text = (result.get('result') or {}).get('text') or ''
            if item.get('chars') != len(text) or item.get('sha256') != sha_text(text):
                ctx.fail('run-log response input hash/chars mismatch')
        elif role == 'source':
            label = item.get('label')
            source = next((s for s in decl_sources if s.get('label') == label), None)
            if source is None:
                ctx.fail('run-log source input %r not in decision.sources' % label)
                continue
            resolved = ctx.resolve(source.get('path'))
            if resolved is None:
                ctx.fail('run-log source %r file not found' % label)
                continue
            if item.get('chars') != len(resolved[2]) \
                    or item.get('sha256') != sha_bytes(resolved[1]):
                ctx.fail('run-log source input %r hash/chars mismatch' % label)
        elif role == 'source_missing':
            label = item.get('label')
            source = next((s for s in decl_sources if s.get('label') == label), None)
            if source is None:
                ctx.fail('run-log source_missing %r not in decision.sources' % label)
            elif source.get('readable'):
                ctx.fail('run-log source_missing %r is marked readable' % label)
            elif not any(m.get('label') == label
                         for m in (decision.get('missing_sources') or [])):
                ctx.fail('run-log source_missing %r not in decision.missing_sources' % label)
        else:
            ctx.fail('run-log unknown input role: %r' % role)
    if len([i for i in inputs if i.get('role') in ('source', 'source_missing')]) \
            != len(decl_sources):
        ctx.fail('run-log source inputs count != decision.sources count')
    if run_log.get('quote_label') != (result.get('inputs') or {}).get('quote_label'):
        ctx.fail('run-log.quote_label != result.inputs.quote_label')
    artifacts = run_log.get('artifacts') or []
    if [item.get('name') for item in artifacts] != sorted(CORE):
        ctx.fail('run-log.artifacts names=%r != %r'
                 % ([item.get('name') for item in artifacts], sorted(CORE)))
    for item in artifacts:
        path = ctx.path(item.get('name') or '')
        if not os.path.isfile(path):
            ctx.fail('run-log lists missing artifact %r' % item.get('name'))
            continue
        with open(path, 'rb') as handle:
            raw = handle.read()
        if item.get('sha256') != sha_bytes(raw) or item.get('bytes') != len(raw):
            ctx.fail('run-log hash/bytes mismatch for %s' % item.get('name'))


def check_manifest(ctx, manifest):
    files = manifest.get('files') or []
    expected_names = sorted(list(CORE) + ['run-log.json'])
    if manifest.get('file_count') != len(expected_names):
        ctx.fail('manifest.file_count=%r != %d' % (manifest.get('file_count'), len(expected_names)))
    if [item.get('name') for item in files] != expected_names:
        ctx.fail('manifest.files names=%r != %r'
                 % ([item.get('name') for item in files], expected_names))
    for item in files:
        path = ctx.path(item.get('name') or '')
        if not os.path.isfile(path):
            ctx.fail('manifest lists missing artifact %r' % item.get('name'))
            continue
        with open(path, 'rb') as handle:
            raw = handle.read()
        if item.get('sha256') != sha_bytes(raw) or item.get('bytes') != len(raw):
            ctx.fail('manifest hash/bytes mismatch for %s' % item.get('name'))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', default='/app/output', help='directory holding the ten artefacts')
    parser.add_argument('--root', default='.', help='prefix for relative source paths')
    args = parser.parse_args(argv)

    ctx = Checker(args.out, args.root)
    for name in DELIVERABLES:
        if not os.path.isfile(ctx.path(name)):
            ctx.fail('missing artifact: %s' % name)
    decision = ctx.load_json('decision.json')
    audit = ctx.load_json('audit.json')
    result = ctx.load_json('result.json')
    evidence = ctx.load_json('evidence.json')
    boundary = ctx.load_json('boundary.json')
    plan = ctx.load_json('plan.json')
    run_log = ctx.load_json('run-log.json')
    manifest = ctx.load_json('manifest.json')
    summary = ctx.load_text('summary.md')
    protected_md = ctx.load_text('protected.md')
    objs = (decision, audit, result, evidence, boundary, plan, run_log, manifest)
    if any(not isinstance(obj, dict) for obj in objs):
        for problem in ctx.problems:
            print(' - %s' % problem)
        print('problems: %d' % len(ctx.problems))
        return 1

    check_chain(ctx, decision, audit, result, evidence, boundary, plan, run_log, manifest)
    check_status(ctx, decision, audit, result)
    check_decision(ctx, decision)
    check_plan(ctx, decision, plan)
    response = (result.get('result') or {}).get('text') or ''
    check_boundary(ctx, decision, boundary, response)
    check_evidence(ctx, decision, result, evidence)
    check_result_extras(ctx, decision, audit, result, evidence, boundary)
    if summary is not None:
        check_summary(ctx, decision, audit, result, evidence, boundary, summary)
    if protected_md is not None:
        check_protected_md(ctx, decision, boundary, protected_md)
    check_run_log(ctx, decision, audit, result, run_log)
    check_manifest(ctx, manifest)

    for problem in ctx.problems:
        print(' - %s' % problem)
    print('problems: %d' % len(ctx.problems))
    return 1 if ctx.problems else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
