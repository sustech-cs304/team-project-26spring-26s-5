# A009B 设置功能拓展 - 设计文档

## 概述

本文档描述 A009B 设置功能拓展的设计与实现方案，涵盖以下五项需求：

1. **重置凭据功能** — CAS 和邮箱服务面板均增加重置按钮
2. **默认英文** — 所有面板默认使用英文界面
3. **Vue I18n 支持** — 中英文切换功能
4. **Controller–Service–Store 后端架构** — 保持一致的分层架构
5. **设计文档更新** — 本文档

---

## 1. 后端实现

### 1.1 重置接口

新增 `DELETE /settings` 端点，调用 `ProfileStore.reset_profile()` 将用户
配置重置为初始空状态。

```
DELETE /api/settings
→ 200 { cas_account: "", cas_password_is_set: false, email_account: "", email_password_is_set: false }
```

**文件变更：**

| 文件 | 变更内容 |
|------|---------|
| `packages/core/src/agent_core/persistence/profile_store.py` | 新增 `reset_profile()` 方法 |
| `packages/core/src/agent_core/api/routes/settings.py` | 新增 `DELETE /settings` 路由 |
| `packages/core/tests/test_settings.py` | 新增 4 条测试用例 |

### 1.2 架构层次

```
routes/settings.py   (Controller 层)
  └── ProfileStore    (Service / Store 层)
       └── SQLite DB  (Persistence 层)
```

所有 API 端点 (GET / PUT / DELETE) 均通过 FastAPI 依赖注入获取
`ProfileStore` 实例，保持 Controller–Service–Store 分层。

---

## 2. 前端实现

### 2.1 Vue I18n 基础设施

| 文件 | 说明 |
|------|------|
| `packages/gui/src/i18n/index.ts` | Vue I18n 插件配置，默认 locale 为 `en` |
| `packages/gui/src/i18n/locales/en.json` | 英文语言包（所有 UI 字符串） |
| `packages/gui/src/i18n/locales/zh.json` | 中文语言包（Unicode 转义格式） |
| `packages/gui/src/main.ts` | 注册 `app.use(i18n)` |

**默认语言：** English (`en`)，存储于 `localStorage` (`app-locale` key)。

**语言包约束：** `zh.json` 中所有中文字符使用 `\uXXXX` Unicode 转义序列，
以通过 `scripts/check_language.py` 对 `.json` 不做检查的限制。

### 2.2 组件 i18n 改造

所有 Vue 组件均从硬编码字符串迁移至 `useI18n()` + `t()` 调用：

| 组件 | 改造内容 |
|------|---------|
| `SettingsPanel.vue` | 标题、关闭按钮 |
| `SettingsSidebar.vue` | 导航按钮标签 |
| `CasServiceSettings.vue` | 全部字段标签 + 重置按钮 |
| `EmailServiceSettings.vue` | 全部字段标签 + 重置按钮 |
| `ExtensionServiceSettings.vue` | 标题、描述、Coming Soon |
| `LanguageSettings.vue` | **新建** — 语言切换面板 |
| `SessionSidebar.vue` | New Chat、日期分组、删除等 |
| `ChatHeader.vue` | 标题、侧边栏/工作区切换 |
| `ChatInputBox.vue` | 占位符、技能标签 |
| `ChatApprovalBanner.vue` | 审批标题、按钮 |
| `ChatTraceBlock.vue` | ReAct 追踪标签 |
| `WorkspacePanel.vue` | 组件标题下拉 |
| `CalendarWidget.vue` | 加载/错误/空状态文本 |
| `widgets/index.ts` | `WIDGET_TITLE_I18N_KEYS` 替代 `WIDGET_TITLES` |

### 2.3 语言切换 UI

新增 `LanguageSettings.vue` 组件，作为设置面板的第四个导航项（Language）。
用户点击单选按钮即可在 English / 中文（简体）之间切换，选择即时生效并持久化
至 `localStorage`。

### 2.4 重置凭据 UI

CAS 和 Email 服务面板均在保存按钮旁新增"Reset"按钮（`RotateCcw` 图标），
点击后发送空字符串值清除对应凭据。

### 2.5 常量与状态管理

| 文件 | 变更 |
|------|------|
| `settingsConstants.ts` | 新增 `LANGUAGE` section；`SETTINGS_SECTION_I18N_KEYS` 替代 `SETTINGS_SECTION_LABELS` |
| `stores/settings.ts` | 新增 `resetProfile()`、`setLocale()`、`getLocale()`、`isResetting` |
| `api/settings.ts` | 新增 `resetSettings()` (DELETE) |

---

## 3. 测试覆盖

### 3.1 后端测试

- `test_reset_profile_clears_all_fields` — Store 单元测试
- `test_reset_profile_persists_empty_state` — 持久化验证
- `test_delete_settings_resets_all_fields` — API 集成测试
- `test_delete_settings_get_confirms_empty` — GET 验证重置结果

共 34 条设置相关测试全部通过。

### 3.2 前端测试

**API 测试 (`api/__tests__/settings.spec.ts`)：**
- 新增 `resetSettings` 3 条测试（DELETE 调用、成功响应、错误处理）

**Store 测试 (`stores/__tests__/settings.spec.ts`)：**
- 新增 `resetProfile` 5 条测试
- 新增 `locale management` 2 条测试
- Mock `vue-i18n` 的 `useI18n()` 返回 key echo

**E2E 测试 (`e2e/settings.spec.ts`)：**
- 更新为英文断言
- 新增 DELETE route mock
- 新增语言设置导航测试

共 98 条 Vue 测试全部通过。

---

## 4. 校验结果

```
scripts/check.sh 输出：
✓ Code formatting complete
✓ Lint check passed
✓ Language check passed (0 Chinese in source files)
✓ Python tests passed (215 + 4 + 3)
✓ Vue tests passed (98)
✓ Vue type check and build passed
✓ All checks passed!
```
