# SUBMISSION — 写作04 · 参考文献与引用管理

**作品：** `citation-reconciler` —— 正文与文末列表的双向对账。
**形态：** 纯文本，无二进制、无凭据、无预制答案。

## 好任务

长稿件的引文管理永远朝两个方向同时漂移：

- 正文有 `[27]`，文末没有第 27 条；
- 文末有第 12 条，正文从没引用过；
- 删掉一条后编号跳号，`[3][5]` 之间空了一格；
- 同一篇文献以 arXiv 版与会议版各录一次，标题大小写不同、没有共同标识；
- 元数据缺年份，条目类型写成 `website`。

这些错误没有一条会让编译失败，所以没人管——直到评审点出来。

## 好作品

**双向**对账 + 三个独立信号：

1. 正文每个标记必须解析到条目（`citation_unresolved` / `citation_dangling`）；
2. 每个条目必须至少被引用一次（`orphan_reference`）；
3. 还要和**稿件自带的参考文献列表**比对（`reference_list_missing` /
   `reference_list_orphan`）——库内部自洽但与稿件不符，照样报出来。

查重同时用两条信号：**DOI 相等**，以及**归一化标题+年份**（去大小写与标点）。
两条一起用才能抓住"arXiv 版 + 会议版"这个真实高频场景。

编号连续性、元数据完整性、DOI 形态、条目类型受控，最后导出**可解析的 BibTeX**
（括号配平与 `@type` 校验），别的工具可以直接吃。

## 好效果（实测，可复现）

```
clean : passed=True  refs=3 citations=3 blockers=0 majors=0
faulty: passed=False refs=5 citations=4 blockers=5 majors=7
        citation_unresolved     正文引用 [5]，库中无此条
        reference_list_missing  [5] 在文末列表里也没有
        citation_dangling       引用键 zaheer2020x 不存在
        marker_not_in_text      被替换掉的 [3] 已不在正文
        duplicate_reference     同一篇 2017 论文的 arXiv 版与会议版
        orphan_reference        两条从未被引用
        missing_metadata        缺 year
        type_out_of_vocab       website
        numbering_gap           [3, 4] 跳号
```

干净集的 `references.bib` 是**真的能解析**的成品，不是示意片段。

**不声称的**：不判定"引文内容是否支持该论断"——那需要语义判断，本题交由平台案例与人工评审；
本作品保证的是**书目关系的机械正确性**。

## 交付

```
SKILL.md                 运行手册
scripts/refs.py          prepare / check / emit（对账 + BibTeX 导出）
scripts/core/common.py   引文标记正则
reference/gates.md       每道闸门的规则与盲区
examples/                干净库 + 故障库 + 真实校验报告 + 可解析 BibTeX
```
