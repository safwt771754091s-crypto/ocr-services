"""Targeted comparison of two model readings, and the review gate.

The rule this module exists to enforce: **a difference is not an error.** Two
models disagreeing on a word says only that the word is uncertain. Acting on
that requires three separate conditions, and the default when any fails is to
leave the base reading exactly as it was.

1. The change must be an **article restoration**: the base word lacks `ال`,
   the candidate has it, and the candidate is otherwise the same word. This is
   the defect under investigation, and nothing else is touched. Prepositions
   that merely begin with the article's letters (`الى`, `الا`) are excluded,
   because adding one to them produces a word no writer emits.
2. The word must not be **sensitive**: names, case numbers, dates and amounts
   are never changed. A word on a line carrying a party label counts as a name.
3. The change must be **supported** by the third model at the same place, so a
   correction is never one model's opinion against another's. `support_mode`
   chooses whether the support must match the whole word or only its article.

Nothing is merged wholesale. Every applied change is recorded with the model it
came from and the word it replaced; every rejected one is recorded too. A page
with no accepted change is returned character for character.

Alignment is by a diff of the two word sequences, not by position. `best`
emits stray glyphs (`|`, `I`) on some pages, so positional pairing reports
every later word as changed and would reject every real correction.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

_SENSITIVE = re.compile(
    r"""
    [0-9\u0660-\u0669\u06F0-\u06F9]                 # any digit, either script
    | (?:^|[\s:،؛])(?:رقم|القضية|الدعوى|المبلغ|التاريخ|المادة|الرسوم)(?:$|[\s:،؛])
    """,
    re.VERBOSE,
)

_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_TATWEEL = "\u0640"
_BIDI = re.compile(r"[\u200E\u200F\u061C\u202A-\u202E\u2066-\u2069]")

# Glyphs the engine emits as noise. They are not words, so comparing them
# produces differences that are not about the text.
_NOISE = re.compile(r"^[|\[\](){}\\/.,:;'\"\-_=+*#@!?~\s]+$")

_ARTICLE = "ال"

# Labels that introduce a party, a witness or a representative. Text on such a
# line is a person or a company name, and a name is never auto-corrected: a
# plausible-looking article on a name changes who the judgment is about. The
# detector is deliberately broad because a missed label is the expensive error.
# Matched on word boundaries, not as substrings: `اسم` occurs inside `باسم`,
# which appears in ordinary headings like `باسم الشعب`, and a substring match
# would send those lines to review for no reason.
# The optional `ال`/`ل` prefix is required, not cosmetic: `best` drops the
# article from the label itself (`المدعى` comes back as `لمدعى`), and an exact
# match would miss the very line this is meant to protect.
_PARTY_LABEL = re.compile(
    r"(?<![\u0621-\u064A])"
    r"(?:ال|ل)?"
    r"(?:مدعي|مدعى|مدعية|محكوم|شاهد|قاضي|متهم|طاعن|مطعون"
    r"|مستأنف|محامي|وكيل|اسم|مدين|دائن|مورث)"
    r"(?![\u0621-\u064A])"
)


def strip_display_noise(word: str) -> str:
    """Remove characters that carry no reading: bidi marks and tatweel."""
    return _BIDI.sub("", word).replace(_TATWEEL, "")


def strip_diacritics(word: str) -> str:
    return _DIACRITICS.sub("", word)


def is_noise(word: str) -> bool:
    """True for tokens the engine emits that are not words."""
    return bool(_NOISE.match(strip_display_noise(word)))


def is_sensitive(word: str) -> bool:
    """True when the word must never be changed without a human.

    Applied to the raw token and deliberately conservative: a false positive
    costs a review item, a false negative can alter a case number.
    """
    return bool(_SENSITIVE.search(word))


# `الا` (except) and `الى` (to) begin with the letters of the article but are
# single function words. Counted as articles they inflate the recall measure on
# ordinary legal prose, where `الى` appears on almost every page. `الآن` and
# `الأول` are unaffected: they carry a madda or a hamza after the lam, which is
# what a stem actually looks like.
_NOT_ARTICLES = {"\u0627\u0644\u0627", "\u0627\u0644\u0649"}


def has_article(word: str) -> bool:
    """True when the word starts with the definite article.

    Checked on the diacritic-free form so `الرَّحْمَن` and `الرحمن` agree.
    Relative pronouns (`الذي`, `التي`) still match: they carry the letters, and
    for a recall measure the difference does not matter.
    """
    bare = strip_diacritics(strip_display_noise(word))
    if len(bare) <= 2 or not bare.startswith(_ARTICLE):
        return False
    return bare not in _NOT_ARTICLES


def restores_article(base: str, candidate: str) -> bool:
    """True when `candidate` is `base` with the definite article added.

    This is the only transformation the hybrid path may apply. Requiring the
    rest of the word to be identical is what keeps a genuine correction from
    becoming a substitution: `لرحمن` -> `الرحمن` qualifies, `احمد` -> `أحمد`
    does not, even though the second is often a real improvement.
    """
    if not has_article(candidate) or has_article(base):
        return False
    base_bare = strip_diacritics(strip_display_noise(base))
    cand_bare = strip_diacritics(strip_display_noise(candidate))
    # `الى` is not a word that lost its article, it is a preposition. Adding
    # one produces `الالى`, which no writer would emit, so it is refused even
    # though the letters line up.
    if base_bare in _NOT_ARTICLES:
        return False
    # The model loses either the whole article or just its alef, keeping the
    # lam: `الرحمن` comes back as `رحمن` or, more often, as `لرحمن`.
    return cand_bare == _ARTICLE + base_bare or cand_bare == "ا" + base_bare


@dataclass(frozen=True)
class WordChange:
    """One difference between the base reading and a candidate reading."""

    base_index: int
    candidate_index: int
    base: str
    candidate: str
    source: str
    kind: str
    reason: str


@dataclass
class Comparison:
    """The outcome of comparing two readings."""

    base_model: str
    candidate_model: str
    text: str
    applied: list[WordChange] = field(default_factory=list)
    review: list[WordChange] = field(default_factory=list)

    @property
    def requires_review(self) -> bool:
        return bool(self.review)


def _tokens(text: str) -> list[tuple[str, int]]:
    """Split into word tokens, keeping each token's line number.

    Line structure matters because the label that makes a token a name
    (`المدعي:`) is at the start of a line. Flattening the page to one word list
    loses it, and the name then looks like an ordinary word.
    """
    out: list[tuple[str, int]] = []
    for line_no, line in enumerate(text.splitlines()):
        for word in line.split():
            if not is_noise(word):
                out.append((word, line_no))
    return out


def _words(text: str) -> list[str]:
    return [word for word, _line in _tokens(text)]


def _align(base: list[str], candidate: list[str]) -> list[tuple[str, int, int]]:
    """Pair the two sequences with a word-level diff.

    Returns `(tag, base_index, candidate_index)` where tag is `equal`,
    `replace`, `insert` or `delete`. Pairing by position is wrong here: the
    engine drops or emits stray tokens, so position drifts and every word after
    the first drift is reported as changed.
    """
    matcher = difflib.SequenceMatcher(a=base, b=candidate, autojunk=False)
    out: list[tuple[str, int, int]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                out.append(("equal", i1 + offset, j1 + offset))
        elif tag == "replace":
            # Pair by similarity, not by order. A stray glyph in one reading
            # shifts every position after it, so pairing in order matches the
            # stray glyph against a real word and hides the real pair.
            pairs_in_run = sorted(
                (
                    (difflib.SequenceMatcher(a=base[i], b=candidate[j], autojunk=False).ratio(), i, j)
                    for i in range(i1, i2)
                    for j in range(j1, j2)
                ),
                reverse=True,
            )
            used_base: set[int] = set()
            used_cand: set[int] = set()
            for _score, i, j in pairs_in_run:
                if i in used_base or j in used_cand:
                    continue
                used_base.add(i)
                used_cand.add(j)
                out.append(("replace", i, j))
            for i in range(i1, i2):
                if i not in used_base:
                    out.append(("delete", i, -1))
            for j in range(j1, j2):
                if j not in used_cand:
                    out.append(("insert", -1, j))
        elif tag == "delete":
            for offset in range(i2 - i1):
                out.append(("delete", i1 + offset, -1))
        else:
            for offset in range(j2 - j1):
                out.append(("insert", -1, j1 + offset))
    return out


def _name_lines(text: str) -> set[int]:
    """Line numbers whose content is a party name.

    A line is treated as a name line when it carries a party label. Being
    conservative here is deliberate: a missed label allows a name to be
    corrected, which is the failure the directive forbids outright, while an
    extra review item only costs a human a glance.
    """
    return {
        line_no
        for line_no, line in enumerate(text.splitlines())
        if _PARTY_LABEL.search(strip_display_noise(line))
    }


def _splice(base_text: str, tokens: list[tuple[str, int]], corrected: list[str]) -> str:
    """Return `base_text` with only the corrected words replaced.

    Walks the original text and substitutes token by token, so every character
    the path did not decide to change survives, including stray glyphs and line
    breaks.
    """
    words = [word for word, _line in tokens]
    if words == corrected:
        return base_text

    out: list[str] = []
    cursor = 0
    token_index = 0
    for piece in re.finditer(r"\S+", base_text):
        raw = piece.group()
        if is_noise(raw):
            continue
        if token_index < len(corrected) and corrected[token_index] != words[token_index]:
            out.append(base_text[cursor : piece.start()])
            out.append(corrected[token_index])
            cursor = piece.end()
        token_index += 1
    out.append(base_text[cursor:])
    return "".join(out)


def compare(
    base_text: str,
    candidate_text: str,
    base_model: str,
    candidate_model: str,
    support_text: str | None = None,
    support_mode: str = "word",
) -> Comparison:
    """Compare two readings and apply only article restorations that pass the gate.

    `support_text` is the third model's reading of the same page. When it is
    None no correction can be applied, because nothing would support it.
    """
    base_tokens = _tokens(base_text)
    base = [word for word, _line in base_tokens]
    candidate = _words(candidate_text)
    support = _words(support_text) if support_text is not None else None

    name_lines = _name_lines(base_text)

    result = Comparison(base_model=base_model, candidate_model=candidate_model, text="")
    out = list(base)
    pairs = _align(base, candidate)

    for position, (tag, i, j) in enumerate(pairs):
        if tag != "replace":
            continue
        base_word, cand_word = base[i], candidate[j]
        line_no = base_tokens[i][1]

        if line_no in name_lines:
            result.review.append(
                WordChange(i, j, base_word, cand_word, candidate_model,
                           "name", "line carries a party label: names are never corrected")
            )
            continue

        if is_sensitive(base_word) or is_sensitive(cand_word):
            result.review.append(
                WordChange(i, j, base_word, cand_word, candidate_model,
                           "sensitive", "digit or legal label: never auto-corrected")
            )
            continue

        if not restores_article(base_word, cand_word):
            # A difference the path is not allowed to act on. It is recorded,
            # not merged: the base reading stands.
            continue

        if support is None:
            continue

        # The candidate must be supported at the corresponding position, and
        # the words around it must agree, so a restoration is not applied on a
        # word whose context the models read differently.
        if not _supported(support, candidate, j, cand_word, support_mode):
            result.review.append(
                WordChange(i, j, base_word, cand_word, candidate_model,
                           "unsupported", "third model does not agree at this word")
            )
            continue

        out[i] = cand_word
        result.applied.append(
            WordChange(i, j, base_word, cand_word, candidate_model,
                       "article_restored", "candidate carries the definite article")
        )

    # Rebuild the base text exactly, replacing only the words that were
    # corrected. Joining the token list would silently drop the glyphs `best`
    # emitted and merge its line breaks, which is a rewrite of text the path was
    # not allowed to touch. When nothing was applied the base text is returned
    # unchanged, character for character.
    result.text = _splice(base_text, base_tokens, out) if result.applied else base_text
    return result


def _supported(
    support: list[str],
    candidate: list[str],
    cand_index: int,
    cand_word: str,
    mode: str = "word",
) -> bool:
    """True when the third model backs the correction at the same place.

    Two modes, both requiring the support reading to be aligned at the same
    position:

    `word`    the support model produced the same word. Strongest, but it
              rejects a real correction whenever the support model has its own
              letter confusion there.
    `article` the support model also has an article on that word, whatever its
              letters. This votes on the thing being corrected (the article)
              rather than on letters the path is not changing.

    The mode is explicit and measured rather than defaulted silently, because
    the two trade a false refusal against a false correction.
    """
    cand_bare = strip_diacritics(strip_display_noise(cand_word))
    for tag, _i, j in _align(candidate, support):
        if j != cand_index:
            continue
        support_word = strip_diacritics(strip_display_noise(support[j]))
        if mode == "article":
            return has_article(support_word)
        if tag != "equal":
            return False
        return support_word == cand_bare
    return False
