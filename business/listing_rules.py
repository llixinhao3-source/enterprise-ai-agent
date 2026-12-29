"""Merchandising decisions, independent of retrieval and inference."""


def check(item, rows):
    if not rows:
        return "没有同款证据，补录商品资料"
    if {r["material"] for r in rows} != {item["material"]}:
        return "材质冲突，联系商品负责人核实"
    if len({r["finish"] for r in rows}) != 1:
        return "表面工艺不一致，待复核"
    if item["image"] is None:
        return "缺少同款图片，申请补拍"


def options(cfg, item, row):
    choices = [fmt.format(**item, finish=row["finish"]) for fmt in cfg["templates"]]
    return [
        s
        for s in choices
        if len(s) <= cfg["limit"] and not any(word in s for word in cfg["forbidden"])
    ]
