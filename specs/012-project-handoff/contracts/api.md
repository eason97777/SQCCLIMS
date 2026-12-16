# 交接契约 v1

GET /api/project-handoff 无参数，认证启用时最低 viewer，无效凭据 401。返回 200 JSON 数组，空库为 []。按 sample_code、batch、sample_id 升序，每个样品一行，不截断。筛选在客户端进行，沿用全库角色权限。

- sample_id 为 samples.id（整数）。sample_code、sample_uid、sample_display_code、name、category、batch 为当前样品字符串字段。batch 是样品序号。
- linked_count 为 submitted 且有 completion=1 工步凭证的记录数，unlinked_count 为其余 submitted，draft_count 仅计 draft。未关联不等于工艺异常。
- raw_count 为 raw_data 档案数，raw_file_count 为所属 raw_data_files 行数，characterization_count 为 characterization_files 行数，manual_count 为 test_data 行数（含导入），performance_count 为 performance_datasets 目录数。均为非负整数，无数据为 0，包含空档案，不把解析行或目录计成测试轮次。不得返回存储路径。
- 表征与数值展开时按 sample_id 使用现有 getCharacterizationFiles、getTestData，最多各 1000 条。复用 saveCharacterizationFile 下载。档案跳转 /raw-data?sample_id=整数，现有列表最多 500 项，保留原来源分派。权限、错误沿用原入口。

### AC-003 文件回查

GET /api/characterization-files/{id}/download 与 /api/raw-data-files/{id}/download 使用现有 viewer 权限并原样返回文件字节。Content-Disposition 用 ASCII 回退名和 UTF-8 filename* 表达中文原名。前端走携带现有凭据的下载请求。非法或重复 sample_id 必须提示，不能自动展示全部样品。
