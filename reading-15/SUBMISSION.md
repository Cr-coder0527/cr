# SUBMISSION — 阅读15 · 文献知识图谱构建

**作品：** `evidence-bound-knowledge-graph` —— 节点必须在文中出现，边必须能引用到原句。
**形态：** 纯文本，无二进制、无凭据、无预制答案。

## 好任务

从论文抽实体关系做图谱，最容易发生的事是**做出一张漂亮但不可信的图**：

- 节点是模型从领域常识补的，论文里根本没提（"这篇讲注意力，那一定有 BERT 节点"）；
- 边来自共现而非断言——两个词在同一段出现，就被连成 `improves_over`；
- 合并全凭感觉，同一对象拆成两个节点，查询只能返回半个答案；
- 图能画但**答不出任何真问题**，或者答不出时给出一个自信的空答案。

四个毛病都指向同一件事：没人能从边回到原句。

## 好作品

两条结构性规则 + 受控词表：

1. **节点标签必须出现在它引用的段落里**——否则 `label_not_in_evidence`。
   这一条直接拦住"领域常识补全"。
2. **每条边必须带引用，且引用是所引段落的字面子串**——否则
   `evidence_not_literal`。共现因此无法伪装成关系。

再加：边端点必须存在（`edge_dangling`）、端点标签至少有一个出现在证据里、
节点/边类型必须在受控词表内、重复标签与别名冲突必须显式合并、至少 3 条真实查询，
答不出的查询必须标 `uncertain` 而不是给一个自信的空答案。

## 好效果（实测，可复现）

```
clean : passed=True  nodes=5 edges=4 blockers=0 majors=0
faulty: passed=False blockers=3 majors=3
        label_not_in_evidence   "BERT" 是为本论文从未提及的对象凭空加的节点
        evidence_not_literal    边引用被改写而非照抄
        edge_dangling           边指向不存在的节点
        node_type_out_of_vocab  type "technique"
        duplicate_label         "Sparse  Attention" 与 "sparse attention" 重复
        too_few_queries         只给了 2 条查询，要求 3 条
```

干净集真正 0 issue；故障集每道闸门都命中它负责的那类错误。

**不声称的**：没有推理准确率。闸门校验的是"可回查"，不是"理解是否正确"；
语义蕴含仍由人工评审判定。

## 交付

```
SKILL.md                    运行手册
scripts/graph.py            prepare / validate / emit
scripts/core/anchor.py      字面证据校验
scripts/core/segment.py     段落模型（每条边指回的落点）
reference/gates.md          每道闸门的规则与盲区
examples/                   干净图 + 故障图 + 真实校验报告
```
