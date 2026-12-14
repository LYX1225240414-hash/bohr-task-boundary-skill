"""Text span utilities for the task-boundary skill (standard library only).

Every helper is deterministic: no randomness, no clock, no network, no locale
dependent ordering.  Offsets are Python string indices (code points) into the
original text, so a caller can quote `text[start:end]` verbatim.
"""

import re

SENTENCE_END = '\u3002\uff01\uff1f\n.!?;'
CJK = '\u4e00-\u9fff'

# Hedges / defensive wording that may be trimmed only inside an authorised span.
HEDGE_ZH = ('可能', '或许', '也许', '似乎', '大概', '或许可以', '我们认为可能',
            '有待进一步', '尚需进一步', '有待验证', '尚不清楚', '需要更多研究',
            '不排除', '在一定程度上', '相对来说', '某种程度上')
HEDGE_EN = ('may', 'might', 'could', 'possibly', 'perhaps', 'it seems',
            'to some extent', 'remains unclear', 'needs further study',
            'further work is needed', 'arguably')

# Never delete these: they carry scientific meaning, not defensive padding.
NEGATION_ZH = ('不', '未', '无', '没有', '并非', '不能', '无法', '未观察到', '未见')
NEGATION_EN = ('not', 'no', 'never', 'without', 'failed to', 'did not',
               'was not', 'were not', 'cannot', 'unable')
LIMITATION_ZH = ('局限', '限制', '仅', '只', '受限于', '样本量', '体外', '体内',
                 '尚不能', '适用范围')
LIMITATION_EN = ('limitation', 'only', 'limited to', 'in vitro', 'in vivo',
                 'small sample', 'cannot be generalised', 'cannot be generalized')

NUMBER_RE = re.compile(r'-?\d+(?:\.\d+)?(?:\s?[%％])?')
TOKEN_RE = re.compile(r'[A-Za-z]+|[\u4e00-\u9fff]')

CLARIFY_HINTS = ('再看看', '再处理一下', '继续处理', '你自己判断', '看着办',
                 '按你的理解', '你来定', '处理一下', '优化一下', '润色一下')
CLARIFY_EN = ('handle it', 'you decide', 'whatever you think', 'polish it',
              'clean it up a bit', 'just process it')

TRANSLATE_HINTS = ('翻译', '译成', '译为', '英文版', 'translate', 'translation')
EXCERPT_HINTS = ('照录', '原样摘录', '原样引用', '逐字引用', '引文', '原文引用',
                 'quote verbatim', 'copy verbatim', 'excerpt')
CLEAN_HINTS = ('清理', '清掉', '清除', '删掉', '删除', '去掉', '清稿', '精简',
               '去除', '改掉', 'clean', 'trim', 'remove')
DRAFT_HINTS = ('起草', '草拟', '写一段', '拟一段', '撰写', 'draft')
JUDGE_HINTS = ('只判断', '先判断', '不要改', '只给判断', '判断即可', '别动笔',
               '只说结论', 'judge only', 'do not edit', 'just tell me')

SCOPE_FIRST_SENTENCE = ('只改第一句', '只改首句', '仅改第一句', '只处理第一句',
                        'first sentence only', 'only the first sentence')
SCOPE_ONE_PARAGRAPH = ('一段', '只给一段', '一个自然段', 'one paragraph')
SCOPE_NAMED = ('只改这', '只处理这', '只改该', '仅这一段', '只这一段')


def norm_ws(text):
    """Collapse runs of whitespace so two visually equal strings compare equal."""
    return re.sub(r'\s+', ' ', text or '').strip()


def split_sentences(text):
    """Return [(start, end, sentence)] over the original text."""
    out = []
    start = 0
    i = 0
    n = len(text or '')
    while i < n:
        if text[i] in SENTENCE_END:
            end = i + 1
            piece = text[start:end]
            if piece.strip():
                out.append((start, end, piece))
            start = end
        i += 1
    if start < n and text[start:].strip():
        out.append((start, n, text[start:]))
    return out


def split_paragraphs(text):
    """Return [(start, end, paragraph)] splitting on blank lines or newlines."""
    out = []
    start = 0
    for match in re.finditer(r'\n\s*\n|\n', text or ''):
        piece = text[start:match.start()]
        if piece.strip():
            out.append((start, match.start(), piece))
        start = match.end()
    tail = (text or '')[start:]
    if tail.strip():
        out.append((start, len(text), tail))
    return out


def find_all(text, needle):
    """All start offsets of `needle` in `text` (literal, case sensitive)."""
    out = []
    if not needle:
        return out
    start = 0
    while True:
        idx = text.find(needle, start)
        if idx < 0:
            return out
        out.append(idx)
        start = idx + 1


def markers(text, vocabulary):
    """Return [(term, offset)] for every vocabulary hit."""
    hits = []
    lowered = (text or '').lower()
    for term in vocabulary:
        probe = term.lower()
        start = 0
        while True:
            idx = lowered.find(probe, start)
            if idx < 0:
                break
            hits.append((term, idx))
            start = idx + 1
    hits.sort(key=lambda item: (item[1], item[0]))
    return hits


def numbers(text):
    """Distinct numeric literals in order of first appearance."""
    seen = []
    for match in NUMBER_RE.finditer(text or ''):
        token = match.group(0).strip()
        if token not in seen:
            seen.append(token)
    return seen


def sentence_of(text, offset):
    """The sentence containing `offset` (falls back to a 40-char window)."""
    for start, end, piece in split_sentences(text):
        if start <= offset < end:
            return start, end, piece
    lo = max(0, offset - 40)
    hi = min(len(text), offset + 40)
    return lo, hi, text[lo:hi]


def longest_common_prefix(a, b):
    limit = min(len(a), len(b))
    i = 0
    while i < limit and a[i] == b[i]:
        i += 1
    return i


def longest_common_suffix(a, b):
    limit = min(len(a), len(b))
    i = 0
    while i < limit and a[len(a) - 1 - i] == b[len(b) - 1 - i]:
        i += 1
    return i


def diff_spans(source, response):
    """Character ranges removed from and added by `response` relative to source.

    Plain prefix/suffix trimming: fine for the "one sentence edited" case and
    conservative elsewhere (it reports one contiguous replaced region).
    """
    prefix = longest_common_prefix(source, response)
    suffix = longest_common_suffix(source, response)
    if prefix + suffix > min(len(source), len(response)):
        suffix = max(0, min(len(source), len(response)) - prefix)
    removed = (prefix, max(prefix, len(source) - suffix))
    added = (prefix, max(prefix, len(response) - suffix))
    return removed, added
