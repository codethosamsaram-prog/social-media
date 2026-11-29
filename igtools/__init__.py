"""Instagram writing checks for the reel pipeline.

Vendored (stdlib only, no network) from github.com/Jakeschincariol/instagram-agent-skill (MIT, see LICENSE):
humanize.py / detect.py / slop.json (ig-human), hookscore.py / hooks.json (ig-reel), caption.py (ig-caption).

The pipeline is unattended, so nothing here ever blocks a post: polish() cleans text, scores are logged only.
"""
from __future__ import annotations

import copy
import functools
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import caption as _caption  # noqa: E402
import hookscore as _hookscore  # noqa: E402
import humanize as _humanize  # noqa: E402

# Words the slop list strips that are plain, correct tech vocabulary on a coding channel.
KEEP_WORDS = {"ecosystem", "hack", "thus", "hence", "curated", "robust", "harness"}
# Narration goes to TTS: arrows and dots would be read out as symbols ("minus greater than").
SPOKEN_SKIP_TYPO = {"→", "·", "•"}


@functools.lru_cache(maxsize=2)
def _lexicon(spoken: bool) -> dict[str, Any]:
    lex = copy.deepcopy(json.loads((HERE / "slop.json").read_text(encoding="utf-8")))
    lex["words"] = [w for w in lex["words"] if w["find"].lower() not in KEEP_WORDS]
    if spoken:
        lex["typographic"] = [t for t in lex["typographic"] if t["from"] not in SPOKEN_SKIP_TYPO]
    return lex


def polish(text: str, spoken: bool = False) -> tuple[str, list[str]]:
    """Strip invisible characters, em dashes and slop phrases. Returns (clean text, list of changes)."""
    if not text or not text.strip():
        return text, []
    clean, report = _humanize.humanize(text, _lexicon(spoken))
    # A deleted phrase can leave its punctuation behind ("ecosystem. Stop scrolling!" -> "ecosystem.!").
    clean = re.sub(r"(?<!\.)\.[!?]+", ".", clean.strip())
    clean = re.sub(r"\s{2,}", " ", clean) if spoken else clean
    changes = [f"{h['find']} -> {h['replace']}" for h in report["lexical"]]
    changes += [f"{h.get('name', 'typo')}" for h in report["typographic"]]
    if report["invisible"]:
        changes.append(f"{sum(h.get('count', 1) for h in report['invisible'])} invisible chars")
    return clean, changes


def hook_score(line: str) -> tuple[float, str, list[str]]:
    """Score a spoken opening line 0-100 (ig-reel hookscore). Returns (score, verdict, dealbreakers)."""
    _, overall, verdict, flags = _hookscore.run(line)
    return round(overall, 1), verdict, flags


def caption_report(text: str) -> list[str]:
    """ig-caption lint: the WARN/FAIL lines only."""
    a = _caption.analyse(text)
    return [f"{c['status']} {c['check']}: {c['detail']}" for c in a.get("checks", []) if c.get("status") != "PASS"]
