# 005 实施方案

状态为 Draft。先读[需求](spec.md)和[交接入口](README.md)。此方案针对本地 main 的 4fac631，兼顾已评审的 Phase 2b 分支 1ed50f8。交付范围是设计与验收，功能尚未上线。

## Constitution Check

| 条款 | 结论 | 设计与实施检查 |
|---|---|---|
| I 核心标准库 | PASS | 核心仅用 sqlite3、statistics、json、hashlib、datetime 等。CSV 适配器位于 parsers/，不新增依赖。 |
| II 单向分层 | PASS | HTTP 调用功能模块，功能模块调用领域及基础模块。删除计数在基础层直接查库，不反向导入功能模块。 |
| III 功能归属 | PASS | MES 管推进，工艺记录管保存，Chip 管身份及轮次，联合分析模块管证据选择和报告。路由无业务判断。 |
| IV 数据安全 | PASS | 新依赖外键级联。删除预览、强确认、数据库快照、行审计和文件清理一起交付。关联修正追加版本。 |
| V 前向迁移 | PASS | 按合入时最新序号增加迁移，测试全新库和旧库，禁止修改 001–008 或先占 004 草案序号。 |
| VI 错误约定 | PASS | ValueError、LookupError、ConflictError 交给现有路由统一映射。 |
| VII SQL 参数 | PASS | 值全部用占位符。参数名和字段由固定映射解析，禁止请求直接拼接列名或 JSON 路径。 |
| VIII 运行配置 | PASS | 运行时读取 config.UPLOAD_DIR 等，沿用 storage 路径检查，不接收客户端绝对路径。 |
| IX 冒烟门禁 | PASS | 每批先跑基线，所有新改端点补充 tests/smoke_test.py，完整复跑后才能交接。 |
| X 简单性 | PASS | 先做一种 CSV、一个 Fab 分组字段、两个表征指标和一个结果指标，复用现有 UI、文件与 SQLite，不引入数据平台。 |
| XI 可选权限 | PASS | 保留默认关闭，开启后 GET 为 viewer，写入为 operator，删除为 admin。沿用统一授权。 |

PASS 表示设计符合条款，开发完成后仍需验证。

## Technical Context 与已验证问题

- 现状见 [架构](../../docs/ARCHITECTURE.md)、[数据安全](../../docs/Data_Flow.md) 和 [004](../004-domain-reform/spec.md)。007 合并手录与解析数值，008 合并两类文件列表。2b 增加统一前端入口，main 尚无此入口。两个视图都没有给出 Chip 与实际工步的可靠关系。
- 1ed50f8 临时库已复现。提交发料及 CPW 前四步，调用 get_mes_sample_route_by_sample 后，CPW 第二次检测及 UBM 光刻被误完成。mes.py 的 has_submitted_process_record_for_mes_step 只比较样品和工序名，sync_mes_route_from_submitted_process_records 在读取路径循环推进。process_records.py 也在搜索与查询时调用同步。
- 同一临时样品有手录电阻 100 Ω 与模拟解析值 101、102。summary 和 test_data 各见 1 条，processing 读到 3 条。007 将解析单位投影为空，run_stats 分两组，run_qc 可能共用阈值，run_normalize 只按指标分组。
- performance_datasets.aliquot_code 是可选文本。parsed_records.die_id 属于解析上下文。均不能单独当作 Chip 身份。原始测试目录、表征文件和结构化数值需分开处理。

## Architecture & Approach

### M1 让 Fab 记录可信

1. app/features/mes.py 移除所有读路径的补偿推进。同步排查 process_records.py 的 lookup、suggestions 和阶段可用性检查。路线匹配只用当前样品关联的真实路线和工步 ID。
2. app/features/process_records.py 在同一写事务内锁定当前步骤、核对所属样品、层名、阶段与记录身份，保存记录并调用 mes.py。推进前按当前状态做条件更新并检查行数。首次提交与事件、下一步激活同成同败。完全相同的请求重放返回原记录，不重复写事件。陈旧提交、并发冲突或重用其他步骤的记录报冲突。跳步也校验预期工步。
3. 保留旧四元组唯一键。显式新建同层重名步骤时在事务内分配未用的 record_no，不能把 record_no 当成路线次序。历史旧记录只读展示为未核验，单独列出疑似补偿事件，禁止自动回退路线。
4. 对照 migrations/003 中 JJs 的“氧化”与当前前后端阶段白名单。首批支持记录该模板工步的通用详情并验证全程可走完，不擅定实际制程参数。

### 上传边界与存量表单

按[最小字段对照表](contracts/minimum-upload-fields.md)逐项校对现有入口，先区分原件、观测和可选归属。共用的是逻辑字段与查询口径，保留现有分表、文件目录及各自写入路径。表单和后端以同一份条件必填表验收。以下 M2 的强校验仅用于结构化 Chip 结果写入，不能阻止原始文件归档。

### M2 建立 Chip 身份和测试结果

从原性能目录选择已归档文件，操作员录入或批量确认晶圆、Die、Chip 对照表。parsers/chip_test_csv_parser.py 只解析[示例格式](fixtures/chip-tests.csv)。app/features/chips.py 校验来源和轮次、预览行级问题、幂等写入并返回来源定位。无法确认属于哪颗 Chip 的行留在原件与预览中。Chip 已确认但尚无原片坐标时，允许导入该 Chip 的结果，位置相关分析等待补齐。复用 performance.py 原上传归档，不复制文件。

### M3 前置设计：晶圆测点与输入规则

- 版图配置负责记录 GDS 修订、Die 布局及测点。命名 Cell 的每次引用用实例路径和阵列位置区分，允许同名批选、单处覆盖；混合结构允许框选后自定义标记。保存相对坐标、方向、单位和测试类型。首版允许采用设计工具导出的实例清单与底图核对，不强制引入新的 GDS 依赖。
- 按[数据交接规范](contracts/measurement-handoff.md)分两步处理。解析保留来源与原始观测，不依赖固定 Die 布局。归属读取观测和版本化的上下文，可单独重做。地图读取已确认的位置，分析按本次问题另行判定资格。同一模块内分步即可。
- Wafer Map 复用坐标转换、区域检索和图层显示。不要在地图中加入设备专用清洗逻辑。WAT 是测量类型，沿用原始文件与测量来源。空间查询不等于代表关系，跨 Die 分析仍需显式确认。
- 实施时先对照 [试点边界](wafer-map.md) 和 [验收剧本](acceptance.md)。首版顺序表仅适用于晶圆级导入，不替换 M2 的 Chip 测试文件合同。具体持久化、接口、删除影响及权限测试需在业务代码开发前补齐，沿用宪章 I、IV、V、IX、XI。

### M3 整理证据并统一统计口径

app/features/joint_analysis.py 负责确认某一来源记录适用于哪颗 Chip、哪次工步及何种范围。每次写入校验实际归属和来源版本，见[数据模型](data-model.md)。对没有独立数值的图像允许仅作为证据。场景和量测类型是独立字段，不能将 SEM 固定判为某个场景。

summary.py 保留 data_count 等旧字段，新增分来源计数。test_data.py 继续提供旧 CRUD，processing.py 提供统一只读测量列表与分组校验。原 measurements 范围仍为手录和解析，Chip 结果数单独展示，避免重复计数。描述统计按指标和单位隔离，归一化同样隔离。质量判定只能对一个明确的指标和兼容单位使用一套阈值，默认拒绝未知单位。旧解析值无可信单位时展示待核验，不猜单位。记录真实采集时间，禁用导入时间替代测量时间来决定先后。

### M4 联合分析方向与可选算例

> **示例，非交付要求。** 按 Fab 参数分两组、选择最近有效复测、要求四类数据完整配对、计算均值和差值、绘制两张散点图，仅用于说明一种可能的分析方法。指标、分组、统计方法、复测规则和图表均待专题评审，不作为默认配置或上线验收门槛。

以下步骤只描述示例，暂不作为实施指令。工步查询、地图查询与 Chip 空间比较各自独立；先选分析问题，再要求其所需的关联，不把缺少其他维度的结果全局过滤。

1. 一次一致性读取中选择指定样品集合、设计、目标指标、单位、测试条件和通道。限定截止时间，只从有效轮次按测试时间选最新。时间并列且值不同时标记歧义，要求显式选轮次。保留全部候选 ID、复测选择及无效原因。
2. 先按 Chip 分别归并 Fab、Inline、Offline，再以选定 Chip 结果为左侧合并。一个上下文一个确定候选。按路线版本、层、步骤次序和字段核对 Fab。两类表征各按指定指标、单位、工步和范围匹配。证据须在指定时间窗内且不晚于所选测试；同秒无明确顺序则标记待核验。
3. 两类表征默认仅允许经确认的直接 Chip 证据。Fab 使用已确认的实际工步所属范围，不受两类表征的范围选项限制。对 Die、晶圆或见证片的共享值要显式选择允许的范围，并显示来源样品及独立证据数。无候选记 missing，多候选记 ambiguous，未授权范围记 scope_excluded，单位不明记 unit_unknown。保留每个问题，逐颗仅计一次缺失。
4. 对两组使用同一完整集合计算均值，差值定义为 B 均值减 A 均值。同时给出两类表征的同组描述统计、配对明细及各自覆盖率。共享表征按独立来源去重后计算均值并单列分母，Chip 结果按 Chip 计数。空组显示 null。展示每组独立晶圆数，输出观察性差异，不宣称因果。
5. 示例界面可采用两幅配对散点图，纵轴固定为 Chip 测试指标，横轴分别为 Inline 和 Offline 数值，颜色区分 Fab 组别。两图共用完整配对集合，点击同一 Chip 可互相定位，展示测试轮次、来源和范围。共享证据单独标识，图旁显示独立晶圆数。用前端原生 SVG 和现有组件呈现，避免为此引入图表依赖。
6. 以参数、输入 ID、原始值、版本和排除理由形成只读报告，保存和依赖写入在同一事务完成。用户能从组查看明细、源文件和工艺记录。新数据到达不改旧报告。

## Data Model Changes 与 API Contracts

详见[数据模型与迁移](data-model.md)和[接口契约](contracts/api.md)。每批按下一个可用迁移序号实施。HTTP handler 只解析、鉴权、分发和序列化。按现有约定处理 400、404、409 与数据库忙的 503。新增删除影响须同时覆盖前端预览和后端审计。

## Affected Modules & Files

| 范围 | 修改位置 |
|---|---|
| 工艺 | app/features/mes.py、process_records.py；frontend/src/pages/ProcessRecordPage.tsx、components/samples/MesFlowArchivePanel.tsx、utils/processStages.ts、types/mes.ts、types/processRecord.ts |
| 结果和证据 | 新增 app/features/chips.py、joint_analysis.py，扩展 performance.py、processing.py、summary.py、app/http/handler.py |
| 页面 | frontend/src/api/ 与 types/ 新增 chips、jointAnalysis 对应文件；复用 SamplesPage、ProcessingPage、DashboardPage、TestDataPage、CharacterizationPage。性能入口随实际分支接入。 |
| 安全与验证 | app/deletion.py、相关源实体删除函数、前端 DeleteConfirmDialog、tests/smoke_test.py、docs/Data_Flow.md、docs/BACKEND_MODULES.md |

## 执行范围说明

本方案的四类完整配对是终测后的演示算例。产品总纲另要求终测前的阶段比较和后续复用。执行时按[路线图](../../ROADMAP.md)分别核对，不能把 Chip 身份或终测结果设成查看晶圆表征的统一门槛。基础设施、部署与容量是后续待论证工程问题，不阻塞本轮功能架构评审。

## Risks & Trade-offs

- 先支持单来源晶圆下的明确映射，多片拼装和仅能按近邻推断的测点单列。保留来源与理由比扩大匹配率重要。
- 同一晶圆上的多个 Chip 不能代表多个独立工艺批次。示例只展示描述性比较。数据量增大时按样品和范围限定读取，不新增后台队列。
- 004 的文件分类草案与本方案可独立推进。性能文件的类型字段不能决定 Chip 身份或表征场景。合并前检查路由冲突和迁移号。

## Testing Approach

每个里程碑完成自己的数据、服务、接口、页面、回归和文档，再进入下一批。[任务清单](tasks.md)列出依赖，[验收剧本](acceptance.md)给出可执行的输入与期望。总验收必须演示从比较到原件及反向查找受影响 Chip。
