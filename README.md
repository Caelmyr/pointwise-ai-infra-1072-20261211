# RotorCue 旋转件声学筛检台

## 本机运行

在工程根目录用 Python 3.11 运行。所有结果均写为标准输出 JSON。

```bash
export PYTHONPATH=src
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests -v
python3 -m rotorcue demo
python3 -m rotorcue --captures 193 --repeat 5 bench
python3 -m rotorcue --rounds 32 fuzz
python3 -m rotorcue serve
```

在另一终端访问本机健康和已开放路由。

```bash
curl -s http://127.0.0.1:22080/healthz
curl -s http://127.0.0.1:22080/routes
curl -s -H 'Content-Type: application/json' --data-binary @examples/inspect.json http://127.0.0.1:22080/api/inspect
```

## 校准与现场复听

`inspect` 给计量员查看单机的加权功率。`file-detail` 显示一台录制器按采集代筛选后的触发分布；`file-residuals` 列单机留样偏差。已有人工核准的系数可用 `install` 登记，通过独立复听片后用 `activate-reviewed` 生效。`short` 执行一个离线独立帧，`simulate` 可一次提交整段短片。`begin` 和 `continue` 用于需要跨调用缓存的长片段，`relay` 将未完部分转中央复听。输入字段和错误响应见 [接口约定](docs/SPEC.md)。

```bash
python3 -m rotorcue --input examples/inspect.json inspect
python3 -m rotorcue --db var/press.db --input examples/install.json install
python3 -m rotorcue --db var/press.db --input examples/activate.json activate-reviewed
python3 -m rotorcue --db var/press.db --input examples/short.json short
```

长期工位可以按 `status` 查看临时槽，按 `station-board` 读中央队列。默认登记簿在 `var/rotorcue.db`。

## 可选容器运行

若本地已有标准 Python 基础镜像，可离线构建，`var/` 保存登记簿。

```bash
docker compose up -d --build
docker compose down
```
