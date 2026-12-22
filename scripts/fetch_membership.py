"""통신사 멤버십 등급별 혜택을 각 사 공식 누리집에서 받아 membership.json을 만든다.

로그인 없이 누구나 보는 공개 제휴사 목록만 읽는다. 한 통신사를 못 받으면 그 통신사는 지난 내용을 그대로 둔다.
"""
import html
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "membership.json"
UA = "eungmo-scan/1.0 (+https://github.com/pos04103-byte/hyetaek-events)"
KST = timezone(timedelta(hours=9))


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def clean(s):
    s = re.sub(r"(?is)<style.*?</style>", "", s or "")
    s = re.sub(r"(?i)<br\s*/?>|</li>|</p>|</h\d>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", "", s)).replace("\xa0", " ")
    lines = [re.sub(r"\s+", " ", x).strip() for x in s.splitlines()]
    return "\n".join(x for x in lines if x)


def short(s, n=400):
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def how_to(notice):
    """'이용 방법' 부분만 남기고 '유의 사항'부터는 뺀다(자세한 조건은 공식 페이지에서)."""
    body = re.split(r"■?\s*유의\s*사항", clean(notice))[0]
    return short(re.sub(r"^■?\s*이용\s*방법\s*", "", body).strip())


# ── SK텔레콤 ──────────────────────────────────────────
SKT_GRADE = {"V": "VIP", "G": "GOLD", "S": "SILVER", "O": "LITE", "L": "LITE"}


def skt():
    items, page = [], 0
    while True:
        d = get(
            "https://m.tworld.co.kr/bypass/core-membership/v1/mp/brands?grade=ALL&memberType=DISCOUNT_MEMBER"
            f"&largeCategoryId=-1&mediumCategoryId=-1&pageNum={page}&pageSize=100&sortType=BRAND_FAVORITE"
        )["result"]
        for b in d["data"]:
            if b["brandStatusType"] != "ACTIVE":
                continue
            reg = b.get("regularPartnership") or {}
            basic = [
                {"grades": list(dict.fromkeys(SKT_GRADE[g] for g in x["grade"] if g in SKT_GRADE)), "text": clean(x["detail"])}
                for x in (reg.get("discountMemberRegularPartnership") or {}).get("discountBenefit") or []
            ]
            # LITE는 할인 없이 포인트 사용만 된다
            basic += [
                {"grades": ["LITE"], "text": clean(x["detail"])}
                for x in (reg.get("savingMemberRegularPartnership") or {}).get("usingBenefit") or []
                if {"O", "L"} & set(x["grade"])
            ]
            common = {
                "name": b["name"].strip(),
                "category": next((c["name"] for c in b["categories"] if c["categoryType"] == "M"), "기타"),
                "logo": b.get("logoImgUrl") or "",
                "url": f"https://m.tworld.co.kr/membership/benefit/brand-benefit?brandId={b['id']}&memberType=DISCOUNT_MEMBER",
            }
            basic = [x for x in basic if x["grades"] and x["text"]]
            if basic:
                items.append({"id": f"skt-{b['id']}", **common, "kind": "basic", "benefits": basic, "limit": "", "how": how_to(reg.get("notice"))})
            picks = [clean(p["text"]) for p in b.get("vipPicks") or [] if p.get("text")]
            if picks:
                items.append({"id": f"skt-vip-{b['id']}", **common, "kind": "vip", "benefits": [{"grades": ["VIP"], "text": "\n".join(picks)}], "limit": "", "how": ""})
        if d["pageable"]["lastPage"]:
            return items
        page += 1


# ── LG유플러스 ────────────────────────────────────────
LG_GRADES = ["VVIP", "VIP", "우수"]
LG_SPLIT = re.compile(r"((?:VVIP|VIP|우수)(?:\s*[/,·]\s*(?:VVIP|VIP|우수))*)\s*(?:등급)?\s*:\s*")


def lg_benefits(text, grades):
    """'VVIP/VIP : 15% 할인  우수 : 5% 할인' → 등급별로 나눈다. 이 모양이 아니면 통째로 둔다."""
    parts = LG_SPLIT.split(text)
    if len(parts) < 3 or parts[0].strip():
        return [{"grades": grades, "text": text}]
    out = [
        {"grades": [g.strip() for g in re.split(r"[/,·]", parts[i])], "text": parts[i + 1].strip()}
        for i in range(1, len(parts), 2)
    ]
    named = {g for x in out for g in x["grades"]}
    return out if named >= set(grades) and all(x["text"] for x in out) else [{"grades": grades, "text": text}]


def lgu():
    items = []
    for div, kind in (("01", "vip"), ("02", "basic")):
        rows = get(
            "https://www.lguplus.com/uhdc/fo/prdv/mebfjnco/v1/jnco?urcMbspDivsCd=01"
            f"&urcMbspBnftDivsCd={div}&urcMbspCatgNo=&pageNo=1&rowSize=500&_paging=true"
        )
        for r in rows:
            text = clean(r["jncoBnftThumCntn"])
            if r["exhiYn"] != "Y" or r["delYn"] == "Y" or not text:
                continue
            link = r.get("jncoShopUrl") or ""
            items.append({
                "id": f"lgu-{'vip-' if kind == 'vip' else ''}{r['urcMbspJncoNo']}",
                "name": r["urcMbspJncoNm"].strip(),
                "category": r["urcMbspCatgNm"],
                "logo": f"https://www.lguplus.com/static{r['pcImgeUrl']}" if r.get("pcImgeUrl") else "",
                "url": link if link.startswith("https://") else "https://www.lguplus.com/benefit-membership",
                "kind": kind,
                "benefits": lg_benefits(text, ["VVIP", "VIP"] if kind == "vip" else LG_GRADES),
                "limit": short(clean(r["jncoBnftDetlCntn"]).replace("\n", " "), 120),
                "how": how_to(r["urcBnftTadvMthdCntn"]),
            })
    return items


CARRIERS = [
    {
        "id": "skt", "name": "SKT", "grades": ["VIP", "GOLD", "SILVER", "LITE"],
        "vipName": "VIP PICK", "vipGrades": ["VIP"],
        "url": "https://m.tworld.co.kr/membership/benefit/brand", "fetch": skt, "min": 80,
    },
    {
        "id": "lgu", "name": "LG U+", "grades": LG_GRADES,
        "vipName": "VIP콕", "vipGrades": ["VVIP", "VIP"],
        "url": "https://www.lguplus.com/benefit-membership", "fetch": lgu, "min": 80,
    },
]


# KT(membership.kt.com)는 자동으로 목록을 받지 못한다. 2026-12-22에 공식 페이지에서 직접 확인한 것만 적어 두고,
# partial 표시로 앱이 "나머지는 공식 목록에서" 안내를 띄우게 한다.
KT_CHOICE = "https://membership.kt.com/vip/choice/VvipChoiceInfo.do"
KT = {
    "id": "kt", "name": "KT", "grades": ["VVIP", "VIP", "GOLD", "SILVER", "WHITE", "일반"],
    "vipName": "VIP 초이스", "vipGrades": ["VVIP", "VIP"],
    "url": "https://membership.kt.com/discount/partner/PartnerList.do",
    "partial": True, "checkedAt": "2026-12-22",
    "items": [
        {
            "id": "kt-vip-choice", "name": "VVIP 초이스", "category": "VIP 초이스", "logo": "", "url": KT_CHOICE, "kind": "vip",
            "benefits": [{"grades": ["VVIP"], "text": "VVIP 초이스 혜택 중 1개를 골라 월 1회 이용"}],
            "limit": "월 1회, 연 최대 12회(기본 6회 + 2026년 프로모션 6회)", "how": "",
        },
        {
            "id": "kt-insurance", "name": "단말보험 할인", "category": "통신", "logo": "", "url": KT_CHOICE, "kind": "basic",
            "benefits": [{"grades": ["VVIP"], "text": "단말보험 월정액 월 최대 4,500원 할인"}],
            "limit": "VVIP 요금제 가입 + 단말보험 가입 고객", "how": "정해진 절차에 따라 할인한도 이용 신청을 해야 적용",
        },
    ],
}


def main():
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"carriers": []}
    before = {c["id"]: c for c in old["carriers"]}
    today = datetime.now(KST).date().isoformat()
    result = []
    for c in CARRIERS:
        fetch, least = c.pop("fetch"), c.pop("min")
        try:
            items = fetch()
            if len(items) < least:  # 페이지 구조가 바뀌어 일부만 읽힌 경우 지난 목록을 지키기 위해
                raise ValueError(f"목록이 너무 적음 ({len(items)}개)")
            result.append({**c, "checkedAt": today, "items": items})
            print(f"{c['name']}: {len(items)}개")
        except Exception as e:  # 한 곳이 막혀도 나머지는 갱신한다
            print(f"{c['name']}: 받지 못함, 지난 내용 유지 ({type(e).__name__}: {e})")
            if c["id"] in before:
                result.append(before[c["id"]])
    if not result:
        sys.exit("받은 통신사가 없음")
    result.insert(1, KT)
    if result != old["carriers"]:
        OUT.write_text(json.dumps({"carriers": result}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
