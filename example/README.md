# mem-lite v0.2.1 使用示例

用同一个问题“拿铁要加糖吗？”观察两位用户各自的记忆。前五个内存示例都新建一个 Memory 实例，互不依赖，退出后数据清空。只用 Python 3.11 标准库，无需模型密钥、数据库或 Mem0。

## 快速运行

在仓库根目录执行以下命令，依次运行五个内存示例。

```bash
uv run --locked python -m example
```

已有 Python 3.11 时也可直接执行 `python3.11 -m example`。请从项目根目录使用模块名运行，让 Python 能同时找到示例和产品包。

## 分别体验五个功能

| 运行命令 | 重点观察 |
| --- | --- |
| `uv run --locked python -m example.add_get` | 从写入回执拿到 ID，按 ID 读回原文、用户和分类。重复直写得到新 ID |
| `uv run --locked python -m example.messages` | 输入四条消息，系统指令和缺正文的消息被跳过，保留用户和署名助手的两条原文 |
| `uv run --locked python -m example.scopes` | 按用户跨会话列出，再加入会话或 Agent 条件。只按共享 Agent 筛选会看到两位用户 |
| `uv run --locked python -m example.search` | 查看第一名、评分明细、数量限制和最低分对结果的影响 |
| `uv run --locked python -m example.errors` | 区分未知 ID、合法查询无结果、身份参数错误和暂未支持的推理写入 |

## 读懂检索结果

示例给问题指定向量 `[1, 0]`，每条记忆也有预设向量。先按用户筛选，再用余弦相似度选取相关记忆。

| 用户 | 记忆 | 向量 | 分数 |
| --- | --- | --- | ---: |
| 甲 u1 | 喝咖啡不加糖 | [0.8, 0.6] | 0.8 |
| 甲 u1 | 喜欢徒步 | [0, 1] | 0 |
| 乙 u2 | 喝咖啡加糖 | [1, 0] | 1 |

乙的记录得分最高，但甲只取一条时，得到的仍是甲的无糖偏好。给甲两个名额，最低分为 0 时两条都返回，升到 0.8 时仅保留无糖偏好，升到 0.9 时结果为空。

**动手试试**　把“喝咖啡不加糖”的向量改为 `(8.0, 6.0)`，重新运行检索示例。方向没变，分数仍应是 0.8。想换成自己的文本时，也需要为新文本和问题补充非零二维向量。这里使用固定映射演示计算规则，不能据此评估真实模型的语言理解能力。

`example/vectors.py:3`

## 接入时注意

- 直写要显式传 `infer=False`。写入时直接指定 `user_id`，列出或检索时使用 `filters={"user_id": "u1"}`。
- `add`、`get_all` 和 `search` 在 `results` 中返回列表。`get` 返回一条记录或 `None`，`history` 直接返回事件列表。
- `get` 只按 ID 定位。多用户应用在展示内容前需要核对归属。

## 验证重启恢复

从根目录依次运行三条命令，每条都会启动新进程。这里用二维固定向量，无需下载嵌入模型。

```bash
export DEMO_ROOT="$(mktemp -d)"
uv run --locked --extra storage python -m example.persistent write "$DEMO_ROOT/fixed"
uv run --locked --extra storage python -m example.persistent reopen-add "$DEMO_ROOT/fixed"
uv run --locked --extra storage python -m example.persistent verify "$DEMO_ROOT/fixed"
```

第一次为甲写两次“喝咖啡不加糖”，得到两个不同的编号。第二次读取、查找并追加徒步。第三次只读。输出中的 ids 是当前编号，events 是用独立连接读到的新增事件，adds 是本进程对原文的编码次数，依次为 2、1、0。示例在数据目录旁保存核对文件，Memory 自身只从目录中的数据库恢复。

## 用本地 BGE 试两句中文改写

先按[验证指南第 4 节](../specs/003-persistent-memory/quickstart.md)准备本地分词器和 ONNX 权重，校验两个文件并设置 MEM_LITE_BGE_DIR。也可以复用已校验的模型目录。模型首次编码时加载到 CPU，不自动下载。另开数据目录，避免混用二维和 512 维向量。

```bash
uv run --locked --extra storage --extra bge python -m example.semantic write "$DEMO_ROOT/real" "$MEM_LITE_BGE_DIR"
uv run --locked --extra storage --extra bge python -m example.semantic query "$DEMO_ROOT/real" "$MEM_LITE_BGE_DIR"
```

第二个进程用“拿铁要加糖吗？”和“平时怎么去上班？”提问。查看 answers 中的 expected、actual 和 score，核对是否分别找到第一条咖啡偏好和第三条通勤方式。首个问题的耗时包含本地模型加载。

**数据管理**　每轮请用新的临时目录。用上下文管理器或 close 释放独占锁后再打开同一目录。模型改变时，即使新旧维度一致也应分开保存。若当前记忆已写入而历史提交失败，调用会报错，先按用户范围核实再决定是否重试。直接重试可能生成重复记忆。

示例目录包含原文。确认不再需要后，只清理本轮创建的临时目录和核对文件。若模型也放在该目录，清理前先决定是否保留，勿删除另行配置的共享模型。

## 更正、过期、删除与追溯

```bash
uv run --locked --extra storage python -m example.management
```

示例在临时目录操作两位用户的咖啡偏好。沿用原编号把无糖改成半糖，设为已过期，续期，再取消期限。观察每个 update 都会编码，包括只修改期限。过期后默认检索隐藏，按编号仍可读取。删除后重新打开目录，当前值为空，仍能看见六个事件。最后仅清理甲的早餐会话，乙的同名会话保留。

- 自定义编码器需支持 update，正文处理与 add 相同。直写仍需 infer=False。
- 传入已有 v0.2.0 数据目录会自动升级已知的旧历史表。请先关闭实例，完整备份整个目录。旧载荷的 expiration_date 现在会被解释为有效期。
- 按编号读取、更正、删除和查历史前，由调用方校验归属。普通删除保留历史原文。历史写入失败后当前值可能已变，先分别调用 get 和 history 核对。批量清理请显式限定用户，单独指定共享助手或会话可涉及多人。
