# 飞书读写

所有命令都加 `--as user`。返回的 JSON 体积很大，先存成 scratchpad 里的文件，再用 python 取 `data.document.content`。

## 读

```bash
lark-cli docs +fetch --as user --doc <URL或token> --detail with-ids > doc.json
```

- 写入前先用 python 把 XML 转成可读文本，列出每个 h1/h2 的 id 和位置，按 id 精确定位要改的块。
- 第一次写之前，读一遍 `lark-cli skills read lark-doc references/lark-doc-xml.md`，确认 XML 语法。

## 写

`docs +update --command <cmd>`，content 用 `@file`。文件路径相对当前目录，所以要先 `cd` 到文件所在的目录再执行。

| 命令 | 用途 |
|---|---|
| `block_insert_after --block-id X --content @f.xml` | 在块 X 后面插入。大段重写优先用它：先插新内容，验证无误后再删旧内容 |
| `block_replace --block-id X` 或 `--start-block-id A --end-block-id B` | 替换单个块或一段连续区间 |
| `block_delete --block-id X` 或区间 | 删除 |
| `str_replace --pattern "旧" --content "新"` | 全文纯文本替换，适合改一处措辞 |

注意：

- **被替换的块会换成新 id。** 继续改之前要重新 fetch，不能沿用旧 id。
- **复制已有图片不用重新上传。** 写 `<img src="<图片token>" name="x.png" caption="…" align="center" width="W" height="H"/>` 即可。改图注也是用同样的方式替换。
- **列表项**写成 `<ol><li>…</li></ol>`，嵌套时把列表放在 `<li>` 末尾；嵌套列表后面的文字会丢，要另起一个 `<li>`。列表本身没有 id，替换整个列表要用首尾两个 `<li>` 的 id 作区间。
- **嵌入表格可能静默失败**（"Sheet content copy failed"）。写入后要逐个 fetch，检查每个嵌入表格的内容。
- 遇到网络 EOF 之类的报错时，不要直接重发，先 fetch 一次，看改动是否已经生效。

## 回读核对

改完后重新 fetch 全文，用脚本统计以下几项，和改动前对比：

- `<img` 的数量
- `<sheet` 的数量
- `<whiteboard` 的数量和 type（应为原生画板，不是 mermaid）
- h1/h2 大纲是否符合 doc-skeleton.xml
- 残留的 `{{`、「场景 X」这类旧编号，以及「见 …」引用的目标是否都存在
