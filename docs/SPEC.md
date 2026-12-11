# 工作台输入约定

`--input` 读指定 JSON 文件。缺省从标准输入接收一个对象。HTTP 动作是 `POST /api/<命令>`，使用带 `Content-Length` 的 UTF-8 JSON。`GET /healthz` 检查就绪，`GET /routes` 给出动作清单。请求语法或校验失败从 CLI 返回状态 2，HTTP 按传输错误或非法业务输入返回 4xx。

## 工站录制材料

录制文件在 `shards` 数组中，每项有 `key` 和 `rows`。原始读取字段包括 `capture`、`generation`、`i`、`q`、`turn`、`weight`、`state`。`turn` 表示向主触发基准逆时针旋转的四分之一周期数，取值 0 至 3。I/Q 是有符号整数；`train` 与 `witness` 有正权重，`pad` 允许零权重。ID 精确重复可重试，冲突须人工确认。`intake` 生成证据摘要，`capture` 按 ID 回查文件归属。`pickup` 接收 `captures` 与 `generation`，核对准备取用的训练记录。`roster` 接收 `reservations`，含每条 `capture`、`recorder`、`generation` 和 `maximum_weight`。

`inspect` 列单机能量，`local-fit` 仍供日常单机检查。`file-detail`、`file-residuals`、`recorder-influence`、`energy-bands` 另收 `file` 和 `generation`，分别提供留样偏差、删除一条后单机变化或指定 `cuts` 的能量桶。`recorder-check` 附带 `settings`，包含 `file`、`generation`、`minimum_weight`、`max_sample_energy` 和 `expected_turns`。`recorder-drift` 对比 `former` 和 `current` 两份相同格式的设置。

## 模型头和独立复听

`head` 为不可变模型编号，`gain` 为 0 到 1 的精确有理数字符串，`threshold` 为非负阈值，`generation` 标记采集配置。原有 `install` 可人工登记；`activate` 仍支持维护授权下的手工选头。`activate-reviewed` 读取已经登记的头，接受 `witnesses`，全组通过时方可改活动头。每份 witness 包含 `clip`、完整 `samples`、逐帧精确 `expected`、`tolerance`。筛检分数为 `gain * (当帧样本 + 上一帧样本)`，首帧上一值为零。分数绝对值达到阈值就进入复听。

`qualify` 接收 `candidate` 与 `witnesses`，`witness-range` 根据同一材料给出系数区间。`head-bundle` 接收 `heads`，`import-head-bundle` 收到 `bundle` 后按内容核对再整体写入。`tablet-preflight` 可用 `head`、`bits`、`accumulator_bits`、`maximum_error` 及 `witnesses` 复现旧平板显示的定点得分。`tablet-image` 用 `min_bits` 和 `max_bits` 查找能够通过现有复听的精度。

## 校准与发布

`coherent-fit` 收 `shards` 和 `generation`。只归约该采集代的 `train` 记录；`pad`、`witness` 与其他采集代不参与。分片按既有 `Shipment` 合约合并，逐字段相同的重送只计一次，冲突仍报错。本机 I/Q 按 `turn` 逆时针旋转 0/90/180/270 度后：

- 权重 `weight` 是有效权重总和；
- 两轴和 `i_sum`、`q_sum` 是各轴加权和；
- 能量 `power` 是加权原始能量 `i²+q²` 之和；
- 系数分子 `numerator = i_sum² + q_sum²`，分母 `denominator = weight × power`，`gain` 为约分后的精确有理数字符串。

无有效记录时 `state` 为 `empty`，总能量为零时为 `quiet`，两者 `gain` 均为 `null`；正能量的完全抵消是合法的 `gain` `"0"`。`fingerprint` 只覆盖参与归约的记录。

`publish` 收 `release`、`generation`、`shards`、完整 `witnesses`，可选 `head`（默认等于 `release`）和 `threshold`。服务端用上述归约得到 `gain`，构造不可变候选头，再用既有 `qualify` 逐帧复听全体 witness。全部通过时写入并激活该头，回执带候选头、证据摘要和拟合明细；复听为空或未通过时回执 `refused`，活动头、本地长片槽与复听队列均不变。

同一 `release` 的重试返回首次决定，不重复占槽或生成复听单。同一 `release` 若 `shards` 归约结果、`witnesses`、`generation`、候选头名或阈值有实质冲突，返回校验错误。`release` 按标识读回已记录决定，`releases` 列出全部发布决定。

## 筛检与交接

`short` 收 `sample`；`simulate` 收 `samples` 与可选 `head`。`screen-tray` 收 `clips`，每个含 `clip` 和完整 `samples`。这些入口使用调用内的帧历史。

`begin` 收 `clip`、`sample`，可占用设备唯一长片缓存。`continue` 收对应 `clip`、严格递增的 `frame` 和 `sample`，可带 `final`。长片在启动时冻结模型记录；之后的活动头切换、流程重启或同一发布重试都不改变下一帧和头身份。`relay` 将当前未完片段移到中央队列。

槽位被占用时新长片到达，工作台执行 `newest-takes-slot` 策略：在位长片保留本地槽并按冻结原头继续；新长片首帧转中央复听，交接单带原头记录、`start_frame` 与前一读数。回执的 `local` 与 `central` 分别写明两条片段的实际去向。新长片随后也可作为完整短片用新头执行。`continue-conflict` 收 `clip`、`sample`，用于值守台显式记录这一冲突班次的去向而不必先尝试 `begin`。

`ticket` 按 `clip` 取中央凭单及冻结头。`register-review` 提供凭单的 `referral`、`ticket` 和从 `start_frame` 起完整顺序的 `frames`（含 `frame`、`sample`）。中央结果从指定头与前帧边界重算，存入台账。同一凭单重送相同结果安全。`review` 按 `ticket` 读结果，`station-board` 查看本地占位、待办、已回结果。
