# 谐振腔分析 · v0.3 需求与验收

**研究人员在同一轮原始数据上选择结果来源。** 可以先用外部拟合参数分析，之后切换内部重算，也可以从一开始就独立使用内部拟合。两者共用曲线与分析入口。

```mermaid
flowchart TB
  A["Chip · 测试轮次 · 原始扫频"] --> B["原始曲线与功率点"]
  B --> C{"本次解析选择"}
  E["同轮外部拟合表"] --> F["外部模式 · 载入参数"]
  C --> F
  C --> G["内部模式 · 逐点拟合与 TLS 求解"]
  F --> H["统一模型 · 曲线与指标"]
  G --> H
  H --> I["全腔总览 · 人工勾选统计 · 单腔详情"]
  H --> J["正式选用 · 联合分析"]
```

- [需求及验收](spec.md) · [技术方案](plan.md) · [开发任务](tasks.md)
- [原始扫频](contracts/raw.md) · [外部参数](contracts/qn-fit-csv.md) · [模型与绘图](contracts/model.md)
- [数据关系](data-model.md) · [交接契约](contracts/import.md) · [合成验证集](https://github.com/eason97777/SQCCLIMS/tree/42fdfad79e21fe75fb006f94bc4893d9114cbfa3/specs/015-resonator-fit-import/fixtures)

对应[产品总纲](../../FRS.md) FR-10.5、FR-10.6 与场景 J、K。见[全腔总览验收](../../docs/RESONATOR.md#全腔总览验收)。总览的临时勾选不改变正式报告选用。合成验证集链接指向独立需求分支的固定版本。本次仅纳入文档。
