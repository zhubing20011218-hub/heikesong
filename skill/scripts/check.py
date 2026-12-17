#!/usr/bin/env python3
"""第 3 步：校验结果是否可靠。全部是确定的规则，不调用大模型。

用法：python check.py <工作文件夹>
读取 materials.json 和 contract.json，写出 report.json。有不通过的项目时退出码为 1。
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATUS = {"confirmed": "已确认", "uncontested": "对方条款", "conflict": "冲突", "our_proposal": "我方提议", "missing": "待补", "absent": "模板补充"}
MUST = {"parties": "当事人", "scope": "服务内容（标的）", "term": "期限", "price": "价款", "payment": "付款",
        "acceptance": "验收", "provider_breach": "对方违约责任", "payer_breach": "我方逾期付款责任", "dispute": "争议解决"}
WORDS = {"parties": "甲方|乙方", "scope": "服务|标的|货物|设备", "term": "期限|日起|届满", "price": "价款|总价|费用|服务费|元", "payment": "支付|付款",
         "acceptance": "验收", "provider_breach": "违约|赔偿", "payer_breach": "违约|利息|逾期", "dispute": "仲裁|诉讼|法院"}
INTERNAL = ("审批", "内部目标", "财务尚未", "财务未确认", "尚未确认是否接受")
WEEK = "一二三四五六日"


def norm(s):
    return re.sub(r"[\s　]+", "", s or "").translate(str.maketrans("（），：；", "(),:;"))


def outside(t):
    """去掉【】里的内容，支持嵌套。"""
    out, depth = [], 0
    for ch in t:
        if ch == "【":
            depth += 1
        elif ch == "】":
            depth = max(0, depth - 1)
        elif not depth:
            out.append(ch)
    return "".join(out)


def fmt(x):
    return str(int(round(x))) if abs(x - round(x)) < 1e-9 else f"{x:g}"


def numbers(t):
    t = re.sub(r"第?\s*\d+(?:\.\d+)+\s*[条款项]|第\s*\d+\s*[条款项部分日]", " ", t)
    t = re.sub(r"[（(]\s*\d+\s*[）)]|\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日", " ", t)
    return [x.replace(",", "") for x in re.findall(r"\d[\d,]*(?:\.\d+)?", t)]


def allowed_numbers(segs):
    text = " ".join(s["text"] + " " + s.get("time", "") for s in segs)
    nums = {x.replace(",", "") for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    pct = {float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)}
    wan = {float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*万", text)}
    for p in pct:
        nums |= {fmt(100 - p)} | {fmt(w * q / 100 * k) for w in wan for q in (p, 100 - p) for k in (1, 10000)}
    return nums | {fmt(w * 10000) for w in wan}


def run(work):
    mat = json.loads((work / "materials.json").read_text(encoding="utf-8"))
    con = json.loads((work / "contract.json").read_text(encoding="utf-8"))
    laws = {x["id"] for x in json.loads((HERE.parent / "references" / "laws.json").read_text(encoding="utf-8"))["laws"]}
    segs = {s["id"]: s for s in mat["segments"]}
    ids = set(segs) | {i.split("·")[0] for i in segs}
    clauses = [c for s in con["sections"] for c in s["clauses"]]
    topics = {t["key"]: t for t in con["topics"]}
    checks = []

    def add(name, items, warn=(), detail=""):
        checks.append({"name": name, "status": "fail" if items else "warn" if warn else "pass", "detail": detail, "items": list(items) + list(warn)})

    quotes = [(t["name"], e.get("id", ""), e.get("quote", "")) for t in con["topics"] for e in t.get("evidence", [])] + \
             [("风险", r.get("source", ""), r.get("quote", "")) for r in con.get("risks", [])]
    add("原话能在材料里逐字找到",
        [f"{w}：[{i}] 里找不到「{q}」" for w, i, q in quotes if not q or norm(q) not in norm(segs.get(i, {}).get("text", ""))], detail=f"核对 {len(quotes)} 处引用")

    used = [(c["no"], i) for c in clauses for i in c.get("sources", [])] + [("待办", t.get("source", "")) for t in con.get("todos", []) if t.get("source")]
    add("来源编号真实存在", [f"{w}：没有编号 {i}" for w, i in used if i not in ids],
        [f"{c['no']}：没有写来源" for c in clauses if not c.get("sources") and c["status"] != "absent"], f"核对 {len(used)} 个编号")

    cited = [(c["no"], x) for c in clauses for x in c.get("laws", [])] + [(r["source"], x) for r in con.get("risks", []) for x in r.get("laws", [])]
    add("法条都在已核对的法条库里", [f"{w}：法条库里没有 {x}" for w, x in cited if x not in laws] +
        [f"{c['no']}：正文直接引用了法条，应移到 note" for c in clauses if re.search(r"《[^》]*法[^》]*》\s*第", c["text"])], detail=f"引用 {len({x for _, x in cited})} 条不同的法条")

    ok = allowed_numbers(mat["segments"])
    add("正文里的数字都有出处", [f"{c['no']}：数字 {n} 在材料里找不到，也没有放进【】" for c in clauses for n in numbers(outside(c["text"])) if n not in ok],
        detail="材料以外的数字必须放进【】")

    bad, warn = [], []
    for c in clauses:
        if c["status"] not in STATUS:
            bad.append(f"{c['no']}：status 写成了 {c['status']}，只能是 {' / '.join(STATUS)}")
        if c["status"] in ("conflict", "our_proposal", "missing") and "【" not in c["text"]:
            bad.append(f"{c['no']}：{STATUS[c['status']]}的条款必须用【】标出未确认的内容")
        if c["text"].count("【") != c["text"].count("】"):
            bad.append(f"{c['no']}：【】没有成对")
        for k in c.get("topics", []):
            t = topics.get(k)
            if not t:
                bad.append(f"{c['no']}：议题 {k} 不在 topics 里")
            elif t["status"] == "conflict":
                theirs, ours = set(re.findall(r"\d+(?:\.\d+)?%", t.get("theirs", ""))), set(re.findall(r"\d+(?:\.\d+)?%", t.get("ours", "")))
                for v in theirs - ours:
                    if v in outside(c["text"]).replace(" ", ""):
                        bad.append(f"{c['no']}：「{v}」还在冲突中，正文却写成了约定")
                if c["status"] in ("confirmed", "uncontested"):
                    warn.append(f"{c['no']}：议题「{t['name']}」还在冲突中，请律师确认本条是否涉及")
    for t in con["topics"]:
        if t["status"] == "conflict" and not any(t["key"] in c.get("topics", []) and c["status"] == "conflict" for c in clauses):
            bad.append(f"议题「{t['name']}」是冲突，却没有一条条款标成冲突")
    add("没确认的内容没有写成约定", bad, warn, "冲突、我方提议、待补都必须带【】")

    edits = [f"{c['no']}：写成了修改意见（「{m[0]}」），正文要写最终的条款文字" for c in clauses for m in [re.search(r"删除(?:对|第|该|原|乙方|甲方)|改为[^，。]{0,12}$|建议(?:将|把)", c["text"])] if m]
    add("正文是最终条款，不是修改意见", edits)

    ours = ("provider_breach", "payer_breach", "third_party_liability", "dispute")
    need = {r.get("topic") for r in con.get("risks", []) if r.get("level") in ("high", "medium")} | {t["key"] for t in con["topics"] if t.get("focus")}
    soft = [k for k in ours if k in need and k in topics and topics[k]["status"] != "confirmed" and
            not any(k in c.get("topics", []) and c["status"] in ("our_proposal", "conflict", "confirmed") for c in clauses)]
    add("重要风险都有我方方案", [f"{topics[k]['name']}：对方条款有风险，正文却没有我方方案（只有待补或照抄），请写成【我方提议：…】" for k in soft], detail="【待补】只用于不知道的事实")

    names = [n for n in con.get("insiders", []) if len(n) >= 2]
    add("没有泄露我方内部信息", [f"{c['no']}：正文出现「{w}」，这份稿子要发给对方" for c in clauses for w in [*names, *INTERNAL] if w in c["text"]] +
        ([] if names else ["insiders 是空的，没法检查人员姓名"]), detail=f"检查 {len(names)} 个姓名和内部用语")

    pay = [c for c in clauses if "payment" in c.get("topics", [])]
    text = "。".join(c["text"] for c in pay)
    pcts = [float(x) for sent in re.split(r"[。；]", text) if not re.search(r"违约金|利率|扣减|上限|其中|保函|质保", sent) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", sent)]
    rest = re.search(r"余款|剩余|其余", text)
    good = pcts and (abs(sum(pcts) - 100) < 0.01 or (sum(pcts) < 100 and rest))
    add("付款比例合计 100%", [], [] if good else [f"付款条款里的比例是 {'、'.join(map(fmt, pcts)) or '空'}，请人工核对"], " + ".join(map(fmt, pcts)) + ("，其余为余款" if rest and sum(pcts) < 100 else ""))

    bad, n = [], 0
    for w, t in [(c["no"], c["text"] + c.get("note", "")) for c in clauses] + [("摘要", con.get("summary", ""))]:
        for y, m, d, k in re.findall(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日\s*[（(]?\s*(?:周|星期)([一二三四五六日天])", t):
            n += 1
            real = WEEK[dt.date(int(y), int(m), int(d)).weekday()]
            if k.replace("天", "日") != real:
                bad.append(f"{w}：{y}年{m}月{d}日是周{real}，不是周{k}")
    add("日期和星期对得上", bad, detail=f"核对 {n} 处")

    have = {k for c in clauses for k in c.get("topics", [])}
    empty = [k for k in MUST if k in have and not any(re.search(WORDS[k], c["text"]) for c in clauses if k in c.get("topics", []))]
    add("必备条款齐全", [f"缺少：{v}" for k, v in MUST.items() if k not in have] +
        [f"{MUST[k]}：只在 topics 里标了这个议题，没有一条正文真的写到它，请补一条（信息不全就写【待补：…】）" for k in empty], detail="依据《民法典》第四百七十条（L02）")

    prev = sorted((work / "versions").glob("v*.json"), key=lambda p: int(p.stem[1:])) if (work / "versions").exists() else []
    if prev and con.get("trigger", "") != "初次起草":
        old = json.loads(prev[-1].read_text(encoding="utf-8"))
        if old.get("trigger") == con.get("trigger") and len(prev) > 1:     # 同一次改动重复生成时，和再前一版比
            old = json.loads(prev[-2].read_text(encoding="utf-8"))
        ot = {t["key"]: t for t in old["topics"]}
        moved = {k for k, t in topics.items() if any(t.get(f) != ot.get(k, {}).get(f) for f in ("status", "theirs", "ours"))}
        oc = {c["no"]: c for s in old["sections"] for c in s["clauses"]}
        add("只改了受影响的条款", [f"{c['no']}：这条的议题没有变化，却被改写了" for c in clauses
                            if c["no"] in oc and oc[c["no"]]["text"] != c["text"] and not moved & set(c.get("topics", []) + oc[c["no"]].get("topics", []))] +
            [f"{k}：上一版有这条，这一版不见了" for k in oc if k not in {c["no"] for c in clauses}], detail=f"变化的议题：{'、'.join(topics[k]['name'] for k in moved) or '无'}")
    return {"checks": checks, **{k: sum(c["status"] == k for c in checks) for k in ("pass", "warn", "fail")}}


def main():
    work = Path(sys.argv[1])
    try:
        rep = run(work)
    except (KeyError, TypeError, json.JSONDecodeError) as e:
        print(f"contract.json 格式不对：{type(e).__name__} {e}。请对照 references/format.md 改正。")
        sys.exit(2)
    (work / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in rep["checks"]:
        print({"pass": "通过", "warn": "提醒", "fail": "不通过"}[c["status"]], c["name"], f"（{c['detail']}）" if c["detail"] else "")
        for i in c["items"]:
            print("   -", i)
    print(f"\n{rep['pass']} 通过，{rep['warn']} 提醒，{rep['fail']} 不通过")
    sys.exit(1 if rep["fail"] else 0)


if __name__ == "__main__":
    main()
