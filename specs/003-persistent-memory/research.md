# 003 · 持久化存储技术调研

2026-12-29。已核对相邻 Mem0 2.2.1 的提交为 `01e71093f862b7a76d83384433f7be3a955da06e`，源码和包配置无本地变动。以下为源码、依赖清单及模型发布信息的调研结论，所有运行结果均待实现后验证。

## 1. 在哪里替换存储

**决策**　沿用 `Memory(embed=...)`，仅增加可选关键字 `path`。未传路径时继续用实例内的两个列表。传路径时由 `PersistentStore` 协调 Qdrant 和 SQLite。两种存储共用一份结构化协议，包含 `dimension`、`append`、`get`、`list`、`candidates`、`close`。

**理由**　现有调用已经把一条记忆与一个新增事件同时交给 `append`。把持久化顺序限制在该边界内，消息清洗、身份校验、回执和最终排名只需维护一份。产品不依赖参考包。旧的内存用法可以完全离线运行。

`mem_lite/memory.py:72`

`mem_lite/store.py:10`

**备选**　复制一套公开方法容易让默认值和报错分叉。全局供应商注册表会提前引入多供应商配置。当前只需要两种存储方式和一个向量函数。

## 2. 怎样让中文改写可离线复现

**决策**　用 [BAAI/bge-small-zh-v1.5 模型卡](https://modelscope.cn/models/BAAI/bge-small-zh-v1.5)规定的检索指令及首词元汇聚，选 [Xenova 的 ONNX 导出](https://modelscope.cn/models/Xenova/bge-small-zh-v1.5)。仅使用未量化的 `onnx/model.onnx` 和 `tokenizer.json`。发布清单中两者的文件修订均为 `08d7186b7de51be7c12444137221ad96825593d6`，按验证指南中的 SHA-256 固定实际内容。

- 新增可调用对象 `BgeSmallZh(model_dir)`。构造只记路径，首次编码才加载本地分词器和 CPU 推理会话，成功后实例内复用。禁止隐式下载和联网回退。文件缺失时仍可打开已有数据并按编号或范围读取。
- 写入用原文。检索对去除首尾空白的问题加前缀“为这个句子生成表示以用于检索相关文章：”。只对送入模型的副本处理。含特殊词元最多 512 个位置，超长截尾，保存的原文不截断。
- 按模型声明的输入名提供整数编号、注意力掩码及需要的分段编号。读取最后一层的首词元，核对输出形状、非零及有限性，做 L2 归一化得到 512 维向量。输出不符即报错，不用随机向量补位。
- 拟将 [onnxruntime 1.23.2](https://pypi.org/project/onnxruntime/1.23.2/#files)、[tokenizers 0.22.2](https://pypi.org/project/tokenizers/0.22.2/#files) 与 NumPy 2.4.6 放进 `bge` 可选依赖。前两项的发布清单有适配当前 Intel macOS 和 Python 3.11 的安装包。锁定、实际加载及两条问法的排名仍需验证。

**理由**　中文样例无需向外部服务发送原文，下载一次后可以在断网条件下复验。查询与文档的编码策略可以分别观察。模型元数据见[文件清单](https://modelscope.cn/api/v1/models/Xenova/bge-small-zh-v1.5/repo/files?Recursive=true)与[模型配置](https://modelscope.cn/models/Xenova/bge-small-zh-v1.5/resolve/master/config.json)。

**备选**　OpenAI 兼容服务需要服务地址、可用凭据和联网，结果受服务端版本影响。Sentence Transformers 的调用更简短，需额外验证本机 PyTorch 兼容性。这里选择固定模型的轻量本地推理，代价是自行维护分词、汇聚和模型文件校验。Mem0 的写入与查询会分别传递动作，具体编码方式由供应商决定。

`../mem0/mem0/memory/main.py:904`

`../mem0/mem0/memory/main.py:1652`

## 3. 什么决定重启后还能读到数据

**决策**　`storage` 可选依赖采用与参考环境一致的 `qdrant-client==1.21.0`。显式使用目录模式，每个根目录一个 `memories` 集合，单个未命名稠密向量，余弦距离。已有集合读取其结构与维度，拒绝非预期布局。新集合在第一条有效写入时按向量长度建立。空库搜索不会决定未来写入的维度。

`comparison/uv.lock:472`

`../mem0/mem0/vector_stores/qdrant.py:84`

`../mem0/mem0/vector_stores/qdrant.py:145`

**理由**　本地客户端从路径恢复集合，并对目录加独占锁。使用上下文管理器显式关闭两个资源，构造失败也释放已打开的资源。重启实验用独立进程。仅重建对象不足以证明跨进程恢复。不要把向量配置中的 `on_disk` 当成本地目录的替代品。

`comparison/.venv/lib/python3.11/site-packages/qdrant_client/local/qdrant_local.py:90`

`comparison/.venv/lib/python3.11/site-packages/qdrant_client/local/qdrant_local.py:170`

**备选**　独立 Qdrant 服务适用于并发和索引性能实验，本版无需部署服务。内存目录无法验证重启。已知偏差是参考端预先配置维度且支持稀疏向量，本版延迟建集合，只对照纯语义行为。维度相同不能证明模型兼容，换模型必须换目录。

## 4. 为什么查询不能直接传最低分

**决策**　将所有指定身份作为 `must` 条件传给列表和查询。语义查询依照参考取最多 `max(4 × top_k, 60)` 个候选，不向客户端传 `score_threshold`。按原始分数保留 `score >= threshold`，最终分封顶 1，再排序截取。请求零条仍编码和检查维度，直接返回空列表。

**理由**　已安装的本地客户端在余弦分数小于或等于门槛时中断，参考评分函数仅剔除严格低于门槛的候选。若把 1 直接下推，乙唯一得分 1 的记忆可能消失。浮点对照允许绝对误差 1e-6，筛选本身不加容差。

`comparison/.venv/lib/python3.11/site-packages/qdrant_client/local/local_collection.py:937`

`../mem0/mem0/utils/scoring.py:110`

`../mem0/mem0/vector_stores/qdrant.py:445`

`../mem0/mem0/memory/main.py:1654`

**备选**　先取全库前几名再过滤会漏掉范围内记录。扫描所有向量再自行算分会绕开要验证的数据库行为。客户端用 float32 保存余弦向量，极大或极小分量可能溢出或下溢。进入持久化后端前复用安全单位化处理写入和查询，预期方向不变，保留原始数据库分用于定位舍入差异。边界差异纳入对照报告。

`mem_lite/scoring.py:25`

`comparison/.venv/lib/python3.11/site-packages/qdrant_client/local/local_collection.py:3152`

## 5. 两次写入之间失败时应看到什么

**决策**　每条消息先完成 Point 写入，再用标准库 sqlite3 参数绑定和单条事务保存 ADD。新增事件有独立编号。只有提交成功才产生该条回执。事件失败时回滚本次历史事务、向上抛错并保留当前记忆。后续消息停止处理。

`../mem0/mem0/memory/main.py:1990`

`../mem0/mem0/memory/storage.py:108`

`../mem0/mem0/memory/storage.py:163`

**理由**　SQLite 事务不覆盖 Qdrant。按此顺序能够重现“报错后仍可搜到”的状态。用临时库中仅针对本条的插入触发器拒绝 ADD，重启后检查增量为 1 条记忆、0 个事件。解除故障后手工重试预期累计 2 条记忆、1 个事件。

**备选**　自动删除已写入的数据或后台补写都会改变已确认的部分失败语义。ORM 对当前单表单条事务没有额外收益。

## 6. 怎样证明兼容性

**决策**　保留原 27 步快照和 17 步内存采集入口。持久化采集器复用同样的步骤和比较器，从已打开的客户端精确计数，通过独立只读连接核对已提交事件。另按编号验证各字段。重启时保留真实编号和时间值，只在跨实现对照时归一化。

`comparison/basic.py:55`

`comparison/record.py:52`

**理由**　原采集器依赖内存列表，单凭回执数量无法验证落盘。参考环境的普通入口要求初始状态全空，重启对照要单设受限入口，并按上次保存的实际编号验证其初始状态。保持原入口的空库检查。

**备选**　直接复用内存计数或每次重启重放写入都可能造成假通过。真实模型样本单独计算首名命中数，固定向量只判断控制流程与评分。
