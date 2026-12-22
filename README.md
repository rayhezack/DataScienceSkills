# DataScienceSkills

AB 实验回收 skill：提供分析框架、统计方法和报告结构。先把结果整理成论证图给你确认，再写回收报告。

**它不带任何数仓连接、飞书账号或密钥。** 取数和写飞书都用你自己的工具和权限。

仓库里的案例和数字全部虚构，只用来示范写法。

## 安装

**Claude Code**，在终端依次运行：

```bash
claude plugin marketplace add rayhezack/DataScienceSkills
```

```bash
claude plugin install ab@pollo-ds
```

**Codex 等其他工具**：

```bash
npx skills add rayhezack/DataScienceSkills -g -s ray-ab-experiment-report -s maxcompute-ab-analysis
```

装完重新打开工具，新开一个对话。

## 使用

Claude Code 输入 `/ab:ray-ab-experiment-report`，Codex 输入 `$ray-ab-experiment-report`，后面写需求：

> 回收「XX 实验」，设计文档见附件，数据在 detail.csv，截至 2026-12-20。先给我论证图，确认后再写正文。

| 你手上有什么 | AI 会怎么做 |
|---|---|
| 已有检验结果 | 直接画论证图、写报告 |
| 用户级明细 CSV | 先做 SRM 和 CUPED 检验，再写报告 |
| 还没取数 | 写好 SQL 给你看，用你自己的查询工具执行；没有工具就由你跑完给回 CSV |

明细 CSV 每个用户一行：`group_name`、`user_id`、`entry_date`、各指标，以及进组前的同名历史指标 `pre_指标`（用于 CUPED，没有就改用经典检验）。

想让 AI 直接读写飞书，需先装好并登录自己的飞书工具，例如 `npx @larksuite/cli@latest install`。没有也能用，报告会存成本地文件。

- `ray-ab-experiment-report`：完整回收，从论证图到报告。
- `maxcompute-ab-analysis`：只做检验，输入明细 CSV，输出 Markdown。通常由上一个 skill 调用。

## 更新

Claude Code 依次运行：

```bash
claude plugin marketplace update pollo-ds
```

```bash
claude plugin update ab@pollo-ds
```

Codex 等：重跑一次安装命令。

## 常见问题

| 现象 | 怎么办 |
|---|---|
| 提示缺 pandas 等库 | 让 AI 按 `maxcompute-ab-analysis/scripts/requirements.txt` 安装 |

## 维护

skill 都在 `.agents/skills/`，`.claude-plugin/marketplace.json` 是 Claude Code 的安装清单，推到 `main` 后同事更新即生效。仓库是公开的，不要写入真实实验数据、个人路径、账号、数仓连接或飞书链接。
