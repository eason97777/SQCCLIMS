# 数据模型

迁移 010_research.sql。新子表外键均 ON DELETE CASCADE。所有 id 为 INTEGER PRIMARY KEY AUTOINCREMENT，除明确可空外，文本默认空串。时间使用带时区 ISO，发生时间未知保留空串。以下列名为 v1，JSON 字段默认对象。主负责人写 SQL。各表均追加历史，除明确版本变更不覆盖原证据。

- research_profiles(id,sample_id,revision,purpose,owner,kind,physical_uid,origin,aliases,design,group_name,operator,reason,created_at)，唯一 sample_id + revision。kind 为 wafer/piece/chip/unknown。项目字段按同一项目近期记录展示，不替换 samples.name。
- research_methods(id,name,revision,instruction,parameters_json,operator,created_at)，唯一 name + revision。
- research_steps(id,sample_id,chip_id 可空,method_id 可空,name,instruction,parameters_json,performed_at,operator,reason,request_uid,created_at)，request_uid 唯一。research_plans(id,sample_id,revision,steps_json,operator,reason,created_at)，唯一 sample_id + revision，steps_json 为数组。与 MES 不相互隐式推进。
- chips(id,sample_id,chip_uid,design,wafer_uid,die_code,mapping_ref,package_uid,selection,reason,operator,created_at)，chip_uid 全局唯一，selection 取 unknown/unselected/selected/unable。chip_runs(id,chip_id,run_uid,condition_key,conditions_json,tested_at,status,invalid_reason,created_at)，唯一 chip_id + run_uid，status 取 valid/invalid/failed/unknown。chip_results(id,run_id,channel,device_id,metric,value 可空 REAL,unit,performance_file_id,sha256,source_row INTEGER,parser_version,raw_value,created_at)，唯一 run_id + channel + metric + device_id 及 performance_file_id + sha256 + source_row。条件键不能复用为其他条件。
- wafer_maps(id,sample_id,version,origin,orientation,unit,operator,created_at)，唯一 sample_id + version。map_sites(id,map_id,layer,die_code,cell,instance,name,x REAL,y REAL,geometry_json,purpose,metric,created_at)。observations(id,sample_id,chip_id 可空,site_id 可空,step_id 可空指 research_steps,sample_step_id 可空指 mes_sample_steps,source_sample_id,characterization_file_id 可空,test_data_id 可空,parsed_record_id 可空,kind,scope,metric,value 可空 REAL,unit,observed_at,technique,instrument,purpose,defect_state,locator_json,mapping_ref,operator,link_uid,revision INTEGER,state,reason,created_at)，唯一 link_uid + revision。kind 为 inline/offline/unknown，scope 为 chip/die/wafer/region/witness，state 为 confirmed/withdrawn/pending。源文件按已存主键定位，值可来自图像标记。
- research_reports(id,created_at,operator,question,request_json,result_json,input_digest)，research_report_samples(report_id,sample_id) 复合主键。删除前查询受影响样品、证据和报告，重新核对摘要。对关联报告同步快照审计和清理，明确展示影响；无独立证据硬删除入口。

chip_revisions(id,chip_id,revision,previous_json,operator,reason,created_at) 在修改选测或映射时保留之前的值。chip_id 与 revision 唯一。
迁移 011_chip_quality.sql 独立增加 chip_results.quality_status，区分有效测量和是否达标。

迁移 012_measurement_origin.sql 为 test_data 增加 entry_source。现有行保留 unknown，不猜录入方式；单录 manual、批量 bulk。测量统一视图保留原 source 键。数据安全仍由原样品及数值删除路径处理。

013_chip_import_operator.sql 为 chip_results 增加 operator。仅新提交显式填写，既有结果置空待核对。新增结果按来源文件行保留导入人和时间。

014_research_batch.sql 新增 research_profiles.batch_ref 存放实验批次。未填时保持空值，与样品序号 batch 分开。
