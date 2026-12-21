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
data = {
    "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.gmtime(time.time() + 9 * 3600)),
    "source": "행정안전부_대한민국 공공서비스(혜택) 정보 (공공데이터포털 15113968)",
    "count": len(out),
    "benefits": out,
}
with open("benefits.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
print(f"서비스 {len(services)}건 중 개인 대상 {len(out)}건 저장, 조건 {len(conds)}건")
