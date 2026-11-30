# 业务模块与边界测试

领域 `AI/ML` · 子方向 `搜索与推荐`。

## 功能模块

| 编号 | 业务子包 | 职责 | 核心文件 | 测试 |
|---|---|---|---|---|
| M1 | commute_profile | 隔夜泊位申请约束与归一化 | `src/baypass/commute_profile/parsing.py` | `tests/test_commute_profile.py` |
| M2 | garage_calendar | 按查询时间重建版本与隔离脏行 | `src/baypass/garage_calendar/mapping.py` | `tests/test_garage_calendar.py` |
| M3 | access_recall | 关键词和业务结构多路检索 | `src/baypass/access_recall/matching.py` | `tests/test_access_recall.py` |
| M4 | overnight_access | 业务硬约束与裁决理由 | `src/baypass/overnight_access/rules.py` | `tests/test_overnight_access.py` |
| M5 | monthly_value | 业务价值重排和结果摘要 | `src/baypass/monthly_value/scoring.py` | `tests/test_monthly_value.py` |
| M6 | parking_reconcile | 批内守恒、基线对比与结果复核 | `src/baypass/parking_reconcile/metrics.py` | `tests/test_parking_reconcile.py` |
| M7 | verification_plan | 名额受限的在线自适应核验编排与版本失效 | `src/baypass/verification_plan/policy.py` | `tests/test_verification_plan.py` |

## 风险与验证

| 编号 | 业务风险 | 处理位置 | 测试 |
|---|---|---|---|
| TRAP-45 | 全角、组合字符使查询证据偏移 | `src/baypass/commute_profile/parsing.py` | `tests/test_commute_profile.py::test_original_offsets` |
| TRAP-42 | 未来版本污染索引 | `src/baypass/access_recall/matching.py` | `tests/test_access_recall.py::test_session_uses_historical_index` |
| TRAP-25 | 同一版本冲突时任取一条 | `src/baypass/garage_calendar/mapping.py` | `tests/test_garage_calendar.py::test_conflicting_revisions_are_isolated` |
| TRAP-23 | 生效窗口端点双算 | `src/baypass/garage_calendar/mapping.py` | `tests/test_garage_calendar.py::test_exact_effective_end_belongs_to_next_window` |
| TRAP-50 | 把关键词与业务原始得分直接相加 | `src/baypass/access_recall/matching.py` | `tests/test_access_recall.py::test_rank_fusion_is_scale_invariant` |
| TRAP-43 | 无正例单据评估除零 | `src/baypass/parking_reconcile/metrics.py` | `tests/test_parking_reconcile.py::test_empty_truth_kept_as_separate_slice` |
| TRAP-53 | 回放顺序改变单据得分 | `src/baypass/parking_reconcile/metrics.py` | `tests/test_parking_reconcile.py::test_batch_does_not_change_short_request` |
| TRAP-61 | 落选不占名额导致超额核验 | `src/baypass/verification_plan/service.py` | `tests/test_verification_plan.py::test_quota_is_hard_and_rejections_also_consume_slots` |
| TRAP-62 | 同组封场连吃名额、或无拒因就预先分散 | `src/baypass/verification_plan/policy.py` | `tests/test_verification_plan.py::test_adaptive_policy_deprioritizes_group_closures` |
| TRAP-63 | 台账换版后混用两版核验依据 | `src/baypass/verification_plan/contracts.py` | `tests/test_verification_plan.py::test_registry_blocks_mixing_two_snapshot_versions` |
| TRAP-64 | 放行了通行或报价不合格的车库 | `src/baypass/verification_plan/service.py` | `tests/test_verification_plan.py::test_only_access_and_price_qualified_garages_are_admitted` |
