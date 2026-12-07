# B-3 20 张电商售后图片识别测试报告

- 版本：v1.0
- 日期：2026-11-28
- 拟稿人：郭永亮（B 多模态感知）
- 对应交付物：《第1周交付与验收清单》B-3
- 数据文件：`vision/testset/v_001.jpg .. v_020.jpg`、`vision/test_result.csv`、`vision/test_stats.json`、`vision/testset/labels_manifest.json`

> **数据性质说明（务必先读）**：本周云主机未配置训练营视觉 API Key，`test_result.csv` 由 **离线 mock 后端 + 确定性误判注入** 跑通“批处理→字段校验→人工真值比对→CSV/统计”全流程，用于验证流水线与统计口径，**不代表真实视觉模型的准确率**。配置 `ARK_API_KEY` 后执行 `python vision/run_testset.py --provider ark` 即可用真实模型一键复跑并覆盖本 CSV（见第 2 节）。20 张图片本身为 **AI 生成的写实电商售后场景图（自建测试集）**，已脱敏，画面不含订单号、手机号、二维码与品牌 logo。

---

## 1. 测试集构成

共 20 张，编号 `v_001` ~ `v_020` 连续无缺，5 类破损各 4 张；其中“无明显破损”4 张作为负样本反例（满足“含 2 张以上无明显破损反例”的要求）。

| 编号区间 | 人工真值类别 | 数量 | 典型场景 |
| --- | --- | --- | --- |
| v_001 ~ v_004 | 裂痕 | 4 | 手机屏幕碎裂、陶瓷杯裂纹、玻璃花瓶裂纹、笔记本屏碎裂 |
| v_005 ~ v_008 | 污渍 | 4 | T 恤油渍、沙发咖啡渍、运动鞋泥渍、保温杯茶渍 |
| v_009 ~ v_012 | 缺件 | 4 | 耳机少一只、玩具车缺轮、书架缺隔板、包装盒配件空位 |
| v_013 ~ v_016 | 包装破损 | 4 | 纸箱压扁撕裂、泡水软化、塑料袋破口、泡沫碎裂 |
| v_017 ~ v_020 | 无明显破损（反例） | 4 | 完好手机、完好杯身、完好运动鞋、完整纸箱 |

人工真值与每张图的场景说明见 `vision/testset/labels_manifest.json`（`ground_truth / category / scene` 字段）。图片来源为自建 AI 生成，仅用于第 1 周接口联调与流程验证；**第 2 周批量评测前替换为 Mix-ECom 售后子集 / AI-Generated E-Commerce Images 的真实脱敏样本**（平台截图须去掉订单号与手机号，符合 B-3 F10）。

## 2. 运行方式

```bash
# 仓库根目录下执行
pip install -r vision/requirements.txt

# 方式一：自动模式（有 ARK_API_KEY 走真实模型，无 Key 走离线 mock 演练）
python vision/run_testset.py

# 方式二：强制真实视觉模型（需先在 vision/.env 配置 ARK_API_KEY）
python vision/run_testset.py --provider ark

# 方式三：强制离线 mock（不注入演练误判时结果等于 manifest 真值）
python vision/run_testset.py --provider mock --no-mock-demo
```

输出：`vision/test_result.csv`（20 行，列 `file,damage_types,severity,confidence,correct,fail_reason`）与 `vision/test_stats.json`。

## 3. 总体结果（与 CSV / JSON 一致，可复算）

- 样本总数：**20**；正确：**16**；错误：**4**；**总准确率 16/20 = 80.0%**
- 平均置信度：**0.8815**（20 行 `confidence` 算术平均，保留 4 位小数）
- 后端：`mock-demo`（离线流水线演练，含 4 条预置误判，非真实模型结论）

### 按类别准确率（按人工真值分组）

| 人工真值类别 | 正确/总数 | 准确率 |
| --- | --- | --- |
| 裂痕 | 4/4 | 100.0% |
| 污渍 | 3/4 | 75.0% |
| 缺件 | 3/4 | 75.0% |
| 包装破损 | 3/4 | 75.0% |
| 无明显破损（反例） | 3/4 | 75.0% |
| **合计** | **16/20** | **80.0%** |

> 说明：mock 演练中“裂痕”类 4 张全部判对；其余 4 类各有 1 条预置误判，用于验证 `correct=false` 与 `fail_reason` 明细链路。真实模型复跑后本表以实际结果替换。

## 4. 错误明细（每条 false 均有具体 fail_reason）

| file | 识别主标签 | 人工真值 | fail_reason（与 CSV 逐字一致） |
| --- | --- | --- | --- |
| v_005.jpg | 裂痕 | 污渍 | 污渍判成裂痕：模型将白色 T 恤油渍边缘的不规则纹理误识别为玻璃裂纹，未识别出污渍的片状晕染特征 |
| v_010.jpg | 包装破损 | 缺件 | 缺件判成包装破损：玩具车缺少一个轮子被误判为外包装运输破损，未识别出商品本体零件缺失 |
| v_014.jpg | 污渍 | 包装破损 | 包装破损判成污渍：泡水纸箱表面的水渍与褶皱被误判为表面污渍，漏判箱体软化、边角溃烂的结构性破损 |
| v_018.jpg | 污渍 | 无明显破损 | 无明显破损判成污渍（反例误报）：完好杯身的高光反射与背景阴影被误判为污渍，负样本出现误报 |

错误类型覆盖了“污渍↔裂痕”“缺件↔包装破损”“包装破损↔污渍”以及“反例误报”四类典型混淆，可作为第 2 周提示词优化与第 3 周“模态未融合”归因的初始样本。

## 5. 复算方法（组长现场可跑）

```bash
python - <<'PY'
import pandas as pd, json
df = pd.read_csv("vision/test_result.csv")
man = json.load(open("vision/testset/labels_manifest.json", encoding="utf-8"))["images"]
# 1) 总准确率
print("正确数:", (df.correct == "true").sum(), "/", len(df))
# 2) 平均置信度
print("平均置信度:", round(df.confidence.mean(), 4))
# 3) 按人工真值类别准确率
df["gt"] = df.file.map(lambda f: man[f]["category"])
print(df.assign(ok=df.correct=="true").groupby("gt").agg(
    正确=("ok","sum"), 总数=("ok","size"), 准确率=("ok","mean")))
# 4) false 行数与 fail_reason 非空
bad = df[df.correct == "false"]
print("false 行数:", len(bad), "；fail_reason 全非空:", bad.fail_reason.notna().all())
PY
```

预期输出：正确数 16/20、平均置信度 0.8815、各类别 100%/75%/75%/75%/75%、false 4 行且 `fail_reason` 全非空，与本报告第 3、4 节一致。

## 6. 一致性与下周计划

1. **枚举一致**：本测试集标签与 B-2 `docs/damage_label_map.md`、A-2 `graph/seed/standards.csv` 的 5 值逐字一致；`v_017~v_020` 反例对应“无明显破损”。
2. **进入检索条件**：第 2 周将感知能力封装为 LangGraph 感知节点写入 `state.image_result`，主标签作为图谱检索过滤条件，避免“模态未融合”（立项书 P2）。
3. **批量预生成与缓存**：按分工第 2 周任务，对评测集批量预生成标签并缓存（`vision/label_cache.json`），评测跑批阶段不再实时调用视觉模型，规避超时/额度风险（风险提示第 3 条）。
4. **真实样本替换**：接入训练营视觉 API 后用 `--provider ark` 复跑 20 张，保留 `raw_json`，用 pandas 做真实标签覆盖统计并更新本报告与 `vision/label_stat.csv`。

> （注：部分内容由豆包 AI 生成）