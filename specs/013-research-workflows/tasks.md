# 013 任务与核查

主负责人 Codex，基线 0a32a89，分支 feat/research-workflows，组合 012。依赖 005 M1、006、007、004 列表。子任务基线为 main，读取 delivery 的契约与测试。

- [x] T001 核对全部产品 FR 及已明确范围，检查已有工作树，复测基线。NFR-001。
- [x] T002 主负责人先复现各模块缺口，冻结 v1 契约与编号。依赖 T001。
- [x] T003 history 实现履历和调整。依赖 T002，FR-001。
- [x] T004 spatial 实现地图及表征。依赖 T002，FR-002。
- [x] T005 chips 实现实物与各轮导入。依赖 T002，FR-003。
- [x] T006 historyui 履历面板，依赖 T003。
- [x] T007 spatialui 地图及证据入口，依赖 T004。
- [x] T008 chipsui 测试记录和预览，依赖 T005。
- [x] T009 主负责人实现报告和来源治理。依赖 T002，FR-004 至 005。
- [x] T013 reportsui 阶段及联合报告交互，依赖 T005 与 T009 报告接口，AC-004。
- [x] T014 researchtests 场景回放和反例，依赖 T003、004、005，AC-001 至 005。
- [x] T015 measureui 统一测量、导出与程序顺序映射，依赖 T004、T009，AC-002。
- [x] T010 主负责人组合路由、迁移和全场景测试。依赖 T003 至 T009 和 T013 至 T015。
- [x] T011 独立组合复核及修正。依赖 T010。
- [x] T012 统一验证与交接，记录未验证项。依赖 T011。

## Subagents

Base: 0a32a89cff3c9df5caee3ae4b40db5468d976850

| Task | Role | State | Needs | Branch | Files | Evidence |
|---|---|---|---|---|---|---|
| T003 | backend | accepted | - | feat/research-history | app/features/history.py | 版本与并发用例通过 |
| T004 | backend | accepted | - | feat/research-spatial | app/features/spatial.py | 修订及交集用例通过 |
| T005 | backend | accepted | - | feat/research-chips | app/features/chips.py | 导入和复测用例通过 |
| T006 | frontend | accepted | T003 | feat/research-historyui | frontend/src/components/HistoryPanel.tsx,frontend/src/components/HistoryPanel.css | 构建与增量检查通过 |
| T007 | frontend | accepted | T004 | feat/research-spatialui | frontend/src/components/SpatialPanel.tsx,frontend/src/components/SpatialPanel.css | 构建与组件测试通过 |
| T008 | frontend | accepted | T005 | feat/research-chipsui | frontend/src/components/ChipPanel.tsx,frontend/src/components/ChipPanel.css | 构建与增量检查通过 |
| T013 | frontend | accepted | T005 | feat/research-reportsui | frontend/src/components/ReportPanel.tsx,frontend/src/components/ReportPanel.css | 构建与交互测试通过 |
| T014 | tester | accepted | T003,T004,T005 | feat/research-researchtests | tests/test_scenarios.py | 归属更正修复后七项通过 |
| T015 | frontend | accepted | T004 | feat/research-measureui | frontend/src/components/MeasurementPanel.tsx,frontend/src/components/MeasurementPanel.css | 构建与交互测试通过 |
| T011 | reviewer | accepted | T006,T007,T008,T013,T014,T015 | - | - | review13 复审通过 |

## 实施记录

T001 · 012 组合基线冒烟 TCP bind 受限，内存 HTTP 51 项通过。合成数据已获许可，不替代 D01 至 D05 业务确认。

T002 · tests/test_research.py 五例基线失败，履历、地图、Chip、报告模块缺失，混合单位 QC 未拒绝。实现前红灯已确认。

T003–T008、T013–T015 · 逐树校验独占路径并接收，主负责人整合。未在工作分支自动提交。T014 独立反例证实更正 Chip 归属时旧证据被新报告误用。更正改为新增 pending 修订并保留旧报告，确认、撤回和 7 项场景测试通过。

T009–T010 · tests/test_research.py 先复现名称必填、混合单位、旧映射和报告缺口。tests/smoke_test.py 新场景先在 chips 返回 404，接入路由后 61 项通过内存 HTTP。人工复用映射时必须逐行核对，未知时间、分类、单位和缺陷不推断。

T011 · 独立评审 review13 提出的旧删除摘要未失效、未知分类预选、跨片更正后撤回、项目字段被空值覆盖、无时区时间、旧解析版本、导入人及参数可比性均已修正并复审。后续补充实验批次、同名测点单点更正、009 升级到 014、重解析后的交接计数，有对应回归。

T012 · [产品验收与实操](acceptance.md)。python3 tests/smoke_test.py 和 python3 scripts/verify.py 在 sandbox 的 TCP bind 停止。临时内存 HTTP 复跑 61 项，通过真实处理器与原断言，未覆盖 TCP 和子进程生命周期。独立运行 python3 -m unittest discover -s tests -p 'test_*.py' 39 项通过。前端 build 和 lint:check 通过，22 个既有错误，无新增。主包有 500 kB 提示。模拟库生成、生产包静态导入、迁移校验、暂存差异检查、真实后端样例响应与五个 React 面板的内存 DOM 交互均通过。未完成真实浏览器、远端 CI、Windows 和实验室业务验收。不将模拟口径列为既定业务规则。


2026-12-17 更新。上述早期 TCP 阻塞已在 014 整合树解除，正式检查和浏览器测试记录见[验证报告](../../docs/VERIFICATION.md)。
