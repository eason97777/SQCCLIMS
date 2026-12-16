# 已有测试数据写入合同

- POST /api/test-data 成功 201，输入歧义或冲突返回 400 和 error 文本。POST /api/test-data/bulk 仍接收 records 列表，返回 201 和 inserted、errors。启用鉴权时两者均需 operator 以上。无需修改路由。
- 提供正整数 sample_id（也接受整数字符串）或非空 sample_uid。两者及项目编号 sample_code 同时出现时须指向同一样品。旧输入只提供 sample_code 时须恰好命中一条。空标识按未传处理。禁止模糊匹配。
- 批次按输入顺序处理，错误中的 row 为从 1 开始的数据记录序号，不含 CSV 标题行。合法行仍写入，重试只传失败条目。CSV 列名用小写英文，不允许重复。项目编号与 UID 均按文本读取。例子使用虚构值。

```csv
sample_uid,test_name,metric_name,numeric_value,unit
SMP-2026-000001,resistance,Rs,12.5,ohm
```

```json
{"inserted":1,"errors":[{"row":2,"message":"项目编号对应多个样品，请提供 sample_id 或 sample_uid"}]}
```
