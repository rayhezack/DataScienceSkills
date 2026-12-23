# 生成与飞书操作

以下命令以技能目录为当前目录，项目文件使用绝对路径。脚本只读本地数据并输出文件，不联网、不写飞书。输出写入工作目录。检验脚本缺 pandas 等库时，按它的 `scripts/requirements.txt` 安装。

```sh
# 在 maxcompute-ab-analysis 目录运行：从明细 CSV 得到 SRM、cup.csv 和 trend.json
python3 scripts/run_ab_analysis.py --input-csv 明细.csv --groups V0,V1 --control V0 --treatments V1 --metric-config metrics.json --output-dir 工作目录 --cup-csv cup.csv --trend-metrics is_pay --trend-json trend.json

# 以下在本技能目录运行
python3 scripts/report.py check spec.json
python3 scripts/report.py sheet spec.json --cup cup.csv --name 真实子表名 --output sheet.json
python3 scripts/report.py cite spec.json --cup cup.csv --body body.xml --output body_filled.xml
python3 scripts/lint_text.py body.xml
python3 scripts/report.py trend trend.json --output trend.html
python3 scripts/verify.py html trend.html
python3 scripts/trend_read.py trend.json --target D1留存率=0.5
python3 scripts/verify.py outer body.xml
python3 scripts/verify.py tables body.xml
python3 scripts/verify.py marks body.xml cup.csv
python3 scripts/chart_claims.py actual.json chart_rules.json
python3 -m unittest discover -s tests -v
```

正文由你直接写成飞书 XML：复制[骨架](../assets/report.xml)，逐处替换其中的提示文字，保留标题、引用框、列表和表格的结构；论点不够或多出时增减列表项，不改块的类型和顺序。脚本只负责制表、画图、填数和校验。`verify.py outer` 检查背景、预期、实验配置的结构，可传本地 XML 或飞书导出的 JSON；`verify.py marks` 对照 cup.csv 检查正文底色，漏标、错标、标反都会报错，并列出 cup.csv 里没有的数字供人工核对。`verify.py tables` 检查每条编号论点下面是否有自己的表。这些检查在本地稿和写入后的回读稿上各跑一次。

## 输入

- **spec.json**（样例 tests/example.json）定义方案、窗口、人群、指标和分母。days 指需完整经过的日数，last_entry 为最后一批合格进组日。首订实验填 first_subscription：overall 和 unpaid 填两个指标键，eligibility 填 before_entry，history_start 填可追溯历史首日。检查脚本只验证声明和日期，实际 SQL 仍须核对。
- **cup.csv** 由上面的 `--cup-csv` 生成，保留数值精度，“指标”列是 metrics.json 里的 name。已有 ab_recovery.py 结果时用 `from_recovery.py 结果_results.csv --cup cup.csv` 转换，画趋势另加 `--tool` 等参数，见 `--help`。经典检验的行，协变量写“经典检验”，spec 里该指标的 covariate 也写“经典检验”。行键为实验组与指标，必须和 spec 一致；不同人群用不同指标键。type 可选 rate、usd、orders、mean、count。人群描述、路径和 SRM 不走检验表。
- **填数：** 正文里写 {{实验组|指标键|rel}}，支持 rel、abs、test、control、sig。cite 填入数字，并给 rel 和 abs 着底色：显著的绿或红，不显著的灰。检验结果一律用占位符填，手写会漏标底色。cup.csv 里没有的检验值（如分时段结果）手工包 `<span background-color="rgba(183,237,177,0.8)">`（显著为正）、`"rgb(251,191,188)"`（显著为负）或 `"rgba(222,224,227,0.8)"`（不显著）。两组的原始值不标，显著时在后面补一个带底色的差值。
- **trend.json**（样例 tests/trend.json）日期为 ISO 连续日，series 按比较对象给每日 [累计差, 95%下界, 95%上界]，取逐日累计的 CUPED 估计，由 `--trend-json` 生成。比例差及上下界同时乘 100 转 pp。最后一日须与表内结果一致。改用经典估计时加 "estimator": "经典"。
- **chart_rules.json** 按正文及附录顺序，每个元素为 [最近章节标题, 紧邻论点或图注中的原文短语, 按顺序列出的子图指标名数组]。从论证图写出，不从成图反推。每版导出用独立目录，避免同名 HTML 覆盖。
- **UI 图**先看原图再写图注，参考 assets/ui.xml。没有同场景图时写明缺口。

## 表和底色

- 单表能读清的结果、分层、漏斗和路径用可编辑原生 Sheet，列名写明业务对象和分母。仅当额外维度使单表难读时用交互 HTML 表。逐日误差线图用 HTML 块。
- 分层结果用“分层列 + 八列”的九列表，分层列与分析视角列分别合并。sheet 命令只生成八列，九列表在其基础上加列；verify.py sheet 只校验八列表，九列表自行逐格回读。
- 内嵌检验表只给显著的差异数值着底色：正差绿、负差红；不显著的、标“线索”的、描述值、原始值和 P 值都不着色。正文不同，不显著的和标“线索”的变化值要标灰。

## 飞书

1. 用使用者自己登录的飞书账号和工具（如 lark-cli 的 lark-doc、lark-sheets），不预设任何账号、文档或表格。没有可用的飞书工具时，交付本地正文、表格和趋势图，由用户自行贴入。对目标与参考执行 docs +fetch --detail full，解析 token 和 sheet-id。读参考的 +sheet-info 与 +cells-get --include value,style,truncation。检查权限、版本和负责人，保留原稿快照。
2. 按用户授权范围用 docs +update 的 block_replace 或 block_insert_after，携带 revision-id。已有正文局部修改仅替换对应块，不删除无关内容。新建内嵌表使用 sheet type="blank"。用更新响应和回读确定新 token、工作表 ID、实际名称。外部写入中断先读版本和已写内容，不盲目重复追加。
3. sheet 输出 values 按真实范围写入，样式提取为 {"styles":[...]} 交 sheets +styles-put。先写值后合并。新表仅裁掉已核空的尾行列，重复更新先检查旧合并区域和已有非空数据。八列模板用于检验表，原始统计沿用参考的表头和对齐，描述表 P 值和显著性留空。P 值按四位显示，接近 0.05 且会舍入到 0.0500 时显示不等号。参考模板未指定平台时默认保留本轮要求。
   - 已验证的做法：`<sheet type="blank"/>` 新建的子表名即其 sheet-id，初始 5×5。可在一次 `sheets +table-put` 中按 name=sheet-id 写入全部子表的值，并用 `--styles` 带上表头、数字格式、显著着色、合并、行高和列宽，写入时自动扩容。
   - 编号列表被表、图或截图隔开后，续接的列表项要写明起始编号（如 `<li seq="2">`），否则会从 1 重新编号。写完回读编号，并核对“见某章第 N 条”的引用。
   - 列表项内嵌子列表（a/b/c）后不能再接正文，飞书会丢弃子列表之后的文字；收尾说明写成独立子项。写入后用正文逐字比对确认。
   - 局部替换列表项和子表时，先回读并核对旧块仍含预期文字，再带 revision-id 替换，防止覆盖用户的并行修改；被替换块的 ID 会变化，下一步重新取 ID。子表列数或合并结构改变时，用 `<sheet type="blank"/>` 替换旧表块生成新子表再写入，不在旧表上覆盖。
   - 需保留原文中的图片或其他资源块时，用两次同父连续区间的 block_replace 夹住它，不整段替换。列表在顶层没有块 ID，区间端点选有 ID 的块。未被替换的块 ID 不变，可连续执行；被替换区间内的块要重新回读取 ID。
4. 写完回读。verify.py structure ref.json actual.json 比较标题层级、一级标题顺序和表格数，输出需人工核对的业务标题。数量有差异时区分需求变化与漏项，不凑数。verify.py sheet cells.json info.json sheet.json 校验单表，前两份用 +cells-get 和 +sheet-info --include merges,row_heights,col_widths,frozen 的实际输出，第三份用生成的表。verify.py charts actual.json 校验飞书导出的趋势块。若包含无关 HTML，只取本次趋势引用。逐图抽验真实渲染，核对截图与论点相邻。回读稿与本地稿对照，检查旧日期、版本、图文和数字。回读时整数按千分位格式显示为字符串，按格式化值比对；HTML 块从 fetch 结果的 reference_map 取出，与本地文件逐字节比对；着色数字按出现顺序与本地 XML 比对文字和底色。

## 更新同一实验

保留逐期汇总和 SQL 版本，固定指标键；比较本期与上期同窗同口径的样本、差异、CI 和显著性。口径切换先重算同窗再归因。用户明确要求定时监控时另行配置周期、分区检查、异常通知和停止条件，默认只执行本次调用。

## 回归检查

改动脚本后执行上方 unittest。
