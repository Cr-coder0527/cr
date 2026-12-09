# Bohrium Playground 北信科分站赛 · 第一期 — 十道赛题作品索引

十个独立 Skill，共享一套解析核心，每个都围绕同一条原则：

> **结论必须能被指认或复算** —— 每一处断言要么锚定到原文位置，要么由确定性闸门校验，
> 读不出来的部分如实标注而不是猜。

| 赛道 | 赛题 | 目录 | Skill | Attempt |
| --- | --- | --- | --- | --- |
| 文献阅读 | 阅读01 文献文档解析 | [`reading-01/`](reading-01/SKILL.md) | `paper-structure-parser` | 152228 |
| 文献阅读 | 阅读03 文献翻译 | [`SKILL.md`](SKILL.md) | `bilingual-paper-translator` | 152211 |
| 文献阅读 | 阅读10 结构化笔记 | [`reading-10/`](reading-10/SKILL.md) | `anchored-reading-notes` | 152235 |
| 文献阅读 | 阅读14 Nanopublication | [`reading-14/`](reading-14/SKILL.md) | `nano-assertion-builder` | 152230 |
| 文献阅读 | 阅读15 知识图谱 | [`reading-15/`](reading-15/SKILL.md) | `evidence-bound-knowledge-graph` | 152236 |
| 学术写作 | 写作02 学术语言润色 | [`writing-02/`](writing-02/SKILL.md) | `academic-edit-patch` | 152239 |
| 学术写作 | 写作04 参考文献管理 | [`writing-04/`](writing-04/SKILL.md) | `citation-reconciler` | 152242 |
| 学术写作 | 写作08 引言与相关工作 | [`writing-08/`](writing-08/SKILL.md) | `grounded-intro-related-work` | 152250 |
| 学术写作 | 写作09 方法与实验 | [`writing-09/`](writing-09/SKILL.md) | `methods-from-config` | 152247 |
| 学术写作 | 写作13 LaTeX 写作与编译 | [`writing-13/`](writing-13/SKILL.md) | `latex-build-checker` | 152244 |

## 共享核心

`reading-*` 与部分 `writing-*` 复用同一套确定性解析层（各自目录内 `scripts/core/`）：

| 模块 | 作用 |
| --- | --- |
| `extract.py` | 按字形间隙重建词语，多后端回退（pdfplumber → PyMuPDF → pypdf → pdftotext） |
| `segment.py` | 栏缝测量、双栏阅读顺序修复、表行归组、段落重建、角色判定 |
| `anchor.py` | 证据字面校验：引文必须是所引段落的归一化子串 |
| `emit.py` | 契约自适应输出：未知字段写 null 并注明，绝不编造 |

## 每个作品的共同结构

```
SKILL.md           运行手册（何时用、怎么跑、闸门、失败处理、限制）
SUBMISSION.md      好任务 / 好作品 / 好效果
GITHUB_URL.txt     公开链接
scripts/           确定性实现
reference/gates.md 每道闸门的精确规则与盲区
examples/          干净样例 + 故障样例 + 真实校验报告
```

## 每个作品都做了同一件事

- **有干净样例通过**（0 issue），证明管线能跑通；
- **有故障样例触发**，且每道闸门命中它负责的那类错误——
  一份从不报警的质量报告证明不了任何事情；
- **不声称没有测量过的东西**：没有模型质量分、没有 benchmark 分数、没有编译成功声明
  （在没有 TeX 引擎时明确写 "compilation was not performed and is not claimed"）。

## 提交格式注意

平台对提交包的文件类型有白名单。实测 **`.jsonl` 与 `.log` 会被拒绝**
（预检报 `不支持的文件类型`，不扣提交次数），修复方式：
- `.jsonl` → `.json`（JSON 数组或 `{"assertions": [...]}` 包装）
- `.log` → `.txt`

所有作品现已统一为 `.md / .txt / .py / .json / .csv / .yaml / .tex / .bib`。
如果重交后仍被拒，先检查是否又引入了白名单外的扩展名。

另注：不要把「仓库根目录」直接当作单个题目的 `--outputs`——本仓库根目录同时是
阅读03 的作品目录，包含其余九个目录，直接提交会超过 50 文件 / 2 MB 上限。
