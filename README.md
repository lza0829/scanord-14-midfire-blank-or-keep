# 场序 scanord

扫描线时序控制器（行/场同步 · 消隐 · 有效像素窗）。

合取：波形仿真过 ∧ 中途清场 ∧ 肩宽装载 ∧ 综合无锁存 ∧ 双册对读 ∧ 并跑区分 ∧ 坐标对拍 ∧ 当拍重合双口径互换。

```sh
docker compose up -d --build
# 观测 http://127.0.0.1:9700 （右侧索引“当拍口径”页可直接切换）
# API   http://127.0.0.1:14700/api/health
```

体量：13 个 RTL 模块、6 套激励（含 `tb_collision` 窗内/消隐双样本对拍）、24 份夹具与场景、31 个策略桩、13 页中文观测（右侧索引杂志栏，非双槽换皮）。前端本地构建：`cd frontend && npm install && npm run build`。

## 当拍重合口径（same-beat ruling，可翻转验收）

清场脉冲碰巧落在有效窗口内部某一拍时，重合拍的有效标记 `de` 按哪一种口径裁定，由**一个**策略开关贯穿 RTL 门、坐标校尺账本、有效窗格页、坐标校尺页与通关总页：

- RTL 侧：`rtl/collision_gate.v` 是无锁存组合门 `de_out = de_raw & ~(de_raw & clear & kill_mode)`，由 `scan_core` 的 `collision_clear/collision_kill` 端口接入；`tb/tb_collision.v` 用真实 `h_beam/v_beam/active_window` 解码出脉冲拍并独立计数。
- 校尺侧：`harness/collision.py` 是单一事实源，从两份夹具的 `timing_book.txt` 读账本，与 RTL 实测逐值对拍（`agreement=1`）后落 `data/runs/collision_meta.txt`。

固定样本（紧凑时序 H_TOTAL=25 / V_TOTAL=13，有效 16×8=128 拍）：

| 口径 | 重合拍（pix 5,3 → h=12,v=7） | 坐标校尺 | 窗内样本有效集合基数 | 消隐对照（h=24 行前肩） | 清场脉冲次数 |
| --- | --- | --- | --- | --- | --- |
| `kill` 当拍掐灭（默认） | `de` 强制无效、`killed=1` | 剔除该拍 | **127**（128−1） | **128** | 1 |
| `keep` 当拍仍有效 | `de` 保持有效、`killed=0` | 计入该拍 | **128** | **128** | 1 |

同一份窗内样本上两口径结果截然相反（127 vs 128）；消隐区对照样本两口径同值 128；脉冲统计两口径都恒为 1，翻转只改变重合拍的成员资格，不改变脉冲计数。邻路双核/双槽扫描由 `dual_slot` 私有 probe 核对，`neighbor_isolated=1`，本路翻转不串改邻路数据。

### 切换通道与优先级

环境变量 → 持久化 JSON → 纯文本状态 → 随仓策略桩 → 内置默认：

1. `SCANORD_COLLISION_POLICY=kill|keep`（别名 `COLLISION_POLICY`、`MIDRST_COLLISION_POLICY`、`SCANORD_MID_COLLISION`，也认中文“当拍掐灭/当拍仍有效”与 `cut/retain/0/1`）；
2. `data/runs/collision_policy.json`（`set/flip` 原子写入）；
3. `data/runs/collision_policy.txt`（`policy=...`）；
4. `policies/collision_same_beat/mode.txt`（随仓分叉说明 + 机器可读口径）；
5. 默认 `kill`。

`set/flip` 一次写三处持久化；任何**冷启动新进程**重新解析磁盘，通关页基数沿用同一口径。只读视图（`collision_view`，被 `/api/window`、`/api/coords`、`/api/suite` 复用）永远以当前解析口径给出裁定与基数；若最近一次 RTL meta 属于另一侧旧口径，页面明确标注“证据陈旧、需重跑”，但计入/剔除结论已即时同步互换。

### 复现命令

```sh
python3 -m harness.collision status            # 当前口径 + 账本 + 最近对拍状态
python3 -m harness.collision policy-value      # 供 shell 取用的规范值
python3 -m harness.collision set keep          # 持久化切到“当拍仍有效”（冷启动沿用）
python3 -m harness.collision flip              # kill <-> keep 翻转并三处落盘
python3 -m harness.collision run               # 按当前口径跑 RTL 对拍、重写 meta 并核对
python3 -m harness.collision verify --policy keep
python3 -m harness.collision verify-suite --policy keep   # 再核对通关总页/conj/综合/邻路
sh scripts/run_collision.sh                    # 仅当拍 RTL 双样本对拍（可带 $1 口径）
sh scripts/accept_collision.sh                 # 一键对外验收（见下）
python3 -m unittest tests.test_collision        # 17 条：归一化/账本对立/持久化/视图同步/日志
```

`sh scripts/accept_collision.sh` 依次执行：持久化冷跑 **kill（须 127）→ keep（须 128）→ kill（翻回）** 三轮，每轮全新执行 `scripts/run_conj.sh`（仿真/中途/肩宽/综合净室/双册/并跑/当拍对拍/通关总评全合取）并做 `verify-suite` 与三个视图断言；随后走环境变量通道 keep/kill 各一次；收尾把持久化口径复位为 `kill`。成功末行：

```
ACCEPT_COLLISION_ALL_PASS kill_inwin=127 keep_inwin=128 blank=128 pulses=1 neighbor_isolated=1 synth_pass=1
```

HTTP 面：`GET /api/collision-policy`（只读视图）、`POST /api/collision-policy`（body `{"policy":"kill"|"keep"}` 持久化翻转）、`POST /api/collision/run`（跑 RTL 对拍）；前端 `/collision` 页提供两个口径分段按钮与“跑当拍对拍”。

关键产物：`data/runs/collision.log`（`COLLISION_CASE` / `COLLISION_SUMMARY` / `COLLISION_PASS`）、`data/runs/collision_meta.txt`（RTL 实测 vs 校尺账本、`agreement`、`neighbor_isolated`）、`data/runs/suite_report.txt`（通关总页含“当拍重合口径”块与七行门禁表）、`data/runs/conj.txt`（`CONJ_PASS`）、`data/runs/synth.log`（`SYNTH_PASS`，含 `collision_gate` 且无锁存痕迹）。
