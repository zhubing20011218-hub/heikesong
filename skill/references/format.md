# contract.json 的格式

整个作品只有这一份结果文件。校验、Word、网页都从它生成，所以字段名和取值必须照这里写。

```json
{
  "title": "写字楼保洁服务合同（示例，案情是虚构的，不要照抄内容）",
  "client": "甲方",
  "counterparty": "乙方",
  "trigger": "初次起草",
  "summary": "两三句话：这是什么合同、对方现在是哪一版、最要紧的问题是什么",
  "current_version": "V3",
  "insiders": ["我方所有人员的姓名"],
  "deadlines": [{"what": "向客户交谈判稿", "when": "2030-03-08 12:00", "source": "MAIL-91"}],
  "topics": [
    {"key": "acceptance", "name": "验收标准与附件", "status": "conflict",
     "theirs": "每季度验收一次", "ours": "每月验收一次", "focus": true,
     "reason": "两方说法不同，我方行政部没有同意按季度验收",
     "evidence": [{"id": "MSG-91", "quote": "从材料里逐字复制，不改一个字"}]}
  ],
  "risks": [
    {"source": "Z09·6.2", "level": "high", "topic": "acceptance", "quote": "逐字复制对方原文",
     "issue": "问题是什么", "suggestion": "我方怎么改", "laws": ["L07"]}
  ],
  "sections": [
    {"no": "5", "title": "验收与整改", "clauses": [
      {"no": "5.1", "text": "甲方【每月】验收一次……", "status": "conflict", "topics": ["acceptance"],
       "sources": ["Z09·6.2", "MSG-91"], "laws": ["L07"], "note": "给律师的提示：为什么这么写、要找谁确认"}
    ]}
  ],
  "todos": [
    {"who": "对方", "item": "提供保洁用品清单", "source": "MSG-92", "clause": "2.3"}
  ]
}
```

- `title` 只写合同名称，不加“谈判稿”“第 1 版”。
- `status` 只能是 confirmed / uncontested / conflict / our_proposal / missing / absent。
- `level` 只能是 high / medium / low；`who` 只能是 对方 / 客户 / 律师。
- 来源编号原样照抄 `materials.md` 方括号里的编号。
- `topics` 里每个议题至少一条 `evidence`；材料完全没提的议题（absent）可以为空。
- `quote` 必须能在那一段材料里逐字找到，取最关键的一句，不超过 40 个字。
- `insiders` 写上我方所有人的姓名，校验程序用它检查有没有泄露内部信息。
