import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

TITLE_ID = os.getenv("NAVER_WEBTOON_TITLE_ID") or "833041"
WEBHOOK = os.environ["DISCORD_WEBHOOK_URL"]
STATE_PATH = Path("state.json")

API_URL = f"https://comic.naver.com/api/article/list?titleId={TITLE_ID}&page=1"
LIST_URL = f"https://comic.naver.com/webtoon/list?titleId={TITLE_ID}"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
    "Referer": "https://comic.naver.com/",
}

def get_episode_rows():
    """Try Naver's public episode-list response first, then the public list page."""
    response = requests.get(API_URL, headers=HEADERS, timeout=25)
    response.raise_for_status()
    payload = response.json()

    rows = None
    if isinstance(payload, dict):
        for key in ("articleList", "articles", "list", "contentList"):
            if isinstance(payload.get(key), list):
                rows = payload[key]
                break
        if rows is None:
            # Some API responses nest the list one level down.
            for value in payload.values():
                if isinstance(value, dict):
                    for key in ("articleList", "articles", "list", "contentList"):
                        if isinstance(value.get(key), list):
                            rows = value[key]
                            break
                if rows is not None:
                    break
    if rows is None:
        raise RuntimeError("네이버웹툰 회차 API 응답에서 회차 목록을 찾지 못했습니다.")

    episodes = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        no = row.get("no") or row.get("articleNo") or row.get("episodeNo")
        title = row.get("subtitle") or row.get("title") or row.get("episodeTitle") or (f"{no}화" if no else None)
        if no is None or not title:
            continue
        thumbnail = (
            row.get("thumbnailUrl") or row.get("thumbnail") or
            row.get("imageUrl") or row.get("thumbUrl") or ""
        )
        if thumbnail.startswith("//"):
            thumbnail = "https:" + thumbnail
        elif thumbnail.startswith("/"):
            thumbnail = urljoin("https://comic.naver.com", thumbnail)
        link = f"https://comic.naver.com/webtoon/detail?titleId={TITLE_ID}&no={no}"
        episodes.append({
            "id": str(no),
            "title": str(title),
            "url": link,
            "thumbnail": thumbnail,
        })
    if not episodes:
        raise RuntimeError("회차 목록은 받았지만 회차 번호를 해석하지 못했습니다.")
    return episodes

def send_discord(episode):
    embed = {
        "title": f"사운즈라이크 · {episode['title']}",
        "url": episode["url"],
        "description": "새로운 회차가 업데이트되었습니다!",
        "color": 0x5865F2,
        "footer": {"text": "NAVER WEBTOON · 사운즈라이크"},
    }
    if episode.get("thumbnail"):
        embed["thumbnail"] = {"url": episode["thumbnail"]}
    payload = {
        "content": "@everyone",
        "embeds": [embed],
        "allowed_mentions": {"parse": ["everyone"]},
    }
    response = requests.post(WEBHOOK, json=payload, timeout=25)
    response.raise_for_status()

def main():
    episodes = get_episode_rows()
    # API normally returns newest first. Compare numeric episode numbers safely.
    episodes.sort(key=lambda item: int(re.sub(r"\D", "", item["id"]) or "0"), reverse=True)
    state = json.loads(STATE_PATH.read_text("utf-8")) if STATE_PATH.exists() else {}
    newest_id = episodes[0]["id"]

    if not state.get("last_episode_id"):
        # First run: save the current latest episode as a baseline, don't spam old episodes.
        state["last_episode_id"] = newest_id
        STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), "utf-8")
        print(f"초기 기준 회차 저장: {newest_id} (알림은 보내지 않음)")
        return

    last_id = str(state["last_episode_id"])
    unseen = []
    for episode in episodes:
        if int(episode["id"]) > int(last_id):
            unseen.append(episode)
    unseen.sort(key=lambda item: int(item["id"]))

    for episode in unseen:
        send_discord(episode)
        print(f"알림 전송 완료: {episode['id']} / {episode['title']}")

    if unseen:
        state["last_episode_id"] = newest_id
        STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), "utf-8")
    else:
        print(f"새 회차 없음 (최신 회차: {newest_id})")

if __name__ == "__main__":
    try:
        response = requests.post(
            WEBHOOK,
            json={
                "content": "🎉 사운즈라이크 봇 테스트 성공! 디스코드 연결 완료!"
            },
            timeout=25
        )
        response.raise_for_status()
        print("디스코드 테스트 알림 전송 성공!")
    except Exception as exc:
        print(f"오류: {exc}", file=sys.stderr)
        raise
