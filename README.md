> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 隔夜停车月租推荐

月租调度员通过隔夜泊位申请核对候选。跨午夜时段覆盖、封场冲突、整月费用排序。

## 开始验证

```sh
docker compose up -d --build
docker compose exec -T app pytest -q
docker compose exec -T app python -m baypass.cli search primary
```

本地端口为 `18202`。查询接口为 `POST /api/v1/search`，接口清单位于 `/docs`。通过接口或 CLI 使用。

```sh
docker compose exec -T app python -m baypass.cli cases
docker compose exec -T app python -m baypass.cli search exception
docker compose exec -T app python -m baypass.cli plan primary --quota 6
docker compose exec -T app python -m baypass.cli evaluate --cutoff 5
```

## 在线核验名额

`POST /api/v1/verification_plan` 按每单名额（`quota`，落选也占名额）顺序核验，`policy=adaptive` 随已核拒因决定下一家、`naive` 固定召回顺序用于对照。只有通行与整月报价都合格的车库进入 `admitted`；回执带每步降权依据与 `snapshot_stamp`，台账换版后旧核验结果失效，禁止混用两版依据。字段与口径见 [docs/SPEC.md](docs/SPEC.md) 的“在线核验编排”。

## 输入和复核

- 使用 `GET /api/v1/cases` 获取完整查询样例。将 `request` 对象发送到搜索接口，可修改业务条件进行复盘。
- 若需使用新台账，将文件挂载到容器并执行 `python -m baypass.cli inspect 请求.json --ledger 台账.json`。
- `results` 是放行且位于截位内的候选。`alternatives` 保留同一排序中的截位外项。`rejections` 带裁决理由和证据。
- [字段及计算](docs/SPEC.md) · [模块与边界测试](docs/DEPTH.md)

| 业务模块 | 查询入口 |
|---|---|
| `commute_profile` | `/api/v1/commute_profile` |
| `garage_calendar` | `/api/v1/garage_calendar` |
| `access_recall` | `/api/v1/access_recall` |
| `overnight_access` | `/api/v1/overnight_access` |
| `monthly_value` | `/api/v1/monthly_value` |
| `parking_reconcile` | `/api/v1/parking_reconcile` |
