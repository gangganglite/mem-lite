# 003 · 同步 Memory 接口契约

以下是 v0.2.0 的 Python SDK 契约。原有四个操作保留签名和返回结构。

## 1. 创建与关闭

```python
from mem_lite import BgeSmallZh, Memory

embed = BgeSmallZh(model_dir=".mem-lite/models/bge-small-zh-v1.5")
with Memory(embed=embed, path=".mem-lite/agent") as memory:
    receipt = memory.add("喝咖啡不加糖", user_id="u1", run_id="r1", infer=False)
    mid = receipt["results"][0]["id"]

with Memory(embed=embed, path=".mem-lite/agent") as memory:
    item = memory.get(mid)
    hits = memory.search("拿铁要加糖吗？", filters={"user_id": "u1"}, top_k=1)
```

| 入口 | 契约 |
| --- | --- |
| `Memory(*, embed, path=None)` | embed 为可调用对象。省略 path 或传 None 时仍是独立内存实例。显式传非空字符串或 Path 表示持久目录，自动创建缺失目录。禁止因目录锁定、权限或依赖错误而静默退回内存 |
| `BgeSmallZh(model_dir)` | 读取指定本地快照，实例满足下面的向量函数约定。构造和导入不加载权重，不下载文件 |
| `embed(text, action)` | 逐条写入使用 `"add"` 和原文，合法检索使用 `"search"` 和去首尾空白的问题，返回有限、非零、等维实数序列。每条有效消息或问题各调用一次。查询零名额也调用 |
| `close()` | 可重复调用，关闭自有资源并释放目录锁。此后四项操作均抛 RuntimeError。外部传入的 embed 生命周期由调用方管理 |
| `with Memory(...) as memory` | 进入时返回实例，离开时关闭，不吞业务异常。支持两个模式 |

内存路径不导入任何可选第三方依赖。固定向量配合持久目录只依赖 `storage`。同一目录同一时刻只开一个实例。重新打开时须传入兼容的编码器。维度不同时在向量操作中拒绝，同维不同模型无法自动识别。若模型不可用，仍可读取、列出已有数据。

## 2. 公开操作

| 调用 | 约定 |
| --- | --- |
| `add(messages, *, user_id=None, agent_id=None, run_id=None, metadata=None, infer=True)` | 本版只支持显式 `infer=False`。单条文本、单条消息字典或消息列表按原规则校验。系统消息与缺角色、正文的消息跳过。按顺序保存，每条在事件提交后生成独立回执 |
| `get(memory_id)` | 直接按编号读取，未知有效编号返回 `None`。无用户鉴权，应用在展示前必须核验归属 |
| `get_all(*, filters=None, top_k=20)` | 要求合法范围，正整数上限。按所有条件交集列出，无排序承诺 |
| `search(query, *, filters=None, top_k=20, threshold=0.1, explain=False)` | 要求非空问题和合法范围。名额非负整数，最低分为闭区间 [0, 1] 内有限数。仅按语义分入选，最终分降序，同分次序不限 |

写入至少提供一个显式身份。列表和检索只能通过 `filters` 指定用户、Agent 和会话的非空子集，拒绝其他字段和顶层身份参数。布尔值不能用作名额或最低分。身份与普通元数据规则见数据模型。

`specs/003-persistent-memory/data-model.md:22`

**返回形状**

- 直写、列表、检索均返回 `{"results": [...]}`。全部跳过、无匹配、合法零名额时相应列表为空。批中失败直接抛错，先前已提交的数据保留。
- 写入回执含 `id、memory、event、role、actor_id`。事件类型为 ADD，缺署名时 actor_id 为 None。事件自身编号只供存储核验。
- 读取项含 `id、memory、hash、created_at、updated_at、role、metadata` 和已指定的身份字段。有署名时包含 actor_id。单条读取含 `score=None`，列表项无 score，命中项带数值 score。空附加信息返回 None，不暴露内部向量。
- 仅检索且开启解释时添加 `score_details`。设数据库原始语义分为 s，`semantic_score` 与 `raw_score` 为 s，`bm25_score` 和 `entity_boost` 为 0，`max_possible_score` 为 1，`threshold` 为调用门槛，`final_score` 和公开 score 为 min(s, 1)。用未舍入的 s 与门槛比较，等于门槛保留。

## 3. 错误与可恢复性

| 情况 | 调用方可观察行为 |
| --- | --- |
| 未提供写入归属、消息结构不合法 | 沿用 ValidationError。普通输入、身份值、筛选及范围参数错误沿用 ValueError |
| 未显式关闭推理 | 归属合法时抛 NotImplementedError，提示使用直写 |
| 选择了缺失依赖的能力 | ImportError 指明应启用的依赖组，模型相关导入延迟到首次编码 |
| 模型文件缺失、内容校验失败或推理失败 | 内置编码器抛 RuntimeError，说明失败阶段并保留原始原因。自定义编码器异常按原样传播 |
| 返回向量无效或维度冲突 | ValueError 指明向量问题，维度冲突含预期与实际值。已有数据不变 |
| 已有集合结构不兼容 | ValueError，拒绝覆盖、删除或重建 |
| 目录、锁、Point 或事件写入失败 | 传播原始存储异常，保留失败原因，不跨库回滚。事件失败后按范围核查再决定是否手工重试 |

拒绝输入时不改变已有数据。调用方不能依靠“出现异常”推断本批完全未落盘。新增事件按独立数据库核对，本版不提供公开的历史、修复、更新或删除方法。
