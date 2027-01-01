"""Self-contained read-only report for the person reviewing the delivery."""

from html import escape as esc


def page(result, thumbs, patches=()):
    pair = "".join(
        f'<figure><img src="data:image/png;base64,{patch}" alt="{label}"><figcaption>{label}</figcaption></figure>'
        for label, patch in zip(("原图局部", "配准后局部"), patches)
    )
    spec = result["case"]
    image = result["registration"]
    subject = {
        "coffee": "咖啡",
        "clock": "挂钟",
        "cat": "猫",
        "rocket": "火箭",
        "other": "其他",
    }
    labels = {
        "mismatch": "主体错配",
        "review_copy": "核对文案",
        "review_image": "核对画面",
        "subject_match": "主体一致",
    }
    rows = []
    for i, (s, line, thumb) in enumerate(
        zip(result["captions"]["shots"], spec["lines"], thumbs)
    ):
        tag = s["status"]
        rows.append(
            f"""<article><img src="data:image/jpeg;base64,{thumb}" alt="镜头 {i + 1} 中间帧"><div><small>0{i + 1}　{5 * i}–{5 * i + 5} 秒</small><h3>{esc(line)}</h3><b class="{"good" if tag == "subject_match" else "flag"}">{labels[tag]}</b><p>画面候选为{subject[s["subject"]]}，{s["votes"]}/3 帧支持。</p></div></article>"""
        )
    nli = {
        "entailment": "原文支持",
        "neutral": "证据不足",
        "contradiction": "可能冲突",
    }[result["nli"]["predicted"]]
    if image["state"] == "manual_review":
        visual = "配准可信度不足，请整图复核。"
    else:
        visual = f"共同可见区域 {image['coverage']:.1%}，发现 {image['count']} 处疑点。"
        if image["regions"]:
            x, y, r, b = image["regions"][0]["box"]
            visual += f"优先检查原图坐标 ({x}, {y}) 至 ({r}, {b})。"
    issue = sum(s["status"] != "subject_match" for s in result["captions"]["shots"])
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(spec["title"])} · 交付复核</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f7f5ef;color:#153634;font:16px/1.65 system-ui,'PingFang SC',sans-serif}}
main{{max-width:1080px;margin:auto;padding:32px 5% 60px}}header,section,footer{{border-top:1px solid #b4c4bc;padding:20px 0}}
nav,header{{display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap}}
nav{{font-weight:650;margin-bottom:12px}}small,footer,summary{{font-size:14px;color:#415d57}}h1,h2,h3,p{{margin:0}}h1{{font-size:clamp(28px,4vw,42px)}}h2{{font-size:21px;margin-bottom:8px}}h3{{font-size:19px;margin:3px 0 8px}}.grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px}}
article{{display:flex;align-items:center;gap:14px}}article p{{font-size:14px;margin-top:10px}}img{{width:39%;height:auto;border-radius:3px}}.flag{{color:#943818}}.good{{color:#14624c}}
.twocol{{display:grid;grid-template-columns:1fr 1fr;gap:30px}}section p{{overflow-wrap:anywhere}}
figure{{margin:12px 14px 0 0;display:inline-grid;gap:4px;text-align:center;font-size:14px;color:#415d57}}figure img{{width:110px}}summary{{cursor:pointer;padding:12px 0}}details p{{font-size:14px;margin:8px 0}}footer{{margin-top:14px}}
@media(max-width:880px){{.grid,.twocol{{grid-template-columns:1fr;gap:14px}}article img{{width:98px}}main{{padding:18px 6%}}article{{gap:20px}}}}
</style>
<main><nav>交付复核 <small>V18　/　{"模拟案例" if result["demo"] else "本地资料"}</small></nav>
<header><h1>{esc(spec["title"])}</h1><b class="flag">文案与画面待核对　{issue} / 3 镜</b></header>
<section><h2>逐镜核对</h2><div class="grid">{"".join(rows)}</div></section>
<section class="twocol"><div><h2>资料比对　<span class="flag">{nli}</span></h2><p>原文　{esc(spec["premise"])}</p><p>待核　{esc(spec["claim"])}</p></div>
<div><h2>商品细节</h2><p>{visual}</p><small>裁切边缘和细刻字需要查看原图。</small><div>{pair}</div></div></section>
<details><summary>查看检查方法与文件摘要</summary><p>CLIP 每镜对照 3 帧与配置的主体词，屏蔽字幕区域。mDeBERTa 判断两句话的关系。配准采用 SIFT 和 RANSAC。上述结果仅供人工判断。</p>
<p>画面信号检查　{"未发现低对比帧或异常突变" if result["quality"]["ok"] else "请查看报告中的异常帧"}</p>
<p>视频 SHA-256　{result["inputs"]["video"]}</p></details>
<footer>请核对主体错配、成分或效果声明及引用依据后再交付。{"示例图片来自 scikit-image，Rachel Michetti，CC0。" if result["demo"] else ""}</footer></main></html>"""
