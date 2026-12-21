"""설문·퀴즈 넓게 훑기 — AI 없이 공식 기관 홈페이지·게시판 글 제목에서 경품 이벤트 후보를 찾는다.

1) sources/orgs.txt 의 기관 홈페이지 + events.json 의 web 출처를 읽는다.
2) 홈페이지에서 '이벤트·설문·퀴즈·참여' 메뉴 링크를 찾아 sources/boards.json 에 기억한다 (7일마다 다시 찾음).
3) 홈페이지와 그 게시판들의 링크 글자에서 설문·퀴즈·경품 단어가 있는 글을 candidates.json 에 모은다.
4) 매일 아침 수집 작업(AI)이 candidates.json 의 새 후보만 열어 기간·경품을 확인하고 events.json 에 넣는다.

표준 라이브러리만 쓴다. robots.txt 를 지키고, 기관마다 하루 몇 쪽만 읽는다.
"""
import concurrent.futures as cf
import hashlib
import http.cookiejar
import ssl
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import urllib.robotparser

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 eungmo-scan/1.0 (+https://github.com/pos04103-byte/hyetaek-events)"
TODAY = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600))
MAX_BOARDS = 4
KEEP_DAYS = 30

MENU_RE = re.compile(r"이벤트|설문|퀴즈|참여마당|시민참여|국민참여|주민참여|도민참여|구민참여|군민참여|열린참여|소통참여|참여광장")
KEY_RE = re.compile(
    r"(?<!연)설문|퀴즈|이벤트|경품|추첨|기프티콘|모바일\s?상품권|온누리\s?상품권|커피\s?쿠폰|인증샷|댓글\s?달|OX|퀴즈쇼|SNS\s?참여|만족도\s?조사"
)
DROP_RE = re.compile(
    r"당첨자?|결과|소개$|문항|현황|개인정보\s?처리|위탁|바로가기|참여하기$|설문\s?[/·ㆍ]|[/·ㆍ]\s?설문|진행중|선택됨|결과\s?(발표|안내|공지|공개)|발표|종료|마감되었|입찰|채용|인사|결산|계약|용역|공시|보도자료\s?목록|이벤트\s?$|^설문조사$|^이벤트$|^퀴즈$"
)


# 공공기관 누리집은 중간 인증서 누락·옛 TLS 설정이 흔하다. 공개 페이지를 읽기만 하므로(로그인·전송 없음) 인증서 검사를 끄고
# 옛 서버와의 연결을 허용한다.
_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE
_CTX.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
try:
    _CTX.set_ciphers("DEFAULT:@SECLEVEL=0")
except ssl.SSLError:
    pass


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if code == 308:
            code = 307
        return super().redirect_request(req, fp, code, msg, headers, newurl)

    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_302


# 첫 화면이 '자바스크립트로 이동'만 하는 짧은 페이지일 때 따라간다
JS_GO = re.compile(r"""(?:location(?:\.href)?\s*=\s*|location\.replace\(\s*|http-equiv=["']?refresh["']?[^>]*url=)["']?([^"'>\s)]+)""", re.I)


def _get(opener, url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*", "Accept-Language": "ko-KR,ko;q=0.9"})
    with opener.open(req, timeout=timeout) as r:
        raw = r.read(1_500_000)
        final = r.geturl()
        cs = r.headers.get_content_charset()
    if not cs:
        m = re.search(rb'charset=["\']?([A-Za-z0-9_-]+)', raw[:3000])
        cs = m.group(1).decode() if m else "utf-8"
    cs = {"ks_c_5601-1987": "cp949", "euc-kr": "cp949"}.get(cs.lower(), cs)
    try:
        text = raw.decode(cs, errors="replace")
    except LookupError:
        text = raw.decode("utf-8", errors="replace")
    return final, text


def fetch(url, timeout=15):
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        urllib.request.HTTPSHandler(context=_CTX),
        _Redirect,
    )
    final, text = _get(opener, url, timeout)
    for _ in range(2):
        m = JS_GO.search(text) if len(text) < 4000 else None
        if not m:
            break
        nxt = urllib.parse.urljoin(final, html.unescape(m.group(1)))
        if not nxt.startswith("http") or nxt == final:
            break
        final, text = _get(opener, nxt, timeout)
    return final, text


_robots = {}


def allowed(url):
    p = urllib.parse.urlsplit(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            _, txt = fetch(base + "/robots.txt", timeout=8)
            rp.parse(txt.splitlines())
        except Exception:
            rp.parse([])  # robots.txt 없음 = 허용
        _robots[base] = rp
    return _robots[base].can_fetch(UA, url)


A_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)
HREF_RE = re.compile(r"""href\s*=\s*["']([^"'#][^"']*)["']""", re.I)
TITLE_RE = re.compile(r"""title\s*=\s*["']([^"']+)["']""", re.I)
TAG_RE = re.compile(r"<[^>]+>")


def links(page_url, text):
    """(글자, 절대주소) 목록. javascript: 링크는 버린다"""
    out = []
    for attrs, inner in A_RE.findall(text):
        h = HREF_RE.search(attrs)
        if not h:
            continue
        href = html.unescape(h.group(1)).strip()
        if href.lower().startswith(("javascript", "mailto", "tel")):
            continue
        label = " ".join(html.unescape(TAG_RE.sub(" ", inner)).split())
        t = TITLE_RE.search(attrs)
        if t and len(t.group(1)) > len(label):
            label = " ".join(html.unescape(t.group(1)).split())
        if label:
            out.append((label[:120], urllib.parse.urljoin(page_url, href)))
    return out


def same_site(a, b):
    ha, hb = urllib.parse.urlsplit(a).netloc.lower(), urllib.parse.urlsplit(b).netloc.lower()
    root = lambda h: ".".join(h.split(".")[-3:]) if h.endswith(("go.kr", "or.kr", "co.kr", "re.kr")) else ".".join(h.split(".")[-2:])
    return root(ha) == root(hb)


def load_sources():
    orgs = []
    with open("sources/orgs.txt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            region, name, url = line.split("|")
            orgs.append({"region": region, "name": name, "url": url})
    try:
        ev = json.load(open("events.json", encoding="utf-8"))
        known = {o["url"] for o in orgs}
        for a in ev.get("apps", []):
            if a.get("kind") == "web" and a.get("url") and a["url"] not in known:
                orgs.append({"region": a.get("region") or "전국", "name": a["name"], "url": a["url"]})
    except FileNotFoundError:
        pass
    return orgs


def scan_org(org, boards_cache):
    """한 기관: 게시판 찾기(필요하면) + 후보 모으기"""
    res = {"ok": False, "boards": None, "hits": [], "error": None}
    try:
        if not allowed(org["url"]):
            res["error"] = "robots"
            return res
        home, text = fetch(org["url"])
        res["ok"] = True
        pages = [(home, text)]
        cached = boards_cache.get(org["url"])
        if cached and cached.get("checked", "") >= time.strftime("%Y-%m-%d", time.gmtime(time.time() - 7 * 86400)):
            boards = cached["boards"]
        else:
            boards = []
            for label, url in links(home, text):
                if MENU_RE.search(label) and same_site(home, url) and url not in boards and url != home:
                    boards.append(url)
                if len(boards) >= MAX_BOARDS:
                    break
            res["boards"] = {"boards": boards, "checked": TODAY}
        for b in boards:
            try:
                if allowed(b):
                    pages.append(fetch(b))
            except Exception:
                pass
        seen = set()
        for page_url, page in pages:
            for label, url in links(page_url, page):
                if len(label) < 10 or not KEY_RE.search(label) or DROP_RE.search(label):
                    continue
                years = [int(y) for y in re.findall(r"(20\d\d)\s*년?", label)]
                if years and max(years) < int(TODAY[:4]):
                    continue  # 지난해 이전 글
                key = re.sub(r"\s|새글|새창으로 열림|등록일.*$|\d{4}[.-]\d\d[.-]\d\d.*$", "", label)
                if key in seen:
                    continue
                seen.add(key)
                res["hits"].append({"title": label, "url": url, "page": page_url})
    except Exception as e:
        res["error"] = f"{type(e).__name__}"
    return res


def main():
    os.makedirs("sources", exist_ok=True)
    orgs = load_sources()
    try:
        boards_cache = json.load(open("sources/boards.json", encoding="utf-8"))
    except FileNotFoundError:
        boards_cache = {}
    try:
        old = {c["id"]: c for c in json.load(open("candidates.json", encoding="utf-8"))["candidates"]}
    except FileNotFoundError:
        old = {}

    stats = {"orgs": len(orgs), "reached": 0, "robots": 0, "failed": 0}
    found = {}
    failed = []
    with cf.ThreadPoolExecutor(max_workers=16) as pool:
        futs = {pool.submit(scan_org, o, boards_cache): o for o in orgs}
        for fut in cf.as_completed(futs):
            o, r = futs[fut], fut.result()
            if r["ok"]:
                stats["reached"] += 1
            elif r["error"] == "robots":
                stats["robots"] += 1
            else:
                stats["failed"] += 1
                failed.append(f"{o['region']}|{o['name']}|{o['url']} ({r['error']})")
            if r["boards"] is not None:
                boards_cache[o["url"]] = r["boards"]
            for h in r["hits"]:
                cid = hashlib.sha1(h["url"].encode()).hexdigest()[:12]
                prev = old.get(cid, {})
                found[cid] = {
                    "id": cid,
                    "org": o["name"],
                    "region": o["region"],
                    "title": h["title"],
                    "url": h["url"],
                    "firstSeen": prev.get("firstSeen", TODAY),
                    "lastSeen": TODAY,
                    "status": prev.get("status", "new"),  # new → 수집 작업이 added / rejected 로 바꾼다
                }

    # 오늘 못 본 것도 30일은 남긴다 (사이트가 잠깐 안 열렸을 수 있음)
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600 - KEEP_DAYS * 86400))
    for cid, c in old.items():
        if cid not in found and c.get("lastSeen", "") >= cutoff:
            found[cid] = c

    cands = sorted(found.values(), key=lambda c: (c["firstSeen"], c["org"]), reverse=True)
    with open("candidates.json", "w", encoding="utf-8") as f:
        json.dump({"updatedAt": TODAY, "stats": stats, "failedOrgs": sorted(failed), "candidates": cands}, f, ensure_ascii=False, indent=1)
    with open("sources/boards.json", "w", encoding="utf-8") as f:
        json.dump(boards_cache, f, ensure_ascii=False, indent=1, sort_keys=True)
    new = sum(1 for c in cands if c["firstSeen"] == TODAY and c["status"] == "new")
    print(f"기관 {stats['orgs']}곳 중 {stats['reached']}곳 열림, robots 거부 {stats['robots']}, 실패 {stats['failed']} / 후보 {len(cands)}건 (오늘 새로 {new}건)")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
