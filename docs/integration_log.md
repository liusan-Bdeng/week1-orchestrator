# W2 C 1.3 集成记录（2026-12-06）

## 本次实际来源及版本决策
使用最新上传 C 契约v1.1修订工程（保留未变节点、契约和历史资料），复用已核对的1.2中B/E整合基础。B/E此次文件内容与上一轮一致。新增实际 `w2杨昊博.zip`，A 的25个 `graph/` 文件按原字节复制至 `graph/week2/`；检索、查询、规则、订单、验库、向量基线不再依靠Excel重建。A 文档与报告保存在 `upstream_a/`，包括 `a_response_to_c.md`、`A_confirm_list.md`、`graph_report.md`、原始路径报告。D 的接口和20条任务字节保留；A任务副本与D相同。文件哈希见 source_manifest_v13.json。工程1.3而非团队接口2.0；原v1.1尚待签字。

## C2-1 至 C2-5
| 项目 | 本次变化 | 验证及边界 |
|---|---|---|
| C2-1 | 保留三值意图、原始query、订单/商品解析，五节点冻结顺序 | 回归测试通过可运行部分 |
| C2-2 | A本周10笔实际CSV，pay_time、signed_days等五字段；固定参考日显式配置，订单/商品矛盾受控 | 订单结构、边界及缺失测试；D正式订单仍缺 |
| C2-3 | 16字段，A原始retrieve七键转换为C六键路径校验+error；q_window/q_evidence真实返回、签收天数控制3/4跳、规则详情读取 | strict优先遵守D；A窗口优先建议显式诊断；不从Gold取输入 |
| C2-4 | 真实工具参数/查询/结果、每节点seq1..5、内存缓存后统一落盘；完整invoke计时；r3离线重放 | 两组20次/100行/双重放20/20；W2结构与重放；W1耗时另报告 |
| C2-5 | A native adapter（Neo4j/CSV两分支）、B真模型和真实哈希缓存、E共享Runtime、部署初始化/HTTP smoke/同任务对照 | 已接入代码；真实数据库、API、Docker及B付费接口尚未执行 |

`graph_retrieve` 先从本次只读订单快照预读商品/签收日（记录工具调用），以便传入A新签名；正式 `order_info` 仍由后续 `order_query` 写入。保持五节点契约顺序，未新增第17字段。A `retrieve` 返回 error 作为State.error；A查询异常与真正空结果均受控，但 trace 标记 `query_failed`，不允许故障冒充无规则正确样本。规则详情补充查询基于A实际返回路径。真实模式使用原始Cypher；本地CSV session为显式模拟，不是实际Cypher引擎。

## A / D / B 尚需会签
- A `graph/week2/seed/products.csv` 已按D标注调整 P001/002手机，P003/004家电，P005/006服饰 C_APPAREL，P007–P010无规则；R1包装slug=pkg，标准7条。A报告38节点/33关系/10订单。A原始 path_check报告20/20基于Gold提供product/damage/window条件；本次本地独立路径专项复核20/20，只验证路径，不计C预测分数。
- D §8.1 规定 rule_evidence=null 一律需人工；A `a_response_to_c.md` §3.3 要求窗口外优先读取 outside_window_decision（3条规则现为不可退换）。t_004、t_015 窗口外 Gold=不可退换，与D正文冲突；t_016 无标准却 Gold=不可退换。默认 strict 遵守正文，显式 `--a-window-first` 只供诊断；正式 real/cache 不允许开启。请D/F正式修订或会签明确优先级后再改默认。A的接口注释部分仍说 signed_days不参与路径，但实际实现及 query_notes 明确会控制3/4跳；以真实代码分支为准。
- A说明阈值和实际成因不可从标签直接推断：规则 is_non_human 是标准属性，不是本次损坏原因；例如R1包装阈值要求内部商品受损，D t_003描述机器没拆。R3缺件标准实际 is_non_human=true，D标注说明称R3标准均false。严格模式对不足证据转人工；`--a-demo-policy` 显式按标签近似匹配，仅演示并记录原因，不是正式可判定。不能硬编码任务ID/Gold答案。
- A 10笔订单只有 `t_006/O20261128006` 匹配D 20条，实际签收日2026-11-27，在A演示日2026-11-28算1天，D文本第7天。其余19笔缺失；不要按Gold路径或用户诉求生成订单。需A/D提供完整订单和统一参考日。D `eval/images/t_*.png` 0/20，B独立20张 v_*.jpg 非正式图。B随包20条mock-demo缓存不符合正式输入。真实缓存须匹配正式原图SHA256、真实来源和模型格式，真实视觉费用需获授权。详见 `logs/v13_final_sandbox/formal_preflight.json`。

## 实际测试及限制
`logs/v13_final_sandbox/` 是当前环境实际执行（Python 3.13；缺LangGraph、Neo4j驱动，安装尝试失败，Docker不可用）。165 passed、6 skipped；A seed通过、D 20条结构通过（跳过图片）、B异常注入通过；A CSV路径专项20/20；strict/demo各20独立任务、各100行及20/20双重放；两轮离线计时检查通过，不能外推Windows LangGraph或W1。正式预检退出2、ready=false，故未给正式准确率。真实A、B、E的外部依赖/镜像/接口待本机复跑。C/E统一采用已有集成锁，A/B上游原始锁不同，不混装；E镜像依赖待实际构建验证。`logs/v13_vector_summary.json` 是A实际向量脚本本地复核，不是C端到端结果。A原始说明中涉及旧商品映射或旧环境路径时，按实际CSV及本版手册运行。

## 下一步责任
C：Windows真实LangGraph与Trace重放；A：订单及数据/窗口核对、实际库验证；B：授权模型与正式缓存；D/F：正式图片、基准日期、口径会签；E：Docker构建、API、撤Mock对照、正式批跑。个人签字/Git/验收截图不代做。不要将诊断/专项/上游报告写成正式C2-5全部通过。

## 安全处理
排除全部实际.env；A三份原始说明（A_Q&A.md、a2_acceptance_demo.md、A_README.md）含随包配置凭据，已替换为脱敏标记，原图谱25个代码/数据文件未修改。请使用本机新生成的独立口令，不复用共享演示凭据。
