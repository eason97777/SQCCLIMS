# 012 任务与交接

基线 0a32a89 · 负责人 Codex · feat/project-handoff · 无迁移。HANDOFF 仅核查，HANDVIEW 对应核查确认的终测前缺口。

- [x] T001 核查场景 I，复现总览缺口，核定 v1 及排除范围。FR-001 至 003。
- [x] T002 在临时库和冒烟中建立红灯用例。依赖 T001，AC-001 至 003。
- [x] T003 实现只读聚合。依赖 T002，FR-001、002。
- [x] T004 实现交接面板、按样品复用记录。依赖 T002，FR-001 至 003。
- [x] T005 接入 HTTP 及原始档案范围，组合复测。依赖 T003、T004，AC-001 至 003。
- [x] T006 独立复核归属、计数、权限和回归。依赖 T005，AC-001 至 003。
- [x] T007 更新技术参考、交接与 Unreleased，运行完整门禁。依赖 T006，NFR-001。

## Subagents

Base: 0a32a89cff3c9df5caee3ae4b40db5468d976850

| Task | Role | State | Needs | Branch | Files | Evidence |
|---|---|---|---|---|---|---|
| T001 | architect | accepted | - | - | - | v1 现状核查 |
| T003 | backend | accepted | T001 | feat/handoff-query | app/features/summary.py | 两例通过 |
| T004 | frontend | accepted | T001 | feat/handoff-panel | frontend/src/pages/DashboardPage.tsx,frontend/src/components/ProjectHandoff.tsx,frontend/src/components/ProjectHandoff.css,frontend/src/api/dashboardApi.ts,frontend/src/types/dashboard.ts | 构建及增量 lint 通过 |
| T006 | reviewer | accepted | T003,T004 | - | - | 三处意见已复核 |

## 记录

主负责人管理 T002、T005、T007。派发实现前必须复现 T002。独立工作树别名 query、panel，契约 v1。

### HANDOFF 核查（T001，architect 和主负责人）

基线 0a32a89。临时库依次建 B、A 两项目同名 demo、序号 01，每件创建 5 条 CD 值 0 至 4 nm。期望从总览分别找出两件及其来源。summary.get_summary 只有 8 条 recent_data，没有分项目清单。test_data.get_test_data 按 ID 查回 5 条，processing.run_processing 按单件 stats 得均值 2 nm。核查和实现分开登记为 HANDOFF 与 HANDVIEW。未用实验数据。

| 产品条目 | 基线证据与缺口 |
|---|---|
| FR-01.1、01.3、01.4 | samples.py 可区分样品，DashboardPage 缺选定项目与样品交接。HANDVIEW 补部分，项目目的、设计版本与批次待建模。 |
| FR-01.2 | MES 路线按样品读取，异路线调整未验证，留 ROUTE。 |
| FR-12.1、12.5 | RawDataPage 只读类型参数。数值、表征及档案已有样品查询，缺同一交接入口。HANDVIEW 补此段。时间范围与工步、地图、Chip 联查仍开放。 |
| FR-12.2、12.3 | visualization.py 有图表生成，图例、多图联动、导出与原件回查未逐条验证。留 SOURCE。 |
| FR-12.4 | 全库计数和有限列表口径不同。HANDVIEW 补来源计数。独立测点、轮次、Chip 和入选分母留 COUNT 和 005。 |
| FR-13.1、13.2、13.3、13.4 | processing.py 仅支持全库或单样品和指标，缺问题、可比条件和入选分母。依赖 005 M2–M4 及 D01–D05。 |
| FR-13.5、13.6、13.7 | 已保存单次结果及解析批次。缺多样品条件回放、新增与缺失核对、完整输入版本和终测后联合分析。后续按同一范围生成独立结果并验证旧报告不变。场景 I 未整体验收。 |

T002 · python3 -m unittest discover -s tests -p 'test_project_handoff.py' 两例因缺 get_project_handoff 失败，冒烟新增 GET 返回 404。原版命令因沙箱禁止 TCP bind 停在 free_port。临时内存 HTTP 传输连接真实 AppHandler，保留用例和断言，基线 45 项通过，增加用例后 3 处 404。

T003（query）、T004（panel）· 独立工作树按 v1 交回，dispatch --audit 核对独占路径，主负责人审阅后组合。T003 两项测试转绿。T004 分树构建和增量 lint 通过。两树原 TCP 冒烟均受限，内存传输各 45 项通过。

T005 · 临时 React 内存路由测试复现 /raw-data?sample_id=2 发出无过滤请求。范围初始化后首请求携带 sample_id，旧性能地址保留过滤，错误编号不发请求。启用权限时原始下载原先未携带凭据，改用现有 downloadRawDataFile。新增中文文件名回查冒烟在表征下载出现 400，统一响应头编码后，表征和原始文件名与内容均通过。组合 51 项内存 HTTP、构建和增量 lint 通过。

T006 · review 独立复核后提出三处意见。修正 EVID3 行，恢复 CHIP2 前置；延迟样品 A 详情，切到 B 再放行，复现 A 反向覆盖后增加选择序号并移除重复加载，复测 B 保持；档案列表达到 500 项提示可能截断。三项复审通过。

### T007 交接与回放

- 在临时库运行 python3 -m unittest discover -s tests -p 'test_*.py'，18 项通过。test_project_handoff.py 覆盖空库、跨项目同名、同项目不同序号、零记录与 1001 条全量统计。tests/smoke_test.py 另核对重解析、后补目录与文件、工步状态、权限和中文原件。
- React 内存路由加临时 DOM 替身验证交互。以 A/01、A/02、B/01 为样品，只给 B/01 留未绑定记录。打开 /?project=A&sample=01，展开 A/01 数值和表征，应能看到 0 nm 和原名。加入项目 B 再选待核对，只余 B/01。故意给 B 返回 A 的数据时提示不符。重置恢复 3 项。档案地址首请求带样品条件，重复编号、无效编号和已删除样品不显示其他样品。仍需真实浏览器回放。
- frontend 下 npm run build 通过（主包大于 500 kB 提示），npm run lint:check 22 个已有错误，新增 0。python3 scripts/release.py check、迁移历史 --migration-base 0a32a89、跟踪文件及暂存差异检查通过。
- 阻塞在真实 TCP 验证。python3 tests/smoke_test.py 与 python3 scripts/verify.py 均在 free_port 绑定本地端口收到 PermissionError。临时内存传输替代后 51 项冒烟通过，未覆盖 TCP 和进程启动。允许监听的环境复跑上述两条命令后再转待评审。未验证远端 CI、Windows 和生产实验数据。撤回前后端版本即可停用本次只读入口，无数据迁移。


2026-12-17 更新。上述早期 TCP 阻塞已在 014 整合树解除，正式检查和浏览器测试记录见[验证报告](../../docs/VERIFICATION.md)。
