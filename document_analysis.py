"""Read-only analysis of a single published reconciliation snapshot."""

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from data_center import ROOT, normalize, rule

CONFIG = json.loads((ROOT / "business/analysis.json").read_text())
HELP = "请按一个月份和一种核对状态提问，例如“本月有哪些异常，由谁处理？”或“上月核对一致的合计是多少？”"
PERIOD = re.compile(r"本月|这个月|上月|上个月|[0-9]{4}(?:年[0-9]{1,2}月|-[0-9]{2})")
WORDS = CONFIG["question_words"]


def today():
    return datetime.now(timezone(timedelta(hours=8))).date()


def parse(scene, question, asof):
    text = re.sub(r"[\s,。?、!]+", "", normalize(question))
    periods = PERIOD.findall(text)
    if len(periods) > 1:
        raise ValueError(HELP)
    month = None
    if periods:
        p = periods[0]
        if p in ["本月", "这个月"]:
            month = asof.isoformat()[:7]
        elif p in ["上月", "上个月"]:
            month = (asof.replace(day=1) - timedelta(days=1)).isoformat()[:7]
        else:
            y, m = re.split("年|-", p.rstrip("月"))
            try:
                month = date(int(y), int(m), 1).isoformat()[:7]
            except ValueError:
                raise ValueError(HELP) from None
        text = PERIOD.sub("", text)
    filters = {word: k for k, words in CONFIG["filters"].items() for word in words}
    subjects = CONFIG["subjects"][scene]
    tokens = sorted([*filters, *subjects, *WORDS], key=len, reverse=True)
    found = set()
    intent = False
    while text:
        token = next((s for s in tokens if text.startswith(s)), None)
        if not token:
            raise ValueError(HELP)
        if token in filters:
            found.add(filters[token])
        if token in subjects or token in (
            "合计",
            "汇总",
            "记录",
            "总额",
            "全部",
            "负责人",
            "差额",
        ):
            intent = True
        text = text[len(token) :]
    if len(found) > 1 or not (intent or found):
        raise ValueError(HELP)
    return month, next(iter(found), "all")


def metadata(refs, kind):
    values = set()
    for ref in refs:
        for field in re.split("[|;]", normalize(ref["text"])):
            name, sep, value = field.partition(":")
            value = value.strip()
            if not sep or name.lower().strip() not in CONFIG[kind] or not value:
                continue
            if kind == "date":
                try:
                    value = datetime.fromisoformat(value).date().isoformat()
                except ValueError:
                    return None, "日期无效"
            values.add(value)
    label = "日期" if kind == "date" else "负责人"
    if len(values) != 1:
        return None, label + ("冲突" if values else "缺失")
    return values.pop(), None


def analyze(snapshot, question, asof=None):
    scene = snapshot["scene"]
    report = snapshot["report"]
    r = rule(scene)
    month, mode = parse(scene, question, asof or today())
    rows = []
    excluded = []
    totals = {"verified": Decimal(0), "single": Decimal(0), "spread": Decimal(0)}
    for row in report["rows"]:
        status = row["status"]
        if mode == "exception" and status == "verified":
            continue
        if mode not in ("exception", "all", status):
            continue
        refs = row["evidence"]
        when, issue = metadata(refs, "date")
        owner, reason = metadata(refs, "owner")
        if month and issue:
            excluded.append(dict(**row, reason=issue))
            continue
        if month and not when.startswith(month):
            continue
        values = sorted(
            {Decimal(ref["value"]) for ref in refs if ref["value"] is not None}
        )
        spread = None
        if status in ("verified", "single"):
            totals[status] += values[0]
        if status == "conflict":
            gap = values[-1] - values[0]
            totals["spread"] += gap
            spread = str(gap)
        rows.append(
            dict(
                **row,
                date=when or issue,
                owner=owner or reason,
                values=list(map(str, values)),
                spread=spread,
                label=CONFIG["labels"][status],
                action=report["actions"].get(status, "已计入核对合计"),
            )
        )
    return {
        "scene": scene,
        "question": question,
        "month": month,
        "mode": mode,
        "metric": report["metric"],
        "unit": r["unit"],
        "rows": rows,
        "excluded": excluded,
        "unmatched_lines_in_snapshot": len(report["unmatched"]),
        "files": [{"name": f["name"], "rev": f["rev"]} for f in snapshot["files"]],
        "owners": dict(Counter(row["owner"] for row in rows)),
        "counts": dict(Counter(row["label"] for row in rows)),
        "totals": {k: format(v, f".{r['digits']}f") for k, v in totals.items()},
        "note": "冲突差额按每个编号最高值减最低值后求和。单一来源仅供参考，异常记录无法确认合计。",
    }
