"""Rewrite city permit descriptions into clean sentences with an open model (issue 204).

An open model (Llama or Qwen) on Cloudflare Workers AI rewrites each
description that the build added automatically, following the house style
in PROMPT. Every rewrite has to pass `check()`: the same numbers as the
city's text, no new name, no sales words, a sane length. A rewrite that
fails gets one second try, told why (second_try()); if that fails too it
is never used, and the rules-only text from display_tidy.py stays.

The daily build calls `apply()` right after display_tidy.polish (phase 1):
a usable rewrite becomes the project's `description`, and the rules-only
text is kept as `descriptionCity` so the page can show the city's version.
Model: Gemma 4 26B (BUILD_MODEL), chosen from the phase 0 dry run.

`python3 describe_ai.py --dry-run` still rewrites the descriptions in
projects.json with one or more models and writes a side-by-side comparison
to data/description-dry-run.md (and .json), for trying prompt changes.

Descriptions Anthony typed or edited are never sent ("description" in a
project's `edited` list). Results are cached in data/description-rewrites.json
by model, prompt version, name and text, so unchanged text is never sent twice.

Needs CF_ACCOUNT_ID and CF_AI_TOKEN (a Cloudflare API token with Workers AI
permission). Without them, nothing is sent. Standard library only.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

PROMPT_VERSION = "3"
# Qwen3 30B was retired by Cloudflare on Nov. 20, 2026; Gemma 4 26B is the similar-cost stand-in.
MODELS = ["@cf/meta/llama-3.1-8b-instruct-fp8-fast", "@cf/google/gemma-4-26b-a4b-it"]
CACHE = os.path.join("data", "description-rewrites.json")
REVIEW = os.path.join("data", "description-review.json")   # /admin/'s "AI descriptions" (phase 2)
OUT = os.path.join("data", "description-dry-run")
BUILD_MODEL = "@cf/google/gemma-4-26b-a4b-it"
MAX_CALLS = 1500          # per run, per model: well inside Cloudflare's free daily allowance
BUILD_CALLS = 60          # per daily build: new or changed text only; the rest waits a day
BUILD_SECONDS = 150       # and no more than this long, so the refresh stays quick
SITE = "https://projects.spokanerising.com"

PROMPT = """You tidy up building-permit descriptions for a public housing tracker in Spokane, Washington. You get a project's name and the city's description. Rewrite the description in clean, plain English.

Rules:
- Keep every fact and every number in the city's text. Never add, round, or total numbers. Never add facts, adjectives, opinions, dates, or names that are not in the text. Never use sales words like luxury, stunning, or much-needed. Do not say "affordable" unless the text does.
- Numbers in AP style: spell out one through nine, use numerals for 10 and up ("a three-story building with six homes", "29 homes"). Hyphenate before a noun ("a six-unit building", "a 29-unit building", "three-story"), not after ("three stories"). Always use numerals for money, area, and percentages, written exactly as in the text. Never start a sentence with a numeral.
- Count dwellings as homes, not units or dwelling units, where it reads naturally ("an apartment building with 29 homes"); "N-unit" is fine before a noun.
- Keep the city's terms for the kind of project: short plat, unit lot subdivision, mixed-use, multifamily, change of use. Never call something single-family unless the text does.
- Use plex words, never digits: duplex, triplex, fourplex, sixplex, eightplex ("6-Plex" becomes "sixplex").
- Write "townhouses", never "townhomes".
- Spell out city shorthand: COU is "change of use", BLA is "boundary line adjustment", SFR is "single-family house". Keep "ADU" as "ADU", and keep "attached" or "detached" exactly as the text says.
- Sentence case. Keep proper names capitalized. Use the Oxford comma and AP street abbreviations (St., Ave., Blvd.).
- Cut permit-office boilerplate ("trade permits to be pulled separately", "per plans", "see attached") and repeated lines.
- Never mention the project's name; the page's title already shows it. If the description begins with the project's name, or with another clear project name, cut it from the text.
- One or two complete sentences, present tense, under 40 words. Start with what is being built, as a noun: "A new...", "A conversion of...", "A short plat...". Never start with a verb.

Answer in exactly two lines and nothing else:
NAME: the clear project name the description begins with, if it has one that is not just an address, else none
TEXT: the rewritten description"""

EXAMPLES = [
    ("Monroe Lofts", "MONROE LOFTS Renovation of a funeral home to apartments",
     "NAME: Monroe Lofts\nTEXT: A conversion of a former funeral home into apartments."),
    ("St. Agnes Family Haven", "New 3 story multi-family building and associated site improvements. 24 dwelling units.",
     "NAME: none\nTEXT: A new three-story multifamily building with 24 homes, plus site improvements."),
    ("1915 N Cook St", "Cook St 6-Plex New 6-Plex apartment building.",
     "NAME: Cook St 6-Plex\nTEXT: A new sixplex apartment building."),
    ("2410 E Hartson Ave",
     "New 3 story 3 unit residential building. New 2 story 4 unit residential building. New 3 story 4 unit residential building.",
     "NAME: none\nTEXT: Three new residential buildings: a three-story building with three homes, a two-story building with four, and a three-story building with four."),
    ("618 W Shannon Ave", "New 8 Bedroom Duplex with garage, finished basement, and air conditioning.",
     "NAME: none\nTEXT: A new duplex with eight bedrooms, a garage, a finished basement, and air conditioning."),
]


# ---------------------------------------------------------------- numbers

WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}
ORDINALS = {w: i + 1 for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth".split())}
PLEX = {"duplex": 2, "triplex": 3, "fourplex": 4, "quadplex": 4, "fiveplex": 5, "sixplex": 6,
        "sevenplex": 7, "eightplex": 8}


PLEX_WORD = {2: "duplex", 3: "triplex", 4: "fourplex", 5: "fiveplex", 6: "sixplex", 7: "sevenplex", 8: "eightplex"}


def not_counts(text):
    """Lower-cased text without the "numbers" that aren't counts: "one-family"
    (= single-family) and "one" as a pronoun ("one with 12 homes"). "4-unit" and "4 plex" become "fourplex", so a
    rewrite that says "fourplex" keeps the fact. "L2" (a floor) is level 2,
    "x3" is 3."""
    t = (text or "").lower()
    t = re.sub(r"\bone[- ]family\b", "single-family", t)
    t = re.sub(r"\b(" + "|".join(WORDS) + r")\s*\(\d+\)", r"\1", t)     # legal style: "two (2)"
    t = re.sub(r"\b[a-z]+\d*-\d+[a-z]*\b", " ", t)                         # codes like OT-FIRE-26, Z26-105FSP
    t = re.sub(r"\b([2-8])[- ]?(?:units?|plex(?:es)?)\b", lambda m: PLEX_WORD[int(m.group(1))], t)
    t = re.sub(r"\bl(\d)\b", r"level \1", t)
    t = re.sub(r"\bx(\d+)\b", r"\1", t)
    return re.sub(r"\bone(?=\s+(with|of|and|another|each)\b)", " ", t)


def only_bare_one(text):
    """True when the text's only 1 is the plain word "one", which reads the
    same as "a" ("One Duplex" = "a duplex"), so it may come or go."""
    return "1" in numbers(text) and "1" not in numbers(re.sub(r"\bone\b(?!-)", " ", text, flags=re.I))


def numbers(text):
    """Every number in the text, as a set of strings: digits, spelled-out
    numbers ("twenty-four"), ordinals and plex words all become digits.
    "12,000" is 12000; "3.3" stays 3.3. Digits inside permit numbers
    (B25M0032) don't count."""
    t = not_counts(text)
    found = set()
    # A number may run straight into its unit ("30,000sf", "2nd").
    for m in re.finditer(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?=[a-z]*(?![\w]))", t):
        n = m.group(0).rstrip(",").replace(",", "")
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        found.add(str(int(n)) if n.isdigit() else n)
    for m in re.finditer(r"\b(" + "|".join(TENS) + r")(?:[- ](" + "|".join(list(WORDS)[1:10]) + r"))?\b", t):
        found.add(str(TENS[m.group(1)] + (WORDS[m.group(2)] if m.group(2) else 0)))
    t = re.sub(r"\b(" + "|".join(TENS) + r")[- ](" + "|".join(list(WORDS)[1:10]) + r")\b", " ", t)
    for w, n in WORDS.items():
        if re.search(r"\b" + w + r"\b", t):
            found.add(str(n))
    for w, n in ORDINALS.items():
        if re.search(r"\b" + w + r"\b", t):
            found.add(str(n))
    for w, n in PLEX.items():
        if re.search(r"\b" + w + r"(es)?\b", t):
            found.add(str(n))
    return found


def counted(text):
    """How many times each number appears (one sentence's numbers at a time)."""
    from collections import Counter
    c = Counter()
    for piece in re.findall(r"[\w$.,-]+", not_counts(text)):
        # A building type said twice ("New Duplex ... New Duplex", "6-Plex
        # New 6-Plex") is one fact, so plex words count once (as a set).
        if re.search(r"plex(es)?\W*$", piece, re.I):
            continue
        for n in numbers(piece):
            c[n] += 1
    return c


def parts(text):
    """How many separate lines the city's text has (sentences or ' / ' parts):
    the only number the model may add, as a count of buildings."""
    return len([p for p in re.split(r"(?<=[.!?])\s+|\s+/\s+", text or "") if re.search(r"[A-Za-z]", p)])


# ---------------------------------------------------------------- checks

ME = r"(?<!Phase )(?<!Type )(?<!Class )\bI\b"   # the model talking, not "Phase I" or "Type I"
BANNED = [r"\bluxur", r"\bstunning\b", r"\bmuch[- ]needed\b", r"\bvibrant\b", r"\bstate[- ]of[- ]the[- ]art\b",
          r"\bboasts?\b", r"\bnestled\b", r"\bcharming\b", r"\bexciting\b", r"\bhere is\b",
          r"\bhere's\b", r"^sure\b", ME, r"\brewrit", r"\bcity'?s? (text|description)\b", r"\btownhomes?\b"]
# Words a rewrite may use only when the city's text has them (or its shorthand).
ONLY_IF_SOURCE = [(r"\baffordab", r"\baffordab"), (r"\bsenior", r"\bsenior"), (r"\bmodern\b", r"\bmodern\b"),
                  (r"\bmarket[- ]rate\b", r"\bmarket[- ]rate\b"), (r"\bincome\b", r"\bincome\b"),
                  (r"\bsingle[- ]family\b", r"\bsingle[- ]family\b|\bSFR\b|\bone[- ]family\b"),
                  (r"\bdetached\b", r"\bdetached\b|\bDADU\b"), (r"\battached\b", r"\battached\b"),
                  (r"\baccessory dwelling\b", r"\baccessory dwelling\b")]
# Sentences the build writes itself (houses.py's short plats): already clean,
# and their number style changes with the rules in phase 1, not the model.
OURS = re.compile(r"^An? [\w-]+-lot [\w -]+, dividing land for [\w-]+ new homes?\.$")


def finish(text):
    """House-style fixes the model doesn't always make: "10,000sf" and
    "10,000 sq ft" become "10,000 sq. ft."."""
    t = re.sub(r"(\d[\d,]*)\s?(?:sf|sq\.?\s?ft)\b\.?", r"\1 sq. ft.", text or "", flags=re.I)
    return re.sub(r"sq\. ft\.\.", "sq. ft.", t)


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def looks_like_address(name):
    return bool(re.match(r"^\d+\s+\w", (name or "").strip()))


SUFFIX = r"(?:st|street|ave|avenue|rd|road|blvd|ln|lane|ct|court|dr|drive|pl|place|way|trail|pkwy)"
STREET = r"\d{1,6}\s+(?:[NSEW]|NE|NW|SE|SW|north|south|east|west)\.?\s+\w+(?:\s+" + SUFFIX + r"\b\.?)?"
# Street names by number ("25th Ave", "29th & Garfield"), with no house number.
ORDINAL_STREET = r"\b\d+(?:st|nd|rd|th)(?=\s+(?:" + SUFFIX + r"\b|&|and\b))"
# What the model is told to cut, or may leave out, so a number in it is no
# loss: dates and years, parcel numbers, lot and plan numbers in a plat
# proposal, bedroom/bath splits like "(5/3)", owner-builder resale rules and
# revision notes, and years ("2018 IRC", "late fall of 2025").
BOILERPLATE = [
    r"\brevision on \S+ to\b(?:approx\.|[^.])*\.",
    r"\b\d{1,2}/\d{1,2}/\d{2,4}(?!\d)",
    r"\b(?:19|20)\d\d\b(?!\s*(?:sq|sf|square|gsf|ft|feet|units?|homes|acres|stalls|spaces)\b)",
    r"\bparcel\s*#?\s*[\d.-]+",
    r"\blots?\s+\d+(?:\s*(?:,|and|&)\s*(?:and\s+)?\d+)*",
    r"\b(?:lot\s*)?plan\s*\d+",
    r"\(\d+/\d+\)",
    r"\b(?:cannot|can not|may not|no intent to)\s+sell\s+within\s+(?:\d+|one)?\s*years?\b",
]


def loose(name):
    """A pattern for a name that ignores spacing and punctuation, so
    "Multifamily" matches the city's "Multi-Family"."""
    chars = [re.escape(c) for c in name if c.isalnum()]
    return r"[^a-z0-9]*".join(chars)


def strip_names(source, name=None, suggested=None, address=None):
    """The city's text without what the model is told to cut, or may drop
    because the page shows it: the project's name, a name it found, the
    address, any other street address ("1830 E 5th Fourplex") or numbered
    street, and boilerplate."""
    t = source
    for n in (suggested, name, address):
        if n and loose(n):
            t = re.sub(loose(n), " ", t, count=1, flags=re.I)
    t = re.sub(STREET, " ", t, flags=re.I)
    t = re.sub(ORDINAL_STREET, " ", t, flags=re.I)
    for pat in BOILERPLATE:
        t = re.sub(pat, " ", t, flags=re.I)
    return t


def check(source, output, name=None, suggested=None, address=None):
    """None if the rewrite can be used, else the reason it can't."""
    out = (output or "").strip()
    if not out:
        return "empty"
    if "\n" in out:
        return "more than one paragraph"
    if len(out) > len(source) * 1.6 + 60 or len(out) > 400:
        return "too long"
    if len(re.findall(r"\w+", out)) > 55:
        return "more than 55 words"
    for pat in BANNED:
        m = re.search(pat, out, re.I if pat != ME else 0)
        if m:
            return f"word not allowed: {m.group(0)!r}"
    for pat, src_pat in ONLY_IF_SOURCE:
        m = re.search(pat, out, re.I)
        if m and not re.search(src_pat, source, re.I):
            return f"added word: {m.group(0)!r}"
    trimmed = strip_names(source, name, suggested, address)
    have, got = numbers(trimmed), numbers(out)
    # A number the city gives twice ("a 4-lot plat for 4 new homes") must
    # appear twice: one copy dropped is a dropped fact. Repeated whole lines
    # are the exception, folded into one ("three buildings, each...").
    counts_in, counts_out = counted(trimmed), counted(out)
    short = [n for n in counts_in if counts_out.get(n, 0) < counts_in[n]]
    missing = have - got
    if only_bare_one(trimmed):
        missing.discard("1")
        short = [n for n in short if n != "1"]
    if short and not missing and parts(source) <= 1:
        missing = set(short)
    extra = got - numbers(source)   # a number from the name or address may stay
    if extra == {str(parts(source))} and parts(source) > 1:
        extra = set()
    if only_bare_one(out):
        extra.discard("1")
    if missing:
        return "dropped number " + ", ".join(sorted(missing, key=lambda x: float(x)))
    if extra:
        return "added number " + ", ".join(sorted(extra, key=lambda x: float(x)))
    if re.match(r"^\d", out):
        return "starts with a numeral"
    if suggested:
        if norm(suggested) not in norm(source):
            return f"name {suggested!r} isn't in the city's text"
    return None


# ---------------------------------------------------------------- the model

def parse(reply):
    """The model's two lines → (name or None, text)."""
    reply = re.sub(r"<think>.*?</think>", "", reply or "", flags=re.S).strip()
    name, text = None, None
    for line in reply.splitlines():
        m = re.match(r"\s*\**\s*(NAME|TEXT)\s*\**\s*:\s*\**\s*(.*)", line, re.I)
        if m:
            val = m.group(2).strip().strip('"').strip()
            if m.group(1).upper() == "NAME":
                name = None if val.lower() in ("", "none", "n/a", "null") else val
            else:
                text = val
    if text is None:
        text = reply
    return name, text.strip().strip('"').strip()


def messages(model, name, source):
    msgs = [{"role": "system", "content": PROMPT}]
    for n, s, a in EXAMPLES:
        msgs.append({"role": "user", "content": f"Project name: {n}\nCity description: {s}"})
        msgs.append({"role": "assistant", "content": a})
    user = f"Project name: {name}\nCity description: {source}"
    if "qwen3" in model:
        user += " /no_think"
    msgs.append({"role": "user", "content": user})
    return msgs


LIMIT = "call limit for this run reached"


class Stop(Exception):
    """Cloudflare said no more today (quota, bad token): stop asking this run."""


def cloudflare(model, msgs, account=None, token=None):
    account = account or os.environ.get("CF_ACCOUNT_ID", "").strip()
    token = token or os.environ.get("CF_AI_TOKEN", "").strip()
    if not account or not token:
        raise Stop("CF_ACCOUNT_ID or CF_AI_TOKEN isn't set")
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
    payload = {"messages": msgs, "max_tokens": 220, "temperature": 0.2}
    if "gemma-4" in model or "qwen3" in model:
        # Reasoning models: ask for no thinking, and leave room in case they think anyway.
        payload.update(max_tokens=1200, max_completion_tokens=1200,
                       chat_template_kwargs={"enable_thinking": False})
    body = json.dumps(payload).encode()
    for attempt in range(2):
        req = urllib.request.Request(url, data=body, method="POST", headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            res = data.get("result") or {}
            text = None
            if isinstance(res, dict) and res.get("response"):
                text = res["response"]
            elif isinstance(res, dict) and res.get("choices"):
                choice = res["choices"][0]
                text = (choice.get("message") or {}).get("content")
            if not isinstance(text, str) or not text.strip():
                why = res.get("choices", [{}])[0].get("finish_reason") if isinstance(res, dict) and res.get("choices") else None
                raise ValueError(f"no text in the answer (finish: {why}): {json.dumps(res)[-300:]}")
            return text
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code in (401, 403, 404, 410, 429) or "neuron" in detail.lower():
                raise Stop(f"Cloudflare {e.code}: {detail}")
            if attempt:
                raise RuntimeError(f"Cloudflare {e.code}: {detail}")
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt:
                raise RuntimeError(str(e))
        time.sleep(3)


# ---------------------------------------------------------------- rewriting

def key(model, name, source):
    return hashlib.sha256(f"{model}\n{PROMPT_VERSION}\n{name}\n{source}".encode()).hexdigest()[:20]


def load_cache(path=CACHE):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_cache(cache, path=CACHE):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(cache, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")


def eligible(p):
    """Projects whose description the model may rewrite."""
    d = (p.get("description") or "").strip()
    return bool(p.get("autoAdded") and d and not OURS.match(d)
                and "description" not in (p.get("edited") or []))


def rewrite(p, model, cache, ask=cloudflare, budget=None):
    """The cached or fresh rewrite for one project: a dict with output, name,
    reason (None when usable). Raises Stop when Cloudflare refuses."""
    source, name = p["description"].strip(), (p.get("name") or "").strip()
    k = key(model, name, source)
    if k in cache:
        r = cache[k]
        r["output"] = finish(r["output"])
        r["reason"] = check(source, r["output"], name, r.get("name"), p.get("address"))   # the checks may have changed since
        return second_try(p, model, r, ask, budget)
    if budget is not None:
        if budget[0] <= 0:
            raise Stop(LIMIT)
        budget[0] -= 1
    try:
        reply = ask(model, messages(model, name, source))
    except Stop:
        raise
    except Exception as e:  # one bad answer never stops the run
        return {"model": model, "source": source, "output": "", "name": None, "reason": f"error: {e}"}
    reply, text, suggested, reason = answer(p, reply)
    entry = {"model": model, "prompt": PROMPT_VERSION, "source": source, "projectName": name,
             "raw": reply.strip()[:600], "output": text, "name": suggested, "reason": reason,
             "at": datetime.date.today().isoformat()}
    cache[k] = entry
    return second_try(p, model, entry, ask, budget)


def answer(p, reply):
    """The model's reply → (reply, text, suggested name, reason it can't be used or None)."""
    source, name = p["description"].strip(), (p.get("name") or "").strip()
    reply = reply if isinstance(reply, str) else ""
    suggested, text = parse(reply)
    text = finish(text)
    if suggested and norm(suggested) == norm(name):
        suggested = None   # the name it stripped is the one the project already has
    # A name is only offered when the project's name is just its address and
    # Anthony hasn't edited it (Dec. 1 naming rule).
    if suggested and (not looks_like_address(name) or "name" in (p.get("edited") or [])):
        suggested = None
    return reply, text, suggested, check(source, text, name, suggested, p.get("address"))


def feedback(reason):
    """What to tell the model when its first rewrite failed a check."""
    fmt = " Answer in the same two lines. You may use up to 50 words if you need them to keep every fact."
    if reason.startswith("dropped number"):
        return (f"Your rewrite left out facts. These numbers from the city's text are missing: {reason[15:]}. "
                "Every number is a fact (stories, height, floor area, homes, buildings). Rewrite it again with all of them, "
                "as words or numerals by the style rules." + fmt)
    if reason.startswith("added number"):
        return (f"Your rewrite added numbers that are not in the city's text: {reason[13:]}. "
                "Rewrite it again with only the city's numbers." + fmt)
    if reason.startswith(("added word", "word not allowed")):
        word = reason.split(":", 1)[1].strip()
        return f"Your rewrite says {word}, which the rules don't allow for this text. Rewrite it again without it." + fmt
    return f"Your rewrite can't be used ({reason}). Rewrite it again, following every rule." + fmt


def second_try(p, model, r, ask, budget):
    """One more call when a rewrite fails a check (not a failed call): the
    model sees its answer and the reason, and tries again. Every check
    still applies, and each rewrite gets one second try at most. Only in
    runs with a call budget (the build and the dry run), out of that budget."""
    reason = r.get("reason")
    if (not reason or reason.startswith("error") or r.get("retried") or not r.get("raw")
            or budget is None or budget[0] <= 0):
        return r
    budget[0] -= 1
    msgs = messages(model, (p.get("name") or "").strip(), p["description"].strip()) + [
        {"role": "assistant", "content": r["raw"]}, {"role": "user", "content": feedback(reason)}]
    try:
        reply = ask(model, msgs)
    except Stop:
        budget[0] += 1     # not spent; asked again on a day Cloudflare says yes
        raise
    except Exception:  # noqa: BLE001 - a failed second try leaves the first rejection
        return r
    r["retried"] = True
    reply, text, suggested, why = answer(p, reply)
    if why:
        r.update(retryOutput=text, retryReason=why)
    else:
        r.update(firstOutput=r["output"], firstReason=reason, raw=reply.strip()[:600], output=text,
                 name=suggested, reason=None, at=datetime.date.today().isoformat())
    return r


# ---------------------------------------------------------------- the build

def apply(projects, ask=None, model=BUILD_MODEL, cache_path=CACHE, log=print, clock=time.monotonic, review_path=REVIEW):
    """Phase 1, called by build.py: give each eligible project its rewrite.
    Cached rewrites are used even without a Cloudflare key; new or changed
    text is sent only when the key is set, up to BUILD_CALLS and BUILD_SECONDS
    a build. Anything not rewritten keeps the rules-only text. Your edited
    descriptions are never touched (eligible()), and a name is only taken
    from the text when the project's name is just its address and you
    haven't renamed it."""
    if ask is None and os.environ.get("CF_ACCOUNT_ID") and os.environ.get("CF_AI_TOKEN"):
        ask = cloudflare
    cache = load_cache(cache_path)
    budget = [BUILD_CALLS if ask else 0]
    start, used, sent, stopped, review = clock(), 0, 0, None, []
    for p in projects:
        p.pop("descriptionCity", None)
        if not eligible(p):
            continue
        if clock() - start > BUILD_SECONDS:
            budget[0] = 0
        before = budget[0]
        try:
            r = rewrite(p, model, cache, ask or cloudflare, budget)   # budget 0 without a key: cache only
        except Stop as e:
            if str(e) != LIMIT and not stopped:
                stopped = str(e)
            budget[0] = 0
            continue
        sent += before - budget[0]
        if r.get("reason") or not r.get("output"):
            continue
        review.append({"id": p.get("id"), "name": p.get("name"), "ai": r["output"], "city": p["description"],
                       "since": r.get("at") or datetime.date.today().isoformat()})
        p["descriptionCity"] = p["description"]
        p["description"] = r["output"]
        used += 1
        edited = p.get("edited") or []
        if r.get("name") and looks_like_address(p.get("name")) and "name" not in edited:
            p["name"] = r["name"]
    save_cache(cache, cache_path)
    for item in review:                     # the name as the site shows it, after any taken from the text
        item["name"] = next((p.get("name") for p in projects if p.get("id") == item["id"]), item["name"])
    if review_path:
        with open(review_path, "w", encoding="utf-8") as f:
            review.sort(key=lambda x: (x["name"] or "").lower())
            review.sort(key=lambda x: x["since"], reverse=True)   # newest first, then by name
            json.dump(review, f, indent=1, ensure_ascii=False)
            f.write("\n")
    note = f"Descriptions: {used} rewritten by {model.split('/')[-1]} ({sent} sent today)"
    if stopped:
        note += f"; stopped asking: {stopped}"
    log(note + ".")
    return used


# ---------------------------------------------------------------- dry run

def cell(s):
    return (s or "").replace("|", "\\|").replace("\n", " ")


def dry_run(projects, models, ask=cloudflare, cache_path=CACHE, out=OUT, limit=None, log=print):
    cache = load_cache(cache_path)
    todo = [p for p in projects if eligible(p)]
    skipped = sum(1 for p in projects if p.get("autoAdded") and "description" in (p.get("edited") or []))
    ours = sum(1 for p in projects if OURS.match((p.get("description") or "").strip()))
    if limit:
        todo = todo[:limit]
    rows, stopped = [], {}
    for model in models:
        budget = [MAX_CALLS]
        for p in todo:
            if model in stopped:
                break
            try:
                r = rewrite(p, model, cache, ask, budget)
            except Stop as e:
                stopped[model] = str(e)
                log(f"{model}: stopped: {e}")
                break
            rows.append((p, model, r))
        save_cache(cache, cache_path)

    by_project = {}
    for p, model, r in rows:
        by_project.setdefault(p["id"], (p, {}))[1][model] = r
    stats = {m: {"ok": 0, "rejected": 0} for m in models}
    for _, (_, rs) in by_project.items():
        for m, r in rs.items():
            stats[m]["ok" if not r["reason"] else "rejected"] += 1

    result = {"builtAt": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
              "prompt": PROMPT_VERSION, "models": models, "stats": stats, "stopped": stopped,
              "skippedEdited": skipped, "skippedOurs": ours,
              "projects": [{"id": pid, "name": p.get("name"), "source": p["description"],
                            "rewrites": {m: {k: r.get(k) for k in ("output", "name", "reason")} for m, r in rs.items()}}
                           for pid, (p, rs) in by_project.items()]}
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out + ".json", "w") as f:
        json.dump(result, f, indent=1, ensure_ascii=False)
        f.write("\n")

    short = {m: m.split("/")[-1] for m in models}
    lines = ["# Description rewrites: dry run (issue 204)", "",
             f"Built {result['builtAt'][:16].replace('T', ' ')} UTC · prompt v{PROMPT_VERSION} · "
             f"{len(by_project)} projects · skipped: {skipped} you edited, {ours} the build wrote itself (short plats).", ""]
    for m in models:
        s = stats[m]
        lines.append(f"- **{short[m]}**: {s['ok']} usable, {s['rejected']} rejected (city text kept)"
                     + (f". Stopped early: {stopped[m]}" if m in stopped else ""))
    lines += ["", "✗ = rejected by the checks; the site would keep the city text. "
              "**Name:** a project name the model found in the text, offered only when the project's name is just its address.", ""]
    lines.append("| Project | City text | " + " | ".join(short[m] for m in models) + " |")
    lines.append("|---|---|" + "---|" * len(models))
    for pid, (p, rs) in by_project.items():
        cols = []
        for m in models:
            r = rs.get(m)
            if not r:
                cols.append("")
                continue
            c = cell(r["output"]) or "—"
            if r["reason"]:
                c = f"✗ {c} *({cell(r['reason'])})*"
            if r.get("name") and not r["reason"]:
                c += f" **Name:** {cell(r['name'])}"
            cols.append(c)
        lines.append(f"| [{cell(p.get('name'))}]({SITE}/p/{pid}/) | {cell(p['description'])} | " + " | ".join(cols) + " |")
    with open(out + ".md", "w") as f:
        f.write("\n".join(lines) + "\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write("\n".join(lines[:8 + len(models)]) + "\n\nFull table: `data/description-dry-run.md`\n")
    log(f"{len(by_project)} projects; " + "; ".join(f"{short[m]}: {stats[m]['ok']} usable, {stats[m]['rejected']} rejected" for m in models))
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="rewrite projects.json's descriptions into data/description-dry-run.*")
    ap.add_argument("--models", default=",".join(MODELS), help="comma-separated Workers AI model ids")
    ap.add_argument("--limit", type=int, default=None, help="only the first N projects (for a quick test)")
    a = ap.parse_args(argv)
    if not a.dry_run:
        ap.print_help()
        return 0
    if not (os.environ.get("CF_ACCOUNT_ID") and os.environ.get("CF_AI_TOKEN")):
        print("::warning::CF_ACCOUNT_ID or CF_AI_TOKEN isn't set, so nothing was sent. See issue 204 for the setup.")
        return 1
    with open("projects.json") as f:
        projects = json.load(f)["projects"]
    models = [m.strip() for m in a.models.split(",") if m.strip()]
    dry_run(projects, models, limit=a.limit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
