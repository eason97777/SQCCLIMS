# 既有接口的可靠性约定

- POST /api/raw-data/{id}/parse 沿用原响应。任务日志记录解析器实际声明的版本。GET /api/processing-jobs 及 GET /api/parsed-data 可对照。
- POST /api/process 沿用原请求和输出，result_json 增加参与分析的解析批次信息。按同一样品、原始档案、文件 ID 取最后成功写入的批次。缺乏可靠文件定位的成功旧批次保留并列明。单独上传的文件和手录值保持独立，不能用数值或摘要猜测实物身份。原始解析历史仍可从详情逐批查询。
- DELETE /api/samples/{id}、/api/raw-data/{id}、/api/raw-data-files/{id}、/api/characterization-files/{id}、/api/performance-datasets/{id} 缺必要归档、校验不符或快照失败时抛 ConflictError（409）。模板工步删除也要求先取得备份。源记录不变，不清理活动文件。成功响应、已有预览和权限约定保持。
- 既有 GET、POST、DELETE 保持 viewer、operator、admin 下限，权限关闭时不加额外登录步骤。新增检查只影响被操作对象，不对全部历史文件做在线扫描。
