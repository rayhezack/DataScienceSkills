# 卡片字段

`cards.py check` 会逐条检查，这里只写含义和写法。**大括号里的话带逗号或冒号时加引号**：`{say: "15,000 单"}`。

整份文件的字段：`title`、`batch`（只用英文字母、数字、下划线，和文件名 `卡片_<批次>.yaml` 一致）、`when`（数是哪天跑的、哪天的数据，`group` 必填）、`cards`。`options`、`impact`、`wait`、`before` 可以写在最外层，给所有卡共用。

## 每张卡都有

| 字段 | 写什么 |
|---|---|
| `id` | 英文短名，变更记录里引用 |
| `q` | 一个问题，带问号 |
| `wrong` | 现在怎么了，两句以内，用真实数字 |
| `impact` | 改了会影响什么：哪些指标、题、历史数字变，哪些不变 |
| `options` | 2 到 4 个 `{t: 选项, then: 选了以后会怎样}`，其中一个加 `best: true` |
| `wait` | 先不选会怎样 |
| `pic` | 可选，见下面 |
| `proof` | 可选，样本数、发生过几次、谁定过、外部依据 |

## full：有题目和模型回答

| 字段 | 写什么 |
|---|---|
| `model` | `{round, id, who}`，从评测记录取；没有记录时写 `{who, answer, sql}`，并在卡上写 `question` |
| `ref` | `{card: 题号}`，从题卡取；题卡在别的文件里时加 `file`；没有题卡时写 `{text, sql, source}`，`sql` 可以是 `.sql` 文件路径 |
| `compare` | `{heads, rows}`，逐项对，最后一列只写 对、错、漏了、对不上。问的就是“默认给哪个”时，还没有正确答案：表头写“照建议该怎样”，用“对不上”，不判模型错 |
| `diff` | 差在哪，一句话 |
| `sqldiff` | 两边 SQL 差在哪；没差也写出来，说明问题在哪一步 |
| `advise` | 建议和理由 |
| `change` | `[{where: 文件和条目, before: 现在的原文, after: 改成的原文}]` |

## group：一组相近的指标

`members` 每个写 `{id, big, basis, mix}`：`big` 是同一天的实跑数，`basis` 是按什么算，`mix` 是容易和谁认错。别的说明用 `after`（可加 `before`）代替 `basis`、`mix`。文字里的指标编号会自动显示成名字。`ask` 写 `[[同事这样问, 应该用哪个编号]]`，拿真实问法试。名字、定义、算法由脚本从指标卡带出。

## plain：没有题目和 SQL

写 `facts`（`{heads, rows}`，带来源列）、`advise`、`change`；看的人会纳闷为什么没有题目和 SQL 时，加一句 `why_plain`。能找到题目就用 `full`。

## 详版多写的字段

三种卡都能用。写了 `glance`，除 `trend` 外都是必填。

| 字段 | 页面上叫 | 写什么 |
|---|---|---|
| `short` | 我的建议 | 一两句，先说选什么，再说为什么 |
| `glance` | 概况四格 | `scale` 影响多大、`sure` 把握多大、`undo` 选错能改吗、`due` 什么时候要定，各 `{big, say}` |
| `history` | 怎么走到这一步的 | `[[日期, 谁, 定了什么]]`，查提交记录和变更记录，写到今天为什么又要定 |
| `trend` | 走势 | `{title, unit, min, max, step, x, series: [{name, values}], note, source}`，最多三条线；`note` 写该看出什么，纵轴不从 0 开始也写在这里 |
| `against` | 反过来想 | 什么情况下建议是错的 |
| `known`、`unknown` | 已经查清的、还没弄清的 | 各一个列表；没弄清的写清是查不到还是没查 |
| `after` | 定了以后怎么办 | `[[什么时候, 谁, 做什么]]`，含怎么验证、怎么告诉用的人、怎么退回去。整张卡里“我”是出卡的 AI，“你”是拿主意的人，其他人写名字 |
| 选项里的 `answer`、`good`、`cost` | 几个选项放一起比 | 用同一个问题写每个选项下别人会看到什么、好处、代价 |

详版卡会自动多一个“我有问题，先不定”，选它必须写问题。

## 配图 pic

| kind | 适合 | 字段 |
|---|---|---|
| `dots` | 两个比例比大小 | `rows: [{name, hit: 每 100 个里几个, say}]`，两行 |
| `three` | 同一件事几个数 | `items: [{big, name, say}]` |
| `swap` | 拿错了东西 | `left`、`right` 各 `{tag, big, say}`，左错右对 |
| `steps` | 总变化拆成几步 | `from`、`to` 各 `{n, say}`，`items: [{name, v}]`，`unit` 默认“人” |

都可以加 `note`，写图里该看出什么。

## 项目.yaml

路径相对卡片目录。`records` 用 `{round}`、`{id}` 占位，文件要有 `question`、`answer_text`、`sql_calls[].{status, sql}`，取最后一条成功的。`ref_card` 是按 `### 题号` 分节的 Markdown，表里有“标准答案”一行。`ref_sql` 用 `{id}` 占位。`metrics` 是指标卡 YAML 的通配路径。`sealed` 是不许读的路径关键字。`agent` 是提交按钮上的名字，默认 Claude。
