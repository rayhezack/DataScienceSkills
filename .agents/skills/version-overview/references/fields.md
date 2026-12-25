# 总览字段

`overview.py check` 会检查缺漏，这里只写含义和写法。文字里 `**加粗**` 有效。

| 字段 | 写什么 |
|---|---|
| `now` | 现在什么情况，一两句，结论在前 |
| `goal` | 整个项目的目标，一句话，以句号结尾 |
| `cards` | 正在等人选的拍板卡批次，没有就写 `""` |
| `need_note` | 别的要人定的事；没有就写清为什么现在不用定 |
| `checked` | 框架、各处版本、风险最近一次核对的日期 |
| `map` | 建设框架主线，从上到下是一个问题走过的路：`{name, st, now, boxes: [具体有什么]}` |
| `side` | 管全程的几块，如评测、经验沉淀：`{name, st, now}` |
| `plan` | `{st, t: 做什么, who: 谁, ok: 做到什么算完}`，按顺序，写到这个版本之后的一两步 |
| `steps` | 这一版的步骤条，每条有 `name`，再加一种：`round: 轮次`（盲测加 `blind: true`）、`cards: 批次`、`state` + `text` |
| `use` | `[场景, 以前, 这一版]` |
| `where` | `[哪里, 版本, 说明]`，正式版、开发版、各平台都写 |
| `risk` | `[风险, 说明, 怎么处理]` |
| `eval` | 可选，见下面 |

`st`：`map` 和 `side` 用 ok 建好、warn 在做、bad 没通过、todo 没开始；`plan` 用 done、now、todo，收尾时没做的用 next（下一版做）。

值里有逗号、冒号、`#` 或开头是 `**` 时，整句加引号，否则 YAML 会切断它；检查会指出被切断的地方。

`项目.yaml` 写总览从哪里读东西，路径都相对它所在的目录：`title`、`cards_dir`、`records_dir`、`docs_dir`、`root`，和框架图上面那句 `map_note`。

## eval

没有评测就整块不写，页面会写“这一版没有评测”。

```yaml
eval:
  runs: 评测/记录              # 从 项目.yaml 的 root 算起
  doc: 题集                    # 从 docs_dir 算起，放学习题、复核.yaml、迭代记录.md
  learn_set: 学习题.yaml
  learn: [{name: V1.1, round: v1.1}]          # 跑过的每一遍
  compare: [v1.1]                              # 几版对比表里放哪几遍，要在 learn 里
  blind_dir: 盲测                              # 从 docs_dir 算起，里面有 题集.yaml
  blind: [{name: 第一次盲测, round: blind-1}]   # 还没测写 []
  # 下面都可选
  para: {set: 换说法.yaml, round: para-1}      # 学习题换个问法再测，题集放在 doc 里
  judges: 3                                    # 每题判几次，默认 3
  line: 0.9                                    # 发布线，默认 0.9
  learn_note: 第 2 遍没跑完，不算。
```

题集是 `cases: [{id: 类别-序号, question: 题目}]`，页面按类别分组。

**一遍评测的记录**，两种写法都认：

- 一个文件 `runs/<轮次>.yaml`：`ref: 提交号`，`results: {题号: {votes: [true, false, true], why, sec, cmds}}`。手工记或从别的系统导出时用。
- 一个目录 `runs/<轮次>/`，边跑边写：`meta.json`（`ref`）、`runs/<题号>__r0.json`（`elapsed_sec`、`tool_calls`）、`grades/<题号>__r0.json` 是第 1 票，`grades3/<题号>__j1.json`、`__j2.json` 是第 2、3 票（`pass`、`reason`）。

多数票算过。每题判满 2 票（`judges: 1` 时 1 票）才显示成绩，平票算没过。

`复核.yaml` 记人工复核，没列的按多数票：

```yaml
v1.1:
  改判通过: {题号: 理由}
  没过: {题号: 一句错因}
```

盲测轮次只写 `改判通过` 的题号和笼统理由，不写题目内容和错因。
