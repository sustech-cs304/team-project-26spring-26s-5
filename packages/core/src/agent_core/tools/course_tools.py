"""Course assistant tools — document analysis, quiz generation, and study aids.

These tools support the Course Assistant skill by providing structured
analysis of course materials.
"""

import json
import re
from typing import Any, Literal

from pydantic import Field

from agent_core.models.events import WidgetData, WidgetType
from agent_core.tools.registry import ToolRegistry


# ---------------------------------------------------------------------------
# Typed widget payload models
# ---------------------------------------------------------------------------


class DocumentAnalysisWidgetData(WidgetData):
    """Payload for the document analysis widget."""

    widget_type: Literal[WidgetType.DOCUMENT_ANALYSIS] = (
        WidgetType.DOCUMENT_ANALYSIS
    )
    summary: str = ""
    key_points: list[str] = Field(default_factory=list)
    difficult_concepts: list[str] = Field(default_factory=list)
    suggested_topics: list[str] = Field(default_factory=list)
    doc_type: str = "text"
    original_length: int = 0


# ---------------------------------------------------------------------------
# Helper functions for document analysis
# ---------------------------------------------------------------------------


def _extract_sentences(text: str) -> list[str]:
    """Split text into sentences."""
    return re.split(r"[.!?]+", text)


def _split_into_paragraphs(text: str) -> list[str]:
    """Split text into paragraphs."""
    return [p.strip() for p in re.split(r"\n\n+", text) if p.strip()]


def _identify_key_terms(text: str) -> list[str]:
    """Identify potential key terms from text.

    Looks for capitalized terms, quoted phrases, and technical-looking patterns.
    """
    terms: set[str] = set()

    # Find capitalized multi-word phrases
    capitalized = re.findall(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b", text)
    terms.update(capitalized)

    # Find quoted phrases
    quoted = re.findall(r'"([^"]+)"', text)
    terms.update(quoted)

    # Find terms in parentheses (often definitions)
    parens = re.findall(r"\(([^)]+)\)", text)
    for p in parens:
        if len(p.split()) <= 4 and len(p) > 3:
            terms.add(p.strip())

    return list(terms)[:10]


def _estimate_difficulty(text: str) -> str:
    """Estimate difficulty based on text characteristics."""
    avg_sentence_length = sum(len(s.split()) for s in _extract_sentences(text)) / max(
        len(_extract_sentences(text)), 1
    )

    technical_indicators = [
        r"\b(?:theorem|proof|lemma|algorithm|derivation)\b",
        r"\b(?:implement|optimize|complexity|efficiency)\b",
        r"\b(?:hypothesis|variable|coefficient|equation)\b",
    ]
    technical_count = sum(
        len(re.findall(pattern, text, re.IGNORECASE))
        for pattern in technical_indicators
    )

    if avg_sentence_length > 25 or technical_count > 5:
        return "advanced"
    elif avg_sentence_length > 15 or technical_count > 2:
        return "intermediate"
    return "basic"


# ---------------------------------------------------------------------------
# Tool functions
# ---------------------------------------------------------------------------


def analyze_document(content: str, doc_type: str = "text") -> str:
    """Analyze course material and generate a structured summary.

    This tool extracts key information from lecture notes, slides, or other
    course materials and presents it in a structured format suitable for
    review and exam preparation.

    Args:
        content: The full text content of the document to analyze.
        doc_type: Type of document (text, markdown, pdf, slides).

    Returns:
        DocumentAnalysisWidgetData JSON that triggers the frontend widget.
    """
    if not content or not content.strip():
        return DocumentAnalysisWidgetData(
            summary="No content provided for analysis.",
            doc_type=doc_type,
            original_length=0,
        ).model_dump_json()

    original_length = len(content)

    # Split into paragraphs for analysis
    paragraphs = _split_into_paragraphs(content)

    # Generate summary (first 2-3 significant paragraphs)
    summary_paragraphs = []
    for p in paragraphs[:3]:
        if len(p.split()) > 10:  # Skip short paragraphs
            summary_paragraphs.append(p)
    summary = "\n\n".join(summary_paragraphs) if summary_paragraphs else paragraphs[0][:500] + "..."

    # Extract key points (paragraphs that seem significant)
    key_points: list[str] = []
    for p in paragraphs:
        p_stripped = p.strip()
        # Heuristic: paragraphs with numbers, key terms, or moderate length
        if (
            10 <= len(p_stripped.split()) <= 80
            and len(re.findall(r"\d+|[A-Z]", p_stripped)) > 2
        ):
            key_points.append(p_stripped)
        if len(key_points) >= 5:
            break

    # If we don't have enough key points, extract significant sentences
    if len(key_points) < 3:
        sentences = _extract_sentences(content)
        for s in sentences:
            s = s.strip()
            if 15 < len(s.split()) < 50 and len(re.findall(r"\d+|[A-Z]", s)) > 1:
                key_points.append(s)
            if len(key_points) >= 5:
                break

    # Identify difficult concepts
    difficult_concepts = _identify_key_terms(content)

    # Generate suggested topics based on content
    suggested_topics: list[str] = []
    words = content.lower().split()
    topic_indicators = [
        "introduction",
        "overview",
        "fundamentals",
        "principles",
        "applications",
        "examples",
        "exercises",
        "summary",
        "conclusion",
    ]
    for indicator in topic_indicators:
        if indicator in words:
            suggested_topics.append(indicator.title().replace(" ", ""))

    # Add common academic topics if none found
    common_topics = [
        "Definitions",
        "Core Concepts",
        "Key Formulas",
        "Practical Applications",
        "Review Questions",
    ]
    if not suggested_topics:
        suggested_topics = common_topics[:3]

    return DocumentAnalysisWidgetData(
        summary=summary,
        key_points=key_points,
        difficult_concepts=difficult_concepts,
        suggested_topics=suggested_topics,
        doc_type=doc_type,
        original_length=original_length,
    ).model_dump_json()


def register_course_tools(registry: ToolRegistry) -> None:
    """Register all course assistant tools with the given registry.

    Args:
        registry: The tool registry to register with.
    """
    registry.add_tool(
        func=analyze_document,
        description=(
            "Analyze course material and generate a structured summary. "
            "Input: the full text content of lecture notes, slides, or materials. "
            "Output: a structured analysis with summary, key points, difficult concepts, "
            "and suggested study topics. "
            "Use this when the user wants to understand or review course material."
        ),
    )
