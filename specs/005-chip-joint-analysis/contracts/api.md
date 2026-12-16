# 005 接口契约草案

**分层校验。** 现有三类上传入口见[原件最小字段与表单对照](minimum-upload-fields.md)。下列 M2 结果导入、M3 证据确认和 M4 完整配对接口分别校验自己的输入。单纯归档不要求存在工步、GDS 坐标、Chip 或数值。工步和空间查询可独立使用；需要同时按二者过滤时只返回匹配交集。

相对路径均以 /api 开头。全局授权沿用 app/auth.py。关闭时保持无感，开启后 GET 需 viewer，POST / PUT 需 operator，DELETE 需 admin。现有端点保持响应兼容，新增 GET 200，新建 POST 201，预览和更新 200，幂等重放可返回 200。错误沿用 {"error":"原因"}，业务层抛 ValueError（400）、LookupError（404）、ConflictError（409）。鉴权失败 401 / 403，锁超时沿用 503。禁止由路由解释业务字段。

## M1 工步

| 路径 | 请求与响应增量 |
|---|---|
| GET /api/samples/{id}/mes-route | 只读返回已有路线与 steps，不写入事件或补偿完成。 |
| GET /api/process-records/sample-lookup、/api/process-records/sample-suggestions | 保留旧查询条件。lookup 额外返回 sample_step_id、layer_name、step_sequence_no 与当前工步对应记录。不得按同名阶段复用旧记录。 |
| POST /api/process-records、PUT /api/process-records | 在原请求上增加 sample_step_id。有路线时必填。首次提交写完成凭证并推进一步，返回记录及 sample_step_id。PUT 只允许编辑该步骤未提交的草稿。 |
| POST /api/mes-sample-routes/{id}/advance | 原 action=skip 增加 expected_sample_step_id；旧状态报 409，仍保留跳步事件和说明。 |

提交示例，ID 用创建结果替换。省略 record_no 时由服务端分配。同一已完成步骤完全相同的提交返回原结果，内容不同报 409。严禁把重放解析为下一步的提交。

```json
{"sample_id":1,"sample_step_id":6,"stage":"检测","layer_name":"CPW","status":"submitted","details":{"inspection_ref":"I-02"}}
```

## M2 身份和导入

**M2 身份边界。** 下方 JSON 是已确认映射的示例，晶圆、Die 和映射依据可在原片位置待核实时暂缺。已知实物身份、样品归属和设计的 Chip 可先登记并查询性能。实际位置未确认时不得出现在指定位置的结果中。

| 路径 | 输入 | 输出 |
|---|---|---|
| POST /api/chips | 下方身份示例。相同身份及全部归属相同为重放，冲突 409。 | Chip 对象，含 id 与确认信息 |
| GET /api/chips?sample_id=1 | 可按 chip_uid 精确查找。sample_id 或 chip_uid 至少一个。 | Chip 数组，含 wafer_uid、die_code、design |
| GET /api/chips/{id}/results | 可选 metric、channel、condition_key | 全部轮次，含无效原因、来源文件 ID、摘要和源行号 |
| POST /api/chip-test-imports/preview | performance_file_id、format、conditions，引用已有上传。 | sha256、rows_total、ready、duplicate、errors 数组（row、code、message），不写业务数据 |
| POST /api/chip-test-imports | 预览请求加 expected_sha256。摘要过期或业务键冲突 409，格式错误或无法确认受测 Chip 时 400，缺原片位置本身不报错。 | inserted、duplicate、run_count、result_ids，批次原子写入 |

```json
{"sample_id":1,"wafer_uid":"W1","die_code":"D01","chip_uid":"C1","design":"V1","mapping_ref":"demo-map-v1"}
```

```json
{"performance_file_id":17,"format":"chip_csv_v1","conditions":{"K1":{"profile":"demo-1"}}}
```

使用现有 POST /api/performance-datasets 上传，GET /api/performance-datasets/{id}/files 选原件。测试 CSV 按所属样品拆分提交。预览拒绝非法时间、空单位、无效数值、来源归属冲突、未知条件、同键不同值。每个错误带原文件行号。无效轮次 valid=0 允许留存，但须有 invalid_reason。条件键必须映射到已确认的唯一条件组合。测试文件下载若当前分支缺失，补 GET /api/performance-files/{id}/download，沿用鉴权文件响应与目录约束。

## M3 证据、计数与质量判定

- POST /api/chip-evidence 接收下方对象，返回 id、link_uid、revision、state、scope 和来源定位。服务端读取来源数值与字段，忽略客户端伪造的所属信息，不允许提交任意 SQL、文件路径或数值覆盖。工艺参数仅从预定义字段映射获取。数值表征单位若来源不含单位，须有已核实的单位依据，否则只允许作为非定量证据。
- GET /api/chips/{id}/evidence 返回 Fab、Inline、Offline 三组及候选状态。GET /api/chip-evidence?source_kind=parsed_record&source_id=7 用于从表征或工步反查关联 Chip。
- POST /api/chip-evidence/{link_uid}/revisions 接收 expected_revision、state、reason 和修订后的映射字段。旧版 409。换来源时传 replacement 对象，原关系撤销与新关系创建同成同败。返回旧、新关系 ID。
- GET /api/summary 保留 data_count 原语义，新增 measurement_counts 对象，字段 manual、parsed、total、unit_unknown，以及独立 chip_result_count。前端明确标注结果行数、Chip 数与入选数。
- GET /api/measurements?sample_id=1&source=parsed 可选来源和指标筛选，返回 counts 和 items。来源明确为 manual / parsed，以 (source,source_row_id) 定位。/api/test-data 仍用于手录维护。面板以服务端计数为准，不能用原列表的截断长度。
- POST /api/process 保留 stats / normalize / qc，接受 parameters.unit 和 metric_name。混合单位按组描述、分组归一化。QC 必须筛到单一已知单位、单一指标，不能从空单位推断单位。返回 source_count 与实际入选范围一致。旧混合请求提示明确筛选，不能悄悄丢行。

```json
{"chip_id":1,"kind":"inline","sample_step_id":3,"scope":"chip","source":{"kind":"parsed_record","id":7,"field_key":"numeric_value"},"metric":"inline_demo","unit":"nm","unit_ref":"demo-schema-v1","observed_at":"2026-01-02T08:00:00Z","mapping_ref":"demo-map-v1","source_location":"W1/D01/C1"}
```

来源类型限定 process_record、parsed_record、test_data、characterization_file。Fab 例为 kind=fab，scope=wafer，source 指向实际完成记录，field_key=recipe_group。文件类证据返回可预览 ID，不能凭文件名构造测量值。确认者从已认证身份或明确填写的操作人取得，禁止记录原始令牌。关闭鉴权时要求提交 operator 或沿用可核实的业务操作人。

## M4 联合分析接口示例

> **示例，非交付要求。** 按 Fab 参数分两组、选择最近有效复测、要求四类数据完整配对、计算均值和差值、绘制两张散点图，仅用于说明一种可能的分析方法。指标、分组、统计方法、复测规则和图表均待专题评审，不作为默认配置或上线验收门槛。 本节请求和返回值仅作示意，具体字段和算法不作为固定接口合同。

POST /api/joint-analyses 持久化快照。示例 ID 需按测试库替换。层和顺序用于跨样品匹配相同模板位置，每颗 Chip 仍须核实具体工步 ID。时间范围左闭右开。

```json
{
  "sample_ids":[1,2],"design":"V1","operator":"demo",
  "outcome":{"metric":"score_demo","unit":"a.u.","channel":"Q0","condition_key":"K1"},
  "window":{"from":"2026-01-01T00:00:00Z","until":"2026-02-01T00:00:00Z"},
  "repeat_policy":"latest_valid","selected_run_ids":{},
  "fab":{"project":"JJtest","version":"v1.0","layer":"CPW","step_sequence_no":2,"field_key":"recipe_group","groups":["A","B"]},
  "inline":{"metric":"inline_demo","unit":"nm","scopes":["chip"]},
  "offline":{"metric":"offline_demo","unit":"nm","scopes":["chip"]}
}
```

首版两类表征均绑定所选工步。默认仅 chip，显式允许其他范围时返回每条的 scope。selected_run_ids 为 Chip 主键到轮次主键的映射，只能指定同一范围内的有效候选。参数缺失或重复组名报 400；请求含未知样品报 404；显式选择已过期报 409。证据缺失、候选歧义和空组属于可报告结果，不让整次分析失败。

响应摘录如下，示例仅列一条缺失行。实际 rows 必含全部候选，每行含可跳转的 result_id、run_id、工步、证据 ID、来源文件与行号、scope、每个输入的值和单位、候选及选择理由。

```json
{
  "id":31,"algorithm_version":"joint-v1","candidate_chips":5,"complete_chips":4,
  "coverage":{"fab":5,"inline":5,"offline":4},
  "groups":[
    {"key":"A","chips":2,"wafers":1,"mean":12,"inline_mean":101,"offline_mean":41,"inline_sources":2,"offline_sources":2},
    {"key":"B","chips":2,"wafers":1,"mean":20,"inline_mean":105,"offline_mean":45,"inline_sources":2,"offline_sources":2}
  ],
  "difference_b_minus_a":8,"excluded_chips":1,
  "rows":[{"chip_uid":"C5","value":30,"included":false,"reasons":["offline_missing"]}]
}
```

- GET /api/joint-analyses?sample_id=1 返回该样品参与的报告索引。GET /api/joint-analyses/{id} 读取已存快照，含参数、生成时间、规则版本、输入摘要、候选和排除项。源级联已删除的报告返回 404。
- 候选母集为所选样品与设计下已确认的全部 Chip。无目标结果者 outcome_missing，全部无效者 outcome_invalid。完整配对要求唯一有效结果、指定组的可信 Fab 及两类合规数值。原因码带来源前缀，如 inline_ambiguous、offline_scope_excluded。每颗只算一次 excluded_chips。
- 旧前端关联删除预览路径维持不变，增加 GET /api/test-data/{id}/delete-preview、GET /api/characterization-files/{id}/delete-preview。所有涉及新增依赖的预览返回 affected_counts、report_ids、sample_ids、impact_digest。原 DELETE 通过 X-Impact-Digest 带回已确认摘要，有依赖时缺失或失效返回 409，重新预览。无依赖沿用原策略。
