# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]
- Support settings panel in GUI
- Support Basic Deadline Management Functionalities 
    - import data
    - add/edit/delete deadlines
    - deadline display in 3 views (timeline, week, month)
- Deprecated Chainlit POC frontend.
- Email Agent Feature:
    - Created IMAP/SMTP email client (`email_client.py`) with full protocol support
    - Blocking I/O offloaded to threads via `asyncio.to_thread` for non-blocking UI
    - CID inline image rewriting — embedded images now render in email HTML view
    - `content_id` field on `AttachmentRecord` for CID-to-URL mapping
    - Attachment deduplication via upsert prevents duplicates on repeated sync
    - Email settings panel enhanced with fetch period, auto-sync toggle, test connection, and clear cache
    - i18n keys added for all new email settings UI (en + zh)
    - 73 backend email tests passing

## [0.1.0] - 2025-04-01
- Project Initialization:
    - Monorepo project structure with 4 packages (core, cli, poc_frontend, gui)
    - check.sh script for local validation
    - Language check script for source code
    - CI workflow for GitHub Actions
    - Full Chinese documentation
    - Taskfile.yml for task orchestration
- POC Agent Backend:
    - ReAct agent engine using LangGraph StateGraph
    - Tool registry system with decorator-based registration
    - Calculator tools (add, subtract, multiply, divide) for POC demo
    - FastAPI REST API with SSE streaming support
- POC Frontends:
    - CLI frontend with interactive chat and server modes   
    - Chainlit POC frontend with tool call visualization (deprecate in future)
    - Vue3 + TypeScript frontend with Pinia state management and SSE, event support
    - Comprehensive test suite 
