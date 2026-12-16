# 006 实施方案

## Parent Spec

[006 需求](spec.md)。项目负责人授权实施本轮必要架构，未授权直接提交或发布。以 main 4fac631 为基准。005 是独立设计输入，未假定业务规则通过评审。

## Constitution Check

| Article | Verdict | Notes |
|---|---|---|
| I | PASS | 核心只用现有 Python 标准库，前端沿用 ESLint。 |
| II | PASS | 功能模块内查询，HTTP 层不增加校验。 |
| III | PASS | test_data.py 控制单条与批量共用的写入校验。 |
| IV | PASS | 没有破坏性操作。测试使用临时库，不回填历史。 |
| V | PASS | 无表结构变化，不修改迁移。 |
| VI | PASS | 输入不明确抛 ValueError，沿用单条映射和逐行错误返回。 |
| VII | PASS | 固定字段及占位参数，不拼接用户数据。 |
| VIII | PASS | 业务无路径变更。测试在临时目录运行并恢复配置。 |
| IX | PASS | 基线 29 项通过。单笔、批量及分析路径补回归，修改后复跑。 |
| X | PASS | 用 Markdown 和现有工具记录状态，不引入新服务。 |
| XI | PASS | 原有入口、统一角色策略与默认开关不变。 |

## Technical Context / Architecture & Approach

1. PRODUCT 定义结果，PROJECT_STATUS 记录里程碑，ROADMAP 描述顺序，数据字典和分析规范负责语义。决策表用于登记未决项，具体任务仍在各规格目录。入口与贡献指南引用同一份规则。
2. 在 app/features/test_data.py 的同一事务中解析样品身份并写入。优先显式主键或 UID，多个输入必须相符。仅项目编号时最多读两行。获取写锁后再确认候选，防止校验与插入之间新增同项目样品。保留既有逐行错误合同。
3. frontend/src/types/testData.ts 修正导入结果类型，stores/testDataStore.ts 返回服务端结果，pages/TestDataPage.tsx 展示部分失败，提示只重试失败记录。
4. 复用 tests/smoke_test.py 做端点回归与真实双来源分析，增加针对样品身份的独立单测，并核对迁移前缀唯一性和 007、008 升级前后的历史数据。CI 对 PR 与 main 执行同一检查。前端保留原 lint 可见性，按历史违规位置建立可审查的增量基线。

### 产品级需求增补

在仓库根目录用 FRS.md 维护产品功能边界，以 FR-模块号.条目号标记每个目标行为。产品入口、开发入口和规格索引均引用同一文档。各功能规格继续拥有本次增量、合同和技术方案。更新配套的术语、分析及业务决策说明，避免把试点的完整配对和时间顺序变成全局条件。把全流程数据管理和日常分析明确为首要场景，区分产品能力和当前单机部署。沿用上方宪章检查，本次增补仅涉及文档。检查 14 个模块、唯一编号、验收覆盖、本地链接与两份 Agent 入口的一致性，再复跑冒烟。

## Data Model Changes / API Contracts

无迁移，不新建删除对象。参考[现有写入口变更](contracts/test-data.md)。沿用 GET viewer、POST operator、DELETE admin，关闭鉴权时保持原行为。

## Risks & Trade-offs

仅传项目编号的旧文件在多样品场景会失败。报告失败行并建议带 sample_uid，不对旧记录自动纠错。UID 的唯一性针对活动样品，不据此推断已删除样品。并行 MES 变更也可能扩展同一冒烟脚本，合并时保留两套验证。

## Testing Approach

基线运行 python3 tests/smoke_test.py，frontend 下 npm ci、npm run build、npm run lint。依据 AC-001 检查新文档与 004 证据，AC-002/003 测真实 HTTP、批量反馈和构建，AC-004 验证精确计数及新增 lint 检出。云端执行待 PR。
