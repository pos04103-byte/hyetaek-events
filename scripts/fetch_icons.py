"""기관 아이콘 모으기 — 공식 홈페이지가 스스로 내건 아이콘(apple-touch-icon·favicon) 주소를 icons.json 에 적는다.

앱은 App Store 아이콘이 없는 공공기관에 이 그림을 쓴다. 그림 파일은 저장소에 복사하지 않고 주소만 둔다.
정사각형에 가깝고 32px 이상인 것만 쓴다. 30일마다, 또는 새 기관이 생기면 다시 찾는다. 표준 라이브러리만 쓴다.
"""
import concurrent.futures as cf
import glob
import html
import json
import os
import re
import struct
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scan_boards import TODAY, UA, allowed, fetch  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "icons.json")
MIN = 32
REFRESH_DAYS = 30
# 눈으로 확인해 뺀 곳: 홈페이지 제작업체·서버 기본 그림, 흰 그림, 기관 로고가 아닌 그림
SKIP = ("www.nabo.go.kr", "www.itstat.go.kr", "www.jinju.go.kr", "www.haman.go.kr", "www.gunpo.go.kr")
# 중앙부처는 모두 같은 정부상징을 쓴다. 자기 상징이 따로 있는 청은 제외
GOV_RE = re.compile(r"^(?!.*(경찰|소방|검찰))\S+(부|처|청)$")
GOV_SITE = "https://www.mois.go.kr/"
# 자체 아이콘이 없는 사이트는 운영 기관 것을 쓴다
OWNER = {"korea-kr": "행정안전부", "nodrugzone": "식품의약품안전처", "airkorea": "한국환경공단"}
SIDO = {
    "서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시", "대전": "대전광역시",
    "울산": "울산광역시", "세종": "세종특별자치시", "경기": "경기도", "강원": "강원특별자치도", "충북": "충청북도",
    "충남": "충청남도", "전북": "전북특별자치도", "전남광주": "전남광주통합특별시", "경북": "경상북도", "경남": "경상남도",
    "제주": "제주특별자치도",
}


def size_of(b):
    """그림 머리글에서 (가로, 세로). 폰에서 못 그리는 형식(svg 등)은 None."""
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", b[16:24])
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return struct.unpack("<HH", b[6:10])
    if b[:4] == b"\x00\x00\x01\x00":
        n = struct.unpack("<H", b[4:6])[0]
        return max(((b[6 + 16 * i] or 256, b[7 + 16 * i] or 256) for i in range(n) if len(b) > 7 + 16 * i), default=None)
    if b[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(b):
            if b[i] != 0xFF:
                return None
            if b[i + 1] in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", b[i + 5 : i + 9])
                return w, h
            i += 2 + struct.unpack(">H", b[i + 2 : i + 4])[0]
    return None


def image(url):
    # 폰과 같은 조건(https + 정상 인증서)으로 받아지는 것만 쓴다
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            s = size_of(r.read(600_000)) if r.geturl().startswith("https://") else None
    except Exception:
        return None
    return s if s and min(s) >= MIN and max(s) <= min(s) * 1.15 else None


def find(url):
    """(아이콘 주소 또는 None, 홈페이지를 읽었는지)"""
    try:
        if not allowed(url):
            return None, True
        final, text = fetch(url)
    except Exception:
        return None, False
    cand = []
    for tag in re.findall(r"<link\b[^>]*>", text, re.I):
        at = {k.lower(): html.unescape(v) for k, _, v in re.findall(r"""([\w-]+)\s*=\s*(["'])(.*?)\2""", tag)}
        rel = at.get("rel", "").lower()
        if "icon" in rel and "mask" not in rel and at.get("href"):
            cand.append(("apple" not in rel, urllib.parse.urljoin(final, at["href"].strip())))
    root = "https://" + urllib.parse.urlsplit(final).netloc
    cand += [(False, root + "/apple-touch-icon.png"), (True, root + "/favicon.ico")]
    best = None
    for low, u in dict.fromkeys(cand):
        u = re.sub(r"^http://", "https://", u)
        if not u.startswith("https://") or ";jsessionid" in u.lower():
            continue
        s = image(u)
        if s:
            score = (not low, not u.lower().split("?")[0].endswith(".ico"), min(min(s), 200))
            if best is None or score > best[0]:
                best = (score, u)
    return (best[1] if best else None), True


def main():
    orgs = []
    for line in open(os.path.join(ROOT, "sources", "orgs.txt"), encoding="utf-8"):
        p = line.strip().split("|")
        if len(p) >= 3 and not line.startswith("#"):
            orgs.append((p[0], p[1], p[2]))
    apps = [a for a in json.load(open(os.path.join(ROOT, "events.json"), encoding="utf-8"))["apps"] if a.get("kind") == "web"]
    try:
        old = json.load(open(OUT, encoding="utf-8"))
    except Exception:
        old = {}
    sites = old.get("sites", {})

    home = lambda u: "https://" + urllib.parse.urlsplit(u).netloc + "/"
    need = {home(u) for _, _, u in orgs} | {home(a["web"]) for a in apps}
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600 - REFRESH_DAYS * 86400))
    todo = [u for u in sorted(need) if sites.get(u, {}).get("at", "") <= cutoff]
    with cf.ThreadPoolExecutor(12) as ex:
        for u, (icon, read) in zip(todo, ex.map(find, todo)):
            if read or u not in sites:
                sites[u] = {"icon": icon, "at": TODAY if read else ""}  # 못 열었으면 다음에 다시
    sites = {u: s for u, s in sites.items() if u in need}

    def icon(u):
        return None if urllib.parse.urlsplit(u).netloc in SKIP else sites.get(home(u), {}).get("icon")

    by_app = {a["id"]: icon(a["web"]) for a in apps if icon(a["web"])}

    # 혜택 찾기 탭의 기관 이름(예: '서울특별시 광진구')에 맞춘다
    table = {}
    for region, name, u in orgs:
        if icon(u):  # 광주·전남은 2026년 통합특별시라 혜택 쪽 이름이 하나다
            table[("전남광주" if region in ("광주", "전남") else region, name)] = icon(u)
    gov = icon(GOV_SITE)
    ministries = {n for region, n, u in orgs if region == "전국" and u.endswith(".go.kr") and GOV_RE.match(n)}
    if gov:
        for a in apps:
            if re.sub(r"\s.*|\(.*", "", a["name"]) in ministries:
                by_app.setdefault(a["id"], gov)
    for app_id, owner in OWNER.items():
        if any(a["id"] == app_id for a in apps) and table.get(("전국", owner)):
            by_app.setdefault(app_id, table[("전국", owner)])
    names = set()
    for f in glob.glob(os.path.join(ROOT, "benefits", "*.json")):
        d = json.load(open(f, encoding="utf-8"))
        for v in d.values() if isinstance(d, dict) else [d]:
            if isinstance(v, list):
                names |= {x["org"] for x in v if isinstance(x, dict) and x.get("org")}
    by_org = {}
    full = {v: k for k, v in SIDO.items()}
    for n in sorted(names):
        first, _, rest = n.partition(" ")
        keys = [("전국", n), (full.get(first), rest or first), (full.get(first), n)]
        if not rest and first in full:
            keys += [(full[first], full[first]), (full[first], first)]
        hit = next((table[k] for k in keys if k in table), None)
        if not hit and (n in ministries or re.fullmatch(r"\S+부", n)):
            hit = gov
        if hit:
            by_org[n] = hit
    data = {"updatedAt": TODAY, "apps": by_app, "orgs": by_org, "sites": dict(sorted(sites.items()))}
    if {k: old.get(k) for k in ("apps", "orgs", "sites")} != {k: data[k] for k in ("apps", "orgs", "sites")}:
        with open(OUT, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    print(f"확인 {len(todo)}곳, 아이콘 있음 {sum(1 for s in sites.values() if s['icon'])}/{len(sites)}, 이벤트 기관 {len(by_app)}/{len(apps)}, 혜택 기관 {len(by_org)}/{len(names)}")


if __name__ == "__main__":
    main()
