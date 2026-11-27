#!/usr/bin/env python3
"""
Phone AutoCorrect for KDE Plasma (Wayland) - phone-style autocorrect in every app.

  - Type normally. When you finish a word (space or . , ! ? ; : ) " ) and it
    isn't a real word, it's swapped for the closest real word.
  - When you end a sentence (. ! ?) or press Enter, the sentence gets a quick
    clean-up: "a app" -> "an app", "should of" -> "should have", commas
    ("yeah i know" -> "Yeah, I know"), a capital letter, and a question mark
    on questions ("what time is it" -> "What time is it?").
  - Shift+Backspace right after a fix = change it back (and remember).
  - It learns from you: fix a word by hand ("ut" -> "it") and it does it for
    you next time.
  - Ctrl+Alt+A  pause / resume
  - Ctrl+Alt+X  turn it off (or back on) for the app you're in
  - Ctrl+Alt+Q  quit
  - Stays off in fullscreen apps and the apps listed in skip-apps.txt.

How it works on Wayland: it reads your keyboard directly (/dev/input), passes
every key on to the desktop through a virtual keyboard, and slips its fixes
in between. Your typing and its fixes go through one queue, so they can never
get mixed up. KDE (a tiny KWin script) tells it which app is in front.
Assumes a US keyboard layout.
"""

# ----------------------------- Settings ------------------------------
PAUSE_IN_FULLSCREEN = True    # stay off while a fullscreen game or video is in front
FIX_SENTENCES = True          # clean-up pass at the end of each sentence and before Enter
CAPITALIZE_SENTENCES = True   # capital letter at the start of each sentence
ADD_QUESTION_MARKS = True     # "what time is it" + Enter -> "What time is it?"
ADD_PERIODS = False           # put a period at the end of other messages when you press Enter
TWO_TYPO_SEARCH = True        # also fix words with two mistakes (mispel -> misspell)
MIN_WORD_LENGTH = 3           # don't guess at shorter words (quick fixes and learned fixes still apply)
IGNORE_TOUCHPAD_TAPS = False  # True = never stop for touchpad taps (if you only click with the touchpad button)
# ---------------------------------------------------------------------

import fnmatch
import os
import re
import signal
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WORDS_PATH = os.path.join(HERE, "words.txt")
LEARNED_PATH = os.path.join(HERE, "learned.txt")
PAIRS_PATH = os.path.join(HERE, "learned-fixes.txt")
HABITS_PATH = os.path.join(HERE, "typing-habits.txt")
HABIT_KINDS = ("extra", "swap", "wrong", "missing")


def typo_kind(typed, fix):
    """What kind of slip turned `fix` into `typed`?"""
    t, f = typed.lower(), fix.lower()
    if len(t) == len(f) + 1:
        return "extra"
    if len(t) + 1 == len(f):
        return "missing"
    if len(t) == len(f) and t != f:
        diff = [i for i in range(len(t)) if t[i] != f[i]]
        if len(diff) == 2 and diff[1] == diff[0] + 1 and t[diff[0]] == f[diff[1]] and t[diff[1]] == f[diff[0]]:
            return "swap"
        if len(diff) == 1:
            return "wrong"
    return None
SKIP_PATH = os.path.join(HERE, "skip-apps.txt")
KWIN_SCRIPT_PATH = os.path.join(HERE, "kwin-active-window.js")
DBUS_NAME = "io.github.PhoneAutoCorrect"
VKBD_NAME = "Phone AutoCorrect virtual keyboard"


def log(*a):
    print("[phone-autocorrect]", *a, flush=True)


# =====================================================================
#  Dictionary and spelling
# =====================================================================
ROWS = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]
_POS = {c: (r, i + 0.5 * r) for r, row in enumerate(ROWS) for i, c in enumerate(row)}
NEAR = {a + b for a in _POS for b in _POS
        if a != b and abs(_POS[a][0] - _POS[b][0]) <= 1 and abs(_POS[a][1] - _POS[b][1]) <= 1}
ALPHA = "abcdefghijklmnopqrstuvwxyz"


class Dictionary:
    def __init__(self, path):
        self.rank, self.known, self.fixes, self.buckets = {}, set(), {}, {}
        self.rare_start = 10 ** 9
        section = 0
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if not line or line.startswith(";"):
                    continue
                if line == "[rare]":
                    self.rare_start = len(self.rank) + 1
                    continue
                if line == "[known]":
                    section = 1
                    continue
                if line == "[fixes]":
                    section = 2
                    continue
                if section == 0:
                    if line not in self.rank:
                        r = len(self.rank) + 1
                        self.rank[line] = r
                        if r <= 25000 and line.isalpha() and line.isascii():
                            self.buckets.setdefault((line[0], len(line)), []).append(line)
                elif section == 1:
                    self.known.add(line)
                elif "=" in line:
                    k, v = line.split("=", 1)
                    self.fixes[k] = v


def distance(s1, s2, maxd=2):
    """Typing-aware edit distance: neighbouring keys, swapped and doubled letters cost less."""
    l1, l2 = len(s1), len(s2)
    if abs(l1 - l2) > maxd:
        return 99
    prev2 = None
    prev = [0.0] * (l2 + 1)
    for j in range(1, l2 + 1):
        prev[j] = prev[j - 1] + (0.6 if j > 1 and s2[j - 1] == s2[j - 2] else 1)
    for i in range(1, l1 + 1):
        x = s1[i - 1]
        del_cost = 0.6 if i > 1 and x == s1[i - 2] else 1
        cur = [0.0] * (l2 + 1)
        cur[0] = prev[0] + del_cost
        row_min = cur[0]
        for j in range(1, l2 + 1):
            y = s2[j - 1]
            v = prev[j - 1] + (0 if x == y else (0.6 if x + y in NEAR else 1))
            v = min(v, prev[j] + del_cost, cur[j - 1] + (0.6 if j > 1 and y == s2[j - 2] else 1))
            if i > 1 and j > 1 and x == s2[j - 2] and s1[i - 2] == y:
                v = min(v, prev2[j - 2] + 0.6)
            cur[j] = v
            row_min = min(row_min, v)
        if row_min > maxd:
            return 99
        prev2, prev = prev, cur
    return prev[l2]


def match_case(orig, fix):
    if len(orig) > 1 and orig == orig.upper() and orig != orig.lower():
        return fix.upper()
    if orig[:1].isupper():
        return fix[:1].upper() + fix[1:]
    return fix


class Speller:
    def __init__(self, d):
        self.d = d
        self.habits = {k: 0 for k in HABIT_KINDS}
        try:
            with open(HABITS_PATH, encoding="utf-8") as fh:
                for l in fh:
                    k, _, v = l.strip().partition("=")
                    if k in self.habits and v.isdigit():
                        self.habits[k] = int(v)
        except FileNotFoundError:
            pass

    def habit(self, kind):
        """Boost the kinds of slips you make most (learned from your own fixes)."""
        total = sum(self.habits.values())
        if total < 5:
            return 1.0
        share = self.habits[kind] / total
        return max(0.6, min(2.5, share * len(HABIT_KINDS)))

    def note(self, typed, fix):
        kind = typo_kind(typed, fix)
        if not kind:
            return
        self.habits[kind] += 1
        _write(HABITS_PATH, "".join("%s=%d\n" % (k, v) for k, v in self.habits.items()))

    def best1(self, w):
        """Every word one keystroke away; common words win, likely slips count extra."""
        rank = self.d.rank
        best, best_s = None, 0

        def consider(c, bonus):
            nonlocal best, best_s
            r = rank.get(c)
            if r:
                s = r / bonus
                if best is None or s < best_s:
                    best, best_s = c, s

        n = len(w)
        for i in range(n):  # extra letter
            consider(w[:i] + w[i + 1:], (3 if i > 0 and w[i] == w[i - 1] else 1.5) * self.habit("extra"))
        for i in range(n - 1):  # swapped letters
            consider(w[:i] + w[i + 1] + w[i] + w[i + 2:], 4 * self.habit("swap"))
        for i in range(n):  # wrong letter
            for ch in ALPHA:
                if ch == w[i]:
                    continue
                near = (w[i] + ch) in NEAR
                if i == 0 and not near:
                    continue  # people rarely miss the first letter by a far-away key
                consider(w[:i] + ch + w[i + 1:], (4 if near else 1) * self.habit("wrong"))
        for i in range(n + 1):  # missing letter
            for ch in ALPHA:
                doubled = (i > 0 and w[i - 1] == ch) or (i < n and w[i] == ch)
                consider(w[:i] + ch + w[i:], (3 if doubled else 1.5) * self.habit("missing"))
        return best

    def best2(self, w):
        """Words two mistakes away, among the 25,000 most common words."""
        n = len(w)
        best, best_s = None, 0
        sounds = {"c": "sk", "s": "c", "k": "c", "f": "p", "j": "g", "g": "j"}
        for f in dict.fromkeys([w[0], w[1]] + list(sounds.get(w[0], ""))):
            for length in range(n - 1, n + 3):
                for c in self.d.buckets.get((f, length), ()):
                    dd = distance(w, c)
                    if dd <= 2:
                        s = self.d.rank[c] * 3 ** dd
                        if best is None or s < best_s:
                            best, best_s = c, s
        return best


# =====================================================================
#  Sentence clean-up
# =====================================================================
_INTRO_EXCL = ("one|way|problem|idea|worries|matter|more|longer|need|thanks|wonder|doubt|clue|cap|well|no|my|god|man|wow|sir|"
               "nice|ok|okay|yeah|really|for|about|to|so|done|said|played|then|enough|deserved|guys|dude|bro|everyone|everybody|"
               "all|there|y'all|yall|gang|team|chat")
GRAMMAR_RULES = [
    # punctuation and spacing
    (r"(?<=[A-Za-z0-9')\]\"])[ \t]+(?=[,.!?;:](?:\s|$))", ""),        # "hello ." -> "hello."
    (r"(?<=[A-Za-z])([,;])(?=[A-Za-z])", "$1 "),                        # "hi,how" -> "hi, how"
    (r"(?<=[a-z])([!?])(?=[A-Za-z])", "$1 "),                           # "wow!that" -> "wow! that"
    (r"(?<=\S)  +(?=\S)", " "),                                          # double spaces
    (r",{2,}", ","),                                                    # ",," -> ","
    (r"(?<![.])\.\.(?![.])", "."),                                       # ".." -> "." (keeps "...")
    (r",(?=[.!?])", ""),                                                # ",." -> "."
    (r"\bi(?=(?:'m|'ve|'d|'ll)?\b)(?!')", "I"),                          # lone i -> I
    (r"\bi(')(m|ve|d|ll)\b", "I$1$2"),                                   # i'm -> I'm
    (r"i)\b(the|my|your|his|her|our|their|at)(\s+)fist(?=\s+(?:time|place|one|thing|day|week|game|round|step|try|person|half|part)\b)", "$1$2first"),
    (r"i)\b(f)ro(\s+)(?=(?:the|a|an|my|your|me|you|him|her|us|them|it|this|that|real|sure|now|free|example|ever)\b)", "$1or$2"),
    (r"i)\b(w)ith(\s+)out\b", "$1ithout"),
    # pauses (commas)
    (r"i)^([\s\"'(\[]*)(yeah|yea|yes|yep|yup|no|nope|nah|ok|okay|oh|well|hey|hi|hello|thanks|thank you|sorry|alright|anyway|anyways|honestly)(?=\s+[a-z])(?!\s+(?:" + _INTRO_EXCL + r")\b)", "$1$2,"),
    (r"i)^((?:\S+\s+){2,}?\S*[a-z'])(?<!\bnothing)(?<!\ball)(?<!\banything)(?<!\beverything)(?<!\blast)(\s+)(but\s+\S)", "$1,$2$3"),
    (r"i)^((?:\S+\s+){2,}?\S*[a-z'])(\s+)(so\s+(?:i|we|they|he|she|you|it|u)\b)", "$1,$2$3"),
    # grammar slips
    (r"i)\b(?!(?:had|that|is|so|no|very|really|bye|go|ha|haha|lol|knock|well|far|more|over|again|on|now|yeah|yes|blah|night|bang|boom)\b)([a-z]+)\s+\1\b", "$1"),
    (r"i)\b(should|could|would|must|might)(\s+)of\b", "$1$2have"),
    (r"i)\b(a)(\s+)(?=(?-i:(?:a|e(?!u|we)|i|o(?!ne\b|nce\b|ne-)|u(?!ni|s[aeiu]|t[ie]|r[aeiou]|k\b|bi|fo|rl)|hour|honest|hono|heir)))", "$1n$2"),
    (r"i)\b(a)n(\s+)(?=(?-i:(?:[bcdfgjklmnpqrstvwxz]|h(?!our|onest|ono|eir)|y)[a-z]|u(?:ni|s[aeiu]|t[ie]|r[aeiou])|one\b|once\b))", "$1$2"),
    (r"i)\b(you)r(\s+)(?=(?:welcome|so|not|going|gonna|doing|being|kidding|joking|crazy|funny|always|never|too)\b|(?:right|wrong)\s*(?:[.!?,]|$))", "$1're$2"),
    (r"i)\b(t)h(?:eir|ere)(\s+)(?=(?:going|gonna|not|so|doing|being|coming|playing|trying|always|never)\b)", "$1hey're$2"),
    (r"i)\b(t)heir(\s+)(?=(?:is|are|was|were|isn't|aren't|wasn't)\b)", "$1here$2"),
    (r"i)\b(i)ts(\s+)(?=(?:a|an|not|so|the|been|going|gonna|ok|okay|fine|over|just|really|like|all|time|true|fun|cool|my|your|only|very|too)\b)", "$1t's$2"),
    (r"i)\b(l)ets(\s+)(?=(?:go|goo|do|see|play|try|get|talk|be|make|gooo)\b)", "$1et's$2"),
    (r"i)\b(more|less|better|worse|bigger|smaller|faster|slower|rather|other|higher|lower|older|younger|cheaper|easier|harder|greater|longer|shorter|stronger|fewer|smarter)(\s+)then\b", "$1$2than"),
    (r"i)\b(t)o(\s+)(?=(?:much|expensive|cheap|early|often)\b)", "$1oo$2"),
    (r"i)\b(me)(\s+)to(?=\s*(?:[.!?,]|$))", "$1$2too"),
    # mixed-up words
    (r"i)\b(you)(\s+)(?=(?:sentence|sentences|house|car|pc|computer|games|account|messages|friend|friends|family|room|life|fault|keyboard|mouse|screen|monitor|number|address|idea|problem|team|dog|cat|birthday|opinion|job|kids|parents|video|channel|discord|server|settings|password|username|profile|favorite|favourite|grammar|spelling|homework|mic|headset|internet|wifi|name(?!\s+it\b)|phone(?!\s+(?:him|her|me|them|us)\b))\b)", "$1r$2"),   # you -> your before a thing
    (r"i)\b(you)r(\s+)(?=(?:the|a|an)\b)", "$1're$2"),   # your -> you're before the/a/an
    (r"i)\b(t)heir(?=\s*(?:[.!?,]|$))", "$1here"),   # their at the end -> there
    (r"i)\b(t)here(\s+)(?=(?:own|house|car|phone|mom|dad|parents|kids|friends|names|team|fault|room|dog|cat)\b)", "$1heir$2"),   # there -> their before a thing
    (r"i)\b(i|you|we|they|u|don't|didn't|do|i'd|you'd)(\s+)no(\s+)(?=(?:what|how|why|that|it|right|him|her|them|where|when|who)\b)", "$1$2know$3"),   # no -> know
    (r"i)\b(and|but|so|just|since|back|now|until|till)(\s+)than\b", "$1$2then"),   # than -> then
    (r"i)\b(is|was|are|were|be|way|it's|that's|its|thats|so|not)(\s+)to(\s+)(?=(?:big|small|hard|easy|fast|slow|late|early|long|short|hot|cold|loud|quiet|good|bad|far|close|expensive|cheap|high|low|old|young|much|many|tired|busy|scared|lazy)\b)", "$1$2too$3"),   # to -> too
    (r"i)\b(l)oose(\s+)(?=(?:the|my|your|his|her|our|their|it|this|that|weight|money|games|track|hope|control|interest|everything)\b)", "$1ose$2"),   # loose -> lose
    (r"i)\b(turn|turned|turning|log|logged|take|took|shut|switch|switched)(\s+)of(?=\s+(?:the|it|my|your|his|her|that|this|them|me|him)\b)", "$1$2off"),   # of -> off
    (r"i)\b(w)ear(\s+)(?=(?:is|are|was|did|does|r)\b)", "$1here$2"),   # wear -> where
    (r"i)^([\s\"'(\[]*)(w)ere(\s+)(?=(?:gonna|going|so|done|good|back|ready|almost|playing|coming)\b)", "$1$2e're$3"),   # were -> we're
]
CAP_RULE = (r"^([\s\"'(\[]*)([a-z])", "$1$U2")

_INTRO_STRIP = r"^(?:(?:ok|okay|so|and|but|hey|hi|hello|yo|also|wait|um|uh|well|oh|lol|bro|dude|bruh|guys|alright|actually|honestly|btw|then|yeah|yea|no|nah)\b[,\s]*)+"
_SUBJ = r"(?:i|you|u|he|she|it|we|they|this|that|these|those|there|the|a|an|my|your|ur|his|her|our|their|anyone|anybody|someone|somebody|everyone|everybody|y'all|yall|ya)"
_PERS = r"(?:i|you|u|he|she|we|they|y'all|yall|ya|anyone|anybody|someone|somebody|everyone|everybody|ur|your|my|his|her|their|our)"
QUESTION_RULES = [re.compile(p) for p in [
    r"^(?:what|where|why|who|whom|whose|which|how)\b(?!\s+(?:a|an)\b)",
    r"^when\b(?!\s+(?:i|you|he|she|we|they|it|u)\b)",
    r"^(?:is|are|am|was|were|can|could|will|would|should|shall|may|might|isn't|aren't|wasn't|weren't|can't|won't|wouldn't|shouldn't|couldn't)\s+" + _SUBJ + r"\b",
    r"^(?:do|does|did|have|has|had|don't|doesn't|didn't|haven't|hasn't)\s+" + _PERS + r"\b",
    r"^(?:does|did|doesn't|didn't|has|had|hasn't)\s+(?:it|this|that|the)\b",
    r"^(?:anyone|anybody|wanna|u wanna|you wanna|ya wanna|you want to|want to)\b",
    r"(?:\bisn't it|\baren't you|\bdon't you think|\bor not)$",
]]


def _compile(pat, rep):
    flags = 0
    if pat.startswith("i)"):
        pat, flags = pat[2:], re.I
    rx = re.compile(pat, flags)

    def sub(m):
        out = rep
        for k in range(rx.groups, 0, -1):
            g = m.group(k) or ""
            out = out.replace("$U%d" % k, g.upper()).replace("$%d" % k, g)
        return out
    return rx, sub


_GRAMMAR = [_compile(p, r) for p, r in GRAMMAR_RULES]
_CAP = _compile(*CAP_RULE)


def fix_grammar(s, cap_first):
    for rx, sub in _GRAMMAR:
        s = rx.sub(sub, s)
    if cap_first:
        m = re.match(r"^[\s\"'(\[]*(\S+)", s)
        if m:
            token = re.sub(r"[.!?,;:)\"']+$", "", m.group(1))
            if not re.search(r"[./@\d_:#]", token):   # not a link, number or username
                s = _CAP[0].sub(_CAP[1], s, count=1)
    return s


def is_question(s):
    t = re.sub(r"^[\s\"'(\[]+", "", s.strip().lower())
    t = re.sub(_INTRO_STRIP, "", t)
    return any(q.search(t) for q in QUESTION_RULES)


# =====================================================================
#  Typing tracker: follows what you type and decides what to fix
# =====================================================================
WORD_CHAR = re.compile(r"[A-Za-z']")
TERMINATORS = ' .,!?;:)"'


class Typist:
    """`out.replace(erase, text)` erases `erase` characters before the cursor and
    types `text`; it returns False if it couldn't (then nothing changed)."""

    def __init__(self, d, out, notify=lambda msg: None):
        self.d, self.sp, self.out, self.notify = d, Speller(d), out, notify
        self.learned, self.pairs = set(), {}
        self.load_learned()
        self.load_pairs()
        self.reset(True)

    # ---------- state ----------
    def reset(self, sentence_start=True):
        self.line = ""             # the text we watched being typed, up to the cursor
        self.blind = False         # cursor is somewhere we didn't see being typed
        self.lss = sentence_start  # does `line` begin at the start of a sentence?
        self.last = None           # last finished word, to notice when you fix it by hand
        self.snap = ""             # the current word as it was before you backspaced in it
        self.snap_start = 0
        self.undo = None

    def lost_track(self, why=""):
        if not self.blind and why:
            log("lost track because of:", why)
        self.reset(False)
        self.blind = True

    def _add(self, s):
        self.line += s
        if len(self.line) > 400:
            cut = len(self.line) - 300
            self.line = self.line[cut:]
            self.lss = False
            if self.last:
                self.last["start"] -= cut
                if self.last["start"] < 1:
                    self.last = None
            self.snap_start -= cut
            if self.snap_start < 1:
                self.snap = ""

    def _sentence_start(self, before):
        t = re.sub(r"[\s\"(\[]+$", "", before)
        return self.lss if t == "" else bool(re.search(r"[.!?]$", t))

    # ---------- key handling ----------
    def char(self, ch):
        self.undo = None
        if WORD_CHAR.fullmatch(ch):
            self._add(ch)
            return
        if ch in TERMINATORS:
            self.finish(ch)
        self.snap = ""
        self._add(ch)
        if ch == " " and self.blind:
            self.blind, self.line, self.lss = False, "", False   # back on solid ground
        if FIX_SENTENCES and ch in ".!?":
            self.fix_sentence(ch)

    def backspace(self):
        self.undo = None
        if not self.line:
            self.blind, self.lss, self.last, self.snap = True, False, None, ""
            return
        if not self.snap:
            m = re.search(r"[A-Za-z']+$", self.line)
            if m and not (self.last and self.last["start"] == m.start() + 1):
                self.snap, self.snap_start = m.group(), m.start() + 1
        self.line = self.line[:-1]
        if self.last and len(self.line) < self.last["start"] - 1:
            self.last = None
        if self.snap and len(self.line) < self.snap_start - 1:
            self.snap = ""

    def before_enter(self):
        if self.line and not self.blind and " " in self.line.strip():   # one word + Enter: maybe a password
            self.finish("", typed_term=False)
            if FIX_SENTENCES:
                self.fix_sentence("", typed_term=False)

    # ---------- word fixing ----------
    def suggest(self, core, sentence_start):
        d = self.d
        low = core.lower()
        if low in self.learned:
            return None, ""
        if low in self.pairs and self.pair_active(low):
            return match_case(core, self.pairs[low][0]), low
        if low in d.fixes:
            return match_case(core, d.fixes[low]), ""
        if len(low) < MIN_WORD_LENGTH or low in d.known:
            return None, ""
        r = d.rank.get(low)
        if r and r < d.rare_start:
            return None, ""                                  # an everyday word
        if r:
            # a rare word: only fix it if it's two words run together (sofar -> so far)
            split = self.split(low)
            if split:
                return match_case(core, split), ""
            return None, ""
        if re.fullmatch(r"(ha|ah|he|hu|lo|xd)+h?", low):
            return None, ""                                  # hahaha
        if re.search(r"(.)\1\1", low):
            squeezed = re.sub(r"(.)\1+", r"\1\1", low)       # welll -> well, sooo -> soo
            for c in (squeezed, re.sub(r"(.)\1+", r"\1", low)):
                if c in d.rank and d.rank[c] < d.rare_start and c != low:
                    return (match_case(core, c), "") if len(set(low)) > 2 and not re.search(r"(.)\1\1\1", low) else (None, "")
            return None, ""                                  # sooo, nooo
        if re.search(r"[a-z].*[A-Z]", core):                 # iPhone, xQc
            return None, ""
        if len(core) > 1 and core == core.upper():           # ALL CAPS / acronyms
            return None, ""
        if core[0].isupper() and not sentence_start:         # probably a name
            return None, ""
        if not re.fullmatch(r"[a-z']+", low):
            return None, ""
        best = self.sp.best1(low)
        if TWO_TYPO_SEARCH and len(low) >= 4 and (not best or d.rank[best] >= d.rare_start):
            alt = self.sp.best2(low)
            if alt and (not best or d.rank[alt] * 3 ** distance(low, alt) < d.rank[best] * 3 ** distance(low, best)):
                best = alt
        elif not best and TWO_TYPO_SEARCH and len(low) >= 5:
            best = self.sp.best2(low)
        if not best:
            return None, ""
        return match_case(core, d.fixes.get(best, best)), ""

    def split(self, low):
        """Two words typed without the space: sofar -> so far."""
        d = self.d
        best, best_s = None, 0
        for i in range(1, len(low)):
            a, b = low[:i], low[i:]
            if (len(a) > 1 or a in ("a", "i")) and len(b) > 1:
                ra, rb = d.rank.get(a), d.rank.get(b)
                if ra and rb and ra < 1500 and rb < 1500:
                    s_ = max(ra, rb)
                    if best is None or s_ < best_s:
                        best, best_s = (("I" if a == "i" else a) + " " + b), s_
        return best

    def finish(self, term, typed_term=True):
        """A word just ended with `term` (already typed, unless typed_term is False)."""
        if self.blind:
            return
        if term != " " and " " not in self.line.strip():
            return                                           # "pasword!" alone: could be a password
        m = re.search(r"[A-Za-z']+$", self.line)
        if not m:
            return
        w, w_start = m.group(), m.start() + 1
        chunk = re.search(r"\S*$", self.line).group()
        if not re.fullmatch(r"[\"(\[]*", chunk[:len(chunk) - len(w)]):
            return                                           # links, emails, file names, numbers
        core = w.strip("'")
        if not core:
            return
        lead = len(w) - len(w.lstrip("'"))
        trail = len(w) - len(w.rstrip("'"))
        trail_str = w[-trail:] if trail else ""
        core_start = w_start + lead
        before = self.line[:core_start - 1]
        low = core.lower()

        prev = None
        if self.last and self.last["start"] == core_start:
            prev = self.last
        elif self.snap and self.snap_start == w_start:
            prev = dict(typed=self.snap, shown=self.snap, fixed=False, pair="")
        self.last, self.snap = None, ""
        if prev and prev["fixed"] and low == prev["typed"].lower():
            # you put back what you typed after we changed it: leave that word alone from now on
            self.remember(prev["typed"], prev["pair"])
            self.last = dict(start=core_start, typed=core, shown=core, fixed=False, pair="")
            return

        fixed, pair = self.suggest(core, self._sentence_start(before))
        final = core
        tail = trail_str + (term if typed_term else "")
        if fixed and fixed != core:
            if self.out.replace(len(core) + len(tail), fixed + tail):
                self.line = before + fixed + trail_str
                self.undo = dict(kind="word", typed=core, fixed=fixed, tail=tail, pair=pair)
                final = fixed
        if prev and final.lower() != prev["shown"].lower():
            self.learn_pair(prev["typed"], final)
        if final != core and " " not in final:
            self.sp.note(core, final)
        self.last = dict(start=core_start, typed=core, shown=final, fixed=final != core, pair=pair)

    # ---------- sentence fixing ----------
    def proofread(self, sent, known):
        """Look at every word in the sentence again and fix the ones that are likely misspelled."""
        out, pos, first = [], 0, True
        for m in re.finditer(r"[A-Za-z']+", sent):
            a, b = m.span()
            chunk_l = sent[:a].rsplit(" ", 1)[-1]
            chunk_r = sent[b:].split(" ", 1)[0]
            word = m.group()
            core = word.strip("'")
            is_first = first and known and not re.search(r"[A-Za-z0-9]", sent[:a])
            first = False
            if not core or re.search(r"[/@#_\d:]", chunk_l + chunk_r) or re.match(r"\.[A-Za-z]", chunk_r) or re.search(r"[A-Za-z]\.$", chunk_l):
                continue                                     # links, emails, file names, numbers
            if re.search(r"[.!?]\s*$", sent[:a]):
                is_first = True
            fixed, _ = self.suggest(core, is_first)
            if fixed and fixed != core:
                lead = word[:len(word) - len(word.lstrip("'"))]
                trail = word[len(word.rstrip("'")):]
                out.append(sent[pos:a] + lead + fixed + trail)
                pos = b
        out.append(sent[pos:])
        return "".join(out)

    def fix_sentence(self, term, typed_term=True):
        if self.blind:
            log("sentence not checked: lost track of the cursor (click, touchpad tap, arrow keys or a held key)")
            return
        if not self.line or " " not in self.line.strip():
            return
        body = self.line[:len(self.line) - len(term)] if typed_term else self.line
        start, known = 1, self.lss
        m = re.match(r"^.*[.!?]\s+", body)
        if m:
            start, known = m.end() + 1, True
        sent = self.line[start - 1:]
        if not known:
            log("sentence checked, but its start wasn't seen (a click or touchpad tap mid-sentence), so no capital letter")
        fixed = fix_grammar(self.proofread(sent, known), known and CAPITALIZE_SENTENCES)
        if known and ADD_QUESTION_MARKS:
            if term == "." and fixed.endswith(".") and not re.search(r"[.?!]\.$", fixed) and is_question(fixed[:-1]):
                fixed = fixed[:-1] + "?"
            elif not typed_term and re.search(r"[A-Za-z0-9']$", fixed) and is_question(fixed):
                fixed += "?"
            elif not typed_term and ADD_PERIODS and re.search(r"[A-Za-z0-9']$", fixed) and len(fixed.split()) >= 3:
                fixed += "."
        if fixed == sent:
            return
        p = 0
        while p < min(len(sent), len(fixed)) and sent[p] == fixed[p]:
            p += 1
        erase = len(sent) - p
        if erase > 150:
            return
        if self.out.replace(erase, fixed[p:]):
            self.line = self.line[:start - 1] + fixed
            self.undo = dict(kind="sentence", before=sent[p:], after=fixed[p:])
            self.last = None

    # ---------- change back / learn ----------
    def undo_ready(self):
        return self.undo is not None

    def change_back(self):
        u, self.undo = self.undo, None
        if not u:
            return
        if u["kind"] == "word":
            shown = u["fixed"] + u["tail"]
            if self.out.replace(len(shown), u["typed"] + u["tail"]):
                self.line = self.line[:len(self.line) - len(shown)] + u["typed"] + u["tail"]
                self.remember(u["typed"], u["pair"])
        else:
            if self.out.replace(len(u["after"]), u["before"]):
                self.line = self.line[:len(self.line) - len(u["after"])] + u["before"]
                self.notify("Sentence put back the way you typed it")
        self.last = None

    def remember(self, word, pair=""):
        low = word.strip("'").lower()
        if pair and pair in self.pairs:
            del self.pairs[pair]
            self.save_pairs()
        if low not in self.learned:
            self.learned.add(low)
            self.save_learned()
        self.notify('Got it - won\'t change "%s" again' % word.strip("'"))

    def pair_needed(self, t):
        r = self.d.rank.get(t)
        return 2 if r and r < self.d.rare_start else 1   # an everyday word needs two fixes first

    def pair_active(self, t):
        return self.pairs[t][1] >= self.pair_needed(t)

    def learn_pair(self, typo, fix):
        """You changed `typo` into `fix` yourself."""
        t = typo.strip("'").lower()
        f = fix.strip("'").lower()
        if f == "i" or f.startswith("i'"):
            f = "I" + f[1:]
        if not t or not f or t == f.lower() or not re.fullmatch(r"[a-z']+", t) or not re.fullmatch(r"[A-Za-z' ]+", f):
            return
        dd = distance(t, f.lower())
        if not all(x in self.d.rank or x in self.d.known or x == "i" for x in f.lower().split()):
            return   # only learn fixes that end in real words
        if len(t) < 2 or (len(t) <= 3 and len(t) != len(f)):
            return   # deleted a short word and typed a different one
        if dd > 2 or (len(t) <= 3 and dd > 1):
            return   # too different - you probably changed your mind, not fixed a typo
        if f.lower() in self.pairs and self.pairs[f.lower()][0].lower() == t:
            del self.pairs[f.lower()]   # forget the opposite rule
        if t in self.learned:
            self.learned.discard(t)
            self.save_learned()
        if t in self.pairs and self.pairs[t][0] == f:
            self.pairs[t][1] += 1
        else:
            self.pairs[t] = [f, 1]
        self.save_pairs()
        self.sp.note(t, f)
        if self.pairs[t][1] == self.pair_needed(t):
            self.notify("Learned: %s -> %s" % (t, f))

    # ---------- files ----------
    def load_learned(self):
        try:
            with open(LEARNED_PATH, encoding="utf-8") as fh:
                self.learned = {l.strip().lower() for l in fh if l.strip()}
        except FileNotFoundError:
            pass

    def save_learned(self):
        _write(LEARNED_PATH, "".join(w + "\n" for w in sorted(self.learned)))

    def load_pairs(self):
        try:
            with open(PAIRS_PATH, encoding="utf-8") as fh:
                for l in fh:
                    l = l.strip()
                    if not l or l.startswith(";"):
                        continue
                    parts = l.split("=")
                    if len(parts) >= 2:
                        n = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 1
                        self.pairs[parts[0].lower()] = [parts[1], n]
        except FileNotFoundError:
            pass

    def save_pairs(self):
        text = "; Fixes learned from you: typo=fix=times you fixed it. Delete a line to forget it.\n"
        text += "".join("%s=%s=%d\n" % (t, p[0], p[1]) for t, p in self.pairs.items())
        _write(PAIRS_PATH, text)


def _write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


# =====================================================================
#  Keyboard (evdev in, uinput out)
# =====================================================================
DEFAULT_SKIP = """\
# Apps where Phone AutoCorrect stays off. One window class per line, * works as a wildcard.
# Tip: press Ctrl+Alt+X in any app to add or remove it here.
# Terminals and code editors
*konsole*
*yakuake*
kitty
alacritty
*wezterm*
foot
xterm
code
code-oss
codium
*vscodium*
jetbrains-*
*kate*
# Password managers
*keepassxc*
bitwarden
1password
# Games (fullscreen games are skipped automatically; these cover windowed mode)
steam_app_*
*.exe
gamescope
*minecraft*
*sober*
*lutris*
*heroic*
"""


class Keyboard:
    MODS = None

    def __init__(self, typist_factory):
        import evdev
        from evdev import ecodes as e
        self.evdev, self.e = evdev, e
        self.MODS = {e.KEY_LEFTSHIFT, e.KEY_RIGHTSHIFT, e.KEY_LEFTCTRL, e.KEY_RIGHTCTRL,
                     e.KEY_LEFTALT, e.KEY_RIGHTALT, e.KEY_LEFTMETA, e.KEY_RIGHTMETA}
        self._build_keymap()
        self.devices = {}        # path -> InputDevice (grabbed keyboards)
        self.pointers = {}       # path -> InputDevice (mice/touchpads we only watch)
        self.watches = {}
        self.ignored = set()
        self.down = set()        # keys currently pressed on the virtual keyboard
        self.swallow = set()     # keys whose release we must not pass on
        self.press_time = {}     # when each key went down
        self.repeating = set()   # keys KDE has started repeating
        self.repeat_delay = self._kde_repeat_delay()
        self.caps = False
        self.numlock = True
        self.ui = None
        self.enabled = True
        self.window_class = ""
        self.window_allowed = True
        self.skip = []
        self.load_skip()
        self.typist = typist_factory(self)

    @staticmethod
    def _kde_repeat_delay():
        """KDE's key repeat delay in seconds (System Settings > Keyboard), default 600 ms."""
        try:
            with open(os.path.expanduser("~/.config/kcminputrc"), encoding="utf-8") as fh:
                section = ""
                for line in fh:
                    line = line.strip()
                    if line.startswith("["):
                        section = line.lower()
                    elif section == "[keyboard]" and line.startswith("RepeatDelay="):
                        return int(line.split("=", 1)[1]) / 1000
        except (OSError, ValueError):
            pass
        return 0.6

    # ---------- key tables (US layout) ----------
    def _build_keymap(self):
        e = self.e
        self.chars = {}
        for c in ALPHA:
            code = getattr(e, "KEY_" + c.upper())
            self.chars[code] = (c, c.upper())
        for code, pair in [(e.KEY_1, "1!"), (e.KEY_2, "2@"), (e.KEY_3, "3#"), (e.KEY_4, "4$"), (e.KEY_5, "5%"),
                           (e.KEY_6, "6^"), (e.KEY_7, "7&"), (e.KEY_8, "8*"), (e.KEY_9, "9("), (e.KEY_0, "0)"),
                           (e.KEY_MINUS, "-_"), (e.KEY_EQUAL, "=+"), (e.KEY_LEFTBRACE, "[{"), (e.KEY_RIGHTBRACE, "]}"),
                           (e.KEY_SEMICOLON, ";:"), (e.KEY_APOSTROPHE, "'\""), (e.KEY_GRAVE, "`~"),
                           (e.KEY_BACKSLASH, "\\|"), (e.KEY_COMMA, ",<"), (e.KEY_DOT, ".>"), (e.KEY_SLASH, "/?"),
                           (e.KEY_SPACE, "  ")]:
            self.chars[code] = (pair[0], pair[1])
        self.keypad = {e.KEY_KP0: "0", e.KEY_KP1: "1", e.KEY_KP2: "2", e.KEY_KP3: "3", e.KEY_KP4: "4",
                       e.KEY_KP5: "5", e.KEY_KP6: "6", e.KEY_KP7: "7", e.KEY_KP8: "8", e.KEY_KP9: "9",
                       e.KEY_KPDOT: "."}
        self.keypad_always = {e.KEY_KPPLUS: "+", e.KEY_KPMINUS: "-", e.KEY_KPASTERISK: "*", e.KEY_KPSLASH: "/"}
        self.typing = {}   # char -> (code, shift)
        for code, (lo, hi) in self.chars.items():
            self.typing.setdefault(lo, (code, False))
            self.typing.setdefault(hi, (code, True))
        self.nav = {e.KEY_LEFT, e.KEY_RIGHT, e.KEY_UP, e.KEY_DOWN, e.KEY_HOME, e.KEY_END,
                    e.KEY_PAGEUP, e.KEY_PAGEDOWN, e.KEY_DELETE, e.KEY_INSERT}

    # ---------- devices ----------
    def _is_keyboard(self, dev):
        keys = set(dev.capabilities().get(self.e.EV_KEY, []))
        e = self.e
        return {e.KEY_A, e.KEY_Z, e.KEY_SPACE, e.KEY_ENTER, e.KEY_BACKSPACE} <= keys

    def _is_pointer(self, dev):
        keys = set(dev.capabilities().get(self.e.EV_KEY, []))
        e = self.e
        return bool(keys & {e.BTN_LEFT, e.BTN_TOUCH})

    def create_virtual_keyboard(self):
        e = self.e
        keys = set(range(1, 249))
        for dev in self.devices.values():
            keys |= set(dev.capabilities().get(e.EV_KEY, []))
        keys = sorted(k for k in keys if k < e.BTN_MISC or k >= e.KEY_OK)
        self.ui = self.evdev.UInput({e.EV_KEY: keys, e.EV_LED: [e.LED_NUML, e.LED_CAPSL, e.LED_SCROLLL]},
                                    name=VKBD_NAME)

    def scan(self, attach):
        """Find keyboards (grab them) and mice/touchpads (just watch them)."""
        for path in self.evdev.list_devices():
            if path in self.devices or path in self.pointers or path in self.ignored:
                continue
            try:
                dev = self.evdev.InputDevice(path)
            except OSError:
                continue
            if dev.name == VKBD_NAME:
                self.ignored.add(path)
                dev.close()
                continue
            if self._is_keyboard(dev):
                for _ in range(60):
                    if not dev.active_keys():
                        break
                    time.sleep(0.05)
                try:
                    leds = dev.leds()
                    self.caps = self.e.LED_CAPSL in leds
                    self.numlock = self.e.LED_NUML in leds
                    dev.grab()
                except OSError as ex:
                    log("couldn't take over keyboard", dev.name, "-", ex)
                    self.ignored.add(path)
                    dev.close()
                    continue
                self.devices[path] = dev
                log("using keyboard:", dev.name)
                attach(dev, self.on_keyboard_event)
            elif self._is_pointer(dev):
                self.pointers[path] = dev
                attach(dev, self.on_pointer_event)
            else:
                self.ignored.add(path)
                dev.close()

    def release_all(self):
        for dev in list(self.devices.values()):
            try:
                dev.ungrab()
            except OSError:
                pass

    def drop(self, dev):
        self.devices.pop(dev.path, None)
        self.pointers.pop(dev.path, None)
        try:
            dev.close()
        except OSError:
            pass

    # ---------- output ----------
    def _emit(self, code, value):
        self.ui.write(self.e.EV_KEY, code, value)
        self.ui.syn()

    def forward(self, code, value):
        if value == 1:
            self.down.add(code)
        elif value == 0:
            self.down.discard(code)
        self._emit(code, value)

    def replace(self, erase, text):
        """Erase `erase` characters before the cursor, then type `text`."""
        plan = []
        for ch in text:
            if ch not in self.typing:
                return False
            plan.append(self.typing[ch])
        held = list(self.down)
        for code in held:                 # let go of everything first so Shift etc. can't mess it up
            self._emit(code, 0)
        self.down.clear()
        bs = self.e.KEY_BACKSPACE
        for _ in range(erase):
            self._emit(bs, 1)
            self._emit(bs, 0)
            time.sleep(0.001)
        shift = self.e.KEY_LEFTSHIFT
        for code, need_shift in plan:
            if self.caps and code in self.chars and self.chars[code][0].isalpha():
                need_shift = not need_shift
            if need_shift:
                self._emit(shift, 1)
            self._emit(code, 1)
            self._emit(code, 0)
            if need_shift:
                self._emit(shift, 0)
            time.sleep(0.001)
        for code in held:                 # press the modifiers you're still holding again
            if code in self.MODS:
                self._emit(code, 1)
                self.down.add(code)
            else:
                self.swallow.add(code)    # already let go of this one for you
        return True

    def on_led_event(self, ev):
        e = self.e
        if ev.type != e.EV_LED:
            return
        if ev.code == e.LED_CAPSL:
            self.caps = bool(ev.value)
        elif ev.code == e.LED_NUML:
            self.numlock = bool(ev.value)
        for dev in self.devices.values():
            try:
                dev.set_led(ev.code, ev.value)
            except OSError:
                pass

    # ---------- input ----------
    def mods(self):
        e, d = self.e, self.down
        return dict(shift=bool(d & {e.KEY_LEFTSHIFT, e.KEY_RIGHTSHIFT}),
                    ctrl=bool(d & {e.KEY_LEFTCTRL, e.KEY_RIGHTCTRL}),
                    alt=bool(d & {e.KEY_LEFTALT, e.KEY_RIGHTALT}),
                    meta=bool(d & {e.KEY_LEFTMETA, e.KEY_RIGHTMETA}))

    def active(self):
        return self.enabled and self.window_allowed

    def on_pointer_event(self, ev):
        e = self.e
        if ev.type != e.EV_KEY:
            return
        now = time.monotonic()
        if ev.code in (e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE):
            if ev.value == 1:
                self.typist.lost_track("click")      # a real click may have moved the cursor
            return
        if ev.code == e.BTN_TOUCH:
            # a finger or palm on the touchpad. Resting or brushing it doesn't move the cursor;
            # only a quick tap (tap-to-click) does - and KDE ignores taps while you're typing.
            if ev.value == 1:
                self.touch_start = now
            elif ev.value == 0:
                start = getattr(self, "touch_start", now)
                last_key = max(self.press_time.values(), default=0)
                if now - start < 0.25 and start - last_key > 0.5:
                    t = self.typist
                    if IGNORE_TOUCHPAD_TAPS:
                        pass
                    elif t.line and not re.search(r"[A-Za-z']$", t.line):
                        # between words: forget the text before the tap (safe), keep fixing what comes next
                        t.reset(False)
                    else:
                        t.lost_track("touchpad tap")

    def on_keyboard_event(self, ev):
        e = self.e
        if ev.type != e.EV_KEY:
            return
        code, value = ev.code, ev.value
        t = self.typist
        if value == 2:
            if code == e.KEY_BACKSPACE and code in self.swallow and self.active():
                # held Backspace: we send each repeat ourselves, so we always know what's on screen
                self._emit(code, 1)
                self._emit(code, 0)
                t.backspace()
                return
            # other held keys: once KDE starts repeating them we lose count of what's on screen.
            # The keyboard says "held" after ~0.25s, but KDE only repeats after its own delay.
            if code not in self.MODS and self.active() and code not in self.repeating:
                if time.monotonic() - self.press_time.get(code, 0) >= self.repeat_delay - 0.02:
                    self.repeating.add(code)
                    t.lost_track("held key %d" % code)
            return
        if value == 1:
            self.press_time[code] = time.monotonic()
            self.repeating.discard(code)
        if value == 1 and code not in self.MODS:
            self.keys_since_change = getattr(self, "keys_since_change", 0) + 1
        if value == 0:
            if code in self.swallow:
                self.swallow.discard(code)
                return
            self.forward(code, 0)
            return
        if code in self.MODS:
            self.forward(code, 1)
            return
        m = self.mods()
        # our own shortcuts: Ctrl+Alt+A / X / Q
        if m["ctrl"] and m["alt"] and code in (e.KEY_A, e.KEY_X, e.KEY_Q):
            self.swallow.add(code)
            if code == e.KEY_A:
                self.toggle_pause()
            elif code == e.KEY_X:
                self.toggle_skip_app()
            else:
                self.app.quit()
            return
        if not self.active():
            self.forward(code, 1)
            return
        if code == e.KEY_BACKSPACE:
            if m["shift"] and not (m["ctrl"] or m["alt"] or m["meta"]) and t.undo_ready():
                self.swallow.add(code)
                t.change_back()
                return
            if m["ctrl"] or m["alt"]:
                self.forward(code, 1)
                t.lost_track("ctrl/alt+backspace")
            else:
                self._emit(code, 1)     # tap it (and each repeat) so the desktop never repeats it on its own
                self._emit(code, 0)
                self.swallow.add(code)
                t.backspace()
            return
        if code in (e.KEY_ENTER, e.KEY_KPENTER):
            if not (m["shift"] or m["ctrl"] or m["alt"] or m["meta"]):
                t.before_enter()    # fix the message before it's sent
                self.forward(code, 1)
                t.reset(True)
            else:
                self.forward(code, 1)
                t.reset(m["shift"])
            return
        if m["ctrl"] or m["alt"] or m["meta"]:
            self.forward(code, 1)   # shortcuts like Ctrl+V or Alt+Tab
            t.reset(False)
            return
        ch = None
        if code in self.chars:
            lo, hi = self.chars[code]
            upper = m["shift"]
            if self.caps and lo.isalpha():
                upper = not upper
            ch = hi if upper else lo
        elif code in self.keypad_always:
            ch = self.keypad_always[code]
        elif code in self.keypad and self.numlock:
            ch = self.keypad[code]
        self.forward(code, 1)
        if ch is not None:
            t.char(ch)
        elif code in (e.KEY_CAPSLOCK, e.KEY_NUMLOCK, e.KEY_SCROLLLOCK):
            pass
        elif code in self.nav or code in self.keypad:
            t.lost_track("cursor key %d" % code)          # cursor moved
        else:
            t.reset(False)          # Tab, Esc, F-keys...

    # ---------- where it's active ----------
    def load_skip(self):
        if not os.path.exists(SKIP_PATH):
            _write(SKIP_PATH, DEFAULT_SKIP)
        with open(SKIP_PATH, encoding="utf-8") as fh:
            self.skip = [l.strip().lower() for l in fh if l.strip() and not l.lstrip().startswith("#")]

    def skipped(self, cls):
        c = cls.lower()
        return any(fnmatch.fnmatchcase(c, p) for p in self.skip)

    OVERLAYS = ("kwin_wayland", "kwin", "org.kde.plasmashell", "plasmashell", "org.kde.krunner", "")

    def window_changed(self, cls, caption, fullscreen):
        new = str(cls or "")
        keys = getattr(self, "keys_since_change", 0)
        self.keys_since_change = 0
        if new.lower() in self.OVERLAYS:
            # a KDE pop-up, notification or overlay flashed up: don't forget what you were typing
            self.real_class = getattr(self, "real_class", self.window_class)
            log("now in: %s (pop-up, ignoring)" % (new or "?"))
            return
        back_again = new == getattr(self, "real_class", None) and keys == 0
        self.real_class = new
        self.window_class = new
        self.window_allowed = not self.skipped(self.window_class) and not (PAUSE_IN_FULLSCREEN and bool(fullscreen))
        if not back_again:
            self.typist.reset(True)
        log("now in: %s - autocorrect %s" % (self.window_class or "?", "ON" if self.window_allowed else "OFF"))

    def toggle_skip_app(self):
        c = self.window_class.lower()
        if not c:
            self.app.notify("Couldn't tell which app this is")
            return
        with open(SKIP_PATH, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        if c in self.skip:
            lines = [l for l in lines if l.strip().lower() != c]
            msg = "AutoCorrect ON in " + c
        else:
            lines.append(c)
            msg = "AutoCorrect OFF in " + c
        _write(SKIP_PATH, "\n".join(lines) + "\n")
        self.load_skip()
        self.window_allowed = not self.skipped(c)
        self.typist.reset(True)
        self.app.notify(msg)

    def toggle_pause(self):
        self.enabled = not self.enabled
        self.typist.reset(False)
        self.app.notify("AutoCorrect on" if self.enabled else "AutoCorrect paused")


# =====================================================================
#  KDE: which window is in front (via a tiny KWin script)
# =====================================================================
KWIN_JS = """
var current = null;
function send() {
    var w = current;
    if (!w) {
        callDBus("%(name)s", "/", "%(name)s", "ActiveWindow", "", "", false);
        return;
    }
    callDBus("%(name)s", "/", "%(name)s", "ActiveWindow",
             String(w.resourceClass || ""), String(w.caption || ""), !!w.fullScreen);
}
function activated(w) {
    if (current) { try { current.fullScreenChanged.disconnect(send); } catch (e) {} }
    current = w;
    if (w) { try { w.fullScreenChanged.connect(send); } catch (e) {} }
    send();
}
if (workspace.windowActivated) {
    workspace.windowActivated.connect(activated);           // Plasma 6
    activated(workspace.activeWindow);
} else {
    workspace.clientActivated.connect(activated);           // Plasma 5
    activated(workspace.activeClient);
}
""" % {"name": DBUS_NAME}


class App:
    def __init__(self):
        import dbus
        import dbus.service
        from dbus.mainloop.glib import DBusGMainLoop
        from gi.repository import GLib
        self.dbus, self.GLib = dbus, GLib
        DBusGMainLoop(set_as_default=True)
        self.bus = dbus.SessionBus()
        self.loop = GLib.MainLoop()
        self.heartbeat = time.monotonic()
        self.notify_id = 0
        self.kwin_plugin = "phoneautocorrect"

        d = Dictionary(WORDS_PATH)
        self.kb = Keyboard(lambda kb: Typist(d, kb, self.notify))
        self.kb.app = self

        app = self

        class Service(dbus.service.Object):
            @dbus.service.method(DBUS_NAME)
            def ActiveWindow(self, cls, caption, fullscreen):
                app.kb.window_changed(cls, caption, fullscreen)

        self.bus_name = dbus.service.BusName(DBUS_NAME, self.bus, replace_existing=True, allow_replacement=True)
        self.service = Service(self.bus, "/")

    # ---------- startup ----------
    def attach(self, dev, handler):
        GLib = self.GLib

        def on_ready(fd, cond):
            try:
                for ev in dev.read():
                    handler(ev)
            except BlockingIOError:
                pass
            except OSError:
                log("device went away:", getattr(dev, "name", "?"))
                self.kb.drop(dev)
                return False
            return True
        GLib.io_add_watch(dev.fileno(), GLib.PRIORITY_HIGH, GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP, on_ready)

    def start(self):
        kb = self.kb
        kb.scan(lambda dev, h: None)          # find keyboards before creating the virtual one
        if not kb.devices:
            log("No keyboard found. Did you run install.sh and log out and back in?")
            sys.exit(1)
        try:
            kb.create_virtual_keyboard()
        except OSError as ex:
            kb.release_all()
            log("couldn't create the virtual keyboard (%s). Did you run install.sh and log out and back in?" % ex)
            sys.exit(1)
        for dev in kb.devices.values():
            self.attach(dev, kb.on_keyboard_event)
        for dev in kb.pointers.values():
            self.attach(dev, kb.on_pointer_event)

        def on_ui(fd, cond):
            try:
                for ev in kb.ui.read():
                    kb.on_led_event(ev)
            except (BlockingIOError, OSError):
                pass
            return True
        self.GLib.io_add_watch(kb.ui.fileno(), self.GLib.IO_IN, on_ui)

        def tick():
            self.heartbeat = time.monotonic()
            return True
        self.GLib.timeout_add(500, tick)

        def rescan():
            kb.scan(self.attach)              # new keyboards / mice plugged in
            return True
        self.GLib.timeout_add_seconds(3, rescan)

        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            try:
                from gi.repository import GLibUnix
                GLibUnix.signal_add(self.GLib.PRIORITY_HIGH, sig, self.quit)
            except ImportError:
                self.GLib.unix_signal_add(self.GLib.PRIORITY_HIGH, sig, self.quit)
        self.load_kwin_script()
        self.notify("Phone AutoCorrect is on  (Ctrl+Alt+A to pause)")
        self.heartbeat = time.monotonic()
        threading.Thread(target=self.watchdog, daemon=True).start()
        log("running")
        self.loop.run()

    def watchdog(self):
        # if something ever hangs, give the keyboard straight back to the desktop
        while True:
            time.sleep(1)
            if time.monotonic() - self.heartbeat > 4:
                log("stuck - releasing the keyboard and exiting")
                self.kb.release_all()
                os._exit(3)

    def load_kwin_script(self):
        dbus = self.dbus
        try:
            _write(KWIN_SCRIPT_PATH, KWIN_JS)
            scripting = dbus.Interface(self.bus.get_object("org.kde.KWin", "/Scripting"), "org.kde.kwin.Scripting")
            try:
                if scripting.isScriptLoaded(self.kwin_plugin):
                    scripting.unloadScript(self.kwin_plugin)
            except dbus.DBusException:
                pass
            sid = int(scripting.loadScript(KWIN_SCRIPT_PATH, self.kwin_plugin, signature="ss"))
            started = False
            for path in ("/Scripting/Script%d" % sid, "/%d" % sid):
                try:
                    dbus.Interface(self.bus.get_object("org.kde.KWin", path), "org.kde.kwin.Script").run()
                    started = True
                    break
                except dbus.DBusException:
                    continue
            if not started:
                scripting.start()
            log("watching the active window through KWin")
        except Exception as ex:
            log("couldn't ask KDE which window is active yet (", ex, ") - trying again shortly")
            self.kwin_tries = getattr(self, "kwin_tries", 0) + 1
            if self.kwin_tries < 12:
                self.GLib.timeout_add_seconds(5, lambda: self.load_kwin_script() and False)

    def unload_kwin_script(self):
        try:
            scripting = self.dbus.Interface(self.bus.get_object("org.kde.KWin", "/Scripting"), "org.kde.kwin.Scripting")
            scripting.unloadScript(self.kwin_plugin)
        except Exception:
            pass

    # ---------- misc ----------
    def notify(self, text):
        log(text)
        try:
            n = self.dbus.Interface(self.bus.get_object("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                                                        introspect=False), "org.freedesktop.Notifications")
            hints = self.dbus.Dictionary({"transient": self.dbus.Boolean(True), "urgency": self.dbus.Byte(0)}, signature="sv")

            def got_id(nid):
                self.notify_id = int(nid)
            n.Notify("Phone AutoCorrect", self.dbus.UInt32(self.notify_id), "tools-check-spelling", "Phone AutoCorrect",
                     text, self.dbus.Array([], signature="s"), hints, 2500,
                     reply_handler=got_id, error_handler=lambda err: None)   # asynchronous: never holds up typing
        except Exception:
            pass

    def quit(self, *a):
        log("stopping")
        self.kb.release_all()
        self.unload_kwin_script()
        try:
            self.kb.ui.close()
        except Exception:
            pass
        self.loop.quit()
        return False


def single_instance():
    """Only one copy at a time: starting it again closes the old one first."""
    import fcntl
    path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "phone-autocorrect.lock")
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    for attempt in range(50):
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if attempt == 0:
                try:
                    old = int(os.pread(fd, 32, 0).decode().strip() or 0)
                    if old and old != os.getpid():
                        log("closing the copy that's already running (pid %d)" % old)
                        os.kill(old, signal.SIGTERM)
                except (ValueError, ProcessLookupError, PermissionError):
                    pass
            time.sleep(0.1)
    else:
        log("another copy is still running and won't close")
        sys.exit(1)
    os.ftruncate(fd, 0)
    os.pwrite(fd, str(os.getpid()).encode(), 0)
    return fd


if __name__ == "__main__":
    _lock = single_instance()
    App().start()
