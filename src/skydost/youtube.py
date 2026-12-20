"""YouTube search-page parsing (no API key, no browser automation)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import quote_plus


@dataclass
class Video:
    id: str
    title: str


def search_url(query: str) -> str:
    return "https://www.youtube.com/results?search_query=" + quote_plus(query)


def watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}&autoplay=1"


def _walk(node, out: list) -> None:
    if isinstance(node, dict):
        vr = node.get("videoRenderer")
        if isinstance(vr, dict) and vr.get("videoId"):
            runs = (vr.get("title") or {}).get("runs") or [{}]
            title = "".join(r.get("text", "") for r in runs).strip()
            out.append(Video(vr["videoId"], title or "Untitled video"))
        for v in node.values():
            _walk(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk(v, out)


def parse_results(html: str, limit: int = 15) -> list[Video]:
    """Ordered, de-duplicated list of real video results (ads/shorts skipped)."""
    videos: list[Video] = []
    m = re.search(r"ytInitialData\s*=\s*(\{.*?\})\s*;\s*</script>", html, re.S)
    if m:
        try:
            _walk(json.loads(m.group(1)), videos)
        except ValueError:
            videos = []
    if not videos:  # regex fallback if the JSON layout changes
        for vid, title in re.findall(
                r'"videoRenderer":\{"videoId":"([\w-]{11})".*?"title":\{"runs":\[\{"text":"(.*?)"\}',
                html, re.S):
            videos.append(Video(vid, title))
    seen, unique = set(), []
    for v in videos:
        if v.id not in seen:
            seen.add(v.id)
            unique.append(v)
    return unique[:limit]
