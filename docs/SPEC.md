# 工作台输入约定

`--input` 读指定 JSON 文件。缺省从标准输入接收一个对象。HTTP 动作是 `POST /api/<命令>`，使用带 `Content-Length` 的 UTF-8 JSON。`GET /healthz` 检查就绪，`GET /routes` 给出动作清单。请求语法或校验失败从 CLI 返回状态 2，HTTP 按传输错误或非法业务输入返回 4xx。

## 工站录制材料

录制文件在 `shards` 数组中，每项有 `key` 和 `rows`。原始读取字段包括 `capture`、`generation`、`i`、`q`、`turn`、`weight`、`state`。`turn` 表示向主触发基准逆时针旋转的四分之一周期数，取值 0 至 3。I/Q 是有符号整数；`train` 与 `witness` 有正权重，`pad` 允许零权重。ID 精确重复可重试，冲突须人工确认。`intake` 生成证据摘要，`capture` 按 ID 回查文件归属。`pickup` 接收 `captures` 与 `generation`，核对准备取用的训练记录。`roster` 接收 `reservations`，含每条 `capture`、`recorder`、`generation` 和 `maximum_weight`。

`inspect` 列单机能量，`local-fit` 仍供日常单机检查。`file-detail`、`file-residuals`、`recorder-influence`、`energy-bands` 另收 `file` 和 `generation`，分别提供留样偏差、删除一条后单机变化或指定 `cuts` 的能量桶。`recorder-check` 附带 `settings`，包含 `file`、`generation`、`minimum_weight`、`max_sample_energy` 和 `expected_turns`。`recorder-drift` 对比 `former` 和 `current` 两份相同格式的设置。

## 模型头和独立复听

`head` 为不可变模型编号，`gain` 为 0 到 1 的精确有理数字符串，`threshold` 为非负阈值，`generation` 标记采集配置。原有 `install` 可人工登记；`activate` 仍支持维护授权下的手工选头。`activate-reviewed` 读取已经登记的头，接受 `witnesses`，全组通过时方可改活动头。每份 witness 包含 `clip`、完整 `samples`、逐帧精确 `expected`、`tolerance`。筛检分数为 `gain * (当帧样本 + 上一帧样本)`，首帧上一值为零。分数绝对值达到阈值就进入复听。

`qualify` 接收 `candidate` 与 `witnesses`，`witness-range` 根据同一材料给出系数区间。`head-bundle` 接收 `heads`，`import-head-bundle` 收到 `bundle` 后按内容核对再整体写入。`tablet-preflight` 可用 `head`、`bits`、`accumulator_bits`、`maximum_error` 及 `witnesses` 复现旧平板显示的定点得分。`tablet-image` 用 `min_bits` 和 `max_bits` 查找能够通过现有复听的精度。

## 筛检与交接

`short` 收 `sample`；`simulate` 收 `samples` 与可选 `head`。`screen-tray` 收 `clips`，每个含 `clip` 和完整 `samples`。这些入口使用调用内的帧历史。

`begin` 收 `clip`、`sample`，可占用设备唯一长片缓存。`continue` 收对应 `clip`、严格递增的 `frame` 和 `sample`，可带 `final`。`relay` 将当前未完片段移到中央队列。如果新长片到达时槽位已占用，工作台会为它建从首帧起的复听单。`ticket` 按 `clip` 取中央凭单及冻结头。`register-review` 提供凭单的 `referral`、`ticket` 和从 `start_frame` 起完整顺序的 `frames`（含 `frame`、`sample`）。中央结果从指定头与前帧边界重算，存入台账。同一凭单重送相同结果安全。`review` 按 `ticket` 读结果，`station-board` 查看本地占位、待办、已回结果。
