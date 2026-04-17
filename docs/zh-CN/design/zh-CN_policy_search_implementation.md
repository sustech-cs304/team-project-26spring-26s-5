# Campus Policy Search（RAG）实现详解

本文档详细说明 Campus Policy Search 的实现原理，包括数据摄取、Embedding、索引构建、检索、工具封装及前端嵌入式 PDF 查看器。

---

## 1. 概述

Campus Policy Search 是本地 RAG 能力，用于回答校园政策、培养方案、课程要求、毕业要求等问题。

**核心流程：**

```
用户提问
  → search_campus_policy tool（一步到位）
    → FAISS 向量检索
    → 返回 PolicySearchWidgetData JSON
  → WidgetDisplayEvent 自动 emit
  → 前端右侧面板渲染结果卡片
  → 用户点击"Open PDF" → PdfViewerWidget 内嵌 PDF 跳转到指定页
```

**相关目录：**

```
packages/core/src/agent_core/policy_search/
├── build_index.py   # 离线索引构建入口
├── embeddings.py    # Embedding API 封装
├── index.py         # FAISS 索引构建/加载/保存
├── ingest.py        # PDF 解析与切片
├── models.py        # Chunk / Metadata / RetrievalResult 数据模型
├── patterns.json    # 中文章节标题正则模式
└── retriever.py     # Top-K 检索

packages/core/src/agent_core/tools/
├── policy_search.py  # search_campus_policy tool
└── widgets.py        # PolicySearchWidgetData 等 WidgetData 定义

packages/core/src/agent_core/api/routes/
└── files.py          # /files/pdfs/{filename} PDF serving endpoint

packages/gui/src/components/widgets/
├── PolicySearchWidget.vue  # 结果卡片列表 + PDF 视图切换
└── PdfViewerWidget.vue     # 嵌入式 PDF.js viewer
```

---

## 2. 数据摄取与切片

**文件：** `packages/core/src/agent_core/policy_search/ingest.py`

`ingest.py` 负责读取 PDF、抽取文本并切分为可检索的文本块。

- PDF 解析：使用 PyMuPDF（`fitz`）
- 切片方式：固定字符窗口 + overlap
- 每个 chunk 绑定元数据：
  - `title` — 文档标题
  - `page` — 起始页码（1-based）
  - `section` — 章节名称
  - `source_path` — PDF 文件绝对路径
  - `official_url` — 线上版本 URL（可选）

### 2.1 PDF 解析

`parse_pdf()` 使用 `fitz.open()` context manager 确保文件句柄正确关闭。遍历每一页，提取纯文本并记录 1-based 页码。

### 2.2 文本分块

`chunk_text()` 使用滑动窗口将连续文本切分为固定长度 chunk。Overlapping 部分保留上下文。跨页边界时，通过 `buffer_spans` 记录每段文字的页码偏移，精确确定 chunk 归属页。

### 2.3 章节检测

`_detect_section_heading()` 从 `patterns.json` 加载正则模式，匹配中文文档章节标题（如"第一章"、"一、"）。

---

## 3. Embedding 与索引

**文件：** `packages/core/src/agent_core/policy_search/embeddings.py`

通过 OpenAI-compatible 接口调用 embedding 模型：
- `EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1`
- `EMBEDDING_MODEL=text-embedding-v4`

**文件：** `packages/core/src/agent_core/policy_search/index.py`

使用 `faiss-cpu` 构建本地向量索引，产物保存到：

```
packages/core/output/policy_index/
├── index.faiss    # FAISS 向量索引文件
└── chunks.json    # chunk 文本及元数据
```

---

## 4. 检索与格式化

**文件：** `packages/core/src/agent_core/policy_search/retriever.py`

`retriever.py` 负责：
1. 将用户问题转换为查询向量
2. 在本地 FAISS 索引中做 Top-K 检索
3. 返回 `RetrievalResult` 列表（含 `source_path`、`chunk_id` 等元数据）

### 4.1 线程安全

retriever 使用模块级单例管理 index 状态（`_index`、`_chunks`、`_index_dir`）。所有读写操作均通过 `threading.Lock()` 保护，避免并发请求在 ThreadPoolExecutor 中出现竞争。

---

## 5. 工具封装

**文件：** `packages/core/src/agent_core/tools/policy_search.py`

`search_campus_policy(query: str)` 是唯一需要暴露的工具：

- **敏感度：** `ToolSensitivity.SAFE`
- **输入：** 自然语言问题（中文）
- **输出：** `PolicySearchWidgetData` JSON（直接触发前端 widget 渲染）
- **错误处理：** 索引不存在时返回明确错误提示，不让 LLM 自由编造

```python
def search_campus_policy(query: str) -> str:
    results = search(query, top_k=5)
    widget_results = [
        {
            "title": r.title,
            "page": r.page,
            "section": r.section,
            "snippet": r.snippet,
            "chunk_id": r.chunk_id,
            "source_path": r.source_path,   # PDF viewer 跳转用
            "score": getattr(r, "score", None),
        }
        for r in results
    ]
    return PolicySearchWidgetData(
        query=query,
        results=widget_results,
        totalCount=len(widget_results),
    ).model_dump_json()
```

**设计原则：** 一个 tool 完成检索 + 渲染，不需要 LLM 额外调用 `show_*` 工具传递数据。

### 5.1 Widget 事件自动触发

agent 的 `stream()` 方法通过 `TypeAdapter` + discriminated union 检测 tool 返回的 JSON 是否为 `WidgetData` 子类：

```python
widget_obj = adapter.validate_json(output)
if isinstance(widget_obj, WidgetData):
    yield WidgetDisplayEvent.from_widget_data(widget_obj).model_dump()
```

只要 tool 返回的 JSON 能被 `PolicySearchWidgetData` 解析，前端就会自动收到 widget 事件。

---

## 6. PDF Serving

**文件：** `packages/core/src/agent_core/api/routes/files.py`

FastAPI 路由 `/files/pdfs/{filename}` 提供静态 PDF 文件服务：

- PDF 存放路径：`/path/to/project/pdfs/`
- 路径安全：禁止 `..` 遍历攻击，使用 `is_relative_to()` 校验
- 文件名安全：正则验证（中文、字母、数字、`-_.`）
- Content-Disposition：RFC 5987 编码，支持中文文件名

```bash
curl "http://localhost:8000/files/pdfs/00-2022级通识培养方案.pdf"
```

---

## 7. 前端组件

### 7.1 PolicySearchWidget

**文件：** `packages/gui/src/components/widgets/PolicySearchWidget.vue`

两种视图：
- **List 视图**：显示结果卡片列表，含标题、页码、章节、摘要
- **PDF 视图**：内嵌 `PdfViewerWidget`

关键函数：
- `getPdfUrl(result)` — 将 `source_path` 转换为 `/files/pdfs/{filename}` URL
- `openPdf(result)` — 切换到 PDF 视图，传入 `{ src, page, filename }`

### 7.2 PdfViewerWidget

**文件：** `packages/gui/src/components/widgets/PdfViewerWidget.vue`

基于 PDF.js 的嵌入式 PDF 查看器：
- **依赖：** `pdfjs-dist@5.6.205`
- **渲染方式：** Canvas 2D
- **Toolbar：** 上一页 / 下一页、缩放（50%–300%）、关闭
- **页面跳转：** `goToPage(page)` — 根据 `result.page` 直接跳转到检索结果对应页

Props：
```ts
data?: {
  src: string      // PDF 文件 URL
  page: number     // 跳转页码
  filename: string // 工具栏显示的文件名
}
```

### 7.3 组件注册

**文件：** `packages/gui/src/components/widgets/index.ts`

`PolicySearchWidget` 和 `PdfViewerWidget` 通过 `defineAsyncComponent` 懒加载注册到 `WIDGET_COMPONENTS` registry。`WorkspacePanel` 运行时读取，无需手动维护 switch-case。

---

## 8. Skill 集成

**文件：** `packages/core/src/agent_core/skills/policy_skill_prompt.json`

policy_search skill 的 prompt 约束：
- 涉及政策/培养方案/课程要求时**必须**先调用 `search_campus_policy`
- 回答必须基于检索内容，禁止自由编造
- 关键结论后附 `[来源 n]`
- 检索不足时明确说明未找到依据

启用方式（API 请求中传入 skill）：

```json
{
  "message": "航空航天工程专业需要多少学分？",
  "skill": "policy_search"
}
```

---

## 9. 来源确认机制

来源确认依赖 ingest 阶段保存的 chunk metadata：

1. ingest 时给每个 chunk 附加文档元数据（`source_path`、`page`、`section`）
2. 检索命中后通过 `search_campus_policy` 保留完整元数据
3. 前端根据 `page` 字段直接跳转到 PDF 对应页

**已实现的溯源粒度：**
- 文档级 ✓
- 页码级 ✓（PDF viewer 直接跳转）
- 章节级 ✓（`section` 字段显示在卡片上）

**尚未实现：**
- 条款级精确锚点
- 对回答每一句做自动引用校验

---

## 10. 索引构建脚本

**文件：** `packages/core/src/agent_core/policy_search/build_index.py`

离线 CLI 入口，用于从 PDF 目录构建 FAISS 索引：

```bash
uv run python -m agent_core.policy_search.build_index --pdf-dir ./pdfs --output-dir ./output/policy_index
```

---

## 11. 相关文档

- [用户指南](../user-guide/zh-CN_user_guide.md) — 使用方式与快速开始
- [项目结构](../devs/zh-CN_project_structure.md) — 模块目录说明
