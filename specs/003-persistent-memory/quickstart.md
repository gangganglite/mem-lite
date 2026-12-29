# 003 · 持久化存储验证指南

以下命令已在本地验证，结果见[学习笔记](../../DOCS/学习笔记/v0.2.0.md)。命令从项目根目录运行，使用 Python 3.11、uv 和新的临时目录。运行前先记录每组预测。使用方式见[接口契约](contracts/memory.md)，存储增量见[故障状态表](data-model.md)。

## 1. 准备与简单回归

```bash
uv sync --locked
uv run --locked python -m example
uv sync --locked --extra storage
uv run --locked --extra storage python -m pytest -q tests/test_memory.py tests/test_search.py tests/test_basic_baseline.py
export DEMO_ROOT="$(mktemp -d)"
```

先确认原内存示例在不装可选依赖时可运行。后续各命令显式带上所需依赖组。不同轮次使用不同的 DEMO_ROOT。不要用真实用户目录。

## 2. 三个进程验证两次重启（SC-001、SC-006）

```bash
uv run --locked --offline --extra storage python -m example.persistent write "$DEMO_ROOT/fixed"
uv run --locked --offline --extra storage python -m example.persistent reopen-add "$DEMO_ROOT/fixed"
uv run --locked --offline --extra storage python -m example.persistent verify "$DEMO_ROOT/fixed"
```

- 第一个进程为甲、点餐助手、会话一连续两次直写“喝咖啡不加糖”，分类“饮品”。输出两个不同的编号、时间及两条事件。示例将核对用的回执和读取结果放在独立的临时对照文件，产品不得依赖该文件恢复数据。
- 第二个进程先按原编号、列表和跨会话检索核对已有两条，再写入“周末喜欢徒步”。该演示为徒步文本显式提供 [0, 1]。重启与读取期间写入编码次数为 0，追加后为 1。原编号、原时间不变。
- 第三个进程只读。预期三条记忆、三个 ADD，各自关联无误，旧记忆未重新编码。比较两个同分偏好时按编号集合核对。每一步都可在进程退出后运行下方只读查询。

```bash
sqlite3 -readonly -header -column "$DEMO_ROOT/fixed/history.sqlite" \
  'SELECT id, memory_id, event, old_memory, new_memory, created_at, updated_at, role, actor_id, is_deleted FROM history ORDER BY rowid'
```

没有 sqlite3 命令时由下节的持久化测试用独立只读连接完成同样检查。重启不允许重放原写入，也不能用新编号替换原编号。

## 3. 过滤、边界和故障（SC-003 至 SC-006）

```bash
uv run --offline --locked --extra storage python -m pytest -q -s \
  tests/test_persistent.py tests/test_persistent_failures.py tests/test_bge.py
```

| 单次改变的条件 | 预测与证据 |
| --- | --- |
| 固定查询 [1, 0]，甲的 A、B 为 [0.8, 0.6]、[0, 1]，乙的 C 为 [1, 0]。只切换用户 | 取一条时甲得 A 约 0.8，乙得 C 为 1。限定甲和不存在的会话为空。追加 60 条更高分的乙记录后甲仍得到 A，能检出先取全库候选再过滤的错误 |
| 仅改变最低分和名额 | 甲设 0 时 B 入选，乙设 1 时 C 仍入选。零名额返回空且仍编码一次。比较非单位向量和前三名，保留数据库原始分和公开评分明细 |
| 2 名用户 × 2 个助手 × 2 次会话，每条均达到门槛 | 选定 u1、a1、r1 的任意非空子集，重开前后列表及检索均按 7 组预期编号判定。单项各 4 条、双项各 2 条、三项 1 条。单独的 21 条等分样例默认各取 20 条 |
| 依次使写入、查询编码失败，再分别让写入和查询维度不符 | 四次分别报错，原记忆和事件不变。读取和列出不触发编码。恢复同一配置后可再次检索 |
| 在实际写 Point 前抛错 | 两端增量均为 0 |
| 临时历史库为目标文本设置插入前触发器，用 RAISE(ABORT) 拒绝新增事件 | 调用失败，重开后找到 1 条记忆、0 个事件。移除测试触发器再手工直写，累计 2 条记忆、1 个事件，只有新编号有关联事件 |
| 三条有效消息中第二条编码失败 | 第一条和对应 ADD 均保留，只编码两次，第三条不执行 |
| 退出上下文、重复关闭、初始化中途失败 | 释放已取得的资源，能立刻再次打开同一路径。独占锁冲突时不能静默建立内存实例 |

性能对照固定 21 条数据、相同查询和名额，在两个后端分别先预热，再重复 30 次，记录检索耗时中位数。真实模型首次加载单列，不与固定向量混算。

模型单元测试用可控输出验证输入指令、截断、延迟加载及错误行为。真实权重验收单独进行。

## 4. 中文改写实验（SC-002）

首次准备需要网络和约 95 MB 模型空间，另计可选依赖。已有同一快照时直接核验两个文件。仅下载到独立模型目录，权重不进入版本库。以下为 macOS 的获取与核验命令。

```bash
uv sync --locked --extra storage --extra bge
export MEM_LITE_BGE_DIR="$DEMO_ROOT/model"
(
  set -e
  base='https://modelscope.cn/models/Xenova/bge-small-zh-v1.5/resolve/08d7186b7de51be7c12444137221ad96825593d6'
  mkdir -p "$MEM_LITE_BGE_DIR/onnx"
  cd "$MEM_LITE_BGE_DIR"
  for file in tokenizer.json onnx/model.onnx; do
    curl --fail --location --retry 2 "$base/$file" --output "$file"
  done
  shasum -a 256 -c <<'HASHES'
48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26  tokenizer.json
69a0b846f4f116b5e6aabf9546ea6754d02264f3211a13a1bd69b31b8040749a  onnx/model.onnx
HASHES
)
```

两个文件均显示 OK 后，断网执行。显式选择真实验收时如缺模型或校验失败，报告未通过，禁止改用预设向量。

```bash
uv run --offline --locked --extra storage --extra bge python -m example.semantic write "$DEMO_ROOT/real" "$MEM_LITE_BGE_DIR"
uv run --offline --locked --extra storage --extra bge python -m example.semantic query "$DEMO_ROOT/real" "$MEM_LITE_BGE_DIR"
uv run --offline --locked --extra storage --extra bge python -m pytest -q -s -m real_model tests/test_bge_real.py
```

第一次仅写入甲的“喝咖啡不加糖”“周末喜欢徒步”“通勤坐地铁”。第二次只查询，保持默认最低分 0.1，取第一名。“拿铁要加糖吗？”应命中第一条，“平时怎么去上班？”应命中第三条。核对编号及原文、三条事件不变，记录模型修订、依赖版本、前缀、每题得分和首名命中数，目标 2/2。失败时另列全部候选作诊断，保留首次结果。两题不能代表整体召回率。

## 5. 独立参考重放与交付（SC-004、SC-006）

核对参考提交是 `01e71093f862b7a76d83384433f7be3a955da06e`，参考源码与包配置没有修改。来源不符时保留原状并单独报告未完成的参考项。

```bash
git -C ../mem0 rev-parse HEAD
git -C ../mem0 status --short -- mem0 pyproject.toml
uv sync --locked --project comparison
uv run --offline --locked --extra storage python -m pytest -q -s tests/test_persistent_reference.py
uv run --offline --locked --extra storage python -m pytest -q -rs -m 'not real_model'
uv run --offline --locked --extra storage ruff check .
uv run --offline --locked --extra storage ruff format --check mem_lite comparison example tests
git diff --exit-code HEAD -- comparison/baseline.json comparison/uv.lock
```

`--offline` 只限制 uv 获取依赖。macOS 可在环境准备完成后用 `sandbox-exec -p '(version 1)(allow default)(deny network*)'` 作为验收命令前缀，另行记录进程禁网结果。

参考对照核对前 17 步的 4 条记忆、4 个事件、11 次单条编码，参考近期消息、批量编码及抽取均为零。两端核对重启和事件失败的增量，保留旧的两轮 27 步重放及三组对比。未运行真实模型或参考环境时分开标记，不据离线结果推断其通过。

评审时分别用原编号、候选及分数、事件关联解释跨会话恢复、乙未挤掉甲、失败再写产生新编号。记录第一个出现偏差的步骤、预期和实测值。
