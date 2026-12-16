015_sample_flow.sql 增加 mes_sample_steps.method_id（可空关联 research_methods，级联）、parameters_json（默认 {}）、chip_id（可空关联 chips，级联）、performed_at（空为待核实）、form_kind（默认空，旧标准工步据名称识别；新值为 standard 或 custom）。新增 mes_flow_revisions(id,sample_id,route_id,operator,reason,snapshot_json,created_at)，外键到 samples 和 mes_sample_routes，均级联。既有 mes_sample_steps 排序、步骤 ID 和完成凭证继续生效。无模板样品使用专用非活动模板作为容器，不向其他样品共享其编辑。

016_flow_targets.sql 为工步添加 chip_ids_json，记录同一样品内明确参与的多颗 Chip。空数组沿用单个 chip_id 或明确选定的样品共同作用域。校验归属后同一事务保存。因 Chip 仅能随样品删除，作用域不单独删除。

017_layout_library.sql 新增 layout_library(id,version,origin,orientation,unit,sites_json,operator,created_at) 不可变布局模板，不持有样品外键或数据。018_channel_mapping.sql 追加 chip_results.channel_ref，存确认依据，未知旧记录留空。

019_chip_sources.sql 在事务内保留 chip_results 主键和列，允许单独引用 test_data 或 parsed_records，三个来源恰有一个非空，手录与解析保留实际来源指针。删除按源追溯报告及剩余轮次，清除最后一项结果的轮次。非当前解析批次不进入新比较。
020_method_reason.sql 记录方法修订的原因。
021_chip_unit.sql 记录手工核验单位的依据。

022_identity_definitions.sql 提供双向实物映射及指标版本。sample_relations 由两侧样品级联，修订附理由、人员与时间，删除清单含另一侧样品。metric_definitions 只追加，以名称、单位和版本确定定义。报告保存所选定义完整快照。

023_result_revisions.sql 保存同一文件重解析后人工复核的结果前像、原始来源、操作人和原因。仅同一文件和同一源序号可重新关联；旧报告独立，源删除摘要包括修订行。迁移器在执行 019 重建表前读取 SQLite 的旧自增序列，事务内恢复较高值，防止编号回收。旧迁移文件不修改。
