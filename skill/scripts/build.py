#!/usr/bin/env python3
"""第 4 步：校验通过后，生成 Word 和工作台网页，并保存这一版。

用法：python build.py <工作文件夹> <输出文件夹> [--force]
校验有不通过时不导出谈判稿（避免把有问题的稿子发给对方）；--force 可以强制导出。
"""
import difflib
import html
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import check  # noqa: E402

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
COLOR = {"confirmed": "276A52", "uncontested": "4F5A6A", "conflict": "B8302A", "our_proposal": "34519A", "missing": "8F5A0C", "absent": "5B6676"}


class Doc:
    """最小的 Word 生成器，只用标准库。"""

    def __init__(self, header):
        self.body, self.header = [], header

    def p(self, parts, size=24, bold=False, color="", center=False, indent=0, before=0, after=120, heading=0):
        parts = [(parts, {})] if isinstance(parts, str) else parts
        runs = []
        for text, o in parts:
            c, b = o.get("color", color), o.get("bold", bold)
            pr = ('<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体"/>' + ("<w:b/>" if b else "") +
                  (f'<w:color w:val="{c}"/>' if c else "") + f'<w:sz w:val="{o.get("size", size)}"/>')
            for i, line in enumerate(text.split("\n")):
                runs.append(("<w:r><w:br/></w:r>" if i else "") + f'<w:r><w:rPr>{pr}</w:rPr><w:t xml:space="preserve">{html.escape(line, quote=False)}</w:t></w:r>')
        ppr = (f'<w:pStyle w:val="Heading{heading}"/>' if heading else "") + f'<w:spacing w:before="{before}" w:after="{after}" w:line="360" w:lineRule="auto"/>' + \
              (f'<w:ind w:left="{indent}"/>' if indent else "") + ('<w:jc w:val="center"/>' if center else "")
        self.body.append(f"<w:p><w:pPr>{ppr}</w:pPr>{''.join(runs)}</w:p>")

    def save(self, path, title):
        st = "".join(f'<w:style w:type="paragraph" w:styleId="Heading{i}"><w:name w:val="heading {i}"/><w:pPr><w:keepNext/><w:outlineLvl w:val="{i - 1}"/></w:pPr></w:style>' for i in (1, 2))
        ct = "application/vnd.openxmlformats-officedocument.wordprocessingml."
        rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        head = f'<w:p><w:pPr><w:jc w:val="right"/></w:pPr><w:r><w:rPr><w:rFonts w:eastAsia="宋体"/><w:color w:val="5B6676"/><w:sz w:val="18"/></w:rPr><w:t>{html.escape(self.header)}</w:t></w:r></w:p>'
        x = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        files = {
            "[Content_Types].xml": f'{x}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="{ct}document.main+xml"/><Override PartName="/word/styles.xml" ContentType="{ct}styles+xml"/><Override PartName="/word/header1.xml" ContentType="{ct}header+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>',
            "_rels/.rels": f'{x}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>',
            "docProps/core.xml": f'{x}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{html.escape(title)}</dc:title><dc:creator>合同起草台</dc:creator></cp:coreProperties>',
            "word/_rels/document.xml.rels": f'{x}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/styles" Target="styles.xml"/><Relationship Id="rId2" Type="{rel}/header" Target="header1.xml"/></Relationships>',
            "word/styles.xml": f"{x}<w:styles {NS}>{st}</w:styles>",
            "word/header1.xml": f"{x}<w:hdr {NS}>{head}</w:hdr>",
            "word/document.xml": f'{x}<w:document {NS} xmlns:r="{rel}"><w:body>{"".join(self.body)}<w:sectPr><w:headerReference w:type="default" r:id="rId2"/><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1588" w:bottom="1440" w:left="1588" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>',
        }
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for k, v in files.items():
                z.writestr(k, v)


def marked(text):
    """【】里的内容用蓝色，支持嵌套。"""
    out, buf, depth = [], "", 0
    for ch in text:
        if ch == "【":
            if not depth and buf:
                out.append((buf, {}))
                buf = ""
            depth += 1
        buf += ch
        if ch == "】" and depth:
            depth -= 1
            if not depth:
                out.append((buf, {"color": "34519A"}))
                buf = ""
    return out + ([(buf, {})] if buf else [])


def negotiation(con, n, path):
    d = Doc(f"谈判稿 第 {n} 版 · 【】内为待确认内容")
    d.p(con["title"], size=36, bold=True, center=True, after=240)
    for s in con["sections"]:
        d.p(f"{s['no']}. {s['title']}", size=28, bold=True, before=200, heading=1)
        for c in s["clauses"]:
            d.p([(c["no"] + "　", {"bold": True}), *marked(c["text"])])
    d.p(f"{con['client']}（盖章）：\n法定代表人或授权代表（签字）：\n日期：", before=480)
    d.p(f"{con['counterparty']}（盖章）：\n法定代表人或授权代表（签字）：\n日期：", before=240)
    d.save(path, con["title"])


def annotated(con, n, mat, laws, rep, chg, path):
    segs = {s["id"]: s for s in mat["segments"]}
    d = Doc("律师批注稿 · 内部使用，不要发给对方")
    d.p(con["title"] + "（律师批注稿）", size=36, bold=True, center=True)
    d.p(f"第 {n} 版 · 起因：{con['trigger']} · 校验：{rep['pass']} 通过，{rep['warn']} 提醒，{rep['fail']} 不通过", size=20, center=True, color="5B6676")
    d.p(con.get("summary", ""))
    if chg:
        d.p("这一版改了什么", size=28, bold=True, heading=1)
        for t in chg["topics"]:
            d.p(f"议题「{t['name']}」：{t['old']} → {t['new']}。{t['reason']}（依据 {t['sources']}）")
        for c in chg["clauses"]:
            d.p(f"第 {c['no']} 条", bold=True, after=40)
            d.p("改前：" + (c["old"] or "无"), size=21, indent=420, after=40, color="B8302A")
            d.p("改后：" + (c["new"] or "删除"), size=21, indent=420, color="276A52")
    d.p("条款和依据", size=28, bold=True, heading=1, before=200)
    quotes = {}     # (议题, 来源编号) → 原话，只显示和这条条款同一议题的原话
    for t in con["topics"]:
        for e in t.get("evidence", []):
            quotes.setdefault((t["key"], e["id"]), []).append(e["quote"])
    for s in con["sections"]:
        d.p(f"{s['no']}. {s['title']}", size=26, bold=True, before=160, heading=2)
        for c in s["clauses"]:
            d.p([(f"{c['no']}　", {"bold": True}), (f"[{check.STATUS.get(c['status'], '')}] ", {"bold": True, "color": COLOR.get(c["status"], "")}), *marked(c["text"])], after=40)
            for i in c.get("sources", []):
                g = segs.get(i, {})
                full = g.get("text", "")
                q = "；".join(dict.fromkeys(x for k in c.get("topics", []) for x in quotes.get((k, i), []))) or (full if len(full) <= 90 else full[:90] + "……")
                d.p(f"来源 {i}　{g.get('time', '')} {g.get('who', '')}：「{q}」", size=18, indent=420, after=20, color="4F5A6A")
            for x in c.get("laws", []):
                w = laws.get(x, {})
                d.p(f"法条 {x}　{w.get('law', '')}{w.get('article', '')}（{w.get('title', '')}）", size=18, indent=420, after=20, color="4F5A6A")
            if c.get("note"):
                d.p("提示　" + c["note"], size=18, indent=420, color="8F5A0C")
    d.p("对方合同的风险", size=28, bold=True, heading=1, before=200)
    for r in con.get("risks", []):
        d.p([(f"{r['source']}（{ {'high': '高', 'medium': '中', 'low': '低'}.get(r['level'], '') }）　", {"bold": True}), (r["issue"], {})], after=40)
        d.p("建议：" + r["suggestion"] + ("　法条：" + "、".join(r.get("laws", [])) if r.get("laws") else ""), size=21, indent=420)
    d.p("待办", size=28, bold=True, heading=1, before=200)
    for t in con.get("todos", []):
        d.p(f"找{t['who']}：{t['item']}（来源 {t.get('source') or '—'}，条款 {t.get('clause') or '—'}）", size=21, after=40)
    d.p("用到的法条原文", size=28, bold=True, heading=1, before=200)
    for x in sorted({x for s in con["sections"] for c in s["clauses"] for x in c.get("laws", [])} | {x for r in con.get("risks", []) for x in r.get("laws", [])}):
        if x in laws:
            d.p(f"{x}　{laws[x]['law']}{laws[x]['article']}　{laws[x]['title']}", bold=True, size=21, after=20)
            d.p(laws[x]["text"], size=20, indent=420)
    d.save(path, con["title"] + " 律师批注稿")


def words(s):
    return re.findall(r"\d+(?:\.\d+)?\s*%?|[A-Za-z]+|.", s or "", re.S)


def mark_diff(a, b):
    x, y, o, n = words(a), words(b), [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        p, q = html.escape("".join(x[i1:i2])), html.escape("".join(y[j1:j2]))
        o.append(p if tag == "equal" else f"<del>{p}</del>" if p else "")
        n.append(q if tag == "equal" else f"<ins>{q}</ins>" if q else "")
    return "".join(o), "".join(n)


def changes(old, new):
    ot = {t["key"]: t for t in old["topics"]}
    show = lambda t: f"{check.STATUS.get(t.get('status'), '无')}（对方：{t.get('theirs') or '—'}；我方：{t.get('ours') or '—'}）"
    seen = {e["id"] for t in old["topics"] for e in t.get("evidence", [])}
    topics = [{"name": t["name"], "old": show(ot.get(t["key"], {})), "new": show(t), "reason": t.get("reason", ""),
               "sources": "、".join([e["id"] for e in t.get("evidence", []) if e["id"] not in seen] or [e["id"] for e in t.get("evidence", [])][-1:])}
              for t in new["topics"] if any(t.get(f) != ot.get(t["key"], {}).get(f) for f in ("status", "theirs", "ours"))]
    oc = {c["no"]: c for s in old["sections"] for c in s["clauses"]}
    nc = {c["no"]: c for s in new["sections"] for c in s["clauses"]}
    cl = []
    for k in dict.fromkeys([*oc, *nc]):
        a, b = oc.get(k, {}).get("text", ""), nc.get(k, {}).get("text", "")
        if a != b:
            ha, hb = mark_diff(a, b)
            cl.append({"no": k, "old": a, "new": b, "oldHtml": ha, "newHtml": hb})
    return {"trigger": new["trigger"], "topics": topics, "clauses": cl, "kept": len([k for k in nc if k in oc and oc[k]["text"] == nc[k]["text"]])}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    work, out = Path(args[0]), Path(args[1])
    out.mkdir(parents=True, exist_ok=True)
    mat = json.loads((work / "materials.json").read_text(encoding="utf-8"))
    con = json.loads((work / "contract.json").read_text(encoding="utf-8"))
    laws = {x["id"]: x for x in json.loads((HERE.parent / "references" / "laws.json").read_text(encoding="utf-8"))["laws"]}
    rep = check.run(work)
    vdir = work / "versions"
    vdir.mkdir(exist_ok=True)
    vs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(vdir.glob("v*.json"), key=lambda p: int(p.stem[1:]))]
    con["report"] = rep
    if vs and vs[-1]["trigger"] == con["trigger"]:
        vs[-1] = con            # 同一次改动重新生成，覆盖这一版
    else:
        vs.append(con)
    n = len(vs)
    (vdir / f"v{n}.json").write_text(json.dumps(con, ensure_ascii=False, indent=1), encoding="utf-8")
    chg = [None] + [changes(a, b) for a, b in zip(vs, vs[1:])]
    annotated(con, n, mat, laws, rep, chg[-1], out / f"律师批注稿_第{n}版.docx")
    made = [f"律师批注稿_第{n}版.docx"]
    if not rep["fail"] or "--force" in sys.argv:
        negotiation(con, n, out / f"谈判稿_第{n}版.docx")
        made.insert(0, f"谈判稿_第{n}版.docx")
    data = {"versions": vs, "changes": chg, "segments": mat["segments"], "diffs": mat["version_changes"], "laws": laws, "status": check.STATUS}
    page = (HERE.parent / "assets" / "workbench.html").read_text(encoding="utf-8")
    page = page.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    (out / "合同起草台.html").write_text(page, encoding="utf-8")
    print(f"第 {n} 版已生成：{'、'.join(made)}、合同起草台.html")
    if chg[-1]:
        print(f"和上一版相比：{len(chg[-1]['topics'])} 个议题变化，改了 {len(chg[-1]['clauses'])} 条，{chg[-1]['kept']} 条原样保留")
    if rep["fail"]:
        print(f"有 {rep['fail']} 项校验不通过，" + ("已强制导出谈判稿。" if "--force" in sys.argv else "没有导出谈判稿。请先按 check.py 的提示改正。"))


if __name__ == "__main__":
    main()
