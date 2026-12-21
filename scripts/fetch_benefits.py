"""정부24 공공서비스(혜택) 목록과 지원조건을 받아 benefits.json으로 저장한다.

출처: 행정안전부_대한민국 공공서비스(혜택) 정보 (공공데이터포털 15113968, 이용허락범위 제한 없음)
인증키는 환경변수 DATA_GO_KR_KEY로만 받는다 (GitHub Secret). 파일·로그에 키를 남기지 않는다.
표준 라이브러리만 쓴다.
"""
import json, os, sys, time, urllib.parse, urllib.request

BASE = "https://api.odcloud.kr/api/gov24/v3"
KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()
if not KEY:
    sys.exit("DATA_GO_KR_KEY 환경변수가 없습니다")
# 공공데이터포털은 Encoding 키와 Decoding 키를 둘 다 준다. 어느 쪽을 넣어도 되게 한다.
KEY_Q = KEY if "%" in KEY else urllib.parse.quote(KEY, safe="")

# 지원조건 코드 → 앱에서 쓰는 짧은 이름 (API 명세의 출력결과 표 그대로)
COND = {
    "JA0101": "남성", "JA0102": "여성",
    "JA0201": "중위소득0-50", "JA0202": "중위소득51-75", "JA0203": "중위소득76-100",
    "JA0204": "중위소득101-200", "JA0205": "중위소득200초과",
    "JA0301": "예비부모·난임", "JA0302": "임산부", "JA0303": "출산·입양",
    "JA0313": "농업인", "JA0314": "어업인", "JA0315": "축산업인", "JA0316": "임업인",
    "JA0322": "특수해당없음", "JA0410": "가구해당없음",
    "JA0317": "초등학생", "JA0318": "중학생", "JA0319": "고등학생", "JA0320": "대학생·대학원생",
    "JA0326": "근로자·직장인", "JA0327": "구직자·실업자", "JA0328": "장애인",
    "JA0329": "국가보훈대상자", "JA0330": "질병·질환자",
    "JA0401": "다문화가족", "JA0402": "북한이탈주민", "JA0403": "한부모·조손가정", "JA0404": "1인가구",
    "JA0411": "다자녀가구", "JA0412": "무주택세대", "JA0413": "신규전입", "JA0414": "확대가족",
    "JA1101": "예비창업자", "JA1102": "영업중", "JA1103": "생계곤란·폐업예정",
}


def get(path, page, per=1000):
    url = f"{BASE}/{path}?page={page}&perPage={per}&returnType=JSON&serviceKey={KEY_Q}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)
        except Exception as e:  # 키가 들어간 URL은 출력하지 않는다
            if attempt == 3:
                sys.exit(f"{path} {page}쪽 실패: {type(e).__name__} {getattr(e, 'code', '')}")
            time.sleep(3 * (attempt + 1))


def all_rows(path):
    rows, page = [], 1
    while True:
        d = get(path, page)
        rows += d.get("data", [])
        total = d.get("totalCount") or d.get("matchCount") or 0
        if not d.get("data") or len(rows) >= total:
            return rows
        page += 1


def cut(s, n):
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def age(v):
    try:
        n = int(float(v))
        return n if 0 <= n <= 120 else None
    except (TypeError, ValueError):
        return None


services = all_rows("serviceList")
conds = {c.get("서비스ID"): c for c in all_rows("supportConditions")}

out = []
for s in services:
    users = s.get("사용자구분") or ""
    if users and "개인" not in users and "가구" not in users:
        continue  # 법인·단체 전용 사업은 뺀다
    sid = s.get("서비스ID")
    c = conds.get(sid, {})
    tags = [name for code, name in COND.items() if c.get(code) == "Y"]
    out.append({
        "id": sid,
        "name": cut(s.get("서비스명"), 80),
        "summary": cut(s.get("서비스목적요약"), 160),
        "field": s.get("서비스분야") or "",
        "type": s.get("지원유형") or "",
        "org": s.get("소관기관명") or "",
        "orgType": s.get("소관기관유형") or "",
        "orgCode": s.get("소관기관코드") or "",
        "target": cut(s.get("지원대상"), 400),
        "criteria": cut(s.get("선정기준"), 300),
        "content": cut(s.get("지원내용"), 300),
        "how": cut(s.get("신청방법"), 160),
        "deadline": cut(s.get("신청기한"), 80),
        "url": s.get("상세조회URL") or "",
        "views": s.get("조회수") or 0,
        "ageMin": age(c.get("JA0110")),
        "ageMax": age(c.get("JA0111")),
        "tags": tags,
        "updated": (s.get("수정일시") or "")[:10],
    })

out.sort(key=lambda b: -int(b["views"] or 0))

# ── 지역별로 나눠 저장 (폰은 전국 + 내 시·도 파일만 받는다) ──
SIDO = {  # 기관 이름에 들어가는 시·도 이름 → 파일 이름
    "서울": "서울", "부산": "부산", "대구": "대구", "인천": "인천", "광주": "광주", "대전": "대전",
    "울산": "울산", "세종": "세종", "경기": "경기", "강원": "강원", "충청북도": "충북", "충북": "충북",
    "충청남도": "충남", "충남": "충남", "전북": "전북", "전라북도": "전북", "전남": "전남", "전라남도": "전남",
    "경상북도": "경북", "경북": "경북", "경상남도": "경남", "경남": "경남", "제주": "제주",
}
def sido_of(name):
    if name.startswith("전남광주"):
        return "전남광주"
    for k, v in SIDO.items():
        if name.startswith(k) or name.startswith("(재)" + k) or name.startswith("(재) " + k):
            return v
    return None

# 시·군·구 기관 이름("경기도 용인시")에서 시·군·구 → 시·도 사전을 만든다. 여러 시·도에 있는 이름(중구 등)은 뺀다
city, dup = {}, set()
for b in out:
    if b["orgType"] == "시군구" and " " in b["org"]:
        sd, sg = sido_of(b["org"]), b["org"].split(" ", 1)[1]
        stem = sg[:-1] if len(sg) > 2 else sg
        for k in {sg, stem}:
            if k in city and city[k] != sd:
                dup.add(k)
            city[k] = sd
for k in dup:
    city.pop(k, None)

def place(b):
    """(시·도 파일, 시·군·구 이름) — 전국 대상은 ("전국", "")"""
    t, org = b["orgType"], b["org"]
    if t in ("중앙행정기관", "공공기관"):
        return "전국", ""
    sd = sido_of(org)
    if t == "시군구" and " " in org:
        return sd, org.split(" ", 1)[1]
    if sd:
        return sd, ""
    bare = org.replace("(재)", "").replace("(주)", "").strip()
    for k in sorted(city, key=len, reverse=True):
        if len(k) >= 2 and bare.startswith(k):
            return city[k], ""
    return None, ""

os.makedirs("benefits", exist_ok=True)
groups, unplaced = {}, 0
for b in out:
    sd, sg = place(b)
    if not sd:
        unplaced += 1
        continue
    b["sgg"] = sg
    groups.setdefault(sd, []).append(b)

now = time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.gmtime(time.time() + 9 * 3600))
SRC = "행정안전부_대한민국 공공서비스(혜택) 정보 (공공데이터포털 15113968)"
for sd, items in groups.items():
    with open(f"benefits/{sd}.json", "w", encoding="utf-8") as f:
        json.dump({"updatedAt": now, "source": SRC, "region": sd, "benefits": items},
                  f, ensure_ascii=False, separators=(",", ":"))
with open("benefits/index.json", "w", encoding="utf-8") as f:
    json.dump({"updatedAt": now, "source": SRC,
               "regions": {sd: {"count": len(v), "sgg": sorted({b["sgg"] for b in v if b["sgg"]})}
                           for sd, v in sorted(groups.items())}},
              f, ensure_ascii=False, separators=(",", ":"))
if os.path.exists("benefits.json"):
    os.remove("benefits.json")
print(f"서비스 {len(services)}건 중 개인 대상 {len(out)}건, 지역 미확인 {unplaced}건 제외, 조건 {len(conds)}건")
print({k: len(v) for k, v in groups.items()})
