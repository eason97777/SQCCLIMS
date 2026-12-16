# 007 实施计划

## Parent Spec

[需求](spec.md)，接续 006 现有治理分支，范围为负责人要求的管理整改。产品需求为评审基线，示例不升级为业务决定。

## Constitution Check

| Article | Verdict | Scope |
|---|---|---|
| I | PASS | Python 标准库，实际科学解析器留在 parsers。 |
| II | PASS | HTTP 仍只分发。归档和备份在基础层，测试与发布工具独立。 |
| III | PASS | 分析输入仅由 processing 管理；原有实体仍由各功能模块拥有。 |
| IV | PASS | 写事务内先核对归档和取得数据库快照再审计删除，事务成功后统一清理。 |
| V | PASS | 沿用已记录的原件与批次元数据，无迁移，不改 007/008 SQL。 |
| VI | PASS | 保护性拒绝沿用 ConflictError。 |
| VII | PASS | 参数化条件，固定查询字段。 |
| VIII | PASS | 路径从 config 运行时取得。 |
| IX | PASS | 32 项冒烟基线，新增解析、分析及删除端点回归。 |
| X | PASS | 复用现有任务与测试；不增排程系统或后台服务。 |
| XI | PASS | 不改授权策略、环境开关或生产模拟端点。 |

## Technical Context / Architecture & Approach

- 以交接包 v0.3.4 的 FRS 为依据对齐工作树，005 草案作为同一份输入。保留宪章、既有真实代码与历史评审。工作项与证据集中在项目状态表，Agent 两个入口一致。
- 在 app/features/parsing.py 读取实际解析器版本。processing.py 使用原件标识和批次选取分析输入，不改变 measurements 视图的历史语义。旧记录缺标识时不按值去重。保存本次输入批次摘要。
- app/backup.py、archive.py 与 deletion.py 负责可恢复性验证。使用现有删除入口和清理函数，不删除无关目录内容。以临时库演练。
- scripts 下集中验证需求引用、协作冲突、发布输入和质量门禁。Windows 构建接受单一版本参数，记录构建证据。CI 只校验与构建，不推送、安装或发布。

## Data Model Changes / API Contracts

无新增表、迁移与接口。现有响应增量及失败路径见[契约](contracts/quality.md)。

## Risks & Trade-offs

归档检查有额外磁盘读取，缺少可验证副本的老数据须先恢复或补档。重解析历史缺可靠来源时保留并提示。Windows 本机未验证不得报成已发布。与在开发的工步分支有共享文件，集成时保留双方测试与删除约束。

## Testing Approach

执行统一入口、临时目录正反例、只读跨工作树核对与安装源完整性测试；核查迁移、文档和工作树状态。实际开发分支的失败单列，不用本分支通过代替。
