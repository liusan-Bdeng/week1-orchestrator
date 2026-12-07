# v1.4 整改记录

- 移除 `MockGraphTool`、视觉 mock 识别及自动回退、默认 mock 工具工厂；真实模式仅可调用真实视觉、真实缓存和真实图谱。订单 JSON fixture 类集中在 order_query.py，原模块只兼容导入。
- 脏非字符串输入归其他，不外抛异常；空字符串/空白保留契约 E02。原始 query 与其他节点字段不改。
- 删除 A 裁决中未会签的 demo 固定业务结果及窗口优先演示分支；保留严格证据不足转人工。三档选择器从真实规则属性读取，正式 Gold 文件不改。
- B 正式缓存缺图标 missing，不把独立样本映射为 D 任务；拒绝 mock provider 和非真实缓存写入。重放沿用原始记录工具 I/O；新轨迹版本 r4。
- 新增本机分项入口、pytest 专项回归和 Windows 终端命令手册。旧版模拟相关运行器、测试和证据转为历史档案；API/部署默认 real-cache，原 demo API 模式关闭。旧版 API HTTP 回归尚未按新模式重写或执行，不声称已通过。
- 本机默认基础验收用 CSV query session 读取 A 实际数据，不是 Neo4j；另有真实 Neo4j 手工标签节点分项入口。

本次实际容器运行：`local_acceptance --offline-diagnostic` 14/14 意图、5/5 订单、3/3 规则选择器与严格保守分支、3/3 缺图轨迹及双重放；pytest 9 passed, 1 skipped（无 LangGraph）；结构、重放、D schema 检查退出码 0；正式预检退出码 2。缺 LangGraph/Neo4j 与真实 Ark 配置，未执行真实工作流、在线数据库和真实模型调用。正式图片 0/20、匹配有效订单 1/20、真实缓存 0/20；不得认定 Gold 一致性通过。


## 最终整改补充

非订单 CSV 图谱模拟移除，视觉默认停用，独立 pytest 保留。见 FINAL_ACCEPTANCE.md。
