# RotorCue 维护设计

计量岗查看转件周期声学证据，复听岗用已核准的检测头给现场片段打标。录制工站用同一种四相触发协议，原始坐标、有效权重与采集代随记录保留。正式台账位于 SQLite。台账按台安装，用于两个角色的单点维护，中央复听的结果以凭单登记回来。

| 模块 | 职责 | 入口 | 测试 |
| --- | --- | --- | --- |
| `intake` | 记录校验、压缩重复入件、按计划查证与取用 | `intake`、`roster`、`pickup` | `test_intake.py` |
| `phasor` | 本机权重、能量、触发、留样偏差与整轮相干归约 | `inspect`、`coherent-fit`、`recorder-check` | `test_phasor.py`、`test_publish.py` |
| `release` | 精确系数入头、独立复听放行、发布身份与证据幂等 | `publish`、`release`、`releases` | `test_publish.py` |
| `heads` | 保存有理系数头、配置代、内容身份及定点导出 | `install`、`head-bundle` | `test_heads.py` |
| `checks` | 独立完整复听片及平板可用性复核 | `qualify`、`tablet-preflight` | `test_checks.py` |
| `radio` | 完整短片与逐帧长片打标、中央转介 | `simulate`、`continue`、`continue-conflict`、`ticket` | `test_radio.py` |
| `ledger` | SQLite 原子状态、历史与中央回执 | `history`、`station-board` | `test_ledger.py` |
| `console` | 终端和 HTTP 共用动作路由 | `demo`、`/routes` | `test_console.py` |

录制台先按捕获 ID 核对一致性，同一波次重拷贝不影响证据摘要。诊断有两种工作入口：固定目标的单机调试，以及对该机、该采集代的独立记录核验。后者用四分之一周期恢复 I/Q 坐标，并把用于拟合的记录与事后留样分开。进入筛检的头对象保存精确系数、标签阈值和内容身份，可通过现场复听再将它选为活动头。

长片缓存仅占一个槽，保存上一读数、下一帧索引及启动时的模型记录；续读与中央复听都从这份冻结记录取头，活动头之后的切换不影响它们。台账同时记录本机继续或向中央复听的去向。转中央的凭单带上原头记录、起始帧和前一读数，与收到的复听结果一起可按片号重新查询。完整短片只使用当前请求内的临时前帧值，可以在槽位占用时执行。

本轮采用 `newest-takes-slot` 作为冲突班次的现场策略：在位长片已经写了首帧、后半段仍待复听时继续占用本地槽，按其启动时冻结的原头读完剩余帧；新长片的首帧转中央复听，凭单冻结当前活动头。这样本地槽中的读数连续，新片从首帧起可完整复听，两条片段都有明确承接方；新长片也可立即作为完整短片用新头处理。若现场改选另一策略，只需替换 `continue-conflict` 的去向决定，凭单与续读边界的数据结构不变。
