# 002 · 基础记忆验证指南

以下是实现完成后的复现步骤和预期结果。本地示例和新增测试已运行，实测结果见本版学习笔记。

## 1. 准备

在项目根目录使用 Python 3.11 和 uv。主环境不需要 Mem0 或模型密钥。首次同步可能需要网络，依赖就绪后可离线运行。

```bash
uv sync --locked
```

接口参数和错误类型以契约为准。

`specs/002-basic-memory/contracts/memory.md:1`

## 2. 独立演示写入与召回

以下示例只向产品注入固定向量。先预测结果，再运行。

```bash
uv run --offline --locked python - <<'PY'
from mem_lite import Memory

vectors = {
    "喝咖啡不加糖": [0.8, 0.6],
    "喜欢徒步": [0, 1],
    "喝咖啡加糖": [1, 0],
    "拿铁要加糖吗？": [1, 0],
}
m = Memory(embed=lambda text, action: vectors[text])
first = m.add("喝咖啡不加糖", user_id="u1", run_id="r1", infer=False)
mid = first["results"][0]["id"]
m.add("喜欢徒步", user_id="u1", run_id="r1", infer=False)
m.add("喝咖啡加糖", user_id="u2", infer=False)
print(m.get(mid))
print(m.get_all(filters={"user_id": "u1"}))
for scope in ({"user_id": "u1"}, {"user_id": "u2"}, {"user_id": "u1", "run_id": "r2"}):
    print(scope, m.search("拿铁要加糖吗？", filters=scope, top_k=1)["results"])
PY
```

预期凭编号读回甲的原文和 r1，会话范围未限定时甲的列表有两条。三个问题依次得到甲的无糖偏好（约 0.8）、乙的加糖偏好（1.0）、空列表。重新创建实例后原编号不可读。

## 3. 本地验收与最小实验

```bash
uv run --offline --locked python -m pytest -q tests/test_memory.py tests/test_search.py tests/test_basic_baseline.py
uv run --offline --locked ruff check .
uv run --offline --locked ruff format --check mem_lite
```

下表的每组实验从独立空实例开始，组内只改变列出的条件。

| 验收项 | 操作 | 预测或判定依据 |
| --- | --- | --- |
| SC-001 | 对照原始快照 01–17，检查第 06 步引用、第 11 步列表、第 12–13 步明细、第 16 步零名额和第 17 步重复直写 | 17 步公开行为一致。末步有 4 条记忆、4 条 ADD、11 次单条向量化，无近期消息、批量向量化和抽取 |
| SC-002 | 两位用户、两个 Agent、两个会话做全组合，每条向量同为 [1, 0]。从 u1、a1、r1 中选任意非空子集作为筛选 | 7 种范围分别列出和检索。单项各 4 条，双项各 2 条，三项 1 条。逐一核对预期编号集合 |
| SC-003 | 固定问题 [1, 0]，同一范围依次写入 [0.6, 0.8]、[0.8, 0.6]、[0, 1]、[1, 0]，阈值 0，取前三名 | 第 4、2、1 条入选，得分 1、0.8、0.6。只把第二条向量改成 [8, 6] 后重建样例，分数和排名不变 |
| SC-003 | 使用演示的三条记忆，只改阈值或数量 | 甲最低分 0 时可取两条，乙最低分 1 时仍命中。取零条时结果为空，向量调用仍增加一次 |
| SC-004 | 同一用户写入 21 条不同编号的等分合格记录，分别用默认数量和上限 1 | 列表、检索各返回 20 个不同编号，改为 1 后各一条。只核对名额和成员资格 |
| SC-004 | 混合系统消息、缺正文、用户和署名助手消息。再分别尝试无归属、冲突元数据、顶层查询身份、空问题、非法上限或阈值 | 混合输入仅保留两条有效消息，署名不串用。普通分类保留，冲突归属不生效。被拒绝的请求不产生新增 |
| SC-004 | 改写返回的嵌套附加信息，重新读取。分别提供空、全零、非有限、维度不匹配的向量 | 原文与附加信息保持不变。无效向量被拒绝，该条没有 ADD |
| SC-005 | 从运行结果中分别找出重复写入、跨用户第一名和跨会话读取的证据 | 评审者能解释为什么同文有两个编号、乙的高分不挤掉甲、仅限定甲可召回 r1 |

对照工具自身也需反例。修改测试副本中步骤 06 的编号、14 的排名、12 的分数超过容差，分别应定位到对应步骤。缺第 17 步应报告未完成。旧入口必须继续拒绝只有 17 步的快照。

## 4. 独立参考环境与完整回归

仅重放真实 Mem0 时需要相邻参考仓库及独立环境。确认提交为 `01e71093f862b7a76d83384433f7be3a955da06e` 且参考源码和配置干净。若来源不符，保留现状并报告参考验证未完成。

```bash
git -C ../mem0 rev-parse HEAD
git -C ../mem0 status --short -- mem0 pyproject.toml
uv sync --locked --project comparison
uv run --offline --locked python -m pytest -q -s tests/test_basic_reference.py
uv run --offline --locked python -m pytest -q -s -rs
git diff --exit-code HEAD -- comparison/baseline.json
```

首个测试文件在隔离的临时环境运行新增共享样例，分别比较两侧的逻辑编号、范围、得分和数量。并列或无序且超过上限时不要求两侧选中同一子集。本地专有保护规则单独记录。完整回归还应保留原有两轮各 27 步、三组比较，不得跳过真实重放后宣称全套通过。

`--offline` 只约束 uv 获取依赖。macOS 可在环境准备后另做进程级禁网验收。

```bash
sandbox-exec -p '(version 1)(allow default)(deny network*)' uv run --offline --locked python -m pytest -q -s -rs
```

保留失败步骤、预期和实际。真实语义理解、持久化、并发和吞吐量不属于本轮结论。
