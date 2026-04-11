# Campus Policy Search 实施总结

## 概述

本次实现在 `packages/core` 内完成了一套完整的校园政策文档检索能力，采用 RAG（Retrieval-Augmented Generation）架构，从 PDF 解析到 Agent 工具调用形成闭环。全部改动集中在 `core` 包内，未修改 GUI 或前端。

## 分支信息

- 分支名：`taojie/feature-policy`
- 基于当前主分支创建，共 4 次提交

## 实现范围

### 新增模块：`packages/core/src/agent_core/policy_search/`

| 文件 | 职责 |
|------|------|
| `models.py` | 数据模型定义：`ChunkMetadata`（文档元数据）、`TextChunk`（文本块）、`RetrievalResult`（检索结果）、`FormattedSource`（引用格式） |
| `ingest.py` | PDF 解析与切片：使用 PyMuPDF 提取文本，固定长度切片（500 字符，100 字符重叠），自动检测章节标题，保留页码和来源信息 |
| `embeddings.py` | Embedding 封装：通过 OpenAI-compatible 接口调用 DashScope `text-embedding-v4`，自动分批（每批 ≤ 10 条）以满足 API 限制 |
| `index.py` | FAISS 索引管理：构建 `IndexFlatL2` 索引，支持保存/加载（`faiss.index` + `chunks.jsonl`） |
| `retriever.py` | 检索接口：Top-K 向量相似度搜索，返回结构化结果，提供 `format_results_for_llm()` 格式化输出（含 `[来源 n]` 引用） |
| `build_index.py` | 索引构建脚本：`python -m agent_core.policy_search.build_index`，从 `pdfs/` 目录读取 PDF 并生成 FAISS 索引到 `output/policy_index/` |
| `__init__.py` | 模块入口 |

### 新增工具：`packages/core/src/agent_core/tools/policy_search.py`

- 注册 `search_campus_policy(query: str)` 工具
- 灵敏度：`ToolSensitivity.SAFE`（不需要 HITL 审批）
- 遵循 `register_*_tools(registry)` 自动发现约定
- 错误处理：索引未构建、配置缺失、运行时异常均有友好提示

### 修改文件：`packages/core/src/agent_core/skills/policy_search.py`

- 重写 `system_prompt`，核心约束：
  1. 遇到政策类问题**必须**调用 `search_campus_policy` 工具
  2. 回答**必须**基于检索结果，不得编造
  3. 关键结论后必须追加 `[来源 n]` 引用标记
  4. 无依据时必须明确说明"未找到相关信息"
  5. 提炼要点而非返回大段原文

### 依赖变更：`packages/core/pyproject.toml`

新增依赖：
- `PyMuPDF >= 1.24.0`
- `faiss-cpu >= 1.8.0`
- `openai >= 1.0.0`

### 环境变量：`.env.example`

新增配置项：
- `EMBEDDING_API_KEY`：Embedding API 密钥
- `EMBEDDING_BASE_URL`：默认 `https://dashscope.aliyuncs.com/compatible-mode/v1`
- `EMBEDDING_MODEL`：默认 `text-embedding-v4`

## 测试

### 测试文件：`packages/core/tests/test_policy_search.py`

共 28 个测试用例，覆盖 6 个层面：

| 测试类 | 数量 | 覆盖范围 |
|--------|------|----------|
| `TestModels` | 6 | 模型创建、序列化/反序列化、引用格式化 |
| `TestIngest` | 8 | doc_id 生成、文件名提取、章节检测、切片逻辑、真实 PDF 解析 |
| `TestIndex` | 4 | 索引构建、空输入异常、保存/加载往返、缺失文件异常 |
| `TestRetriever` | 3 | 空结果格式化、含数据格式化、mock 搜索 |
| `TestToolRegistration` | 3 | 自动发现、SAFE 灵敏度、工具描述 |
| `TestSkillUpdate` | 4 | Skill 存在性、prompt 含工具名、引用格式、禁止编造 |

所有测试均通过（28 passed），不依赖外部 API（embedding 调用全部 mock）。

### 全量回归

运行 `uv run pytest tests/ -v`：181 passed, 0 failed。原有 28 个 API 测试 ERROR 为预存在问题（`ImportError`），与本次改动无关。

## 索引构建结果

- 数据源：`pdfs/` 目录下 3 份 PDF
  - `00-2022级通识培养方案.pdf`
  - `10-2022级航空航天工程专业本科人才培养方案.pdf`
  - `18-2022级信息工程专业本科人才培养方案.pdf`
- 产出：67 个文本块，1024 维向量
- 索引文件：`packages/core/output/policy_index/`（不纳入版本控制）
- 验证查询：
  - ✅ "通识教育课程要求" → 返回通识培养方案相关内容
  - ✅ "航空航天工程专业毕业学分" → 返回航空航天培养方案相关内容
  - ✅ "信息工程专业核心课程" → 返回信息工程培养方案相关内容

## Git 提交记录

| 提交 | 类型 | 说明 |
|------|------|------|
| 1 | `feat(core)` | 添加 PyMuPDF、faiss-cpu、openai 依赖及 embedding 环境变量 |
| 2 | `feat(core)` | 添加 policy_search 模块（ingest、embeddings、index、retriever） |
| 3 | `feat(core)` | 添加 search_campus_policy 工具并更新 skill prompt |
| 4 | `test(core)` | 添加 policy search 测试套件（28 个测试） |

## 设计决策

1. **Embedding 配置独立**：与聊天模型配置分离，使用独立的 `EMBEDDING_*` 环境变量
2. **FAISS IndexFlatL2**：第一版选择最简单的精确搜索，数据规模小无需近似索引
3. **固定长度切片**：500 字符 + 100 字符重叠，playground 试验验证效果可接受
4. **分批 embedding**：每批 ≤ 10 条，满足 DashScope API 限制
5. **索引懒加载**：retriever 采用单例模式，首次查询时加载索引
6. **结构化内部模型**：内部使用 Pydantic 模型（`RetrievalResult`），工具层转为字符串

## 已知限制与后续方向

- 当前 `pdfs/` 中的样例更像"培养方案/课程要求"，不完全等同于学生政策手册
- 第一版未做 rerank，检索质量依赖 embedding 模型
- 第一版不支持在线增量更新，需要手动重新构建索引
- 若要覆盖完整校园政策搜索，后续需补充更典型的政策文档（奖学金、休学、住宿等）
