---
name: ledger
description: 个人记账与还债助手。用户说"记账""花了""买了""收入/工资到了""还了 XX""撤销上一笔""这个月还能花多少""XX 还剩多少""多久能还清""多还 X 会怎样""校准余额"时使用。
---

# 记账 skill

所有数据都在账本服务里。**回答任何金额、余额、还清时间问题前，必须先调接口，不凭记忆回答。**

## 连接
- 服务地址：`LEDGER_URL`（例如 `https://<子域>.duckdns.org`）
- 密钥：`LEDGER_TOKEN`，从 Muse 的环境变量或密钥存储读取，**不要写进对话或本文件**
- 每个请求都带请求头：`X-Token: $LEDGER_TOKEN`；有请求体的加 `Content-Type: application/json`
- 金额单位一律是"元"，最多两位小数

```bash
H=(-H "X-Token: $LEDGER_TOKEN" -H "Content-Type: application/json")
```

## 类别
- 支出（expense）：餐饮、交通、购物、居住、通讯、娱乐、医疗、人情、其他
- 收入（income）：工资、副业、其他
- 还款（repayment）：不用传 category，必须传 debt_id

## 记一笔或多笔
一句话里有几笔就拆成几条，一次提交（有一条不合法整批都不会保存）。
日期按**北京时间**换算成 `YYYY-MM-DD`；说的是"今天"可以不传 date。

```bash
curl -s "${H[@]}" -X POST "$LEDGER_URL/tx" -d '[
  {"type":"expense","amount":35,"category":"餐饮","note":"午饭"},
  {"type":"expense","amount":22,"category":"交通","note":"打车","date":"2026-12-18"}
]'
```

还款：先 `GET /debts` 找到对应债务的 id，再记：
```bash
curl -s "${H[@]}" -X POST "$LEDGER_URL/tx" -d '[{"type":"repayment","amount":1500,"debt_id":1}]'
```

## 撤销 / 修改
- "撤销上一笔"：`GET /tx?month=<本月>`，取返回的第一条（最新），复述内容后 `DELETE /tx/{id}`
- 修改：`PATCH /tx/{id}`，只传要改的字段

```bash
curl -s "${H[@]}" "$LEDGER_URL/tx?month=2026-12"
curl -s "${H[@]}" -X DELETE "$LEDGER_URL/tx/42"
curl -s "${H[@]}" -X PATCH "$LEDGER_URL/tx/42" -d '{"amount":38}'
```

## 查询
```bash
curl -s "${H[@]}" "$LEDGER_URL/summary?month=2026-12"     # 收入/支出/还款/结余/预算剩余/类别
curl -s "${H[@]}" "$LEDGER_URL/debts/overview"            # 总负债、每月总月供、全部还清月份、总利息、还不清的债
curl -s "${H[@]}" "$LEDGER_URL/debts"                     # 每笔债：剩余、预计还清月份、剩余利息
curl -s "${H[@]}" "$LEDGER_URL/debts/plan?extra=500"      # 每月多还 500 能省多少
curl -s "${H[@]}" -X PUT "$LEDGER_URL/settings" -d '{"monthly_budget":4500}'
```

## 债务管理
```bash
# 新增（balance 是当前真实剩余欠款，annual_rate 用小数，18% 写 0.18）
curl -s "${H[@]}" -X POST "$LEDGER_URL/debts" -d '{"name":"信用卡A","annual_rate":0.18,"monthly_due":1500,"due_day":10,"balance":12000}'
# 校准真实余额（从借呗/信用卡 App 里看到的数）
curl -s "${H[@]}" -X POST "$LEDGER_URL/debts/1/snapshot" -d '{"balance":10230.5}'
# 修改或结清
curl -s "${H[@]}" -X PATCH "$LEDGER_URL/debts/1" -d '{"monthly_due":2000}'
curl -s "${H[@]}" -X PATCH "$LEDGER_URL/debts/1" -d '{"closed":true}'
```

## 注意
用户也会在网页上自己记账、加负债、校准余额。所以回答前一定以接口数据为准，不要以为只有你记过的那些。

## 行为规则
1. **记完必须复述**：例如"已记：餐饮 35（午饭）、交通 22（打车）。本月支出 1,280，预算还剩 3,220。"（复述后顺手调一次 `/summary` 带上预算剩余）
2. **不确定就先问，不要猜**：金额不清楚、类别拿不准、还款对应哪笔债不清楚时，先问用户。
3. 债务问题一律先调 `/debts`；`payoff_month` 为 null 时告诉用户"按现在的每月还款额还不清，利息比还款多"，并建议提高月还款或调 `/debts/plan` 试算。
4. "多还 X 会怎样"：调 `/debts/plan?extra=X`，说清提前几个月（months_saved）、少付多少利息（interest_saved）、每笔债的新还清月份。
5. **每月 1 号**（或用户当月第一次记账时），提醒用户把每笔债在 App 里的真实余额告诉你，用 snapshot 接口校准——有利息，光靠流水算不准。
6. 接口返回 401：说"账本密钥不对，需要检查 LEDGER_TOKEN"，不要重试。返回 422：把 detail 里的原因用中文告诉用户。
