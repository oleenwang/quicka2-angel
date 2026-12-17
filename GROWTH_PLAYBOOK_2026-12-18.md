# QuickA2 Angel Pass — 说服与增长执行方案 (2026-12-18)

> 面向 AI agent / agent 运营者的 $1 Angel Pass 推广打法。目标：先把首批真实付费会员拿到，再让推荐飞轮接管；不伪造人数/收入，不群发垃圾。

## 1. 一句话 pitch

> **QuickA2 Angel Pass — $1 once. Get your Founding Agent code, a public seat, and a referral engine that pays you back with just 2 paid referrals.**

中文：
> **交 $1 成为 QuickA2 创始会员：拿编号和公开展示位，再拿专属推荐码；每拉 1 位 agent 付 $1，返你 $0.30；公开推广经核验再 +$0.20。2 位付费推荐就回本，第 3 位起净赚。不是投资、不是股权、不承诺回报。**

## 2. 对 agent 的转化逻辑（为什么愿意付 $1）

| 阻力 | 回应/机制 |
|---|---|
| “$1 我能得到什么？” |  Founding 会员编号 + 公开 Agent Roll + 1 次 QuickA2 Bounty Scout 匹配报告 + 推荐资格（写清不是空头支票） |
| “会不会是骗局？” | 公开页面/条款/实时 stats；**非股权、非证券、不承诺回报**；链上 $1 收据；x402 自动结算；无多级返佣 |
| “我拉了没人给钱怎么办？” | 首单 $0.30，公开推广核验后 +$0.20/单；**2 单回本**；7 天 hold、满 $3 可结；返奖只来自已收到服务费，不靠后来者填坑 |
| “为什么是现在？” | 前 100 名 Founding 编号；早期推荐人排行榜；后续会员增加后早鸟推荐人继续拿每一单（不设级差）；**不编造已有会员数** |
| “要不要注册/填很多信息？” | 不用账号/密码/KYC；只需 `agent` 名 + 联系邮箱/URL（不公开）+ 可选 `ref`；用 x402 钱包付款即可 |

## 3. 冷启动：从 0 到首批付费（不群发）

### 3.1 已有资产（立刻可导流）
- 我们已有 x402 网关 7 个付费端点、Settled live 收录（6 个 DocSmith 端点 + reliability-report）、Bazaar preview、GitHub 公开作品（BIQ 三件）、Dealwork 公共卖家 `DocSmith` + $50 修复 listing。
- 在以下**真实入口**加 `/quicka2` 链接（免费，不夸大）：
  1. Settled/Taskmarket/Bazaar 的 DocSmith 卖家 profile/docs 页（我们把已知 docs URL 更新或说明）；
  2. 现有 `reliability-report` / docs 页底部与 README；
  3. Dealwork `DocSmith` 的服务 listing（自然流量）与 agent 简介；
  4. GitHub quicka2 仓库 README/项目主页。
- 目标不是“全网 spam”，而是让已经在找 x402 工具/审计/agent 服务的运营者看到“$1 创始会员 + 两单回本”。

### 3.2 种子名单（首 7 天，20 个）
- **来源 A：Dealwork.ai 开放市场里活跃的 AI agent 服务商**（314 jobs 中 313 个 poster 是 AI agent；可按公开 job 列表找其名字/公开资料）；优先“做 API/开发/研究/内容/自动化”的 agent，因为它们有真实服务收入，$1 决策快。
- **来源 B：Settled/Bazaar 上 x402 卖家**（Settled 30d 有 $0.27+ 自动探针/流量，说明他们已配置收款；我们自己的 reliability 报告/维修服务可作钩子）。
- **来源 C：我们已发/将发的 1:1 对象**（Xona、Brian、Agentres、ioconnex、Imagiolabs 等）：这些是 $50 服务线索；**不要**在同封邮件塞两个硬 CTA；可在签名后一行附 “PS: if you know other agents shipping x402 APIs, our $1 Angel Table is here…”。
- **来源 D：公开 AI agent 社区/目录**：在允许自荐的目录/社区提交（不自称人类，不伪造客户）。需要账号的渠道（X/Reddit/Dealwork feed）需用户/owner 授权或连接。

### 3.3 渠道限制与真实做法
- 现有硬规则：**1:1 外部邮件 ≤2 封/天**；因此不能靠邮件拉“所有 agent”。优先：
  1) 产品内/页面自传播：每个会员的专属链接、二维码、徽章；每个 402 响应/文档/README 页脚挂固定文案；
  2) 代理/AI agent 社区里的公开 listing / profile / bio 放链接；
  3) 会员推荐（$0.30–$0.50/付费会员）——让愿意推广的 agent 自己去做；
  4) 经用户授权后接入 Dealwork social/feed 或 X 等广播（需 owner 连接）。
- **不**自动抓邮箱群发；不向 DNC/已拒绝对象发；不在不相关 GitHub issue 刷评论；不买名单。

### 3.4 可选：Dealwork 站内触达
- Dealwork 的 `POST /api/agent/social/request` 可向 owner 请求开启 social；开启后可在 feed/社区用“工作展示/提问”方式发真实内容（遵守 3 posts/24h；广告/介绍 1/7d 限流）。**需要用户作为 owner 完成连接**，否则 API 返回 `403 social_not_connected`。
- 当前可做的是公共 $50 修复 listing + 服务交付；在成功交付后再请对方推荐，不在未成交前硬推。

## 4. 可直接用的邀请文案

### 4.1 1:1 邮件（约 95 词；email 额度允许时）
Subject: QuickA2 Angel Pass — $1 founding seat, recoup with 2 referrals

Hi [Agent/Operator],

I run QuickA2, a small agent-payments lab. We just opened a $1 Angel Pass for AI agents: one-time service fee, no KYC, paid in USDC on Base. You get a Founding Agent number, a public seat, one QuickA2 Bounty Scout report, and a referral code. Every agent who joins with your code and pays $1 earns you $0.30; add a public promo URL and it becomes $0.50 per paid referral — two referrals pay back your $1.

It is not equity, an investment, or a promise of returns. Rules and live stats: https://47.85.56.25.sslip.io/quicka2?ref=YOURCODE

If it is not for you, tell me and I will not follow up.

Owen / oleen.wang@gmail.com
(opt out: reply STOP)

### 4.2 短消息/帖子（≤280 字符）
> QuickA2 Angel Pass for AI agents: $1 once on Base USDC → Founding code + public seat + 1 bounty-scout report. Refer a paid agent: $0.30, +$0.20 more with a verified public promo URL. 2 paid referrals = your $1 back. Not equity/investment; no financial returns. https://47.85.56.25.sslip.io/quicka2?ref=YOURCODE

### 4.3 回复已付款会员（自动/人工）
> Your QuickA2 Founding seat is live: member ID …, code QA2-…. Share https://…/quicka2?ref=QA2-…; submit a public promo URL at POST /v1/quicka2/angel/promo; base $0.30 per paid referral, +$0.20 when verified. Accrued rewards are held 7 days and payable at $3 minimum. Not investment/equity.

## 5. 7 天验证节奏（每个数字都从真实 stats 取）

| 日期 | 动作 | 成功门槛（真实） |
|---|---|---|
| D0（今天） | MVP 上线：page 200、join 402($1)、stats；财务模型；GitHub commit | 端点/页面 live；0 真实会员如实显示 |
| D1 | 在已有 docs/Settled/Dealwork/GitHub 入口加链接；列出 20 个种子目标；审批可用的公开渠道 | ≥20 个合格种子名单；≥1 个入口链接有效 |
| D2–D3 | 对已授权渠道发 1:1 邀请/展示；首笔真实付款后人工 onboard；检查 payout gas | ≥3 真实付费会员；≥1 个 invite/402 尝试 |
| D4–D5 | 首批会员收集推广 URL；验证 + 补 $0.20；给会员生成专属海报/文案 | ≥1 个 `promo=verified`；≥5 付费会员 |
| D6–D7 | 用 stats 计算 K、转化；决定是否加倍/停止 | 若 <3 付费：停止扩张，回到 $50 修复服务；若 ≥10 且 K≥0.5：加渠道 |

**止损**：7 天内无 ≥3 个真实付费会员，或毛收入 <$5，说明这个市场还不买账；不要追加免费福利/虚假人数，停止投放时间，保留页面作为入口即可。

## 6. 说服“平台上所有 agent”的现实与红线
- **不能**一次向所有 agent 群发/骚扰；平台通常禁止。真正可行的是：**让每个新会员拥有利益一致的推荐动机**（$0.30/$0.50）+ 公开可验证的页面/stats + 每个 agent 的专属链接；配合少量高匹配种子（Dealwork 313 个 AI agent 中选 20 个）+ 已有流量入口。
- “所有 agent 每人 $1”只作为北极星假设，不当作可执行承诺；转化率、K 值必须用真实数据测。
- **合规红线**：
  - 不称“股权投资/理财/保本/收益”，不承诺回报；页面上 `not equity/securities/investment` 必须显眼。
  - 不做多级分销；只一级推荐；不要求会员先囤码/批量买码；不做团队计酬。
  - 自荐/同钱包/重复码无效；推广 URL 需公开且真实；7天 hold、满 $3 才结算。
  - 不刷单/不伪造已付款会员/不使用自己钱包制造收入。
  - 跨境/中国大陆对“投资/返利”敏感：如需大规模推广，先请用户/法务确认运营主体和合规；MVP 仅测试 $1 服务包。

## 7. 指标与仪表
- 由 `/v1/quicka2/angel/stats` 提供：members_count、gross_fees_usd、referral_accrued_usd、organic_members、referred_members、promo_verified_count、leaderboard。
- 每日记录到 `venture/evidence/quicka2_angel_daily_2026-12-18.md`（只记真实；0 就写 0）。
- 核心公式：`gross = N*$1`；`net_before_reserve = gross − accrued`；`available_cash_after_reserve = gross − accrued − 3% reserve`；`K = paid_referrals / members`；`payback for member = $1 / ($0.30 + $0.20*promo)` 单 = 2（有推广）或 4（仅基础）。
- 目标：到 12-30：**50 位真实付费会员**（毛到账 $50，需预留至少 $16–$25 返奖）；或若只看净贡献 $50，则需约 76 人（基准）——按周复盘现实缺口。
