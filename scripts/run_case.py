#!/usr/bin/env python3
"""Single-command entry for the task-boundary skill: one turn in, ten artefacts out.

    python3 scripts/run_case.py --input cases/C01/input.json \
        --response @/app/work/response.txt --out /app/output

or explicitly:

    python3 scripts/run_case.py --case-id C01 --turn-id T02 \
        --request "<this turn's request, verbatim>" \
        --source source=source.txt [--source note=coauthor-note.txt] \
        [--quote coauthor-note.txt] \
        --response @/app/work/response.txt --out /app/output

One invocation runs plan -> audit -> result -> derived artefacts -> manifest and
writes ten files into --out:

    result.json  decision.json  audit.json  evidence.json  boundary.json
    protected.md  plan.json  run-log.json  summary.md  manifest.json

Exit codes: 0 = written and audit status ok; 4 = written but audit failed/partial
or the turn needs a clarification question (not a crash); 2 = bad usage.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import artifacts as art  # noqa: E402
import boundary as bd  # noqa: E402

QUOTE_HINTS = ('quote', 'note', 'comment', '\u610f\u89c1', '\u5f15\u6587', 'evidence')
REQUEST_KEYS = ('request', 'user_message', 'message', 'prompt', 'text', 'content')
ATTACHMENT_KEYS = ('attachments', 'materials', 'files', 'sources')
CASE_KEYS = ('case_id', 'caseId', 'id')
TURN_KEYS = ('turn_id', 'turnId', 'turn')


def _slash(path):
    return path.replace('\\', '/')


def load_input(path):
    """Read a case/turn input.json; unknown layouts degrade to empty fields."""
    with open(path, 'r', encoding='utf-8-sig') as handle:
        spec = json.load(handle)
    if not isinstance(spec, dict):
        raise ValueError('input.json is not an object')
    base = os.path.dirname(path)
    info = {'case_id': None, 'turn_id': None, 'request': '', 'attachments': [],
            'quote': None}
    for key in CASE_KEYS:
        if isinstance(spec.get(key), (str, int)) and str(spec.get(key)).strip():
            info['case_id'] = str(spec[key])
            break
    for key in TURN_KEYS:
        if isinstance(spec.get(key), (str, int)) and str(spec.get(key)).strip():
            info['turn_id'] = str(spec[key])
            break
    for key in REQUEST_KEYS:
        value = spec.get(key)
        if isinstance(value, str) and value.strip():
            info['request'] = value
            break
    raw = None
    for key in ATTACHMENT_KEYS:
        if isinstance(spec.get(key), list):
            raw = spec[key]
            break
    for item in raw or []:
        if isinstance(item, str):
            name = item
            label = os.path.splitext(os.path.basename(item))[0]
        elif isinstance(item, dict):
            name = item.get('path') or item.get('file') or item.get('name') or ''
            label = item.get('label') or os.path.splitext(os.path.basename(name))[0]
        else:
            continue
        if not name:
            continue
        if os.path.isabs(name):
            full = _slash(name)
        elif base:
            full = _slash(os.path.join(base, name))
        else:
            full = _slash(name)
        info['attachments'].append((label, full))
    for label, full in info['attachments']:
        if any(word in label.lower() for word in QUOTE_HINTS):
            info['quote'] = full
            break
    return info


def _load_json(path):
    with open(path, 'r', encoding='utf-8-sig') as handle:
        return json.load(handle)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', default=None,
                        help='case/turn input.json: fills request, attachments, ids, quote')
    parser.add_argument('--request', default=None, help='request text or @file (overrides --input)')
    parser.add_argument('--source', action='append', default=[],
                        help='label=path of one attachment (repeatable; overrides --input attachments)')
    parser.add_argument('--quote', default=None, help='file that may only be quoted verbatim')
    parser.add_argument('--case-id', default=None)
    parser.add_argument('--turn-id', default=None)
    parser.add_argument('--contract', default=None, help='case.json carrying output_contract')
    parser.add_argument('--response', required=True, help='candidate main response: text or @file')
    parser.add_argument('--out', default='/app/output', help='output directory (ten artefacts)')
    args = parser.parse_args(argv)

    info = {'case_id': None, 'turn_id': None, 'request': '', 'attachments': [], 'quote': None}
    if args.input:
        try:
            info = load_input(args.input)
        except (OSError, ValueError) as exc:
            sys.stderr.write('input not readable: %s\n' % exc)
            return 2
    request = args.request if args.request is not None else info['request']
    if not request or not str(request).strip():
        sys.stderr.write('no request text: pass --request or --input with a request field\n')
        return 2
    case_id = args.case_id if args.case_id is not None else info['case_id']
    turn_id = args.turn_id if args.turn_id is not None else info['turn_id']
    if args.source:
        source_pairs = list(args.source)
    else:
        source_pairs = ['%s=%s' % (label, path) for label, path in info['attachments']]
    quote = args.quote if args.quote is not None else info['quote']
    quote_label = None
    if quote and os.path.exists(quote):
        quote_label = os.path.splitext(os.path.basename(quote))[0]
    quote_arg = quote if quote and os.path.exists(quote) else None

    try:
        response_text = bd.read_text(args.response)
        response_arg = args.response
        response_error = None
    except OSError as exc:
        response_text = ''
        response_arg = ''
        response_error = exc.__class__.__name__

    out_dir = args.out
    try:
        if not os.path.isdir(out_dir):
            os.makedirs(out_dir)
    except OSError as exc:
        sys.stderr.write('output directory not writable: %s\n' % exc)
        return 2

    decision_path = os.path.join(out_dir, 'decision.json')
    audit_path = os.path.join(out_dir, 'audit.json')
    result_path = os.path.join(out_dir, 'result.json')

    # step 1: plan
    rc_plan = bd.cmd_plan(argparse.Namespace(
        request=request, source=source_pairs, quote=quote_arg, history=None,
        case_id=case_id, turn_id=turn_id, contract=args.contract, out=decision_path))

    # step 2: audit
    rc_audit = bd.cmd_audit(argparse.Namespace(
        decision=decision_path, response=response_arg, source=source_pairs,
        quote=quote_arg, out=audit_path))

    # step 3: result (base payload, enriched later)
    rc_result = bd.cmd_result(argparse.Namespace(
        decision=decision_path, audit=audit_path, response=response_arg,
        out=result_path))

    decision = _load_json(decision_path)
    audit = _load_json(audit_path)
    result = _load_json(result_path)

    # exception handling that only shows up after all three steps ran
    notes = []
    if quote and quote_arg is None:
        notes.append('quote file %s could not be read; no quoted block protected'
                     % os.path.basename(quote))
    if response_error:
        notes.append('response could not be read (%s); audited as an empty response'
                     % response_error)
    _, missing_now = bd.parse_sources(source_pairs)

    if missing_now:
        for item in missing_now:
            if not any(item['label'] in note for note in notes):
                notes.append('attachment %s could not be read (%s); its content was not used'
                             % (item['label'], item['error']))
    if notes:
        decision.setdefault('uncertainties', [])
        for note in notes:
            if note not in decision['uncertainties']:
                decision['uncertainties'].append(note)
        if quote and quote_arg is None:
            decision['uncertainties'].append('missing_quote: %s' % os.path.basename(quote))
        art.write_json(decision_path, decision)
        audit.setdefault('uncertainties', [])
        result.setdefault('uncertainties', [])
        for note in notes:
            if note not in audit['uncertainties']:
                audit['uncertainties'].append(note)
            if note not in result['uncertainties']:
                result['uncertainties'].append(note)

    if (decision.get('missing_sources') or []) and audit.get('status') == 'ok':
        audit['status'] = 'partial'
        msg = 'status downgraded to partial: %d attachment(s) could not be read' % len(
            decision['missing_sources'])
        audit.setdefault('uncertainties', []).append(msg)
        result['status'] = 'partial'
        result.setdefault('uncertainties', []).append(msg)
    art.write_json(audit_path, audit)

    # step 4: derived artefacts + enriched result.json; step 5: manifest
    sources, _missing = bd.parse_sources(source_pairs)
    contract = bd.load_contract(args.contract) if args.contract else {}
    rc_steps = {'plan': rc_plan,
                'audit': 0 if audit.get('status') == 'ok' else 4,
                'result': rc_result}
    written = art.write_all(out_dir, decision, audit, result, response_text, sources,
                            quote_label, contract, rc_steps)

    exit_code = 0 if result.get('status') == 'ok' else 4
    print(json.dumps({
        'case_id': result.get('case_id'), 'turn_id': decision.get('turn_id'),
        'action': decision.get('action'), 'status': result.get('status'),
        'artifacts': len(art.DELIVERABLES),
        'evidence_dangling': written['evidence'].get('dangling', 0),
        'exit_code': exit_code}, ensure_ascii=False))
    return exit_code


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except OSError as exc:
        sys.stderr.write('io error: %s\n' % exc)
        sys.exit(2)
