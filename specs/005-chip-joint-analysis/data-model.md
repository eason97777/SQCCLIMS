# 数据模型与安全迁移

**范围说明。** [原件最小字段](contracts/minimum-upload-fields.md)适用于归档。下列 Chip、轮次和证据是后续结构化处理的对象，不能反过来当作原件上传必填项。工步关联与 GDS 测点关联互相独立，允许各自缺省。仅有空间位置的记录不需要先生成 Fab 证据；已有工步且无位置的记录仍可按工步检索。工艺与图层须按版图版本显式对应。

单通道样例中的 channel 在明确映射到具体器件后才能用于器件级分析。若一个通道对应多个器件，须显式区分器件并修订下述试点唯一键及文件行内定位后再推广。

以下是设计约束和建议表名，不是已部署结构。所有 id 使用 SQLite INTEGER 主键，外部编号保留原始文本及前导零，外键列建索引。时间写入带时区的 ISO 8601，比较前转 UTC。值只接受有限数。运行时开启外键。

## 1. 按实施批次增加迁移

按合入时 migrations/ 的最大编号依次增加 NNN_mes_record_step.sql、NNN_chip_tests.sql、NNN_chip_evidence.sql、NNN_joint_reports.sql。不得改动已执行文件，特别是 007、008。禁止在 SQL 中自建 BEGIN / COMMIT，由 run_migrations 管理。以下所有新外键使用 ON DELETE CASCADE。删除限制和交叉影响见第 5 节。

### M1 工步与记录

- 增加 mes_record_links，列为 process_record_id（主键，指向 process_records）、sample_step_id（指向 mes_sample_steps）、linked_at、operator。一个记录只属一个实际工步。支持多次草稿，最终只有一条完成凭证，由下述约束保证。
- 增加 completion 标志，默认 0，值限 0/1。对 sample_step_id 建 WHERE completion=1 的部分唯一索引。只有实际提交并成功推进的记录可为 1。记录与步骤必须同一样品、层和阶段，校验步骤属于指定路线。跳步无完成凭证。
- 保留 process_records 的 UNIQUE(sample_id,stage,layer_name,record_no)，按工步关联查找，禁止因默认 record_no=1 覆盖旧步骤。历史无关联的记录标为未核验，首次迁移不自动补配。旧客户端在有路线时缺少工步 ID 必须提示升级，未绑定路线的独立记录不推进 MES。
- 历史错误只生成只读核查清单，列出事件、步骤、记录候选和判断原因。历史修复另行评审，禁止在迁移时改写旧事件或猜测已完成状态。

### M2 芯片与测试

| 表 | 必要列和约束 |
|---|---|
| chips | id、sample_id 指向 samples、chip_uid 全局唯一、design。wafer_uid、die_code、mapping_ref、confirmed_by、confirmed_at 允许在原片位置待核验时为空，确认后记录依据。索引 (sample_id,wafer_uid,die_code)。不得假设一个 Die 只有一个 Chip。 |
| chip_runs | id、chip_id 指向 chips、run_uid、condition_key、conditions_json、tested_at、valid、invalid_reason。UNIQUE(chip_id,run_uid)。索引 (chip_id,condition_key,tested_at)。同一轮次可有多个通道和指标。 |
| chip_results | id、run_id 指向 chip_runs、channel、metric、value、unit、performance_file_id 指向 performance_dataset_files、sha256、source_row、parser_version、raw_value、raw_unit、created_at。UNIQUE(run_id,channel,metric) 和 UNIQUE(performance_file_id,sha256,source_row)。索引 (metric,unit,channel,run_id)。 |

wafer_uid 由确认后的晶圆标识提供，必要时带项目或批次前缀。同一晶圆可对应多个切割后样品。初版一颗 Chip 归属一个现有样品，源测试目录 sample_id 必须一致。禁止从文件名、分样编号或裸 Die 名自动认定。实物映射如需修改，先冻结该 Chip 的新分析并保留旧报告，提交有依据的更正方案，禁止覆盖历史身份。

导入前在服务端从已归档文件计算摘要。CSV 首行为表头，数据行从 2 计，首版禁止跨行字段。存储来源使用文件主键、摘要、行号和解析版本，运行时按文件 ID 解析位置。预览不持久化业务数据。提交时重新检查摘要，校验整批，任一阻塞错误则不写。完全重复回放为 no-op，同业务键但内容或来源不同报 409。已登记实物仅缺原片位置不阻断其器件结果。未登记 Chip 不建假身份，修正映射后重试原件。多条文件记录共用轮次时轮次元数据须相同。首次试点用 condition_key 代表经确认的固定条件组合，禁止相同键携带不同条件。

### M3 Fab 与表征证据

增加 chip_evidence。每行是经确认的“目标 Chip 与一条来源记录”的关系，不复制原始文件。

| 字段组 | 约束 |
|---|---|
| 主体 | id、chip_id 指向 chips、kind 限 fab / inline / offline、sample_step_id 指向 mes_sample_steps（Fab 必填，其他场景按需关联）、scope 限 chip / die / wafer / witness。Fab 按工步所属样品适用范围标注，首版示例为 wafer。 |
| 来源 | process_record_id、parsed_record_id、test_data_id、characterization_file_id 分别指向 process_records、parsed_records、test_data、characterization_files。CHECK 恰一非空。Fab 必须引用已验证的工艺完成记录，表征引用其余三类之一。 |
| 指标 | field_key、metric、value_num 或 value_text、unit、observed_at、source_version。Fab 可取白名单中的分组字段，表征数值来自来源记录，纯文件只允许展示。 |
| 对应依据 | source_sample_id 指向 samples、source_location、mapping_ref、confirmed_by、confirmed_at。见证片必须说明代表关系和来源样品。 |
| 修订 | link_uid、revision、state 限 confirmed / withdrawn、reason。UNIQUE(link_uid,revision)。更正同一来源的适用关系时追加版本，禁改旧行，禁跨版本更换来源。换源先撤销旧关系再建立新关系，同一事务提交。 |

- 索引 (chip_id,kind,sample_step_id,metric)、(link_uid,revision) 和各来源外键。服务端在写事务中检查同一目标、工步、场景、字段与来源的重复有效关系。相同请求返回原版本，过期修订报 409。先找最高版本再判 state，避免撤销后旧版重新生效。
- 直接 Chip 关联须有具体身份依据。Die 比对 wafer_uid 和 die_code，wafer 比对完整晶圆标识。witness 允许来源样品不同，但必须指定目标工步及代测依据。不能用距离最近、同名文件、同工序或同项目替代确认。首版合成数据以确认清单提供映射，真实映射规则待定。
- parsed_record_id 经 parsed_data 追到 raw_data，不能依赖冗余 sample_id。必须核对所属样品与解析批次。补充 parsed_source_files(parsed_data_id,raw_file_id,sha256)，复合主键，分别引用 parsed_data 和 raw_data_files。在解析时记录实际输入文件，不将目录里的其他文件当作输入。旧批次无法确认原件时标为 provenance_unknown，仅供查看。
- 来源摘要或记录版本发生变化时，已存报告保持原快照，新分析将旧关联标成 stale，需重新确认。表征指标必须有明确单位依据，不使用 007 中的空字符串推断单位。相同物理证据的跨 Chip 去重键为来源类型、来源主键、字段、源版本。

### M4 报告与历史

- joint_reports(id,created_at,operator,algorithm_version,request_json,result_json,input_digest)。结果内保存逐 Chip 行、全部候选及取舍、源定位、分母和缺失原因。禁止保存令牌或文件绝对路径。每次显式运行生成独立报告，不写入通用 processing_results。
- joint_report_results(report_id,result_id) 和 joint_report_evidence(report_id,evidence_id) 分别引用报告、chip_results 或 chip_evidence，复合主键，反向外键建索引。登记所有影响选择的候选和排除项，不能只登记最终选中的行。未映射文件的导入失败明细独立于报告。
- 为无任何测试或证据的候选也登记 joint_report_chips(report_id,chip_id)，复合主键并索引 chip_id。样品删除时由该依赖反查报告，不能漏掉完全缺测的候选。
- 每次比较在同一事务选取、核验并写快照。读取已生成报告不重算；新分析可比较版本。源删除按下节同步处理，不让快照绕过删除策略。

## 2. 单通道配对示例（非统一要求）

> **示例，非交付要求。** 按 Fab 参数分两组、选择最近有效复测、要求四类数据完整配对、计算均值和差值、绘制两张散点图，仅用于说明一种可能的分析方法。指标、分组、统计方法、复测规则和图表均待专题评审，不作为默认配置或上线验收门槛。

本算例的一次请求限定一个设计、条件、通道、结果指标和单位。最终每颗 Chip 至多一行，键为 chip_id，包含所选 result_id。两次测试是两个候选，不能按两颗 Chip 计算。每个分析输入先构造成以 chip_id 为键的候选集合，再按规则唯一选择，禁止多张一对多明细表直接联接后计算均值。

## 3. 单位与时间

首版只接受精确的规范单位，未知和不兼容分开标明。经确认的单位别名和换算须有固定版本、测试及原值。没有可信 measured_at 时不能以 created_at 代替。相同条件按明确键及完整条件核对。Fab 完成时间、表征实际采集时间都要早于所选测试时间，工步关联依据来自人工确认，与自动就近推测无关。

## 4. 升级验证

在空库和脱敏旧库副本各跑两次启动。核对 schema_migrations 版本与 checksum、外键检查、原表行数和旧文件摘要。旧记录应保持未核验。实施前备份，失败时先停服务，按仓库恢复工具说明从验证过的备份恢复到独立目录并核验。禁止降级 SQL、改旧迁移或覆盖唯一原件。

## 5. 删除、归档与审计

1. 为样品、性能目录、原始记录、原始文件、表征文件、手录记录建立完整的受影响集合。查找路径包含直接和跨样品见证片证据、相关解析批次、候选轮次及去重后的报告。原文件被移除时显式失效或移除相应证据，不让剩余解析记录冒充来源完整。删除性能数据后显式清理失去全部结果的空轮次。
2. 扩展 app/deletion.py 的既有预览。手录记录与表征文件若有关联须升级为强删除，同步补预览接口、前端确认和 docs/Data_Flow.md 矩阵。无独立 Chip、证据、报告删除入口。删除见证片不能误删目标 Chip 或其他样品的原记录。
3. 预览显示新增行数和受影响报告 ID、涉及样品及影响摘要。确认后先做数据库备份，在写事务内复查影响摘要，变化报 409。对原目标和显式删除的每份报告先写 deletion_audit，再删除报告、受影响关联及原目标。外键仅清理子行，不能指望删除关联表会反向删除报告。
4. 事务提交后由 app/deletion.py 清理活动目录；只读归档保留。源文件归档是尽力而为，强删除前核对所需归档副本，缺失时阻止破坏性操作并给出恢复提示。回滚时不得清理文件。
