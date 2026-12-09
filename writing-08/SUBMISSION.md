# SUBMISSION — 写作08 · 引言与相关工作写作

**作品：** `grounded-intro-related-work` —— 每个论断要么有出处，要么标明是作者判断。
**形态：** 纯文本，无二进制、无凭据、无预制答案。

## 好任务

引言与相关工作的两种典型失败，**在阅读体验上是看不出来的**：

**空转铺垫。** "近年来，X 受到了广泛关注"——这句话对领域里每一篇论文都成立，
因此什么都没建立。题面把反面要求写得很清楚：立得住，要指向具体未解决的问题。

**无据断言。** 相关工作用没有引用的一句话概括别人的方法与局限，或者引用了一篇
根本不在文献库里的文献。逐篇摘要拼接，读起来充实，实际没有比较。

还有一类更隐蔽的：贡献表述（contribution）与本文实际的图表、实验对不上。

## 好作品

四条可机械校验的规则：

1. 引用键必须存在于提供的文献库（`citation_undefined`）；
2. 数字必须来自所引事实条目，或事实集整体（`number_not_in_facts`）；
3. 每条 contribution 必须指向**真实存在的**证据 id —— 章节 / 图 / 表 / 公式
   （`contribution_without_evidence`、`evidence_id_unknown`）；
4. 没有引用的段落必须显式标 `judgement: true`，否则就是未标注断言
   （`untagged_claim`，在相关工作里是 blocker）。

另加一个针对题面的检查：**空转套话模式库**（中英双语），
"近年来…广泛关注""发挥着重要作用""has attracted widespread attention"
会被标出来，让空铺垫在评审前就可见。

## 好效果（实测，可复现）

```
clean : passed=True  blockers=0 majors=0
faulty: passed=False blockers=5 majors=2
        citation_undefined            引用 ghost2023 不在库中
        fact_ref_undefined            事实 id f99 不存在
        number_not_in_facts           "5% of the memory" 不在任何事实条目里
        evidence_id_unknown           fig:missing 不在证据清单
        contribution_without_evidence 一条贡献没有任何证据 id
        section_missing               缺 related_work
        untagged_claim                相关工作里无引用的段落
        boilerplate_opener            近年来…广泛关注
        orphan_citation               tay2021 从未被引用
```

开发中真实修掉的一个 bug 值得记录：数字闸门一开始把引用标记 `[1]` 里的 1 当成编造的数值，
导致每段都报错。**闸门写出来但没拿正常文档跑过**就会是这样——现在引用括号在数字提取前先剔除。

**不声称的**：不判定"这篇文献是否真的支持这句话"。可解析性可校验，恰当性由人工评审。

## 交付

```
SKILL.md                 运行手册
scripts/intro.py         prepare / check / emit
scripts/core/common.py   数字与引文语法
reference/gates.md       每道闸门的规则与盲区
examples/                事实集 + 干净草稿 + 故障草稿 + 真实校验报告
```
