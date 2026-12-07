# W2 C 编排与工具层 v1.4 最终整改版

接口仍为 v1.1，保留原始正式 Gold、图谱种子/Cypher、B 图片及真实模型调用代码。非订单图谱模拟工具已移除；未经确认的视觉服务默认停用，不生成任何模拟识别标签。

## 当前唯一有效的本机验收指南

[最终验收执行手册](docs/FINAL_ACCEPTANCE.md)。之前版本的说明和历史档案不再作为当前运行命令或验收证据。

```powershell
$env:VISION_PROVIDER = 'disabled'
$env:RUN_NEO4J_TESTS = '0'
python -X utf8 tests/test_all.py
```

配置并启动实际 Neo4j、导入或验证 Week2 数据后，将 `RUN_NEO4J_TESTS` 设置为 `1` 再执行总测试。`vision-unavailable` 模式只测试 E01/E04 异常编排；实际图谱用 `orchestrator.a_path_probe` 单独验证。没有正式图片和可靠模型时，不可能证明20条 Gold 一致，正式评测仍阻塞。详细命令及已验证范围见手册。
