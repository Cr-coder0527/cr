# SUBMISSION — 写作09 · 方法与实验章节写作

**作品：** `methods-from-config` —— 方法章节里的每个数字都必须能在实验记录里找到。
**形态：** 纯文本，无二进制、无凭据、无预制答案。

## 好任务

论文里最贵的一句话，是一个写错超参的句子。

"我们训练了 300 个 epoch，学习率 1e-4" 读起来完全可复现，而真实运行是 200 epoch、3e-4。
没有任何读者能发现，任何复现尝试都会失败。

方法章节的四个真实痛点：
- 参数是模型凭"常见设置"补的，不在任何 config 里；
- 步骤把多步操作压成一句，输入输出不清楚，读者无法照做；
- 复现所需的环境、命令、版本没写全；
- 材料的缺口被抹平，而不是标出来交作者确认。

## 好作品

一条不容协商的规则：

> 步骤与参数表里的**每个数值**，都必须是所提供材料（config / log / notes）中的**数值 token**。

材料在 `prepare` 阶段一次性拼接，之后所有数值都对它校验。模型认为有、文件里没有的值，
**保持缺失并被报出来**，绝不补上。

关键工程细节：数值匹配必须按 **token** 而不能按子串。按子串会放过 `4`
（因为 `3e-4` 里含 `4`）和 `1`（`1e-4` 里含 `1`）——那就完全失去意义了。
这条区分在开发中真实抓到了一次伪造：`grad_accum: 4` 通过了子串检查、没通过 token 检查。

另外两道必须项：每个步骤声明 input / operation / output；
`reproducibility`（环境 / 命令 / 版本）与 `unknowns`（缺口清单）不得为空。

## 好效果（实测，可复现）

```
clean : passed=True  steps=4 params=7 blockers=0 majors=0
faulty: passed=False steps=4 params=9 blockers=6 majors=3
        value_not_in_source    步骤写 lr 1e-3 / 300 epoch，config 是 3e-4 / 200
        value_not_in_source    learning_rate 1e-3
        value_not_in_source    grad_accum 4（config 无此键）
        value_not_in_source    dropout 0.1（无此键）
        step_missing_field     某步缺 `output`
        param_missing_source   dropout 没写来源文件
        reproducibility_incomplete  缺 `command`
        placeholder_left       "TODO: confirm warmup schedule"
        no_unknowns_reported   未列出任何缺口
```

干净集的参数表 7 条**全部**能在 `config.yaml` / `run_stdout.txt` 里逐条对上。

**不声称的**：不判定步骤本身是否正确，只保证"完整且可溯源"；
方法优劣由平台固定案例与人工评审判断。

## 交付

```
SKILL.md                 运行手册
scripts/methods.py       prepare / check / emit
scripts/core/common.py   数值 token 语法
reference/gates.md       每道闸门的规则与盲区
examples/bundle/         真实形态的 config.yaml + run_stdout.txt + notes.md
examples/                干净草稿 + 故障草稿 + 真实校验报告
```
