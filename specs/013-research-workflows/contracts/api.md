# v1 接口

路径前缀 /api。GET 无副作用，POST 新建，错误遵守现有规则。按 sample_id 精确过滤。功能函数自行打开 db_session，GET 参数为 parse_qs 字典，POST 为 JSON 对象。前端由主负责人提供样品、操作人，组件均接收 {sampleId: number; operator: string}，以样品为 key，直接使用现有 apiClient。日期 ISO 带时区。详情由功能负责人补充示例。

- app/features/history.py 的 get_history(query)、add_history(payload)，GET/POST /research-history。GET 必传 sample_id，支持 chip_id、at、step_id，返回对象含 profiles、methods、plans、steps、chips、mes_steps 等数组。POST action=profile/method/plan/step，返回创建行。step 请求 sample_id, name, instruction, parameters 对象, performed_at, operator, request_uid，可加 chip_id、method_id。上述均为独立真实操作。profile、method、plan 带 expected_revision，初次 0。前端 HistoryPanel。
- app/features/spatial.py 的 get_spatial(query)、add_spatial(payload)，GET/POST /spatial。GET 必传 sample_id，支持 site_id、step_id、sample_step_id、chip_id、来源过滤，返回 maps、sites、observations 等数组。POST action=map/site/observation/revise 等，返回创建行。map 请求 sample_id,version,origin,orientation,unit,operator。site 请求 sample_id,map_id,layer,name,x,y,operator。前端 SpatialPanel。
- app/features/chips.py 的 get_chips(query)、create_chip(payload)、get_chip_results(chip_id,query)、preview_import(payload)、commit_import(payload)。沿用 005 contracts/api.md M2 的 GET/POST /chips、GET /chips/{id}/results、POST /chip-test-imports/preview 与 /chip-test-imports。create_chip 必填 sample_id,chip_uid,design,operator，位置待补可接受，允许后补映射及选测状态并保留历史。支持 005 合成 CSV 及可选 device_id、status、failed 等。前端 ChipPanel。
- GET /measurements 按 sample_id、source、metric_name、unit 筛选，返回 items 和 counts。GET /research-reports、GET /research-reports/{id}、POST /research-reports。报告按显式 sample_ids、指标单位、条件、研究问题和操作人独立保存，支持同时选取 Chip 结果及需要的证据范围。删除有新增影响时按 005 摘要复核。原始上传遵循 005 minimum-upload-fields。

### 阶段与联合报告

POST /research-reports 传 sample_ids（不重复正整数数组）、question、operator、metric_name、unit。source 为 manual、parsed、observation、chip。可传 since、until（带时区，左闭右开）。Chip 模式加 design、condition_key、channel、可选 device_id、selected_results（Chip 主键映射到结果主键），多候选不自动选。required_kinds 只含 inline、offline，evidence_metric 与 evidence_unit 限定证据指标，fab_parameter 指定需核对的实际参数名。previous_id 引用旧快照，新增和移除按参与身份记录。GET /research-reports 返回索引，GET /research-reports/{id} 读取快照。保留历史筛选条件、来源键、各样品统计和明确的排除原因，未选 Chip 不自动推断。证据必须经明确关联，按源记录、原图位置和版本去重。

### 安全与原件

GET /api/{实体}/{id}/delete-preview 增加 affected_counts、sample_ids、report_ids、impact_digest。有研究依赖必须用 X-Impact-Digest 复核，缺失或变化 409。记录对应快照并移除依赖报告，已删除报告返回 404。GET /api/performance-files/{id}/download 提供鉴权下载。未知测试时间为空，性能目录必填 test_type，表征包须确认 category。升级前端与服务端需同步。

### 统一测量与程序对照

GET /measurements?sample_id=... 逐条返回当前统计所用来源和版本、记录序号、归属、值和原件。POST /spatial 的 action=sequence 接收 operator、sample_id、map_id、program、program_version、mapping_ref、kind、pairs（每项 site_id、parsed_record_id、record_index）。依赖实际已解析且能定位到同一原件的记录、明确程序及人工确认的逐项对照。必须逐行核对，不能凭行数自动匹配。失败全部回滚。返回 observations 数组。

GET /api/samples/{id}/archive-status 为 viewer 按需核实三类来源的实际文件和独立归档摘要，汇总 live_files、verified、empty_archives 及核验失败明细。空档案不产生已核验文件。GET /api/summary 延续 data_count 并新增 measurement_counts、chip_count、chip_run_count、chip_result_count、research_report_count。GET /measurements 附 entry_source 区分既有未知、手录、批量和解析。

Chip 导入提交要求非空 operator。报告 source=parsed 只读取已核对单位及依据的当前批次表征，不直接将空单位当已知。可选 fab_method_id 与 fab_unit 限制相同工步定义版本和参数单位。fab_parameter 单独给出时只核对参数是否唯一存在，不能据此合并工艺统计。样品、原始档案、单个原件、性能目录删除须提交预览返回的 X-Impact-Digest，覆盖既有级联及研究记录。手录和表征出现关联时也必须携带摘要。空的旧实测时间或无时区的历史时间不参与限定时间的查询。

POST /spatial action=map 可用 template_id 复制定义。传 correction={site_id,name,x,y,layer,instance,cell,die_code,purpose,metric,reason} 时只能更正当前样品同版的一个点，要求新版本和理由，坐标系不变。所有旧关联留在原版，新点 geometry_json 记原版和更正依据。

profile 可显式填写 batch_ref。GET /project-handoff 延续 012 并增加 batch_ref、research_step_count、map_count、chip_count、run_count、pending_count。按最新修订统计待核验表征。终测轮次只用 chip_runs 记录，不从目录推测。
