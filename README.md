# DataScienceSkills

数据分析和产品文档 skill：提供分析框架、统计方法和文档结构。

**不带任何数仓连接、飞书账号或密钥。** 取数和写飞书都用你自己的工具和权限。仓库里的案例和数字全部虚构，只用来示范写法。

## 有哪些 skill

| 插件 | skill | 什么时候用 |
|---|---|---|
| `ab` AB 实验 | `ray-ab-experiment-report` | 回收随机分组的实验：从论证图到回收报告 |
| `ab` AB 实验 | `maxcompute-ab-analysis` | 只做 SRM 和 CUPED 检验：输入明细 CSV，输出 Markdown。通常由上一个 skill 调用 |
| `analysis` 业务分析 | `ray-data-analysis-report` | 没有随机分组的分析：该不该做、指标为什么变、几个方案选哪个、前后对比 |
| `prd` 产品文档 | `ray-prd-writing` | 写、改、精简 PRD，打磨交互步骤表 |
| `decision` 拍板和总览 | `decision-cards` | 有事要人拿主意：做成选择题网页，材料齐全，点选后存回本机 |
| `decision` 拍板和总览 | `version-overview` | 每个版本一页的建设总览：框架、计划、进度、成绩、要人定的事和风险 |

## 安装

**Claude Code**，先添加一次仓库：

```bash
claude plugin marketplace add rayhezack/DataScienceSkills
```

再按需要安装，四个插件互相独立：

```bash
claude plugin install ab@ray-ds
```

```bash
claude plugin install analysis@ray-ds
```

```bash
claude plugin install prd@ray-ds
```

```bash
claude plugin install decision@ray-ds
```

**Codex 等其他工具**，`-s` 后面写要装的 skill：

```bash
npx skills add rayhezack/DataScienceSkills -g -s ray-ab-experiment-report -s maxcompute-ab-analysis -s ray-data-analysis-report -s ray-prd-writing -s decision-cards -s version-overview
```

装完重新打开工具，新开一个对话。

## 使用

Claude Code 输入 `/插件名:skill 名`，例如 `/prd:ray-prd-writing`；Codex 输入 `$skill 名`。后面写需求。

想让 AI 直接读写飞书，需先装好并登录自己的飞书工具，例如 `npx @larksuite/cli@latest install`。没有也能用，文档会存成本地文件。

### AB 实验回收

> 回收「XX 实验」，设计文档见附件，数据在 detail.csv，截至 2026-12-20。先给我论证图，确认后再写正文。

| 你手上有什么 | AI 会怎么做 |
|---|---|
| 已有检验结果 | 直接画论证图、写报告 |
| 用户级明细 CSV | 先做 SRM 和 CUPED 检验，再写报告 |
| 还没取数 | 写好 SQL 给你看，用你自己的查询工具执行；没有工具就由你跑完给回 CSV |

明细 CSV 每个用户一行：`group_name`、`user_id`、`entry_date`、各指标，以及进组前的同名历史指标 `pre_指标`（用于 CUPED，没有就改用经典检验）。

### 业务分析报告

> 次月复购率从 41% 降到 36%，数据在 repurchase.csv，帮我写诊断报告。先看思路。

### PRD

> 按这份分析写一份「退出结算送券」的 PRD，线上截图见附件。

新 PRD 会先给你五句话和一张用户类型表，你改定后再写正文。改已有 PRD 时直接原地改。

### 拍板卡

> 有人只问“准时率”，库里有按订单、按骑手两种，默认给哪个？做成拍板卡给我选。

AI 会先查以前定没定过，再出卡，在本机打开网页给你选。一张卡只问一件事：先给建议和概况（影响多大、把握多大、选错能不能改、什么时候要定），往下是依据、选项对比、反面理由和定了以后怎么办。小事用简版。

想先看样子，在 `.agents/skills/decision-cards` 目录里依次运行，再打开 http://localhost:8793/pai/ ：

```bash
python3 scripts/cards.py build examples/卡片_demo.yaml
```

```bash
python3 scripts/cards.py serve examples
```

需要 Python 3.9 以上，缺库时 `pip install -r requirements.txt`。页面只在本机能打开。

### 建设总览

> 开新版本 V1.2，先建总览页。

一个版本一页，板块固定：要你定的事、建设框架、计划、做到哪一步、成绩、改了什么、各处版本、风险。成绩、进度和选卡情况直接读记录，其余由 AI 填写并跟着进展更新；没有评测的项目也能用。拍板卡会出现在页面最上面，点开就能选。

想先看样子，在 `.agents/skills/version-overview` 目录里运行，再打开 `examples/V1.1.html`：

```bash
python3 scripts/overview.py build examples
```

## 更新

Claude Code 先更新仓库，再更新装过的插件：

```bash
claude plugin marketplace update ray-ds
```

```bash
claude plugin update ab@ray-ds
```

`analysis`、`prd`、`decision` 同理。Codex 等：重跑一次安装命令。

## 常见问题

| 现象 | 怎么办 |
|---|---|
| 提示缺 pandas 等库 | 让 AI 按 `maxcompute-ab-analysis/scripts/requirements.txt` 安装 |

## 维护

推到 `main` 后同事更新即生效。仓库是公开的，不要写入真实实验数据、个人路径、账号、数仓连接或飞书链接。

- `.agents/skills/`：所有 skill 平铺在这里，目录名等于 skill 名。
- `.claude-plugin/marketplace.json`：Claude Code 的安装清单，一个用途一个插件，每个 skill 只列一次。
- `tools/skills.py`：检查和同步，每次推送由 CI 自动检查。

**新增 skill：** 放进 `.agents/skills/`，补 `agents/openai.yaml`，写进安装清单和上面的表，然后检查：

```bash
python3 tools/skills.py check
```

检查能发现文档 token、个人路径、密钥这类有固定格式的内部信息，**认不出真实业务数字**，样例要自己换成虚构的。

**从本地版同步**（`ray-prd-writing`、`ray-data-analysis-report`、`decision-cards`、`version-overview`）：

```bash
python3 tools/skills.py sync ray-prd-writing ~/.claude/skills/ray-prd-writing
```

两边相同的文件直接复制；样例和措辞不同的文件只列出来，由人对照合并，避免把内部内容带进来。
