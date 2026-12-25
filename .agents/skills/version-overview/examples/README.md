# 填好的范例

业务、数字、人名全部虚构：一个外卖平台的“查数机器人”，V1.0 已上线，V1.1 正在做。

```bash
python3 scripts/overview.py build examples
```

打开 `examples/V1.1.html`。装了 decision-cards skill 时可以起服务，拍板卡能直接点开选：

```bash
python3 scripts/overview.py serve examples
```

| 看什么 | 在哪 |
|---|---|
| 页面内容 | `版本/V1.1.yaml` |
| 从哪里读记录 | `项目.yaml` |
| 每版改了什么 | `版本记录/V1.1.md` |
| 一遍评测怎么记 | `评测/记录/v1.1.yaml` |
| 人工复核怎么记 | `评测/题集/复核.yaml` |
| 要人定的事 | `拍板卡/卡片_open.yaml` |
