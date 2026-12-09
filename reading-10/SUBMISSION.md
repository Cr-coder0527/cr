# SUBMISSION — 阅读10 · 文献总结与结构化笔记

**作品：** `anchored-reading-notes` —— 笔记的骨架来自论文本身，每条都能指回段落。
**形态：** 纯文本，无二进制、无凭据、无预制答案。

## 好任务

LLM 生成的论文笔记有一个共同病症：**换一篇论文也成立**。

"该工作提出了一个有效方法并在多个数据集上取得良好效果" —— 这类句子没有锚点，
读者无法判断它来自本文第 4 节，还是模型对这个领域的记忆。更危险的是数字：
一句读起来完全合理的 "显著降低了 50% 的内存"，可能属于另一篇论文。

四个真实痛点：章节骨架套模板而不是跟论文走；研究问题/数据/方法/发现/局限记不全；
每条笔记指不回具体段落；笔记里出现论文从没报过的数字。

## 好作品

两条结构性规则：

1. **骨架来自论文**：章节取自解析出的标题树，笔记挂在不存在的标题上直接拒绝。
2. **每条都要锚定**：卡片字段与章节笔记各自带 `anchor_pids`；
   **任何数字必须出现在所引用段落之一里**。

第二条是关键。引用多个段落是允许的（保留合理的综合），但数字必须落在其中——
这条把"看起来像真的"变成"可以 grep"。

## 好效果（实测，可复现）

```
clean : passed=True  blockers=0 majors=0 sections=4/5
faulty: passed=False blockers=2 majors=1
        number_not_in_anchor  findings 声称 "50% of the memory / 12% of wall-clock"，
                              所引段落里都没有
        section_not_a_heading p0003 是正文块不是标题
        section_unanchored    该章节笔记没有引用任何段落
```

干净集是真正的 0 issue；故障集里每道闸门都在它负责的错误上触发。

**不声称的**：没有任何"摘要质量分"。闸门只能判定锚点与数字，判定不了理解是否正确；
题目由平台固定案例与人工评审，本作品不自报成绩。

## 交付

```
SKILL.md                    运行手册
scripts/notes.py            prepare / validate / emit
scripts/core/anchor.py      锚点与字面证据校验
scripts/core/segment.py     标题树与段落模型
reference/gates.md          每道闸门的规则与盲区
examples/                   干净 fixture + 故障 fixture + 真实校验报告
```
