# Aperture Tune 工程边界

AI Infra 与底层算法

## 功能模块

| 编号 | 模块 | 职责 | 真实路径 | 测试 |
| --- | --- | --- | --- | --- |
| M1 | 曝光 | 读原始观察，记录权重和批接收，保护多行事务。 | `aperture/exposures/encoding.py` `aperture/exposures/observations.py` | `tests/test_exposures.py` |
| M2 | 标定 | 构造单调拟合、空间插值、原观测误差回执，读出精确刻度。 | `aperture/curve/model.py` `aperture/curve/regression.py` | `tests/test_curve.py` |
| M3 | 快门 | 记录实际位置和现场停用，执行工票并读回。 | `aperture/shutter/mechanism.py` `aperture/shutter/tickets.py` | `tests/test_shutter.py` |
| M4 | 终端 | 串接轮次、原读回及实际档案。 | `aperture/station/archive.py` `aperture/station/bench.py` `aperture/station/terminal.py` | `tests/test_station.py` |

## 回归边界

| 编号 | 原入口观察 | 生产路径 | 测试 |
| --- | --- | --- | --- |
| TRAP-09 | 非法成批输入伤不到已收观察。 | `aperture/exposures/observations.py` | `tests/test_exposures.py` |
| TRAP-14 | 缺测代码线性，负亮度和有权重复观察保留。 | `aperture/curve/model.py` | `tests/test_curve.py` |
| TRAP-57 | 等号允许实装，停用的当前位置不能再作为目的地。 | `aperture/shutter/mechanism.py` | `tests/test_shutter.py` |
| TRAP-60 | 冷重开后的真实读回和下一张工票遵循已实装位置。 | `aperture/station/archive.py` | `tests/test_station.py` |
