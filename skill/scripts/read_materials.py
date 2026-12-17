#!/usr/bin/env python3
"""第 1 步：把案件材料读成带编号的小段。只用 Python 标准库，不需要安装任何依赖。

用法：python read_materials.py <材料文件夹> <工作文件夹>
输出：<工作文件夹>/materials.json  给脚本用
      <工作文件夹>/materials.md    给智能体和人阅读
"""
import difflib
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SP = r"[\s　]+"


def docx_paragraphs(path):
    """返回 [(是否标题, 文字)]，表格的每一行合并成一段。"""
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
        heads = set()
        if "word/styles.xml" in z.namelist():
            for s in ET.fromstring(z.read("word/styles.xml")).iter(W + "style"):
                name = s.find(W + "name")
                if name is not None and name.get(W + "val", "").lower().startswith(("heading", "title", "标题")):
                    heads.add(s.get(W + "styleId"))

    def text(p):
        out = []
        for e in p.iter():
            if e.tag == W + "t":
                out.append(e.text or "")
            elif e.tag in (W + "tab", W + "br"):
                out.append(" ")
        return "".join(out).strip()

    rows = []
    for b in root.find(W + "body"):
        if b.tag == W + "p":
            st = b.find(f"{W}pPr/{W}pStyle")
            t = text(b)
            if t:
                rows.append((st is not None and st.get(W + "val") in heads, t))
        elif b.tag == W + "tbl":
            for tr in b.iter(W + "tr"):
                cells = [" ".join(filter(None, (text(p) for p in tc.iter(W + "p")))) for tc in tr.iter(W + "tc")]
                if any(cells):
                    rows.append((False, "　".join(cells)))
    return rows


def read_text(path):
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def iso(t):
    m = re.search(r"(\d{4})\s*[-年/.]\s*(\d{1,2})\s*[-月/.]\s*(\d{1,2})\s*日?\s*T?\s*(?:(\d{1,2}):(\d{2}))?", str(t or ""))
    if not m:
        return ""
    y, mo, d, h, mi = m.groups()
    return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}" + (f" {int(h):02d}:{mi}" if h else "")


def emails(rows):
    segs, cur = [], None
    for head, t in rows:
        m = re.match(r"^([A-Z]{2,6}-\d+)" + SP + r"(.*)$", t)
        if m and head:
            cur = {"id": m[1], "kind": "邮件", "title": m[2], "time": "", "who": "", "to": "", "text": ""}
            segs.append(cur)
            continue
        if cur is None:
            continue
        f = re.match(r"^(发送时间|时间|日期|发件人|收件人|抄送|附件)[\s　:：]+(.+)$", t)
        if not f:
            cur["text"] = (cur["text"] + "\n" + t).strip()
        elif f[1] in ("发送时间", "时间", "日期"):
            cur["time"] = iso(f[2])
        elif f[1] == "发件人":
            cur["who"] = re.sub(r"\s*<[^>]*>", "", f[2])
        elif f[1] == "附件":
            cur["attach"] = f[2]
        else:
            cur["to"] = "、".join(filter(None, [cur["to"], re.sub(r"\s*<[^>]*>", "", f[2])]))
    return segs


CLAUSE = re.compile(r"^第\s*(\d+(?:\.\d+)*|[一二三四五六七八九十百]+)\s*条[\s　:：]*(.*)$")


def contract(rows, did):
    """合同、模板、清单：每条条款一段；不是条款的段落按顺序编号。"""
    segs, n, time, title = [], 0, "", ""
    label = (re.search(r"[_\-\s](V\d+)", did["name"], re.I) or [None, ""])[1]
    for head, t in rows:
        if re.match(r"^(发送时间|日期)", t):
            time = iso(t)
            continue
        if head and not title:
            title = t
            continue
        m = CLAUSE.match(t)
        if not title and not m and any(h for h, _ in rows):   # 标题之前的副标题，例如「V2 / 待审稿」
            label = label or (re.search(r"V\d+", t) or [""])[0]
            continue
        if m:
            segs.append({"id": f"{did['id']}·{m[1]}", "text": t})
        else:
            f = re.match(r"^(甲方|乙方|丙方|甲方住所|乙方住所)[\s　:：]+(.+)$", t)
            n += 1
            segs.append({"id": f"{did['id']}·{f[1] if f else '段' + str(n)}", "text": t})
    for s in segs:
        s.update(kind="合同文件", title=f"{title or did['name']} {label}".strip(), time=time, who="", doc=did["id"])
    return segs, {"id": did["id"], "name": did["name"], "title": title, "version": label.upper(), "time": time,
                  "is_contract": sum(bool(CLAUSE.match(t)) for _, t in rows) >= 3 and "模板" not in did["name"]}


def minutes(text):
    segs, cur = [], None
    for ln in text.splitlines():
        h = re.match(r"^#{1,4}\s*([A-Z]{2,6}-\d+)" + SP + r"(.*)$", ln.strip())
        if h:
            cur = {"id": h[1], "title": h[2], "time": "", "who": ""}
            continue
        m = re.match(r"^\s*[-*]\s*\*\*(.+?)\*\*[\s　:：]*(.+)$", ln)
        if not (m and cur):
            continue
        if m[1] == "时间":
            cur["time"] = iso(m[2])
        elif m[1] in ("参与人", "参会人"):
            cur["who"] = m[2]
        else:
            segs.append({"id": f"{cur['id']}·{m[1]}", "kind": "纪要", "title": cur["title"], "time": cur["time"],
                         "who": cur["who"], "text": m[2].strip()})
    return segs


def chat(data, fid):
    msgs = data if isinstance(data, list) else next((v for v in data.values() if isinstance(v, list)), [])
    segs = []
    for i, m in enumerate(msgs, 1):
        sp = m.get("speaker") or m.get("sender") or m.get("from") or ""
        who = f"{sp.get('name', '')}（{sp.get('role', '')}）" if isinstance(sp, dict) else str(sp)
        text = str(m.get("content") or m.get("text") or m.get("message") or "").strip()
        if not text:
            continue
        att = "、".join(a.get("file_name", "") if isinstance(a, dict) else str(a) for a in m.get("attachments") or [])
        segs.append({"id": str(m.get("message_id") or f"{fid}-{i:02d}"), "kind": "聊天", "title": str(m.get("conversation") or ""),
                     "time": iso(m.get("timestamp") or m.get("time")), "who": who, "text": text, "attach": att})
    return segs


def plain(rows, fid, kind):
    return [{"id": f"{fid}-{i:02d}", "kind": kind, "title": "", "time": iso(t), "who": "", "text": t} for i, (_, t) in enumerate(rows, 1)]


def read_all(folder):
    segs, docs, skipped = [], [], []
    files = [p for p in sorted(Path(folder).rglob("*")) if p.is_file() and not any(x.startswith((".", "_", "~")) for x in p.relative_to(folder).parts)]
    for i, p in enumerate(files, 1):
        fid, ext = f"F{i:02d}", p.suffix.lower()
        try:
            got = []
            if ext == ".docx":
                rows = docx_paragraphs(p)
                got = emails(rows)
                if not got:
                    m = re.match(r"^([A-Z]\d{2,3})[_\-]", p.name)
                    got, d = contract(rows, {"id": m[1] if m else fid, "name": p.stem})
                    docs.append(d)
            elif ext == ".json":
                got = chat(json.loads(read_text(p)), fid)
            elif ext in (".md", ".txt", ".csv"):
                t = read_text(p)
                got = minutes(t) or plain([(False, x.strip()) for x in t.splitlines() if x.strip()], fid, "文本")
            if not got:
                raise ValueError("格式不支持或没有文字，请先另存为 docx、txt 或 md")
            for s in got:
                s["file"] = str(p.relative_to(folder))
            segs += got
        except Exception as e:
            skipped.append({"file": str(p.relative_to(folder)), "why": str(e)})
    for d in docs:      # 合同是谁发来的：从提到这个附件的邮件或消息里找
        src = next((s for s in segs if d["id"] in s.get("attach", "") or d["name"] in s.get("attach", "")), None)
        for s in segs:
            if s.get("doc") == d["id"]:
                s["who"] = (src or {}).get("who", "")
    return {"segments": segs, "docs": docs, "skipped": skipped, "version_changes": version_changes(segs, docs)}


def words(s):
    return re.findall(r"\d+(?:\.\d+)?\s*%?|[A-Za-z]+|.", s or "", re.S)


def version_changes(segs, docs):
    """对方合同相邻两版逐条对比，完全由程序比较，不靠模型判断。"""
    cons = sorted([d for d in docs if d["is_contract"]], key=lambda d: (d["version"], d["time"]))
    out = []
    for a, b in zip(cons, cons[1:]):
        old = {s["id"].split("·", 1)[1]: s["text"] for s in segs if s.get("doc") == a["id"]}
        new = {s["id"].split("·", 1)[1]: s["text"] for s in segs if s.get("doc") == b["id"]}
        for k in dict.fromkeys([*old, *new]):
            if old.get(k) != new.get(k):
                o, n = words(old.get(k)), words(new.get(k))
                ops = [x for x in difflib.SequenceMatcher(None, o, n, autojunk=False).get_opcodes() if x[0] != "equal"]
                out.append({"from": a["version"] or a["id"], "to": b["version"] or b["id"], "clause": k, "old": old.get(k, ""), "new": new.get(k, ""),
                            "summary": "；".join(f"{''.join(o[x[1]:x[2]]).strip() or '无'} → {''.join(n[x[3]:x[4]]).strip() or '无'}" for x in ops)})
    return out


def main():
    src, work = Path(sys.argv[1]), Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)
    data = read_all(src)
    (work / "materials.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# 案件材料（每段前面方括号里的是来源编号）", ""]
    for s in sorted(data["segments"], key=lambda s: (s["kind"] == "合同文件", s["time"])):
        meta = " | ".join(filter(None, [s["time"], s["kind"], s["title"], s["who"], ("发给 " + s["to"]) if s.get("to") else "", ("附件 " + s["attach"]) if s.get("attach") else ""]))
        md += [f"[{s['id']}] {meta}", s["text"], ""]
    md += ["# 对方合同版本差异（程序逐条对比）"] + [f"- {c['from']} → {c['to']} 第 {c['clause']} 条：{c['summary']}" for c in data["version_changes"]]
    (work / "materials.md").write_text("\n".join(md), encoding="utf-8")
    print(f"读到 {len(data['segments'])} 段材料，合同类文件 {len(data['docs'])} 份，对方版本差异 {len(data['version_changes'])} 处")
    for c in data["version_changes"]:
        print(f"  {c['from']} → {c['to']} 第 {c['clause']} 条：{c['summary']}")
    for s in data["skipped"]:
        print(f"  没读进来：{s['file']}：{s['why']}")


if __name__ == "__main__":
    main()
