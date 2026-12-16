# 011 实施方案

按用户指定在 chore/codex-lead 的 8a789a6 上延续 [010](../010-codex-lead/spec.md)，见[管理需求](spec.md)。

## Constitution Check

| Article | Verdict | 依据 |
|---|---|---|
| I | PASS | 管理检查只用 Python 标准库。 |
| II | PASS | 脚本不依赖应用层。 |
| III | PASS | 不拆业务模块，角色按任务临时分工。 |
| IV | PASS | 不触碰真实数据，测试使用临时目录。 |
| V | PASS | 无迁移，编号与写入由主负责人统一管理。 |
| VI | PASS | 无路由或 HTTP 改动。 |
| VII | PASS | 无 SQL。 |
| VIII | PASS | 不读应用配置。 |
| IX | PASS | 改动前 45 项通过，组合后复跑统一验证。 |
| X | PASS | 沿用任务清单与 Git，按需开子任务，不建常驻调度服务。 |
| XI | PASS | 不变更认证、权限或沙箱。 |

## 设计与验证

保留 PROJECT_STATUS 一个在办交付项，在其 tasks.md 的可选 Subagents 表记录并行工作。以 .codex/agents 下的五个角色、仓库技能、管理手册、SDD 和 PR 模板统一分派。架构和评审只读，三类写入者各用独立工作树，主负责人保留共享写入权。规则限定当前委托，不增加系统权限。

scripts/dispatch.py 校验任务引用、基线、依赖、状态、分支及文件归属，可选对照实际 Git 工作树。tests/test_dispatch.py 先验证拒绝场景，再验证并行及只读核查。CI 通过已有 unittest 发现运行。检查只能检测可见差异，需人工复核未提交输入与组合行为。用合成任务演练失败和恢复，复核 TOML、技能、业务文件差异和统一门禁。
