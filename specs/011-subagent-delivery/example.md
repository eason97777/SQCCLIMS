# 分派演练 · 合成数据，不代表已执行或批准的产品任务
- [x] T001 Contract
- [ ] T002 Red test and integrated rerun
- [ ] T003 Backend
- [ ] T004 UI
- [ ] T005 Review

## Subagents

Base: 8a789a6f8b7d8a476d3c4553ea8f9d86ee013a6f

| Task | Role | State | Needs | Branch | Files | Evidence |
|---|---|---|---|---|---|---|
| T001 | architect | accepted | - | - | - | contract v1 |
| T002 | tester | accepted | T001 | chore/test | tests/test_demo.py | red on baseline |
| T003 | backend | running | T002 | feat/api | app/features/demo.py | - |
| T004 | frontend | running | T002 | feat/ui | frontend/src/demo.ts | - |
| T005 | reviewer | queued | T003,T004 | - | - | - |

## Notes

分支名与文件均为示例。T002 接收的是测试证据，业务仍须验证。T003、T004 可并行，T005 等两者均经主负责人接收后再评审组合结果。
