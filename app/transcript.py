"""Turn a meeting transcript into draft meeting notes, with no AI.

Reads plain text, WebVTT (.vtt), SubRip (.srt) or Whisper JSON. Finds people you already
have as contacts, likely actions, decisions and open questions using simple phrase rules.
It's a first draft to review, not a summary.
"""
import json
import re

TIMESTAMP_RE = re.compile(r"^\s*(?:\d+\s*$|(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?\s*-->\s*(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?.*$)")
INLINE_TS_RE = re.compile(r"^\s*[\[(]?(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?[\])]?\s*(?:-\s*)?")
VTT_TAG_RE = re.compile(r"</?[^>]+>")
SPEAKER_RE = re.compile(r"^\s*(?:\[)?([A-Z][\w'.-]*(?: [A-Z][\w'.-]*){0,2})(?:\])?\s*:\s+(.+)$")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])")

ACTION_RE = re.compile(
    r"\b(I'll|I will|I'm going to|we'll|we will|we need to|you need to|need(?:s)? to|can you|could you|"
    r"would you mind|please|action(?: item)?|follow(?: |-)up|to-?do|take (?:that|this) away|"
    r"send (?:it|that|this|them|you|me|over|through)|book (?:in|a)|set up|get back to|"
    r"by (?:monday|tuesday|wednesday|thursday|friday|tomorrow|next week|end of (?:the )?(?:day|week)|eod|cob))\b", re.I)
DECISION_RE = re.compile(
    r"\b(we(?:'ve| have)? decided|decision|agreed|we're going (?:to go )?with|going with|let's go with|"
    r"confirmed|the plan is|settled on|signed off|approved)\b", re.I)
REQUEST_RE = re.compile(r"\b(can|could|would|will) you\b", re.I)
FILLER_RE = re.compile(r"\b(um+|uh+|erm+|ah+|you know|I mean|like,|sort of|kind of)\b[,]?\s*", re.I)


def parse(text, filename=""):
    """Return a list of (speaker, line) from any supported format."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    stripped = text.strip()
    if filename.lower().endswith(".json") or stripped.startswith("{") or stripped.startswith("["):
        try:
            data = json.loads(stripped)
            segs = data.get("segments", []) if isinstance(data, dict) else data
            out = [(s.get("speaker") or "", (s.get("text") or "").strip()) for s in segs if isinstance(s, dict)]
            if not out and isinstance(data, dict) and data.get("text"):
                out = [("", data["text"])]
            return [o for o in out if o[1]]
        except (ValueError, AttributeError):
            pass
    out = []
    for line in text.split("\n"):
        if not line.strip() or line.strip().upper().startswith("WEBVTT") or line.strip().startswith(("NOTE ", "STYLE", "Kind:", "Language:")):
            continue
        if TIMESTAMP_RE.match(line):
            continue
        speaker = ""
        m = re.match(r"^\s*<v(?:\.[\w.]+)?\s+([^>]+)>(.*)$", line)
        if m:
            speaker, line = m.group(1).strip(), m.group(2)
        line = VTT_TAG_RE.sub("", INLINE_TS_RE.sub("", line)).strip()
        if not line:
            continue
        if not speaker:
            m = SPEAKER_RE.match(line)
            if m and len(m.group(1)) <= 30:
                speaker, line = m.group(1), m.group(2)
        out.append((speaker, line))
    # merge consecutive lines from the same speaker
    merged = []
    for sp, ln in out:
        if merged and merged[-1][0] == sp:
            merged[-1] = (sp, merged[-1][1] + " " + ln)
        else:
            merged.append((sp, ln))
    return merged


def sentences(lines):
    for sp, text in lines:
        for s in SENTENCE_RE.split(text):
            s = FILLER_RE.sub("", s).strip(" ,")
            s = re.sub(r"\s{2,}", " ", s)
            if len(s.split()) >= 4:
                yield sp, s


def tidy(s, limit=160):
    s = s[0].upper() + s[1:] if s else s
    if len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0] + "…"
    return s


def find_people(text, contacts):
    """contacts: list of names. Matches full names, and first names when only one contact has it."""
    found = {}
    firsts = {}
    for name in contacts:
        first = name.split()[0]
        firsts.setdefault(first.lower(), []).append(name)
    for name in contacts:
        n = len(re.findall(r"\b" + re.escape(name) + r"\b", text, re.I))
        first = name.split()[0]
        if len(firsts[first.lower()]) == 1 and len(first) > 2:
            n = max(n, len(re.findall(r"\b" + re.escape(first) + r"\b", text)))
        if n:
            found[name] = n
    return sorted(found, key=lambda k: -found[k])


def find_items(text, titles):
    """Existing notes or tasks whose title appears in the transcript (titles of 3+ words only)."""
    low = text.lower()
    return [t for t in titles if len(t.split()) >= 3 and t.lower() in low]


def draft(text, filename="", contacts=(), titles=(), me="", keep_full=True, max_items=12):
    lines = parse(text, filename)
    if not lines:
        return None
    full = " ".join(t for _sp, t in lines)
    speakers = []
    for sp, _t in lines:
        if sp and sp not in speakers:
            speakers.append(sp)
    contacts = list(contacts)
    me_first = (me or "").split()[0].lower() if me else ""
    firsts = {}
    for c in contacts:
        firsts.setdefault(c.split()[0].lower(), []).append(c)
    # map speaker labels to contacts ("Brett" -> "Brett Johnson") when unambiguous
    speaker_map = {}
    for sp in speakers:
        hit = [c for c in contacts if c.lower() == sp.lower()] or firsts.get(sp.split()[0].lower(), [])
        speaker_map[sp] = hit[0] if len(hit) == 1 else sp
    lines = [(speaker_map.get(sp, sp), t) for sp, t in lines]
    speakers = [speaker_map[sp] for sp in speakers]
    people = [p for p in find_people(full, contacts) if p.split()[0].lower() != me_first]
    actions, decisions, questions, seen = [], [], [], set()
    for sp, s in sentences(lines):
        key = s.lower()[:60]
        if key in seen:
            continue
        who = f"{sp}: " if sp else ""
        if DECISION_RE.search(s) and len(decisions) < max_items:
            decisions.append(who + tidy(s)); seen.add(key)
        elif ACTION_RE.search(s) and (not s.endswith("?") or REQUEST_RE.search(s)) and len(actions) < max_items:
            actions.append(who + tidy(s)); seen.add(key)
        elif s.endswith("?") and len(s.split()) >= 6 and len(questions) < 8:
            questions.append(who + tidy(s)); seen.add(key)
    related = find_items(full, titles)
    words = len(full.split())

    def link(name):
        return f"[[{name}]]" if name in contacts else name

    attendees = [sp for sp in speakers if sp.split()[0].lower() != me_first]
    for p in people:
        if p not in attendees:
            attendees.append(p)
    md = []
    md.append(f"_Draft from a transcript ({words:,} words). Found by phrase matching, not AI: check it, delete what's wrong and add what's missing._\n")
    md.append("## People mentioned\n")
    md.append("\n".join(f"- {link(p)}" for p in attendees) if attendees else "- None of your contacts were mentioned by name")
    md.append("\n## Summary\n\n_Add two or three lines on what the meeting covered._\n")
    md.append("## Decisions\n")
    md.append("\n".join(f"- {d}" for d in decisions) if decisions else "- ")
    md.append("\n## Possible actions\n")
    md.append("Delete anything that isn't an action, then use Send actions to tasks.\n")
    md.append("\n".join(f"- [ ] {a}" for a in actions) if actions else "- [ ] ")
    if questions:
        md.append("\n## Open questions\n")
        md.append("\n".join(f"- {q}" for q in questions))
    if related:
        md.append("\n## Related\n")
        md.append("\n".join(f"- [[{t}]]" for t in related))
    if keep_full:
        md.append("\n## Transcript\n")
        md.append("\n\n".join((f"**{sp}:** {t}" if sp else t) for sp, t in lines))
    return {"body": "\n".join(md).strip() + "\n", "attendees": [p for p in attendees if p], "words": words,
            "counts": {"actions": len(actions), "decisions": len(decisions), "questions": len(questions),
                       "people": len(people)}}
