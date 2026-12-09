# SUBMISSION — 写作02 · 学术语言润色

**作品：** `academic-edit-patch` —— 润色是一条可应用的补丁，不是一次重写。
**形态：** 纯文本，无二进制、无凭据、无预制答案。

## 好任务

让模型"润色一段学术文字"是最容易做、也最容易做坏的事。

润色后读起来更顺，所以没人复核——而科学内容已经变了：

- *not significant* 变成 *significant*；
- *may improve* 变成 *improves*（结论被加强）；
- `3.57%` 变成 `3.6%`；
- `41.2 against 41.0` 调换顺序，两个系统的成绩互换了；
- "before" 文本是模型复述的，不是原文，根本没法比对。

共同点：**修改不可审计**。用户拿到一段更好的文字，却不知道哪里被动了。

## 好作品

把润色建模成**补丁**：

1. 每处修改是一个**原文精确片段** + 替换文本 + 类型 + 理由；
2. 修订稿 = 原文**按顺序应用这些片段**的结果，而不是第二次生成；
3. 每处修改都跨两侧比对**数字、引文标记、否定词、限定/归属语气**。

因此被悄悄改掉的否定词、被加强的结论、被调换的数字，都会变成一条带 id 的记录。

受控修改类型 14 个；`span_not_in_source` 直接拦住"改写 before 文本"这种做法。

## 好效果（实测，可复现）

```
clean : passed=True  edits=5 blockers=0 majors=0
faulty: passed=False edits=5 blockers=4 majors=2
        polarity_changed      "did not measure" → "measured"
        hedge_weakened        "may improve" → "improves"
        span_not_in_source    before 文本被改写而非照抄
        polarity_changed      "lose the ability" → "fail to retain" 凭空加了否定
        number_order_changed  "41.2 against 41.0" → "41.0 against 41.2"
```

干净集的修订稿是**真的由补丁算出来的**，不是另外写的；故障集里每道闸门都命中它负责的错误。

**不声称的**：没有"润色质量分"。语域与清晰度无法机器判定，作品只保证
"改动可审计、语义承载项未被改动"，其余交人工评审。

## 交付

```
SKILL.md                 运行手册
scripts/edit.py          prepare / check / emit（补丁解析与闸门）
scripts/core/common.py   数字、引文、否定、限定语气正则
reference/gates.md       每道闸门的规则与盲区
examples/                干净补丁 + 故障补丁 + 真实校验报告
```
