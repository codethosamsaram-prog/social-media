"""Weekly "save this" carousel: a cheat-sheet built from this week's own published reels.

    python carousel.py --render              # -> carousels/<sunday>/01.jpg ... (1080x1350 JPEG)
    python carousel.py --publish --sha SHA   # images must already be pushed at commit SHA (public repo)

Carousels get the most saves in the education niche, and saves are what Instagram rewards. The content is our
own reels (DSA steps, interview "say this" lines, placement answers), so it is original and costs no new research.
Meta fetches carousel images by URL, so they are served from raw.githubusercontent.com at a pinned commit.
The caption never starts with "Day ", so slot_gate's reel count ignores it.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import textwrap
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "carousels"
QUEUE = ROOT / "topics_queue.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
W, H = 1080, 1350
HANDLE = os.environ.get("ACCOUNT_HANDLE", "code_tho_samsaram")

BG, PANEL, FG, MUTED = (13, 17, 23), (22, 27, 34), (230, 237, 243), (139, 148, 158)
ACCENT = {"dsa": (255, 158, 100), "interview": (126, 231, 135), "placement": (76, 201, 240), "quiz": (255, 209, 102)}
TAG = {"dsa": "DSA PATTERN", "interview": "INTERVIEW ANSWER", "placement": "PLACEMENT PREP", "quiz": "QUIZ"}
MIX = (("dsa", 2), ("interview", 2), ("placement", 1), ("quiz", 1))
MAX_ITEMS = 5


# ---------------------------------------------------------------------------
# Content
# ---------------------------------------------------------------------------

def _scene(item: dict[str, Any], kind: str) -> dict[str, Any] | None:
    return next((s for s in item.get("storyboard") or [] if s.get("type") == kind), None)


def _plain(text: str) -> str:
    """Pillow has no colour emoji: keep letters, digits and normal punctuation only."""
    text = re.sub(r"[^\w\s.,:;!?()'\"%₹+\-/*=<>\[\]{}#&]", "", str(text))
    return re.sub(r"\s+", " ", text).strip()


DIGITS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine".split())}


def _digits(text: str) -> str:
    """Narration-style numbers read badly on a slide: "Two zero zero" -> "200", "Five hundred" -> "500"."""
    words = "|".join(DIGITS)
    text = re.sub(rf"\b(?:(?:{words})\s+){{1,}}(?:{words})\b",
                  lambda m: "".join(DIGITS[w.lower()] for w in m.group(0).split()), text, flags=re.I)
    return re.sub(rf"\b({words})\s+hundred\b", lambda m: DIGITS[m.group(1).lower()] + "00", text, flags=re.I)


def slide_for(item: dict[str, Any]) -> dict[str, Any] | None:
    cat = item.get("category")
    topic = item.get("topic", "")
    head, _, pattern = topic.partition(" - ") if cat == "dsa" else (topic, "", "")
    title = _plain(re.sub(r"\s+explained simply$", "", head, flags=re.I))
    lines: list[str] = []
    if cat == "dsa":
        how = _scene(item, "how") or {}
        lines = [f"{s.get('title')}: {s.get('detail')}" for s in (how.get("data") or {}).get("steps", [])]
        if pattern.strip():
            lines.insert(0, f"Pattern: {pattern.strip()}")
    elif cat == "interview":
        cards = ((_scene(item, "use_cases") or {}).get("data") or {}).get("cards", [])
        lines = [f"{c.get('title')} {c.get('detail')}".strip() for c in cards]
    elif cat in ("placement", "quiz"):
        quiz = _scene(item, "quiz") or {}
        data = quiz.get("data") or {}
        if not data.get("options"):
            return None
        question = _plain(data.get("question") or title)
        company = (item.get("placement") or {}).get("company")
        title = f"{company} style: {question}" if company else f"Quiz: {question}"
        if data.get("code"):
            lines.append(f"Code: {data['code']}")
        correct = data["options"][data["correct"]]
        lines.append(f"Answer: {'ABCD'[data['correct']]}) {correct}")
        why = (quiz.get("narration") or "").split(f"The answer is {'ABCD'[data['correct']]}.", 1)[-1]
        why = why.strip()
        if why.lower().startswith(str(correct).lower()):  # "range. In Python..." repeats the answer line
            why = why[len(str(correct)):].lstrip(" .,")
        if why:
            lines.append(why)
    lines = [_digits(_plain(l)) for l in lines if _plain(l)][:4]
    if not title or len(lines) < 2:
        return None
    return {"category": cat, "title": title, "lines": lines, "id": item.get("id")}


def pick_items(now: dt.datetime) -> list[dict[str, Any]]:
    raw = json.loads(QUEUE.read_text(encoding="utf-8"))
    items = raw["items"] if isinstance(raw, dict) else raw
    since = now - dt.timedelta(days=7)

    def published(i: dict[str, Any]) -> dt.datetime | None:
        try:
            return dt.datetime.fromisoformat(str(i.get("published_at")).replace("Z", "+00:00"))
        except ValueError:
            return None

    recent = sorted((i for i in items if i.get("status") == "published" and (published(i) or since) > since),
                    key=lambda i: published(i), reverse=True)
    chosen: list[dict[str, Any]] = []
    for cat, n in MIX:
        for i in [i for i in recent if i.get("category") == cat]:
            slide = slide_for(i)
            if slide and len([c for c in chosen if c["category"] == cat]) < n and len(chosen) < MAX_ITEMS:
                chosen.append(slide)
    return chosen


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------

def _font(names: list[str], size: int):
    from PIL import ImageFont

    dirs = [ROOT / "assets" / "fonts", Path("/usr/share/fonts/truetype/dejavu"), Path("C:/Windows/Fonts")]
    for name in names:
        for d in dirs:
            if (d / name).exists():
                return ImageFont.truetype(str(d / name), size)
    return ImageFont.load_default(size)


DISPLAY = ["Anton-Regular.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"]
BODY = ["DejaVuSans.ttf", "arial.ttf"]
BODY_BOLD = ["DejaVuSans-Bold.ttf", "arialbd.ttf"]


def _wrap(draw, text: str, font, width: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if draw.textlength(test, font=font) <= width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def _frame(n: int, total: int, accent: tuple[int, int, int]):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 14], fill=accent)
    small = _font(BODY_BOLD, 30)
    d.text((70, H - 90), f"@{HANDLE}", font=small, fill=MUTED)
    label = f"{n}/{total}"
    d.text((W - 70 - d.textlength(label, font=small), H - 90), label, font=small, fill=MUTED)
    return img, d


def draw_cover(slides: list[dict[str, Any]], total: int):
    img, d = _frame(1, total, ACCENT["placement"])
    d.text((70, 150), "THIS WEEK'S", font=_font(DISPLAY, 70), fill=MUTED)
    y = 240
    for line in ["PLACEMENT", "CHEAT-SHEET"]:
        d.text((70, y), line, font=_font(DISPLAY, 150), fill=FG)
        y += 175
    y += 40
    body = _font(BODY_BOLD, 38)
    for s in slides:
        d.rounded_rectangle([70, y, 84, y + 40], radius=4, fill=ACCENT.get(s["category"], FG))
        text = _wrap(d, s["title"], body, W - 200)[0]
        d.text((110, y - 2), text, font=body, fill=FG)
        y += 72
    d.text((70, H - 200), "SWIPE  ->", font=_font(DISPLAY, 60), fill=ACCENT["placement"])
    return img


def draw_item(slide: dict[str, Any], n: int, total: int):
    accent = ACCENT.get(slide["category"], FG)
    img, d = _frame(n, total, accent)
    tag = _font(BODY_BOLD, 32)
    d.rounded_rectangle([70, 110, 110 + d.textlength(TAG[slide["category"]], font=tag), 166], radius=28, fill=accent)
    d.text((90, 118), TAG[slide["category"]], font=tag, fill=BG)
    y = 220
    tfont = _font(DISPLAY, 84)
    for line in _wrap(d, slide["title"].upper(), tfont, W - 140)[:4]:
        d.text((70, y), line, font=tfont, fill=FG)
        y += 100
    y += 40
    body = _font(BODY, 38)
    for line in slide["lines"]:
        wrapped = _wrap(d, line, body, W - 220)[:4]
        box_h = 40 + 52 * len(wrapped)
        if y + box_h > H - 140:
            break
        d.rounded_rectangle([70, y, W - 70, y + box_h], radius=22, fill=PANEL)
        d.rectangle([70, y + 18, 78, y + box_h - 18], fill=accent)
        for j, w in enumerate(wrapped):
            d.text((110, y + 20 + 52 * j), w, font=body, fill=FG)
        y += box_h + 26
    return img


def draw_end(total: int):
    img, d = _frame(total, total, ACCENT["dsa"])
    big = _font(DISPLAY, 130)
    y = 330
    for line in ["SAVE THIS", "FOR PLACEMENT", "SEASON"]:
        d.text((70, y), line, font=big, fill=FG)
        y += 150
    body = _font(BODY_BOLD, 44)
    for line in _wrap(d, f"New DSA, interview and placement reels every day on @{HANDLE}", body, W - 140):
        y += 20
        d.text((70, y + 60), line, font=body, fill=MUTED)
        y += 50
    return img


def render(now: dt.datetime) -> Path | None:
    slides = pick_items(now)
    if len(slides) < 3:
        print(f"Only {len(slides)} usable reels this week: no carousel")
        return None
    folder = OUT / now.strftime("%Y-%m-%d")
    if (folder / "posted.json").exists():
        print(f"{folder.name} already posted")
        return None
    folder.mkdir(parents=True, exist_ok=True)
    total = len(slides) + 2
    pages = [draw_cover(slides, total)] + [draw_item(s, i + 2, total) for i, s in enumerate(slides)] + [draw_end(total)]
    for i, page in enumerate(pages, 1):
        page.save(folder / f"{i:02d}.jpg", "JPEG", quality=90, optimize=True)
    (folder / "slides.json").write_text(json.dumps(slides, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Rendered {len(pages)} slides into {folder}")
    return folder


# ---------------------------------------------------------------------------
# Publishing
# ---------------------------------------------------------------------------

CAPTION = (
    "This week's placement cheat-sheet 📌 {topics}\n\n"
    "Save this for placement season.\n\n"
    "New DSA, interview and placement reels every day: @{handle}\n\n"
    "#placementpreparation #dsa #interviewprep #freshers #coding"
)


def publish(folder: Path, sha: str, repo: str) -> dict[str, Any]:
    import httpx

    sys.path.insert(0, str(ROOT))
    from config import settings

    settings.require("instagram_access_token", "instagram_user_id")
    if (folder / "posted.json").exists():
        raise SystemExit(f"{folder.name} already posted")
    images = sorted(folder.glob("*.jpg"))
    slides = json.loads((folder / "slides.json").read_text(encoding="utf-8"))
    base = f"https://raw.githubusercontent.com/{repo}/{sha}/carousels/{folder.name}"
    uid = settings.instagram_user_id

    def graph(client: httpx.Client, method: str, path: str, **params: Any) -> dict[str, Any]:
        params["access_token"] = settings.instagram_access_token
        url = f"{settings.graph_base}/{path}"
        resp = client.request(method, url, params=params if method == "GET" else None,
                              data=params if method != "GET" else None)
        data = resp.json() if resp.content else {}
        if resp.status_code >= 400 or "error" in data:
            raise RuntimeError(f"{method} {path} -> {resp.status_code}: {(data.get('error') or {}).get('message') or resp.text[:300]}")
        return data

    def wait(client: httpx.Client, container: str) -> None:
        for _ in range(60):
            code = graph(client, "GET", container, fields="status_code").get("status_code")
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"container {container} {code}")
            time.sleep(5)
        raise RuntimeError(f"container {container} not ready after 5 minutes")

    topics = "; ".join(s["title"][:60] for s in slides)
    caption = CAPTION.format(topics=topics, handle=HANDLE)
    with httpx.Client(timeout=120) as client:
        children = []
        for img in images:
            child = graph(client, "POST", f"{uid}/media", image_url=f"{base}/{img.name}", is_carousel_item="true")["id"]
            wait(client, child)
            children.append(child)
            print(f"Uploaded {img.name} -> {child}")
        parent = graph(client, "POST", f"{uid}/media", media_type="CAROUSEL", children=",".join(children),
                       caption=caption)["id"]
        wait(client, parent)
        media_id = graph(client, "POST", f"{uid}/media_publish", creation_id=parent)["id"]
        try:
            permalink = graph(client, "GET", media_id, fields="permalink").get("permalink")
        except Exception:  # noqa: BLE001 - it is live already; never post twice over a permalink
            permalink = None
    result = {"ig_media_id": media_id, "permalink": permalink, "published_at": dt.datetime.now(IST).isoformat()}
    (folder / "posted.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Published carousel {media_id} {permalink or ''}")
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--sha", help="commit that contains the images (for --publish)")
    ap.add_argument("--date", help="folder date YYYY-MM-DD (default today, IST)")
    args = ap.parse_args()
    now = dt.datetime.now(IST)
    if args.date:
        now = dt.datetime.fromisoformat(args.date).replace(tzinfo=IST, hour=12)
    folder = OUT / now.strftime("%Y-%m-%d")
    if args.render:
        made = render(now)
        if made is None:
            Path(os.environ.get("GITHUB_OUTPUT", os.devnull)).open("a").write("rendered=false\n")
            return
        Path(os.environ.get("GITHUB_OUTPUT", os.devnull)).open("a").write("rendered=true\n")
    if args.publish:
        if not args.sha:
            raise SystemExit("--publish needs --sha (the pushed commit holding the images)")
        publish(folder, args.sha, os.environ.get("GITHUB_REPOSITORY", "codethosamsaram-prog/social-media"))


if __name__ == "__main__":
    main()
