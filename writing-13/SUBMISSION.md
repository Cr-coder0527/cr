# SUBMISSION — 写作13 · LaTeX 写作与编译

**作品：** `latex-build-checker` —— 专查"编译不报错但结果错"的那类故障。
**形态：** 纯文本，无二进制、无凭据、无预制答案。

## 好任务

LaTeX 的危险故障都是安静的：

- `\ref` 找不到 label → PDF 里印出 `??`，**编译成功**；
- `\label` 重复 → 悄悄指向前一个，编译成功；
- `tabular` 某行少一个 `&` → 整张表列错位，编译成功；
- 少了一个 `}` → 有时只是排版诡异，直到某处才炸；
- 一个未转义的 `$` → 后面全文进入数学模式。

共同点：**构建"通过"了**，错误在成品里。评审看到的是一篇排版错误、交叉引用断裂的稿子，
而作者本地日志是干净的。

## 好作品

检查围绕"静默失败"来设计，编译只是加分项而不是基础：

| 类别 | 闸门 |
|---|---|
| 结构 | 括号配平（尊重 `\{`）、环境栈配对、数学定界符奇偶、`\[`/`\]` 计数 |
| 引用 | `\ref`/`\eqref`/`\autoref` 必须有对应 `\label`；`\cite` 必须在 `.bib` 里；label 重复/未使用 |
| 表格 | 行内 `&` 数必须匹配列声明（`\toprule` 等规则行不计） |
| 打包 | `\input`/`\includegraphics`/`\bibliography` 指向的文件必须在包内 |
| 编译 | 有引擎则跑两遍（交叉引用需两遍），扫日志里的真实 `!` 错误 |

**关于"没有引擎"的处理**：如果没有 TeX 引擎，作品**不声称编译成功**，
而是在 `status_reason` 里明说：

> static gates passed; no TeX engine was available, so compilation was not
> performed and is not claimed.

同时 `reproducibility` 记录引擎、探测过的引擎列表、编译轮数、确切命令、所用 `.bib`，
让别人能复现同一份产物。

## 好效果（实测，可复现）

```
clean : passed=True  blockers=0 majors=0  (3 minor unused_label)
faulty: passed=False blockers=5 majors=2
        brace_unbalanced         \usepackage{booktabs 缺右括号
        environment_unbalanced   \begin{table} 未闭合
        environment_unbalanced   \begin{document} 未闭合
        undefined_reference      \ref{eq:ghost}
        undefined_citation       \cite{ghost2021}
        duplicate_label          \label{eq:router} 出现两次
        tabular_column_mismatch  4 个单元格对 3 列声明
```

干净样例的 `main.tex` 是**真实可编译的完整文档**（article + booktabs + amsmath +
hyperref + 公式 + 三线表 + 参考文献），不是片段。

**不声称的**：在没有引擎的运行环境里不声称编译成功；也不给版式质量打分。

## 交付

```
SKILL.md                 运行手册
scripts/tex.py           lint / compile / emit
reference/gates.md       每道闸门的规则与盲区
examples/                干净 tex+bib + 故障 tex + 真实校验报告
```
