# 流程图：飞书原生画板

流程图用飞书原生画板节点绘制（whiteboard DSL，dagre 布局），**不用 mermaid**。原生节点在飞书里可以直接拖动和改字，评审时 PM、设计、研发都能在图上改。

## 画什么

- 起点是各条入口路径（灰色），接着是改动起点的判断（橙色菱形），然后是本期的每一个步骤（蓝色），终态用绿色表示成功、红色表示失败、过期或失效。沿用线上逻辑的去向用白底灰字。
- 节点文字以步骤编号开头，例如「2 完整弹窗\n开始 30 分钟倒计时」，编号和步骤表一一对应。
- 连线上写用户的动作或条件，例如「No thanks」「首次返回」「30 分钟到」。判断节点出来的线必须写「是 / 否」或具体条件。
- 一张图控制在 15 个节点以内。细节放步骤表，图上只表达走向。
- 「✕」在本地预览图里会显示成方框，但写入飞书后显示正常（2026-12-03 实测），保持和正文一致即可。

## 步骤

以下命令在 scratchpad 里新建一个目录后执行。

**1. 写 spec.json**

格式见 `scripts/flow_board.cjs` 顶部的注释，节点类型为 entry / step / check / ok / stop / online。完整范例见 `references/flow-spec-example.json`：两条入口汇合到一个判断节点，然后分出接受和拒绝两支，接受一支里有重试回路。

**2. 生成 DSL 并在本地渲染预览**

```bash
node <本 skill 目录>/scripts/flow_board.cjs spec.json diagram.json
npx -y @larksuite/whiteboard-cli@^0.2.13 -i diagram.json -o diagram.png
```

用 Read 打开 diagram.png 检查：文字有没有被截断，连线有没有穿过节点，判断分支的标签全不全。有问题就改 spec 里的宽度或文字，最多改两轮。

**3. 转成画板原生节点**

```bash
npx -y @larksuite/whiteboard-cli@^0.2.13 -i diagram.json --to openapi --format json > openapi.json
```

**4. 在文档里放一块空白画板，拿到 token**

在要插入的位置，用 `docs +update --command block_insert_after`，content 写 `<whiteboard type="blank"></whiteboard>`。返回结果的 `data.document.new_blocks` 里，`block_type == "whiteboard"` 那一条的 `block_token` 就是画板 token。

**5. 写入**

新建的空白画板不需要加 `--overwrite`：

```bash
lark-cli whiteboard +update --as user --whiteboard-token <token> \
  --source @openapi.json --input_format raw --idempotent-token prd-flow-<时间戳>
```

**6. 回读验证**

```bash
lark-cli docs +media-download --as user --type whiteboard --token <token> --output ./board_check
```

用 Read 打开下载的缩略图，确认节点和连线都在。

## 修改已有画板

- 整张图重画：先和用户确认，再加 `--overwrite` 写入。这样会清空画板，用户手动调整过的位置会丢失。
- 只改个别文字：直接告诉用户在飞书里手动改，或者按 `lark-cli skills read lark-whiteboard references/lark-whiteboard-workflow.md` 里「编辑 Workflow」的路径②处理。
- 旧文档里如果是 mermaid 画板，可以按上面的步骤重画成原生画板，再替换掉旧的画板块。
