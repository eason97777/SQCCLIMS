# 010 单主负责人实施方案

[管理需求](spec.md) · 从 main 0a32a89 开始。

## Constitution Check

| Article | Verdict | 依据 |
|---|---|---|
| I | PASS | 管理检查仅用 Python 标准库。 |
| II | PASS | 独立脚本，不引入应用依赖。 |
| III | PASS | 无领域和路由变更。 |
| IV | PASS | 只读任务表，不操作实验数据。 |
| V | PASS | 无迁移。 |
| VI | PASS | 无 HTTP 变更。 |
| VII | PASS | 无 SQL。 |
| VIII | PASS | 不读应用配置。 |
| IX | PASS | 基线 45 项通过，变更后复跑冒烟及统一检查。 |
| X | PASS | 复用 Markdown 表及既有交付测试，不设第二套任务系统。 |
| XI | PASS | 认证与角色保持不变。 |

## 设计与验证

先核对 main 与集成树，更新 PROJECT_STATUS 的依赖及合入记录。MANAGEMENT 作为运行手册，AGENTS 和 CLAUDE 同步指向本仓库技能。保留 SDD、现有决策表及质量检查。更新 README、贡献指南与变更记录。

将 tests/test_delivery.py 的表格检查提取到 scripts/lead.py，同一解析供本地只读查询和 CI 使用。仅给出候选，不判定业务已批准。测试非法状态、依赖、顺序、恢复、角色和异常表格。核对产品文件无差异。风险是表格与 Git 脱节，恢复时仍须核实提交和未提交工作树。

保留 SDD 顺序。在 MANAGEMENT.md 定义关键业务改动的 TDD 规则，同步主负责人技能、仓库入口、开发流程、方案、任务与 PR 模板。将冒烟基线移至模板开头，按行为记录测试证据。对照关键行为、基线已满足和纯文档三种情形核验，再跑技能校验及原有门禁。
