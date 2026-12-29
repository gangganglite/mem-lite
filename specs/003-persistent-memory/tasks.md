---
description: "003 · 持久化存储（v0.2.0）的开发、对照与学习任务"
---

# Tasks · 003 持久化存储（v0.2.0）

**状态**　44 项任务已完成。禁网回归 144 项通过，真实模型 1 项单独通过。[学习总结](../../DOCS/学习笔记/v0.2.0.md)待评审。

**输入**　[需求规格](spec.md)、[技术设计](plan.md)、[调研](research.md)、[数据模型](data-model.md)、[接口契约](contracts/memory.md)、[验证指南](quickstart.md)。

**格式与路径**　代码和命令以仓库根目录为起点。设计引用相对本清单。字段引用中的 `payload` 表示当前记忆的业务字段，`history` 表示新增事件表。`[P]` 仅适用于下文列出的同一并行组。每个故事都要用独立临时目录和虚构样本验收，不沿用其他故事的数据。

**执行约定**　先写预测，再为新行为编写测试并确认能检出缺失或错误的实现。已有行为直接保留回归证据。修复缺陷前先复现。每完成一项并核实结果后勾选对应任务。对照环境、模型或测试未运行时明确记录，不能计为通过。

## Phase 1 · 环境与基线

**目标**　保留 v0.1.0 的默认使用方式，将持久化、真实模型和参考环境分别管理。

- [X] T001 [P] 按 `comparison/record.py` 的来源检查核对相邻 Mem0 2.2.1、提交 `01e71093f862b7a76d83384433f7be3a955da06e` 及工作树。用 `comparison/compare.py` 核验 `comparison/baseline.json` 的 27 步完整性，保留原快照及 `comparison/uv.lock` 的校验值供交付复核。
- [X] T002 [P] 在 `DOCS/学习笔记/v0.2.0.md` 写下参考源码入口、三个进程的状态预测、甲乙得分手算、两句改写目标及七种故障的增量预测。预留实测、首个差异和局限，按 [调研](research.md) 记录两端的写入次序。
- [X] T003 在 `pyproject.toml` 按技术设计声明 storage、bge 可选依赖和 real_model 测试标记，仅更新主项目 `uv.lock`。用 Python 3.11 执行 `uv sync --locked`，验证 `example/__main__.py` 无可选依赖也能运行，再同步 storage 并按验证指南第 1 节运行原有本地回归。

**检查点**　主环境无需 Mem0 或模型权重即可运行原有示例。参考来源不符时保留原状，独立部分继续，参考验收单独标明阻塞。

## Phase 2 · 共享基础

**目标**　两种后端共用领域对象、存储协议与向量校验。完成本阶段后开始各故事的实现。

- [X] T004 在 `tests/test_memory.py` 增加内存模式的领域回归，核对事件编号独立、同文不同编号、读取副本和原回执字段。在 `tests/test_search.py` 保留极端向量、空库查询与阈值等号反例。
- [X] T005 [P] 在 `mem_lite/models.py` 提取 StoredItem，让 MemoryRecord 继承公共字段，调整命中类型并为新增事件分配独立编号。依据 `data-model.md:24` 的 `SearchHit.record`、`SearchHit.score`，`data-model.md:31` 的 `MemoryRecord.vector`，`data-model.md:49` 的 `AddEvent.id`，`data-model.md:54` 的 `AddEvent.memory_id` 及 `data-model.md:55` 的 `AddEvent.old_memory` 和 `AddEvent.new_memory`，`data-model.md:56` 的 `AddEvent.event`，`data-model.md:57` 的 `AddEvent.created_at` 和 `AddEvent.updated_at`，`data-model.md:59` 的 `AddEvent.role` 和 `AddEvent.actor_id`。
- [X] T006 [P] 在 `comparison/persistent.py` 准备无 SDK 导入的共享样例与观测格式，复用 `comparison/basic.py` 和 `comparison/scenarios.py` 的固定输入，补充三进程回执、超额干扰项与故障预期。预期成员按逻辑编号手工列出，独立保留原始编号和时间。
- [X] T007 在 `mem_lite/store.py` 定义 dimension、append、get、list、candidates、close 协议，适配 InMemoryStore 并保留 records 和 events 观测。在 `mem_lite/memory.py` 调整读取格式化类型，复用 `mem_lite/scoring.py` 的校验与单位化。依据 `data-model.md:43` 的 `Point.vector` 维度规则。复跑 T004 与原 17 步内存对照。

**检查点**　原内存用例、回执、独立事件和固定向量对照通过。产品代码不导入比较工具或可选推理运行时。

## Phase 3 · US1 重启后按原编号找回偏好（P1）🎯 MVP

**目标**　持久化直写、按编号读取、列表、基础检索和 ADD，覆盖 FR-001、FR-002、FR-003、FR-004。

**独立验收**　使用固定二维向量和一个新目录。进程一写两次偏好。进程二先核对两条，再追加徒步。进程三只读。两次重启后的记忆与事件数分别为 2/2、3/3，原编号与时间一致，旧文本重新编码次数为零。

### 契约与反例

- [X] T008 [P] [US1] 在 `tests/test_persistent.py` 编写构造、上下文、直写与读回契约测试。覆盖空目录、未知编号、同文重复、系统与缺字段消息、署名、冲突身份、嵌套副本、无损 JSON、不开推理和关闭后四项操作。加入三次独立子进程的恢复断言，禁止以重放写入代替重启。
- [X] T009 [P] [US1] 在 `tests/test_persistent_failures.py` 编写生命周期测试，覆盖空路径、缺依赖、锁冲突、不兼容集合、初始化中途失败、重复关闭及某一资源关闭异常。核对目录可再次打开、原数据未被重建、外部编码器未被关闭。

### 存储与接口

- [X] T010 [P] [US1] 在 `mem_lite/history.py` 创建 history 表及参数化单事件事务，提供提交、回滚和关闭。逐列依据 `data-model.md:53` 的 `history.id`，`data-model.md:54` 的 `history.memory_id`，`data-model.md:55` 的 `history.old_memory` 和 `history.new_memory`，`data-model.md:56` 的 `history.event`，`data-model.md:57` 的 `history.created_at` 和 `history.updated_at`，`data-model.md:58` 的 `history.is_deleted`，`data-model.md:59` 的 `history.role` 和 `history.actor_id`。
- [X] T011 [P] [US1] 在 `mem_lite/persistent.py` 实现可逆的 Point 与 StoredItem 映射。按 `data-model.md:30` 的 `Point.id` 和 `StoredItem.id`、`data-model.md:31` 的 `Point.vector`、`data-model.md:32` 的 `payload.data` 和 `StoredItem.text`、`data-model.md:33` 的 `payload.user_id`、`payload.agent_id`、`payload.run_id` 和 `StoredItem.scope`、`data-model.md:34` 的 `payload.role`、`payload.actor_id`、`StoredItem.role`、`StoredItem.actor_id`、`data-model.md:35` 的 `payload.hash` 和 `StoredItem.hash`、`data-model.md:36` 的 `payload.created_at`、`payload.updated_at`、`StoredItem.created_at`、`StoredItem.updated_at` 处理系统字段。按 `data-model.md:37` 与 `data-model.md:39` 的 `StoredItem.metadata` 处理其他业务字段，写前拒绝不能无损往返的值。
- [X] T012 [US1] 在 `mem_lite/persistent.py` 实现 PersistentStore 打开和关闭。按 `data-model.md:9` 与 `data-model.md:10` 管理两处数据，按 `data-model.md:43` 的 `Point.vector` 与 `PersistentStore.dimension` 规则延迟创建集合、重开时检查布局及余弦距离。初始化与关闭异常时释放已取得的资源，保留原始异常。
- [X] T013 [US1] 在 `mem_lite/persistent.py` 串联 append，写入前检查元数据和向量，先确认 Qdrant upsert 完成再提交 ADD。按 `data-model.md:16` 的 `Point.id` 与 `history.memory_id` 关联，重开时直接读当前集合，不重放事件。
- [X] T014 [US1] 在 `mem_lite/persistent.py` 实现 retrieve、scroll 与 query_points，读回仅取 payload。为列表和查询共用所有显式身份的 must 过滤。空库和零名额按契约处理，候选交给公共排名，原始分映射到 `data-model.md:24` 的 `SearchHit.score`。
- [X] T015 [US1] 在 `mem_lite/memory.py` 接入可选 path、存储选择、close 与上下文协议。按 [接口契约](contracts/memory.md) 延迟导入持久化依赖，关闭后拒绝操作，维持四个操作的默认值。保留原消息和身份校验，每条只在两端成功后追加回执。
- [X] T016 [US1] 在 `example/persistent.py` 实现 write、reopen-add、verify 三个独立入口，按验证指南第 2 节记录原始回执、读取结果和编码次数，使用独立核对文件及只读 SQLite 连接，确保产品无需核对文件即可恢复。
- [X] T017 [US1] 运行 `tests/test_persistent.py`、`tests/test_persistent_failures.py` 的本故事用例及 `example/persistent.py` 三个进程。逐条核对 Point、事件编号与字段、列表和跨会话检索，确认读取及重启不调用编码器、同分项按集合比较。

**检查点**　SC-001 通过后可独立演示本版最小功能。使用者不需要先配置 BGE。

## Phase 4 · US2 换一种说法找回相关原文（P1）

**目标**　调用方提供原文和问题即可完成中文检索，验证 FR-004、FR-007、FR-009。真实模型和固定向量使用不同目录。

**独立验收**　新进程在三条中文记忆中分别询问拿铁和通勤，默认最低分下首名应命中第一、第三条原编号，目标 2/2。缺模型时检索报错，仍能按编号和范围读取。

### 契约与反例

- [X] T018 [P] [US2] 在 `tests/test_bge.py` 使用可控的分词与推理输出，覆盖导入和构造不加载、首次加载与复用、动作前缀、截断不改原文、输入名、首词元、归一化、无效输出、缺文件、校验失败和缺依赖。验证模型故障仅影响需要编码的操作。
- [X] T019 [P] [US2] 在 `tests/test_bge_real.py` 编写 real_model 标记的跨进程测试，使用故事二原文和两道原题，断言首名编号及三条事件保持不变。推理依赖仅在测试体内加载，显式运行时缺少权重须报告失败，禁止固定向量代替。

### 编码器与真实验收

- [X] T020 [P] [US2] 在 `mem_lite/embeddings.py` 实现 BgeSmallZh 的首次加载和实例内复用。按 [验证指南第 4 节](quickstart.md) 校验两个文件，创建本地 CPU 推理会话，不自动联网。按接口契约区分依赖缺失、文件错误和推理异常。
- [X] T021 [P] [US2] 按 `specs/003-persistent-memory/quickstart.md` 第 4 节在临时目录准备并核验 `tokenizer.json` 与 `onnx/model.onnx`，设置 MEM_LITE_BGE_DIR。使用主项目 `uv.lock` 同步 storage 与 bge，保留修订和校验结果，权重不进入仓库。
- [X] T022 [US2] 在 `mem_lite/embeddings.py` 按 [调研第 2 节](research.md) 区分 add 原文和 search 指令，完成截断、模型输入、最后一层首词元提取及 L2 归一化。按 `data-model.md:31` 和 `data-model.md:43` 的 `Point.vector` 验证结果，按 `data-model.md:32` 的 `payload.data` 保留原文。
- [X] T023 [US2] 在 `mem_lite/__init__.py` 导出 BgeSmallZh。用 `tests/test_bge.py` 确认默认导入不加载推理库，原有可调用向量函数仍可使用，自定义异常按原样传播。
- [X] T024 [US2] 在 `example/semantic.py` 实现独立 write 与 query 入口。输出预期和实测原编号、首次得分、命中数及耗时。仅在未命中时另列候选，保留第一次检索的结果。
- [X] T025 [US2] 按 `specs/003-persistent-memory/quickstart.md` 第 4 节断网运行 `example/semantic.py` 与 `tests/test_bge_real.py`。记录模型版本、依赖、前缀、两题结果、失败样本、冷启动耗时与查询耗时。明确区分未运行、未通过和 2/2 命中。

**检查点**　以 SC-002 独立判定两道问题，记录模型不可用时的读取结果。两题的命中率不能外推为整体召回率。

## Phase 5 · US3 换用户或限定会话后只返回范围内的记忆（P1）

**目标**　落实 FR-005、FR-006、FR-009 的范围、名额和打分契约。用固定样例区分用户隔离、排序误差与模型质量。

**独立验收**　用两个用户、两个助手、两个会话的八条记录验证七种范围。重开前后，单条件各返回四条、双条件各两条、三条件一条。另用故事三的 A、B、C，加入 60 条属于乙的更高分记录后甲的首名仍为 A。

### 契约与反例

- [X] T026 [P] [US3] 在 `tests/test_persistent.py` 覆盖重启前后七组列表与检索、用户切换、额外 60 条干扰、跨会话和空交集。补测顶层身份、未知条件、身份缺失、最低分与名额非法、空问题、默认 20 条容量及零名额调用次数。
- [X] T027 [P] [US3] 在 `tests/test_search.py` 增加可控原始分的排名和 explain 契约测试。区分恰好等于门槛、略低于门槛、略高于 1 的原始分，保留同分、前三名、非单位和极端向量回归。
- [X] T028 [P] [US3] 在 `tests/test_persistent_reference.py` 为前 17 步和共享排名样例写独立对照断言。用测试副本构造缺步骤、错误编号、交换非并列名次和分差超限，确认能检出偏差。保留原 27 步完整性检查。

### 过滤、评分与对照

- [X] T029 [P] [US3] 在 `mem_lite/persistent.py` 的列表和候选查询中复用同一个身份过滤器，保证 scroll_filter 与 query_filter 的条件一致，核对 `data-model.md:33`、`data-model.md:45` 的 `Scope.user_id`、`Scope.agent_id`、`Scope.run_id`。查询使用 `max(4 × top_k, 60)` 候选且不下推分数门槛，写入和查询在进入后端前共用安全单位化处理。
- [X] T030 [P] [US3] 在 `mem_lite/scoring.py` 和 `mem_lite/memory.py` 按 `data-model.md:24` 的 `SearchHit.score` 分离原始分与最终分。按接口契约第 2 节处理等号、封顶、降序截取及全部解释字段。只在对照时使用误差容限。
- [X] T031 [P] [US3] 在 `comparison/persistent.py` 实现持久化采集器，复用 `comparison/scenarios.py` 的前 17 步和 `comparison/basic.py` 的 compare_prefix、共享样例。逐步采集真实点数、独立连接可见的历史数和编码次数，比较原始快照副本和两种本地模式，保留第一处差异。
- [X] T032 [US3] 运行 `tests/test_persistent.py`、`tests/test_search.py` 和 `tests/test_persistent_reference.py` 的本故事用例。核对七组成员、前三名、等分边界、21 条容量及前 17 步末态 4 条记忆、4 个事件、11 次编码。核对无近期消息、批量编码和抽取，分数绝对误差不超过 1e-6。

**检查点**　SC-003 的越界和合格漏项均为零。SC-004 在固定样例上通过，实时参考重放在第七阶段汇总。

## Phase 6 · US4 分辨写入失败后还留下了什么（P2）

**目标**　按 FR-007、FR-008 核对每个故障发生前后两端的状态，找出直接重试产生重复记忆的条件。

**独立验收**　每种故障从各自的已知状态开始。当前记忆保存后拒绝事件，重开后增量为 1/0，解除故障再手工直写累计 2/1。三条消息的第二条编码失败时只增加 1/1。其余五类失败增量均为 0/0，已有记录不丢失。

### 契约与反例

- [X] T033 [P] [US4] 在 `tests/test_persistent_failures.py` 分别注入写入和查询编码失败、两类维度不符、Point 写入前拒绝、SQLite 事件拒绝与批中断。按 `data-model.md:71` 至 `data-model.md:79` 逐项检查异常、后续调用、恢复后查询和重开后的两端增量。
- [X] T034 [P] [US4] 在 `tests/test_persistent_reference.py` 编写 mem-lite 与 Mem0 的同输入故障、重开和手工重试对照。只给临时历史库的目标文本设置 BEFORE INSERT 触发器执行 RAISE(ABORT)，解除触发器再重试。断言只有新编号关联新增事件，核对两侧提交、版本和重开前的原始编号。

### 故障处理与重放

- [X] T035 [P] [US4] 在 `mem_lite/scoring.py` 和 `mem_lite/memory.py` 完善 `data-model.md:43` 中 `Point.vector` 的维度诊断和逐条失败传播。错误指明期望与实际维度。区分无匹配、校验失败和生成失败，失败后停止后续编码并保留已完成项。
- [X] T036 [P] [US4] 在 `mem_lite/persistent.py` 和 `mem_lite/history.py` 核实并补齐事务异常路径。按 `data-model.md:75` 至 `data-model.md:78` 保留原错，仅回滚失败的本次历史事务。重开时不撤销当前记忆、不补写事件、不自动重试。已有行为符合时保留故障回归证据。
- [X] T037 [P] [US4] 在 `comparison/record.py` 新增专用临时目录的参考重开入口，沿用来源核验和禁网隔离。首轮必须空库，后续进程按原编号校验初态，显式关闭客户端与历史连接。默认入口和原有 basic 入口仍拒绝非空初态。
- [X] T038 [US4] 在 `comparison/persistent.py` 串联独立参考进程与本地进程的重开、故障和手工重试。保留各自的原始编号与时间，跨实现才映射编号并核对关联。按 `comparison/pyproject.toml` 执行 `uv sync --locked --project comparison`，不修改参考源码或锁文件。
- [X] T039 [US4] 运行 `tests/test_persistent_failures.py` 和 `tests/test_persistent_reference.py`，逐项对比失败前、报错后、重启后和手工重试后的记录。核对已提交事件、调用次数与第三条消息未执行的证据，差异定位到首个异常步骤。

**检查点**　SC-005 的七类故障全部有证据。真实参考若有差异，分开记录参考结果、规格预测和本地行为，不能以内存模拟替代实测。

## Phase 7 · 综合验收与学习总结

**目标**　确认四个故事组合后依然成立，保留可重复的演示、与 Mem0 的差异及 SC-006 的解释依据。

- [X] T040 [P] 在 `example/README.md` 说明原内存入口和两个新增示例的命令、依赖、独立目录、进程顺序、预期输出与清理范围。注明按编号读取的鉴权边界、目录独占、同维不同模型不可混用和部分失败后的重试风险。
- [X] T041 [P] 在 `comparison/persistent.py` 增加独立耗时观测，用相同输入和名额在两个后端各写 21 条，预热后各测 30 次检索，记录中位数。将真实模型冷启动单列，不把时间作为通过门槛。
- [X] T042 按 `specs/003-persistent-memory/quickstart.md` 第 1 至 4 节用全新目录复演原内存、固定持久化和真实语义示例，核对命令与输出。执行 T041，保留环境、测量口径及实际耗时，区分禁网执行与 uv 离线取包。
- [X] T043 按 `specs/003-persistent-memory/quickstart.md` 第 5 节运行独立参考、全量非模型回归、Ruff 检查及格式检查。核对 `tests/test_baseline.py` 的两轮 27 步及三组比较、`tests/test_persistent_reference.py` 的 17 步与故障对照，复核 T001 的只读文件及参考仓库，列出未运行项。
- [X] T044 在 `DOCS/学习笔记/v0.2.0.md` 汇总 SC-001 至 SC-006 的命令、预测、实测、模型版本、差异和局限。用原编号解释跨会话恢复，用候选和得分解释甲乙隔离，用两次回执或错误及事件关联解释重试重复。交由用户评审，不自动进入下一版。

**检查点**　分别报告默认环境、持久化、真实模型和 Mem0 对照结果。功能测试通过与用户确认学习总结分别记录。

## 依赖与执行顺序

```mermaid
flowchart TD
    A[环境与基线] --> B[共享基础]
    B --> C[US1 固定向量持久化 MVP]
    C --> D[US2 中文改写]
    C --> E[US3 范围与排名]
    C --> F[US4 部分失败]
    D --> G[综合验收与学习总结]
    E --> G
    F --> G
```

- 按编号顺序执行即可。阶段一、二是共同前置。US1 提供后续三个故事需要的持久化通路。US2、US3、US4 的验收都使用自己的新数据，彼此无需共享运行结果。
- US2 的编码器可与 US3 的固定向量工作并行。US3 与 US4 共用持久化、评分和对照文件，默认先完成 US3 再修改这些文件。若单独验收 US4，T038 使用 T006 的观测格式与 T037 的独立入口，无需执行 17 步采集。
- 每组测试先于对应实现。需要修改同一文件的任务串行。修改主环境依赖时暂停其他使用该环境的命令。所有故事通过或明确列出未通过项后汇总，不把欠缺的证据标为完成。

## 并行示例

以下每一行是一组可并行任务。完成表中前置后再启动该组。没有标记的任务按顺序执行。

| 范围 | 前置 | 可并行的工作 |
| --- | --- | --- |
| 环境 | 编码获准 | T001 核查基线、T002 写实验预测 |
| 基础 | T004 | T005 领域对象、T006 固定输入 |
| US1 | T007 | T008 读写契约、T009 资源释放测试 |
| US1 | T008、T009 | T010 历史事务、T011 Point 映射 |
| US2 | T017 | T018 无权重契约、T019 真实模型契约 |
| US2 | T018、T019 | T020 实现本地加载、T021 准备模型环境 |
| US3 | T017 | T026 作用域测试、T027 评分测试、T028 对照测试 |
| US3 | T026 至 T028 | T029 数据库过滤、T030 公共排名、T031 持久化采集 |
| US4 | T017 且共享测试文件空闲 | T033 本地故障、T034 参考对照契约 |
| US4 | T033、T034 且共享代码文件空闲 | T035 输入与批次错误、T036 历史事务异常、T037 参考进程重开 |
| 收尾 | 四个故事均完成 | T040 示例说明、T041 耗时观测 |

## 实施策略与覆盖核对

先完成 T001 至 T017，演示固定向量跨进程恢复，再分别验证模型、作用域和故障。真实权重不可用时继续固定向量与故障对照，保持真实验收任务未勾选。

| 成功标准 | 对应功能需求 | 主要证据 |
| --- | --- | --- |
| SC-001 | FR-001、FR-002、FR-003、FR-004 | T008 至 T017 的原编号、事件与编码次数 |
| SC-002 | FR-004、FR-009 | T018 至 T025 的两道改写首名和模型失效行为 |
| SC-003 | FR-005、FR-006 | T026、T029、T032 的七种交集与高分干扰反例 |
| SC-004 | FR-001、FR-003、FR-005、FR-006、FR-009 | T027 至 T032、T043 的排名、容量与两套基线 |
| SC-005 | FR-007、FR-008 | T033 至 T039 的故障增量、异常、手工重试 |
| SC-006 | FR-002、FR-005、FR-008、FR-009 | T002、T017、T032、T039、T044 的预测、证据和解释 |
