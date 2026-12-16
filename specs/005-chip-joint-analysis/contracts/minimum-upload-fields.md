# 原始数据最小字段与上传表单对照

本页是经确认的目标字段及建议实现映射。现状核对 main 4fac631 及 Phase 2b 分支 1ed50f8。这里的四项是原件完整入库后的逻辑要求，不代表四个手填框或四列新表。未改变现有应用。

## 1. 入库四项

| 逻辑字段 | 谁提供 | 对应现有字段与边界 |
|---|---|---|
| raw_data_id 记录身份 | 系统 | 原始数据、表征集合、性能目录分别用本来源的 id。统一查询保留来源与本地 ID 的组合，不能把三种主键当成同一个编号。 |
| sample_id 样品归属 | 已选档案带入，否则用户选择 | 服务端核对有效样品及父记录。未确认 Sample 与 Wafer 一一对应时不能用样品号冒充晶圆号。 |
| data_type 数据类型 | 用户选、模板或已确认父记录继承 | 原始数据使用 data_type；表征使用 category；性能数据使用 test_type。来源、测量方法、文件扩展名均与类型分开。 |
| file_ref 原件引用 | 上传成功后由系统返回 | 各来源文件表的来源与文件 ID，可有多项。标题、文件名、目录名或绝对路径都不充当主键。 |

从晶圆档案进入时显示并沿用已确认样品，用户只选类型和原件。直接从独立页面进入时需额外选样品。无文件时允许保留原有空档案，但标为待上传，不能假报已归档。上传成功和备份副本已核验也应分开。原件未能关联工步和地图时仍可按样品检索。

## 2. 现有三个入口逐项对照

### 仪器原始数据

对应前端 RawDataForm、RawDataDetailPanel 与后端 app/features/raw_data.py。POST /api/raw-data 先创建记录，POST /api/raw-data/{id}/files 追加文件。

| 现有字段 | 当前行为 | 目标 |
|---|---|---|
| sample_id | 新建时手选 | 已带入则核对，未带入时必选 |
| data_type | 必填，默认 generic_file | 明确选择或由模板提供。通用文件允许显式选择，不能假定是 WAT |
| raw_data_name | 前端与后端均要求手填 | 选填，未填由服务端使用生成的 raw_data_code 命名，保留手工名称 |
| files | 在详情页单独上传 | 文件上传成功才完成原件入库。失败可向原记录重试 |
| source_type、instrument、operator、measured_at、notes | 附加信息，时间默认当前时间 | 选填。未确认实测时间时留空，上传时间单独记录 |

### 微观表征及光学图像

对应 CollectionForm、FileUploadPanel 与 app/features/characterization.py。现有集合和文件分别由 /api/characterization-collections 与 /api/characterization-files 管理。

| 现有字段 | 当前行为 | 目标 |
|---|---|---|
| sample_id、collection_id | 选样品或继承所选数据包 | 已有包从服务端取归属。显式信息冲突时拒绝静默改挂 |
| category | 表单预选结构表征，后端可回退未分类 | 用户确认分类或从已确认的包继承，不把预选值视为真实测量方法 |
| collection_name、title | 可从包信息或文件名生成 | 保持选填 |
| files | 选中数据包后上传 | 原件必需；无指标、无标注、无坐标也能保存 |
| technique、instrument、captured_at、operator、notes | 表单附加信息 | 可继承或晚补。来源未知时不虚构实测日期 |

### Chip 性能目录

对应 DatasetImportPanel 与 app/features/performance.py。主线从 PerformanceDatasetPage 调用；Phase 2b 从 RawDataPage 调用同一组件。均沿用 POST /api/performance-datasets。

| 现有字段 | 当前行为 | 目标 |
|---|---|---|
| sample_id、files | 母样品及非空文件夹必填 | 样品可带入。保留目录内文件相对路径，文件引用逐个生成 |
| test_type | 可空文本 | 新上传明确选择或继承类型，如 Q-chip 或谐振腔性能数据；具体指标另存。旧记录缺类型标待补，不能自动认定 |
| dataset_name、source_folder_name | 名称必填，目录名由浏览器提取 | 名称改选填，优先沿用目录名，缺失时系统生成；保持安全路径处理 |
| aliquot_code、data_format、collected_at、operator、status、notes | 已有辅助字段 | 选填或系统默认。分样编号不能当作 Chip 身份，上传日期不能冒充测试日期 |

## 3. 什么时候需要其他字段

下列字段在对应结果或查询层使用，不要求每个原文件重复填写。每项结果通过[数据交接规范](measurement-handoff.md)回到具体文件、批次和来源位置。

| 目的 | 最少追加的信息 |
|---|---|
| 从工艺履历查结果 | step_instance_id 映射到实际 mes_sample_steps.id。不能用模板步骤号或工序名称替代 |
| 从地图查测点 | site_ref 指向具体晶圆和版图版本中的位置或区域；无既有测点可用带坐标系的 geometry。目标图层关联显式配置，不以工序次序推算 |
| 微观表征量出线宽 | metric、value、unit，加 derived_from 原图引用及 source_locator 图上标记。原图不要求数值 |
| 探针 / WAT 数值上图 | site_ref 或等价可定位信息，加 metric、value、unit。WAT 是用途，探针是方法，不另建 WAT 实物 |
| 光学缺陷上图 | geometry，包括坐标系、单位和点或区域。只有做分类分析才需要 defect_type |
| Q-chip / 谐振腔数值 | chip_id、device_id、run_id、metric、value、unit。device_id 指具体 Qubit 或腔，run_id 指向轮次和条件。若原数据只有 channel，须确认通道与器件的对应。无量纲用 1，未知单位留空待核验 |

## 4. 两条查询路径

- 晶圆身份是共同入口，Process Flow 与 GDS Mapping 并行建档。没有地图仍能查已关联工步，没有路线仍能查已定位的空间记录。
- 对指定工步和 GDS 测点交叉查询，按同一晶圆、实际工步、版图版本及位置取交集。图层不唯一时指定目标图层。测点由版图定义，未测时仍可选择。区分本次无匹配、待定位、其他工步有结果。
- 原件可含多个 Chip 或位置。关联落在观测或证据上，不能把文件级默认值强制覆盖每行。两条路径均能回到同一原件，共享测量只计一次来源。
- 仅比较 Chip 性能与位置时无需工步；仅比较工步与整片指标时无需 GDS。四类完整配对仍按原验收剧本 D 单独计算。
