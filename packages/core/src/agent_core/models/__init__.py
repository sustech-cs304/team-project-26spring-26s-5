"""Structured data models for the agent framework."""

from agent_core.models.events import (
    AnyWidgetData,
    CalendarWidgetData,
    CourseCardsWidgetData,
    CustomEventName,
    DocumentWidgetData,
    ErrorEvent,
    EventType,
    LangGraphEventKind,
    SourcesWidgetData,
    TokenEvent,
    ToolEndEvent,
    ToolStartEvent,
    WebPreviewWidgetData,
    WidgetData,
    WidgetType,
)
from agent_core.models.session import (
    MessageRecord,
    MessageRole,
    SessionDetail,
    SessionRecord,
    SessionSummary,
)

__all__ = [
    "AnyWidgetData",
    "CalendarWidgetData",
    "CourseCardsWidgetData",
    "CustomEventName",
    "DocumentWidgetData",
    "ErrorEvent",
    "EventType",
    "LangGraphEventKind",
    "MessageRecord",
    "MessageRole",
    "SessionDetail",
    "SessionRecord",
    "SessionSummary",
    "SourcesWidgetData",
    "TokenEvent",
    "ToolEndEvent",
    "ToolStartEvent",
    "WebPreviewWidgetData",
    "WidgetData",
    "WidgetType",
]
