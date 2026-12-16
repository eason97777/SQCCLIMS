# 014 产品需求追踪矩阵

2026-12-17 · 对照 [FRS](FRS.md) 全部 60 个子项及附录 C 的九个场景。范围为本地合成验收，包含 012、013 和 014。证据列给出对应实现或用例，并不表示每个子项都有单独的浏览器测试。设备认证、正式发布和生产验收分开记录。

[操作指南](docs/ACCEPTANCE.md) · [验证及审查报告](docs/VERIFICATION.md) · [增量方案](specs/014-lab-delivery/plan.md)

### 证据索引

| 代号 | 测试入口及覆盖 |
|---|---|
| S | [冒烟](tests/smoke_test.py)。S-MES 为 check_mes_steps，S-ID 为 check_test_data_identity，S-源 为 check_reparse_and_recovery、check_handoff_downloads，S-研 为 check_research。 |
| A、BC、DF、EGI、H、F | [跨模块场景](tests/test_scenarios.py)。按 test_a、test_bc、test_df、test_egi、test_h、test_f 前缀定位。H 包含跨样品见证、Die 更正两个反例。 |
| R | [研发单测](tests/test_research.py)。表中 R 后的名称为测试名的可搜索片段。 |
| P、M、U | [交接](tests/test_project_handoff.py)、[测量归属](tests/test_measurement_identity.py)、[读模型升级](tests/test_read_model_upgrade.py)。 |
| G、D | [归档与恢复](tests/test_data_governance.py)、[交接与构建约束](tests/test_delivery.py)。 |
| Flow | [实例、草稿、重放、修订与角色](tests/test_flow_api.py)、[执行隔离、来源与删除](tests/test_flow.py) |
| ID、RL、L | [实物与指标](tests/test_identity_versions.py)、[报告选择与重挂](tests/test_report_links.py)、[布局](tests/test_layout_links.py) |
| UI-F、UI-R、UI-S | [真实 Chrome 工艺](tests/browser_flow.cjs)、[报告与轮次](tests/browser_research.cjs)、[原件和绘图](tests/browser_sources.cjs) |

## 产品条目

| 需求 | 验收行为 | 规格 | 模块 | 本次实现与证据 |
|---|---|---|---|---|
| FR-01.1 | 项目内可区分负责人、研究目的、样品、设计和实验组 | 001、012、013 | history.get_history、HistoryPanel、ProjectHandoff | 项目版本、责任人和成员档案 · R project_fields |
| FR-01.2 | 同项目样品的路线、工艺参数和测量方案相互独立 | 001、005、013 | history.add_history、mes.create_mes_sample_route | 逐样品编排，专业表单与临时工艺共用实例 · Flow、UI-F |
| FR-01.3 | 项目进入具体样品或比较时保留选择，同名不合并 | 006、012、013 | ProjectHandoff、ResearchPage、ReportPanel | 总览显式选择样品组进入报告 · UI-R |
| FR-01.4 | 项目与实验批次可查询各阶段记录、待核验项及无记录状态 | 012、013 | summary.get_project_handoff、ProjectHandoff | 批次与工序、表征、性能分列，零轮次单列 · P、UI-R |
| FR-02.1 | 无流程、版图、测试时仍能登记晶圆与来源 | 001、013 | samples.create_sample、history.add_history、HistoryPanel | 先建档再挂接工步、地图和测试 · S、BC |
| FR-02.2 | 区分整片、切片与关联实物，保留历史别名，歧义不得自动认领 | 001、006、013 | history、chips、test_data.resolve_test_sample_id | 双向实物关系、更正和撤回 · ID、H、M |
| FR-02.3 | 详情可独立进入工艺、地图、表征、晶圆测试与 Chip，显示缺项与待关联 | 005、012、013 | ResearchPage、ProjectHandoff、summary | 样品交接行及研发记录各页独立展示 · UI-R、UI-S、BC |
| FR-03.1 | 从同一工步库查看、选用标准工序或已有方法，调用相应专用表单 | 005、009、013 | FlowWorkspace、mes、process_records、HistoryPanel | 工艺记录页标准表单与版本库 · UI-F、Flow |
| FR-03.2 | 可临时新建工步、说明、数值或文本参数、单位和证据 | 005、013 | FlowWorkspace、mes、process_records、HistoryPanel | 新增自定义工艺，计划值与实做分离 · UI-F |
| FR-03.3 | 保存可复用版本，升级后旧记录保留旧定义 | 013 | FlowWorkspace、mes、process_records、HistoryPanel | 保存方法、跨样品复用，防定义漂移 · UI-F、Flow |
| FR-04.1 | 每个样品可从模板开始、插入、排序、跳过、返工、重复、补录并追踪原因 | 005、009、013 | FlowWorkspace、mes、process_records、HistoryPanel | 模板与自编路线，插入、移除、调序、重复、跳过、返工及补录 · Flow、UI-F、A |
| FR-04.2 | 明确实际对象、发生顺序、时间及实做参数，区分计划与实际 | 005、013 | FlowWorkspace、mes、process_records、HistoryPanel | 独立工步身份、作用集合、实际时间及补录记录 · Flow、RL |
| FR-04.3 | 读取不推进，重复提交不重记，同名工步各自独立 | 003、005、009、013 | FlowWorkspace、mes、process_records、HistoryPanel | 并发重放、草稿和过期推进拦截 · S-MES、Flow |
| FR-04.4 | 工步和表征、原件、版本化图层显式关联，无图仍可工作 | 005、013 | FlowWorkspace、mes、process_records、HistoryPanel | 按 M 或 R 实际工步链接到表征与测点 · BC、S-研、L |
| FR-05.1 | 版图版本、原点、方向、单位、图层、Die 和实例独立建档并跨片复用 | 005、013 | spatial._map、wafer_maps、SpatialPanel | 独立版图库、样品复用和坐标系验证 · UI-F、L |
| FR-05.2 | Cell 批选、单实例与框选混合区域可设测点、用途和指标，修改互不影响 | 005、013 | spatial._site、LayoutPlot、SpatialPanel | 按名称、实例或框选，另存新版的批量定义 · UI-S、L |
| FR-05.3 | 工步与位置双向查询，未测位置仍存在，无匹配时允许查其他历史 | 005、013 | spatial.get_spatial、SpatialPanel | 工步与点位交集、无匹配及同位置历史 · BC、L |
| FR-05.4 | 换版保留旧坐标和依据，旧观测不会静默迁移 | 005、013 | spatial._map、map_sites.geometry_json | 单点更正，旧版本及未选同名实例保留 · R versioned_site |
| FR-06.1 | 样品、类型、原件足够完成入库，记录身份和名称自动生成 | 002、005、013 | raw_data、characterization、performance、三类上传表单 | 自动命名和继承，父子归属冲突拒绝 · R minimal_uploads、S |
| FR-06.2 | 保留原名、层级与来源，分清空档案、实际上传、归档核验和处理 | 002、005、007、013 | storage、archive、summary.archive_status、ResearchPage | 文件层级、空档案、归档副本分别核验 · S-研、G |
| FR-06.3 | 从样品独立查阅和取回原件，后补位置或器件关联无需重传 | 002、004、005、012、013 | RawDataPage、ProjectHandoff、ChipPanel、SpatialPanel | 按样品查看全量原件，中文名、下载字节对照 · UI-S |
| FR-06.4 | 存储类别、方法、用途和结果形态分开，手录可无原件 | 004、005、013 | test_data、processing、spatial、MeasurementPanel | 手录、批量、解析和图件类型分离 · R entry_sources、UI-S |
| FR-07.1 | 采集场景、方法、设备、时间、对象及范围，未知不得默认推定 | 005、013 | spatial._observe、SpatialPanel | 无默认分类或检测推断，采集信息可补 · UI-S |
| FR-07.2 | 单次采集可有多图多点，原图标记、测量值、单位及依据可回查 | 005、013 | characterization、Marker、spatial._source | 同图多点与零值、图件直取 · BC、UI-S |
| FR-07.3 | 区分直接、区域、整片及见证，维护来源实物、适用对象和更正记录 | 005、013 | spatial._validate_links、_observe、reports._evidence | 直接、区域、整片与见证需显式依据 · RL、H |
| FR-07.4 | 单独或同时按工步、位置关联，排除性能结果自证 | 005、013 | spatial.SOURCES、TARGETS、reports._chip_rows | 工步和位置独立，排除终测自证 · BC、RL |
| FR-08.1 | WAT 作为测试用途，测点可在 Die 内外且只覆盖部分区域 | 005、013 | map_sites、spatial._site、SpatialPanel | WAT 用途和非 Die 点，独立定义 · L、UI-F |
| FR-08.2 | 电测曲线或表格、提取值与缺陷位置可按同点回看历次原件 | 002、005、013 | parsing、MeasurementPanel、SpatialPanel、visualization | 序号曲线、点位、图件和原件关联 · R sequence、UI-S |
| FR-08.3 | 直接与共享分列，不按邻近自动关联，多次引用只计一个来源 | 005、013 | spatial.get_spatial、reports._evidence、SpatialPanel | 共享去重及跨实物约束 · EGI、L |
| FR-08.4 | 区分已测无缺陷、缺陷、未覆盖、失败、未知 | 005、013 | observations.defect_state、SpatialPanel | 缺陷标志分列，失败和未覆盖零值不入分布 · RL、UI-S |
| FR-09.1 | 选测状态、原片位置、切前切后编号、设计及封装可登记和更正 | 005、013 | chips.create_chip、ChipPanel | Chip 身份、位置待补与映射版本 · H、F |
| FR-09.2 | 仅给明确指定的 Chip 追加标准或自定义工步、表征和复测 | 005、013 | history、spatial、chips、ProcessRecordPage | 同片目标子集隔离 · Flow、DF、L |
| FR-09.3 | 回查每轮时点之前的共同和单颗工艺，次序不明单列 | 005、013 | history.get_history、Timeline、reports._chip_rows | 按首复测时点区分共同与追加步骤 · UI-R、DF、RL |
| FR-09.4 | 从实际工步反查受影响 Chip 和后续测试 | 005、013 | history.get_history、Timeline | 实际工步反查该范围 Chip 和后续轮次 · DF、Flow |
| FR-10.1 | 整颗或多器件、多通道指标各有明确器件映射依据 | 005、013 | chips._parse_row、chip_results、ChipPanel | 器件通道依据、整颗或指定器件 · S-研、Flow |
| FR-10.2 | 记录指标、单位、条件、时间、轮次与来源，缺信息先存原件 | 005、013 | performance、chips._inspect、get_chip_results | 归档 CSV 与现有数值可绑定轮次 · S-研、Flow |
| FR-10.3 | 区分未选、待测、无法、失败、无效、有效和未知，合格性单列 | 005、013 | chips、ChipPanel、reports._build | 状态和业务质量独立保存，分母分别计算 · EGI、UI-R |
| FR-10.4 | 复测保留全部轮次、条件、工艺和原件，明示选择及排除理由 | 005、013 | ChipPanel、Timeline、ReportPanel、reports._chip_rows | 所有候选与未选理由，显式指定复测 · DF、UI-R |
| FR-11.1 | 预览来源位置、规则和待核验项，只有顺序时显式核对程序及测点 | 002、005、013 | chips.preview_import、spatial._sequence、MeasurementPanel | 预览、文件摘要复核和程序逐行确认 · S-研、R sequence |
| FR-11.2 | 分开解析状态、归属修订和分析资格，重匹配复用旧观测 | 005、007、013 | parsing、spatial、reports | 原件、有效批次、确认、报告资格分开 · RL、H |
| FR-11.3 | 重放与重解析不重复计权，真实复测不按值合并 | 004、005、007、013 | processing.ACTIVE_BATCHES_SQL、chips.commit_import | 重解析后重挂仍为原结果，真实复测另存 · S-源、RL、DF |
| FR-11.4 | 同一范围三类来源可对账，批量部分失败明确成功数、行号及原因 | 004、006、013 | test_data.bulk_create_test_data、MeasurementPanel、TestDataPage | 录入来源、部分成功与拒绝行 · R entry_sources、S-ID |
| FR-11.5 | 描述统计、质判、归一化按指标单位隔离，未知单位不套共用阈值 | 004、005、013 | processing.run_stats、run_qc、run_normalize | 指标和单位分组，混合质量判定拒绝 · R unit_isolation、M |
| FR-12.1 | 从项目、工步、地图、Chip 和指标切换时保持当前对象、筛选和时间 | 005、012、013 | ResearchPage、ProjectHandoff、SpatialPanel、MeasurementPanel | 样品、轮次、工步、测点和指标通过地址传递 · UI-R、UI-S |
| FR-12.2 | 图表展示热力、缺陷、标注、曲线和分布，图例区分缺失与零 | 002、004、005、013 | visualization、LayoutPlot、Marker、MeasurementPanel、ReportPanel | 分布、热图、缺陷层、原图标记与序列图 · UI-S、UI-R |
| FR-12.3 | 点、区域与分组可反查，跨图保持同一选择，导出保留范围和版本 | 005、013 | MeasurementPanel、ReportPanel.Distribution、SpatialPanel | 跨分布分组联动、明细来源及快照导出 · UI-R |
| FR-12.4 | 原件、测量点、轮次、独立 Chip 和入选数可分别复算 | 005、012、013 | summary.get_summary、DashboardPage、reports._build | 总览和报告均显示范围与计数 · UI-R、EGI |
| FR-12.5 | 制程、表征、测试复用同一项目实物和已确认记录，打开来源与适用范围 | 005、012、013 | ProjectHandoff、ResearchPage、SpatialPanel | 交接筛选直达报告，无需复制文件 · UI-R |
| FR-13.1 | 报告说明问题、样品、条件、证据、统计单位 | 005、013 | reports._request、ReportPanel | 问题、对象、单位和条件保存在报告 · UI-R、RL |
| FR-13.2 | 按问题选择 Fab、Inline、Offline 和性能，不要求所有维度齐备 | 005、013 | reports._chip_rows、ReportPanel | 按问题独立选择两个场景、作用范围和原片位置 · RL、EGI |
| FR-13.3 | 跨路线须确认工步、参数、单位含义，多个候选或不可比时解释差异 | 005、013 | reports._chip_rows、research_methods | 跨样品参数按方法版本及单位确认 · RL |
| FR-13.4 | 披露候选、选测、尝试、有效、入选及排除原因，不补未知分母 | 005、013 | reports._build、ReportPanel | 候选、选测、尝试、有效、入选分别核对 · EGI、UI-R |
| FR-13.5 | 回到实物、工步、表征、轮次及来源，避免共享值重复计权 | 005、013 | reports._evidence、_chip_rows、ReportPanel | 逐颗回查来源、轮次和独立计数 · UI-R、RL |
| FR-13.6 | 保存问题、版本、选择和结果，重算生成独立快照并提示观察边界 | 005、013 | research_reports、reports.create_report、ReportPanel | 持久化报告、摘要、规则和版本，非因果说明 · R reports、UI-R |
| FR-13.7 | 无终测时比较阶段成果，终测后复用范围、比较差异、旧报告不变 | 005、012、013 | reports._stage、_build、ReportPanel | 阶段至终测沿用对象，核对范围变化和旧快照 · UI-R、EGI |
| FR-14.1 | 回溯原件或人工来源、批次、工步、定位和处理版本，缺失显式显示 | 002、005、007、013 | parsing、processing、spatial、history、reports | 记录原件、程序、序号、时间待补与贡献版本 · Flow、R sequence |
| FR-14.2 | 映射、方法、指标、归属和规则修订保留版本、依据、操作人和时间 | 005、013 | chip_revisions、research_methods、observations、research_reports | 实物、指标、方法、解析与报告的版本及依据 · ID、Flow、H、RL |
| FR-14.3 | 离线可用，授权统一覆盖查看、写入、删除、下载与反查 | 001–007、013 | auth.authorize、AppHandler.route、apiClient | 统一角色校验与带令牌图件下载 · S-研、UI-S |
| FR-14.4 | 预览跨实物及报告影响、过期拒绝、备份和审计，显示归档故障 | 001、002、005、007、013 | deletion._research_impact、clear_research_dependencies、summary.archive_status | 过期预览拒绝，关联报告和结果清理及审计 · R changed_delete、H、Flow |
| FR-14.5 | 在隔离副本恢复数据库和原件，受控删除后失效证据不可用 | 001、002、005、007、013 | backup、archive、scripts/restore_db.py、deletion | 隔离数据库与文件恢复、外键检查和无关对象不变 · G、H、U |

## 增量规格与验收依据

各行编号限本行规格。历史任务的勾选只描述当时交付。本轮以对应产品行为、当前实现及可复现证据判断。

| 规格 | 需求与验收 | 实现、测试与核查结论 |
|---|---|---|
| [001 样品](specs/001-samples/spec.md) | FR-001–009 创建、唯一性、显示编号、同项目名称、列表和更新；010–014 预览、删除、路线、文件树和缺失对象；AC-001–009 | samples、mes、characterization、deletion。S、S-ID、M、G。AC-009 已验证带筛选的列表和更新后 UID 保持。同项目名称规则保留。 |
| [002 原件](specs/002-raw-data-parsing/spec.md) | FR-001–006 建档和文件；007–013 解析、明细、过滤；014–016 清洗、热图、图表及原件；017–019 处置；AC-1–10 | raw_data、parsing、visualization、parsers、archive。S-源、R sequence、G。确认 CD/SEM、清洗界限、分页过滤及图件下载。自动名按 005、013 变更。 |
| [003 并发](specs/003-concurrency-safety/spec.md) | FR-001–003 并发和 UID；004–007 409、503、既有语义和依赖；008–009 旧库；AC-001–008 | db、samples、handler、迁移 006。S 的并发创建和旧 UID 去重、S-MES 的竞争。锁超时由 HTTP 统一映射。 |
| [004 领域改革](specs/004-domain-reform/tasks.md) | FR-001、002、002b、008、009 导航和写入用语；003–007 两种读模型；010–012 前向交付；AC-001–012 | 迁移 007、008，processing、raw_data、performance、router。U、S 两个视图。T022–024 核实分析分组、旧地址与可视化入口。T016 的写库调整被既有集成决定暂停，当前按来源分派，勿改写旧表。 |
| [005 联合分析](specs/005-chip-joint-analysis/spec.md) | FR-001–003 工步与测试；004–008 证据、报告与治理；009–011 地图与位置；012–014 上传、交叉查询、非强制配对。AC-001–014 | M1 见 009，M2–M4 通用能力见 013。S-MES、S-研、A–I、G、R。剧本 C 验证共享授权，F 验证单实例、区域与顺序，G 验证从工步查图、可信位置及最小上传。 |
| [006 项目治理](specs/006-project-governance/spec.md) | FR-001–002、006 产品基线与任务；003–004 唯一归属和部分成功；005 验证；AC-001–005 | FRS、PRODUCT、test_data、TestDataPage、scripts/verify.py。S-ID、M、D。 |
| [007 交付治理](specs/007-delivery-governance/spec.md) | FR-001–003、007 责任与检查；004–005 重解析与备份；006 两包同版本；AC-001–005 | scripts/work_status.py、verify.py、release.py，CI、processing、backup、archive。D、S-源、G。发行清单测试与真实安装升级应分列。 |
| [008 架构](specs/008-architecture-baseline/spec.md) | FR-001–003、AC-001–003 统一职责、边界及文档可达性 | PRODUCT、FRS、ROADMAP、docs/decisions。D 验证编号、场景与链接。 |
| [009 集成](specs/009-integrated-delivery/spec.md) | FR-001–003、AC-001–003 读取不推进、真实工步、组合交付 | 迁移 009、mes、process_records、deletion。S-MES、G、U、D。 |
| 010 主负责人 | FR-001–004、AC-001–004 统一交接、任务表与红绿测试 | 另查 chore/codex-lead 的 specs/010-codex-lead、scripts/lead.py 和 test_delivery。基线 10b7b01 未包含该治理分支。 |
| 011 子任务协作 | FR-001–004、AC-001–004 分派、隔离、组合复核 | 另查 chore/codex-lead 的 specs/011-subagent-delivery、scripts/dispatch.py、test_dispatch 和 SUBAGENTS.md。示例表不作真实交付证据。本次仅授权非 main 本地提交。 |
| [012 交接](specs/012-project-handoff/spec.md) | FR-001–003、AC-001–003 项目、来源计数与复用 | summary、ProjectHandoff、RawDataPage。P、S-源、S-MES。重点复核切换中迟到响应和越界请求。 |
| [013 研发](specs/013-research-workflows/spec.md) | FR-001–005、AC-001–005 履历、空间、实物、报告、处置 | 迁移 010–014、history、spatial、chips、reports、deletion。R、A–I、S-研。原有研发计划可在 014 显式追加到样品 Flow。 |
| [014 全产品](specs/014-lab-delivery/spec.md) | FR-001–003、AC-001–003 由工艺库编排样品、实际步骤驱动表单、整体验收 | 本次增量，在 [014 任务](specs/014-lab-delivery/tasks.md) 逐条登记新增路由、回归、评审及端到端证据。 |

## 场景复核

| 产品场景 | 应看到的结果 | 场景证据 |
|---|---|---|
| A 两片不同路线 | 甲沿模板、乙插入和跳过。编辑乙不能改变甲或模板 | A、S-MES。UI-F 在工艺记录主入口完成。 |
| B 独立路径 | 先建工艺或版图都可查，再按实际工步与位置交叉筛选 | BC、R spatial。L、UI-F 验证先建独立版图再绑片。 |
| C 原件逐步丰富 | 一张原图对应多个独立标记，共享证据与直接证据可区分 | BC、H。UI-S 点击图像并核对坐标。 |
| D 切割后分流 | 同片一颗追加处理，仅其复测能见新工步 | DF。Flow、RL 验证实际时点与范围。 |
| E 不同分母 | 候选 10、选测 6、尝试 5、有效 4、入选 3，缺测不能判不合格 | EGI。独立于演示库。 |
| F 重解析与复测 | 同文件重解析不增权重，真实等值复测保留为两轮 | S-源、DF、R sequence。核对旧报告不变。 |
| G 同一批回答不同问题 | 只要求所选证据，位置可信时不强制要求 Fab | EGI。核对证据范围、单位和位置条件。 |
| H 更正与处置 | 更正后旧快照不改，过期预览拒绝，授权处置可恢复，其他实物不受损 | H、G、R changed_delete。检查含跨样品来源的处置。 |
| I 日常研发交接 | 无异常也能先比较阶段数据，终测到达后复用同一范围并解释新增和排除 | P、EGI、S-研、R reports。UI-R 验证条件与范围传递。 |

## 不混用的决策

1. [实验室决策表](docs/decisions/README.md) D01–D05 仍需由业务负责人给出真实材料。用户已明确允许合成验收。合成数据不能确立仪器阈值、复测口径、通道映射或代表关系。
2. 005 剧本 D.1 的两组均值、差值、两幅散点图和“最近有效”是可选算例。必须保证同一批原始数据可用于不同问题，能追溯范围和取舍。
3. 004 [分类修订草案](specs/004-domain-reform/amendment-a-artifact-category-model.md) 非已批准的产品决定。保留专业绘图所需的布局数据，避免将无坐标的标量生造位置。既有物理表不能因统一列表被删除。
4. 安装、升级、生产规模和真实外部环境须据实取证。本地构建、分支提交与项目负责人批准发布是不同事项。
