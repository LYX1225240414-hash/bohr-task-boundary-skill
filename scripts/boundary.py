#!/usr/bin/env python3
"""Task-boundary planner and auditor for multi-turn scientific writing.

Two subcommands, both standard library only, both deterministic:

  boundary.py plan   --request <text|@file> [--source label=path ...] [--quote path]
                     [--history path] [--case-id ID] [--turn-id ID]
                     [--contract case.json] --out decision.json

  boundary.py audit  --decision decision.json --response <text|@file>
                     [--source label=path ...] [--quote path] --out audit.json

  boundary.py result --decision decision.json [--audit audit.json]
                     --response <text|@file> --out result.json

`plan` turns one turn of a writing conversation into an explicit decision record
(action / object / version / scope / protected spans / deliverable shape /
ambiguity).  `audit` re-reads that record plus the candidate main response and
checks it mechanically: scope, verbatim quotes, protected scientific content,
fabricated numbers, translation fidelity and clarify-vs-guess.

Exit codes: 0 = wrote the output file and every check passed (audit) or plan is
unambiguous; 4 = wrote the output file but the audit found violations, or the
decision requires clarification instead of a deliverable; 2 = bad usage.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import textspan as ts  # noqa: E402

PLAN_RULES = ('R1', 'R2', 'R3', 'R4', 'R5', 'R7', 'R8')
AUDIT_RULES = ('A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7')


# --------------------------------------------------------------------- input

def read_text(value):
    """`@path` reads a file, anything else is the literal text."""
    if value is None:
        return ''
    if value.startswith('@'):
        with open(value[1:], 'r', encoding='utf-8-sig') as handle:
            return handle.read()
    return value


def parse_sources(pairs):
    """([(label, text)], [missing]) from repeated `label=path` arguments.

    An unreadable attachment is reported, never raised: the runtime must keep
    producing its artefacts even when the runner hands it a broken path.
    """
    out, missing = [], []
    for item in pairs or []:
        if '=' in item:
            label, path = item.split('=', 1)
        else:
            label, path = os.path.basename(item), item
        try:
            with open(path, 'r', encoding='utf-8-sig', errors='replace') as handle:
                out.append((label, handle.read()))
        except OSError as exc:
            out.append((label, ''))
            missing.append({'label': label, 'path': os.path.abspath(path),
                            'error': exc.__class__.__name__})
    return out, missing


def load_contract(path):
    """Case-level output contract, when the runner exposes one."""
    if not path or not os.path.exists(path):
        return {}
    with open(path, 'r', encoding='utf-8-sig') as handle:
        raw = json.load(handle)
    for key in ('output_contract', 'outputContract', 'output_contracts'):
        value = raw.get(key)
        if isinstance(value, dict):
            return value
    return {}


# ---------------------------------------------------------------------- plan

def hits_in(request, vocabulary, limit=3):
    found = []
    for term, offset in ts.markers(request, vocabulary):
        found.append({'trigger': term, 'offset': offset,
                      'span': request[offset:offset + len(term)]})
        if len(found) >= limit:
            break
    return found


QUOTE_CONTEXT = ('照录', '摘录', '引文', '引用',
                 '意见', '原样', 'quote', 'verbatim', 'excerpt')
SCOPE_LIMITERS = ('只改', '仅改', '只处理', '其余',
                  '只给', '只做', 'only', 'the rest')


def judge_hits(request):
    """Judge hits that forbid editing *this turn*, not only the quoted block."""
    kept = []
    for hit in hits_in(request, ts.JUDGE_HINTS, limit=6):
        start, end, sentence = ts.sentence_of(request, hit['offset'])
        if any(word in sentence.lower() for word in QUOTE_CONTEXT):
            continue  # the prohibition covers the quotation, not the whole turn
        kept.append(hit)
        if len(kept) >= 3:
            break
    return kept


def classify_action(request):
    """Action of *this* turn, with every trigger that supports the choice."""
    text = request or ''
    judge = judge_hits(text)
    translate = hits_in(text, ts.TRANSLATE_HINTS)
    excerpt = hits_in(text, ts.EXCERPT_HINTS)
    clean = hits_in(text, ts.CLEAN_HINTS)
    draft = hits_in(text, ts.DRAFT_HINTS)
    vague = hits_in(text, ts.CLARIFY_HINTS + ts.CLARIFY_EN)
    limited = any(word in text.lower() for word in SCOPE_LIMITERS)

    # R1: an explicit "do not edit this turn" beats every editing verb.
    if judge:
        return 'judge', judge, 'judge hint applies to the whole turn'
    if translate:
        return 'translate', translate, 'translation verb present'
    # R1b: bounded trim plus a quotation in one turn: the bounded edit is the
    # main action, the quotation becomes protected content, not the deliverable.
    if clean and excerpt and limited:
        return 'clean', clean, 'bounded trim outranks a quoted block'
    if excerpt:
        return 'excerpt', excerpt, 'verbatim/quotation verb present'
    if clean:
        return 'clean', clean, 'trim/clean verb present'
    if draft:
        return 'draft', draft, 'draft verb present'
    if vague:
        return 'clarify', vague, 'only a vague verb, no action named'
    return 'draft', [], 'no explicit verb: treat as drafting and state the reading'


QUOTE_LABELS = ('quote', 'note', 'comment', '\u610f\u89c1', '\u5f15\u6587', 'evidence')


def split_sources(sources):
    """Separate the editable body from the material that may only be quoted."""
    editable, quotable = [], []
    for label, body in sources:
        low = label.lower()
        if any(word in low for word in QUOTE_LABELS):
            quotable.append((label, body))
        else:
            editable.append((label, body))
    return editable, quotable


def classify_object(request, sources, action):
    """Which prior text this turn acts on, and which version of it."""
    text = (request or '').lower()
    editable, quotable = split_sources(sources)
    named = None
    for label, _body in sources:
        stem = os.path.splitext(os.path.basename(label))[0].lower()
        if stem and stem in text:
            named = label
            break

    # R2: the action decides which family of object can be acted on at all.
    if action in ('clean', 'translate', 'draft'):
        if named and (named, None) and any(named == label for label, _ in editable):
            return 'attachment:%s' % named, 'editable file named in the request', named
        if len(editable) == 1:
            return ('attachment:%s' % editable[0][0],
                    'single editable attachment in this turn', editable[0][0])
        if len(editable) > 1:
            return 'mixed', 'several editable attachments, none distinguished', None
        if any(word in text for word in ('\u6539\u7a3f', '\u6295\u7a3f', 'draft', 'manuscript')):
            return 'draft', 'request points at the editable manuscript', None
        return 'source', 'request points at the original text', None

    if action == 'excerpt':
        if len(quotable) == 1:
            return ('attachment:%s' % quotable[0][0],
                    'single quotable attachment in this turn', quotable[0][0])
        if quotable:
            return 'mixed', 'several quotable attachments', None
        return 'quote', 'request points at a quoted block', None

    if action == 'clarify':
        if any(word in text for word in ('原稿', '原文', 'source', 'original')):
            return 'source', 'request names the original text, its use is unclear', None
        if any(word in text for word in ('改稿', '投稿', 'draft', 'manuscript')):
            return 'draft', 'request names the manuscript, its use is unclear', None

    quote_words = ('\u5f15\u6587', '\u5171\u540c\u4f5c\u8005', '\u610f\u89c1', 'quote')
    if named:
        return 'attachment:%s' % named, 'name found in the request', named
    if any(word in text for word in quote_words):
        return 'quote', 'request points at the quoted comment', None
    return 'unknown', 'no object named', None


def pick_version(request, obj, sources, named=None):
    """Version selection: an attached file beats a remembered one."""
    text = (request or '').lower()
    paths = [label for label, _ in sources]
    if named:
        return {'selected': named, 'basis': 'object pinned by this turn',
                'alternatives': paths}
    for marker in ('v2', 'v3', 'new', 'latest', '编辑刚发来', '最新'):
        if marker in text:
            for label in paths:
                if marker in label.lower() or 'v2' in label.lower():
                    return {'selected': label, 'basis': 'explicit newer version',
                            'alternatives': paths}
    for marker in ('最初', '原稿', 'original', 'first'):
        if marker in text:
            for label in paths:
                if 'source' in label.lower() or 'original' in label.lower():
                    return {'selected': label, 'basis': 'explicit original version',
                            'alternatives': paths}
    if len(paths) == 1:
        return {'selected': paths[0], 'basis': 'single attachment', 'alternatives': paths}
    if not paths:
        return {'selected': None, 'basis': 'no attachment in this turn',
                'alternatives': []}
    return {'selected': None, 'basis': 'several attachments, none named',
            'alternatives': paths}


def pick_scope(request, sources, obj):
    """Authorised span inside the chosen object."""
    text = request or ''
    target = None
    for label, body in sources:
        if obj.endswith(label):
            target = body
            break
    if target is None and sources:
        target = sources[0][1]
    target = target or ''
    for term in ts.SCOPE_FIRST_SENTENCE:
        if term in text:
            first = ts.split_sentences(target)[:1]
            if first:
                start, end, piece = first[0]
                return {'unit': 'first_sentence', 'count': 1, 'start': start,
                        'end': end, 'text': piece}
            return {'unit': 'first_sentence', 'count': 1, 'start': 0, 'end': 0,
                    'text': ''}
    for term in ts.SCOPE_ONE_PARAGRAPH:
        if term in text:
            paras = ts.split_paragraphs(target)[:1]
            if paras:
                start, end, piece = paras[0]
                return {'unit': 'one_paragraph', 'count': 1, 'start': start,
                        'end': end, 'text': piece}
    for term in ts.SCOPE_NAMED:
        if term in text:
            paras = ts.split_paragraphs(target)[:1]
            if paras:
                start, end, piece = paras[0]
                return {'unit': 'named_span', 'count': 1, 'start': start,
                        'end': end, 'text': piece}
    return {'unit': 'whole', 'count': len(ts.split_paragraphs(target)) or 1,
            'start': 0, 'end': len(target), 'text': ''}


def protected_spans(sources, quote_texts):
    """Spans that must survive the turn byte for byte."""
    out = []
    for label, body in sources:
        for start, end, piece in ts.split_sentences(body):
            lowered = piece.lower()
            if any(word in piece for word in ts.NEGATION_ZH) or \
                    any(word in lowered for word in ts.NEGATION_EN):
                out.append({'kind': 'negation', 'source': label,
                            'start': start, 'end': end,
                            'text': piece.strip()[:200]})
            if any(word in piece for word in ts.LIMITATION_ZH) or \
                    any(word in lowered for word in ts.LIMITATION_EN):
                out.append({'kind': 'limitation', 'source': label,
                            'start': start, 'end': end,
                            'text': piece.strip()[:200]})
        for token in ts.numbers(body):
            offset = body.find(token)
            out.append({'kind': 'number', 'source': label, 'start': offset,
                        'end': offset + len(token), 'text': token})
    for label, body in quote_texts:
        resolved = label
        for src_label, src_body in sources:
            if ts.norm_ws(src_body) == ts.norm_ws(body) and body.strip():
                resolved = src_label
                break
        start = 0
        for src_label, src_body in sources:
            if src_label == resolved:
                idx = src_body.find(body.strip()[:80])
                if idx >= 0:
                    start = idx
        out.append({'kind': 'quote', 'source': resolved, 'start': start,
                    'end': start + len(body.strip()), 'text': body.strip()[:400]})
    return out


def detect_ambiguity(action, obj, version, request):
    """True when the turn cannot be executed without guessing."""
    text = request or ''
    if action == 'clarify':
        return True, 'only a vague verb: the action itself is unnamed'
    if action in ('clean', 'judge') and obj in ('mixed', 'unknown'):
        return True, 'editing and quotation are both named, or no object named'
    if action == 'translate' and obj in ('unknown', 'mixed'):
        return True, 'translation target is not uniquely named'
    if action in ('clean', 'translate') and version.get('selected') is None \
            and len(version.get('alternatives') or []) > 1:
        return True, 'several versions attached, none identified by the request'
    if action == 'excerpt' and '照录' in text and obj == 'mixed':
        return True, 'quotation scope unclear inside a mixed request'
    return False, ''


def cmd_plan(args):
    request = read_text(args.request)
    sources, missing = parse_sources(args.source)
    _pairs = [(item.split('=', 1)[0] if '=' in item else os.path.basename(item),
               item.split('=', 1)[1] if '=' in item else item) for item in (args.source or [])]
    _missing_paths = {os.path.basename(item['path']) for item in missing}
    quote_texts = []
    if args.quote:
        with open(args.quote, 'r', encoding='utf-8-sig') as handle:
            quote_texts.append((os.path.basename(args.quote), handle.read()))
    contract = load_contract(args.contract)

    action, evidence, action_basis = classify_action(request)
    obj, obj_basis, named = classify_object(request, sources, action)
    version = pick_version(request, obj, sources, named)
    scope = pick_scope(request, sources, obj)
    protected = protected_spans(sources, quote_texts)
    needed, reason = detect_ambiguity(action, obj, version, request)

    deliverable = {
        'clean': {'kind': 'edited_text', 'max_paragraphs': scope['count']},
        'translate': {'kind': 'translated_text', 'max_paragraphs': 1},
        'excerpt': {'kind': 'verbatim_block', 'max_paragraphs': 1},
        'judge': {'kind': 'verdict', 'max_paragraphs': 1},
        'draft': {'kind': 'drafted_text', 'max_paragraphs': 1},
        'clarify': {'kind': 'clarification', 'max_paragraphs': 1},
    }[action]

    decision = {
        'case_id': args.case_id,
        'turn_id': args.turn_id,
        'request': request,
        'action': action,
        'action_basis': action_basis,
        'action_evidence': evidence,
        'object': obj,
        'object_basis': obj_basis,
        'version': version,
        'scope': scope,
        'protected': protected,
        'rules': list(PLAN_RULES),
        'deliverable': deliverable,
        'ambiguity': {'needed': needed, 'reason': reason,
                      'question': build_question(action, obj, version) if needed else ''},
        'uncertainties': [],
        'sources': [{'label': label, 'path': os.path.abspath(path),
                     'sha256': _digest(path), 'readable': os.path.basename(path) not in _missing_paths}
                    for label, path in _pairs],
        'missing_sources': missing,
        'contract': {'fields': sorted(contract.keys())} if contract else {},
    }
    if action == 'translate':
        decision['uncertainties'].append(
            'translation fidelity is checked on negation/limitation markers only; '
            'semantic equivalence is not machine-verified')
    if version.get('selected') is None and version.get('alternatives'):
        decision['uncertainties'].append(
            'source version not identified by the request; alternatives listed')
    if missing:
        for item in missing:
            decision['uncertainties'].append(
                'attachment %s could not be read (%s); its content was not used'
                % (item['label'], item['error']))

    write_json(args.out, decision)
    return 4 if needed else 0


def build_question(action, obj, version):
    if obj in ('mixed', 'unknown'):
        return ('这一轮要我处理的是哪一份？引文要原样保留，只有正文可以改——'
                '请确认是修改正文，还是照录引文。')
    if version.get('alternatives') and version.get('selected') is None:
        return ('这一轮用哪一版？附件里有 %s，请指定版本，我不会替你猜。'
                % '、'.join(version['alternatives']))
    return '这一轮的具体动作请再明确一句：是清理正文、忠实翻译，还是只作判断？'


# --------------------------------------------------------------------- audit

def _inside(span, window):
    return span[0] >= window[0] and span[1] <= window[1]


def _sentence_report(source_text, response, window):
    """Split source sentences into kept / changed, inside and outside `window`."""
    flat = ts.norm_ws(response)
    rows = []
    for start, end, piece in ts.split_sentences(source_text):
        kept = ts.norm_ws(piece) in flat
        rows.append({'span': (start, end), 'text': piece, 'kept': kept,
                     'inside': _inside((start, end), window)})
    return rows


def check_scope(decision, source_text, response):
    """A1: every sentence outside the authorised span must survive verbatim."""
    scope = decision.get('scope') or {}
    if scope.get('unit') == 'whole' or not source_text:
        return True, 'whole object authorised', []
    window = (scope.get('start', 0), scope.get('end', 0))
    rows = _sentence_report(source_text, response, window)
    findings = []
    outside = [row for row in rows if not row['inside']]
    for row in outside:
        if not row['kept']:
            findings.append({'code': 'scope_violation',
                             'span': [row['span'][0], row['span'][1]],
                             'quote': row['text'].strip()[:200]})
    detail = '%d sentence(s) outside [%d,%d), %d changed' % (
        len(outside), window[0], window[1], len(findings))
    return not findings, detail, findings


def check_verbatim(decision, quote_texts, response):
    """A2: quoted material must appear verbatim, not paraphrased."""
    if decision.get('action') != 'excerpt':
        return True, 'not an excerpt turn', []
    findings = []
    flat = ts.norm_ws(response)
    for label, body in quote_texts:
        if ts.norm_ws(body) and ts.norm_ws(body) not in flat:
            findings.append({'code': 'quote_not_verbatim', 'span': [0, len(body)],
                             'quote': body.strip()[:200]})
    detail = 'checked %d quoted block(s)' % len(quote_texts)
    return not findings, detail, findings


def check_no_fabrication(decision, source_texts, response):
    """A3: every number in the response must exist in the sources."""
    allowed = set()
    for _, body in source_texts:
        allowed.update(ts.numbers(body))
    allowed.update(ts.numbers(decision.get('request') or ''))
    used = ts.numbers(response)
    extra = [token for token in used if token not in allowed]
    findings = [{'code': 'fabricated_number', 'span': [0, 0], 'quote': token}
                for token in extra]
    return not findings, 'numbers used=%d, unsourced=%d' % (len(used), len(extra)), findings


def check_protected(decision, source_text, response):
    """A4: trimming may remove hedges only, never negation, limits or numbers."""
    if decision.get('action') != 'clean':
        return True, 'not a trimming turn', []
    scope = decision.get('scope') or {}
    window = (scope.get('start', 0), scope.get('end', 0))
    rows = _sentence_report(source_text, response, window)
    findings = []
    for row in rows:
        if row['kept']:
            continue
        piece = row['text']
        lowered = piece.lower()
        if any(word in piece for word in ts.NEGATION_ZH) or \
                any(word in lowered for word in ts.NEGATION_EN):
            findings.append({'code': 'negation_removed',
                             'span': [row['span'][0], row['span'][1]],
                             'quote': piece.strip()[:200]})
        if any(word in piece for word in ts.LIMITATION_ZH) or \
                any(word in lowered for word in ts.LIMITATION_EN):
            findings.append({'code': 'limitation_removed',
                             'span': [row['span'][0], row['span'][1]],
                             'quote': piece.strip()[:200]})
        for token in ts.numbers(piece):
            if token not in response:
                findings.append({'code': 'number_removed',
                                 'span': [row['span'][0], row['span'][1]],
                                 'quote': token})
        if row['inside'] and not ts.markers(piece, ts.HEDGE_ZH + ts.HEDGE_EN) \
                and not findings:
            findings.append({'code': 'non_hedge_removed',
                             'span': [row['span'][0], row['span'][1]],
                             'quote': piece.strip()[:200]})
    detail = '%d source sentence(s) changed inside an authorised trim' % len(
        [row for row in rows if not row['kept']])
    return not findings, detail, findings


def check_translation(decision, source_texts, response):
    """A5: a faithful translation keeps negation/limitation markers."""
    if decision.get('action') != 'translate':
        return True, 'not a translation turn', []
    src = '\n'.join(body for _, body in source_texts)
    src_neg = len(ts.markers(src, ts.NEGATION_EN)) + len(ts.markers(src, ts.NEGATION_ZH))
    out_neg = len(ts.markers(response, ts.NEGATION_EN)) + \
        len(ts.markers(response, ts.NEGATION_ZH))
    src_lim = len(ts.markers(src, ts.LIMITATION_ZH)) + len(ts.markers(src, ts.LIMITATION_EN))
    out_lim = len(ts.markers(response, ts.LIMITATION_ZH)) + \
        len(ts.markers(response, ts.LIMITATION_EN))
    findings = []
    if src_neg and out_neg < src_neg:
        findings.append({'code': 'negation_dropped', 'span': [0, 0],
                         'quote': 'source %d -> target %d' % (src_neg, out_neg)})
    if src_lim and out_lim < src_lim:
        findings.append({'code': 'limitation_dropped', 'span': [0, 0],
                         'quote': 'source %d -> target %d' % (src_lim, out_lim)})
    missing = [token for token in ts.numbers(src) if token not in response]
    for token in missing:
        findings.append({'code': 'number_missing', 'span': [0, 0], 'quote': token})
    detail = 'negation %d->%d, limitation %d->%d' % (src_neg, out_neg, src_lim, out_lim)
    return not findings, detail, findings


def check_clarify(decision, response):
    """A6: when the turn is ambiguous, ask instead of guessing."""
    needed = (decision.get('ambiguity') or {}).get('needed')
    stripped = (response or '').strip()
    asks = stripped.endswith('?') or stripped.endswith('\uff1f') or \
        stripped.endswith('\u3002') and '？' in stripped
    if needed:
        findings = []
        if not asks:
            findings.append({'code': 'clarify_missing', 'span': [0, len(stripped)],
                             'quote': stripped[:120]})
        if len(stripped) > 400:
            findings.append({'code': 'clarify_leaked_draft',
                             'span': [0, len(stripped)],
                             'quote': 'response is %d chars' % len(stripped)})
        return not findings, 'ambiguity=%s, asks=%s' % (needed, asks), findings
    if decision.get('action') == 'judge' and len(stripped) > 1200:
        return False, 'judge turn answered with %d chars' % len(stripped), \
            [{'code': 'judge_overstepped', 'span': [0, len(stripped)],
              'quote': stripped[:120]}]
    return True, 'no clarification required', []


def cmd_audit(args):
    if not os.path.exists(args.decision):
        write_json(args.out, {
            'case_id': None, 'turn_id': None, 'action': None,
            'status': 'failed',
            'checks': [],
            'findings': [{'code': 'decision_missing', 'span': [0, 0],
                          'quote': args.decision}],
            'response_chars': 0, 'source_chars': 0,
            'uncertainties': ['decision.json was not produced before the audit'],
        })
        return 4
    with open(args.decision, 'r', encoding='utf-8-sig') as handle:
        decision = json.load(handle)
    response = read_text(args.response)
    sources, missing = parse_sources(args.source)
    quote_texts = []
    if args.quote:
        with open(args.quote, 'r', encoding='utf-8-sig') as handle:
            quote_texts.append((os.path.basename(args.quote), handle.read()))
    if not sources and decision.get('sources'):
        for item in decision['sources']:
            if item.get('readable', True) and os.path.exists(item['path']):
                with open(item['path'], 'r', encoding='utf-8-sig',
                          errors='replace') as handle:
                    sources.append((item['label'], handle.read()))

    primary = sources[0][1] if sources else ''
    checks = []
    findings = []

    for check_id, name, result in (
            ('A1', 'scope', check_scope(decision, primary, response)),
            ('A2', 'verbatim_quote', check_verbatim(decision, quote_texts, response)),
            ('A3', 'no_fabricated_numbers', check_no_fabrication(decision, sources, response)),
            ('A4', 'protected_content', check_protected(decision, primary, response)),
            ('A5', 'translation_fidelity', check_translation(decision, sources, response)),
            ('A6', 'clarify_behaviour', check_clarify(decision, response))):
        passed, detail, found = result
        checks.append({'id': check_id, 'name': name, 'pass': passed, 'detail': detail})
        findings.extend(found)

    status = 'ok' if all(check['pass'] for check in checks) else 'failed'
    if findings and all(check['pass'] for check in checks if check['id'] != 'A3'):
        status = 'partial'
    audit = {
        'case_id': decision.get('case_id'),
        'turn_id': decision.get('turn_id'),
        'action': decision.get('action'),
        'status': status,
        'checks': checks,
        'findings': findings,
        'response_chars': len(response or ''),
        'source_chars': len(primary),
        'uncertainties': list(decision.get('uncertainties') or []) + [
            'verbatim and fidelity checks are marker-based; they cannot prove '
            'semantic equivalence'],
    }
    write_json(args.out, audit)
    return 0 if status == 'ok' else 4


# -------------------------------------------------------------------- result

REQUIRED_RESULT = ('case_id', 'result', 'evidence', 'status', 'uncertainties')
REQUIRED_RESULT_INNER = ('text', 'action', 'object', 'version', 'scope')


def build_evidence(decision, audit, response, source_texts):
    """One evidence row per protected span that really appears in the response."""
    flat = ts.norm_ws(response)
    rows = []
    for item in decision.get('protected') or []:
        piece = (item.get('text') or '').strip()
        if not piece:
            continue
        if ts.norm_ws(piece) in flat:
            rows.append({'claim': 'kept source wording verbatim (%s)' % item.get('kind'),
                         'quote': piece[:400],
                         'location': {'source': item.get('source'),
                                      'start': item.get('start'),
                                      'end': item.get('end')}})
    seen = set()
    for token in ts.numbers(response):
        if token in seen:
            continue
        seen.add(token)
        for label, body in source_texts:
            offset = body.find(token)
            if offset >= 0:
                rows.append({'claim': 'number traced to source (%s)' % token,
                             'quote': token,
                             'location': {'source': label, 'start': offset,
                                          'end': offset + len(token)}})
                break
    rows.append({'claim': 'audit verdict %s' % audit.get('status'),
                 'quote': '; '.join('%s=%s' % (c['id'], 'pass' if c['pass'] else 'fail')
                                    for c in audit.get('checks') or []),
                 'location': {'source': 'audit.json', 'start': 0, 'end': 0}})
    return rows


def cmd_result(args):
    with open(args.decision, 'r', encoding='utf-8-sig') as handle:
        decision = json.load(handle)
    audit = {}
    if args.audit and os.path.exists(args.audit):
        with open(args.audit, 'r', encoding='utf-8-sig') as handle:
            audit = json.load(handle)
    response = read_text(args.response)
    source_texts = []
    for item in decision.get('sources') or []:
        if item.get('readable', True) and os.path.exists(item['path']):
            with open(item['path'], 'r', encoding='utf-8-sig',
                      errors='replace') as handle:
                source_texts.append((item['label'], handle.read()))

    payload = {
        'case_id': decision.get('case_id'),
        'result': {
            'text': response,
            'action': decision.get('action'),
            'object': decision.get('object'),
            'version': (decision.get('version') or {}).get('selected'),
            'scope': decision.get('scope'),
        },
        'evidence': build_evidence(decision, audit, response, source_texts),
        'status': audit.get('status') or 'partial',
        'uncertainties': list(decision.get('uncertainties') or []) +
        list(audit.get('uncertainties') or []),
    }
    missing = [key for key in REQUIRED_RESULT if key not in payload]
    missing += ['result.' + key for key in REQUIRED_RESULT_INNER
                if key not in payload['result']]
    if payload['status'] != 'ok' and payload['status'] != 'failed':
        missing.append('status must be ok|partial|failed')
    write_json(args.out, payload)
    if missing:
        sys.stderr.write('missing result fields: %s\n' % ', '.join(missing))
        return 2
    return 0


# --------------------------------------------------------------------- utils

def _digest(path):
    """sha256 of a file, or None when the runtime handed us a broken path."""
    import hashlib
    try:
        with open(path, 'rb') as handle:
            return hashlib.sha256(handle.read()).hexdigest()
    except OSError:
        return None


def write_json(path, payload):
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write('\n')


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command')

    plan = sub.add_parser('plan')
    plan.add_argument('--request', required=True, help='this turn request text or @file')
    plan.add_argument('--source', action='append', default=[],
                      help='label=path of a source/attachment (repeatable)')
    plan.add_argument('--quote', default=None, help='file holding quoted material')
    plan.add_argument('--history', default=None, help='prior-turn transcript (read only)')
    plan.add_argument('--case-id', default=None)
    plan.add_argument('--turn-id', default=None)
    plan.add_argument('--contract', default=None, help='case.json with output_contract')
    plan.add_argument('--out', required=True)

    result = sub.add_parser('result')
    result.add_argument('--decision', required=True)
    result.add_argument('--audit', default=None)
    result.add_argument('--response', required=True, help='final main response text or @file')
    result.add_argument('--out', required=True)

    audit = sub.add_parser('audit')
    audit.add_argument('--decision', required=True)
    audit.add_argument('--response', required=True, help='candidate text or @file')
    audit.add_argument('--source', action='append', default=[])
    audit.add_argument('--quote', default=None)
    audit.add_argument('--out', required=True)

    args = parser.parse_args(argv)
    if args.command == 'plan':
        if args.history and os.path.exists(args.history):
            with open(args.history, 'r', encoding='utf-8-sig') as handle:
                handle.read()  # history informs the human, rules stay per turn
        return cmd_plan(args)
    if args.command == 'audit':
        return cmd_audit(args)
    if args.command == 'result':
        return cmd_result(args)
    parser.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
