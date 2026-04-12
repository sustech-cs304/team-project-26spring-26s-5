"""Course assistant tools — document analysis, quiz generation, and study aids.

These tools support the Course Assistant skill by providing structured
analysis of course materials.
"""

import json
import os
import random
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from agent_core.models.course_assistant import QuizQuestion, QuizWidgetData
from agent_core.models.events import WidgetData, WidgetType
from agent_core.tools.registry import ToolRegistry


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SUPPORTED_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".html",
    ".htm",
    ".pdf",
    ".docx",
    ".pptx",
    ".xlsx",
}

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB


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
# Quiz generation helpers
# ---------------------------------------------------------------------------


def _extract_key_concepts(text: str) -> list[str]:
    """Extract potential quiz topics from text.

    Looks for definitions, important terms, processes, and facts.
    """
    concepts: list[str] = []

    # Find numbered points and their explanations
    numbered = re.findall(r"(?:^|\n)(?:\d+[.)]\s*)(.+?)(?:\n|$)", text, re.MULTILINE)
    concepts.extend(numbered[:5])

    # Find terms in bold/emphasis markers
    bold_terms = re.findall(r"\*\*(.+?)\*\*|__(.+?)__", text)
    for match in bold_terms:
        concepts.append(match[0] or match[1])

    # Find capitalized technical terms
    tech_terms = re.findall(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b", text)
    concepts.extend(tech_terms[:5])

    # Find quoted definitions
    quoted = re.findall(r'"([^"]+)"', text)
    concepts.extend(quoted[:5])

    # Look for "is/are" definitions: "X is/are Y"
    definitions = re.findall(r'\b([A-Z][a-z]+(?:\s+[a-z]+)*)\s+(?:is|are)\s+([^.!?]+)', text)
    for d in definitions:
        if len(d[1].split()) <= 15:
            concepts.append(f"{d[0]} is {d[1].strip()}")

    return list(dict.fromkeys(concepts))[:20]  # deduplicate, keep first 20


def _generate_options(correct: str, wrong_answers: list[str]) -> list[str]:
    """Generate shuffled multiple choice options."""
    options = [correct] + wrong_answers[:3]
    random.shuffle(options)
    return options


def _make_wrong_answers(correct: str, concept: str, count: int = 3) -> list[str]:
    """Generate plausible wrong answers."""
    wrong = []
    # Simple variation: add/remove words
    words = correct.split()
    if len(words) > 2:
        wrong.append(" ".join(words[:-1]) if len(words) > 2 else f"not {correct}")
        wrong.append(f"{correct} and more")
        wrong.append(f"the opposite of {correct}")
    else:
        wrong.append(f"not {correct}")
        wrong.append(f"related to {concept[:20] if concept else 'this topic'}")
        wrong.append("none of the above")
    return wrong[:count]


def _build_quiz_question(
    idx: int,
    q_type: str,
    concept: str,
    context: str,
) -> QuizQuestion:
    """Build a single quiz question from a concept."""
    if q_type == "true_false":
        # Create a true/false statement (usually true)
        is_true = random.random() > 0.4
        if is_true:
            statement = concept if len(concept) < 100 else concept[:80] + "..."
            correct = "正确"
            explanation = "根据材料，此说法正确。"
        else:
            # False statement - negate the concept
            statement = f"{concept} (incorrect)"
            if statement.endswith("incorrect)"):
                statement = concept.replace("is", "is not").replace("are", "are not")[:80]
            correct = "错误"
            explanation = "根据材料，此说法不正确。"

        return QuizQuestion(
            id=idx,
            type="true_false",
            question=statement,
            options=["正确", "错误"],
            correct_answer=correct,
            explanation=explanation,
        )

    elif q_type == "short_answer":
        return QuizQuestion(
            id=idx,
            type="short_answer",
            question=f"请简述：{concept[:80]}",
            options=None,
            correct_answer="（见解析）",
            explanation=f"答案要点：{context[:100]}..." if context else "参考课程材料回答。",
        )

    else:  # multiple_choice
        wrong = _make_wrong_answers(concept.split("。")[0][:30], concept)
        options = _generate_options(concept.split("。")[0][:30], wrong)

        return QuizQuestion(
            id=idx,
            type="multiple_choice",
            question=f"关于以下概念，哪项描述正确？\n{concept[:100]}",
            options=options,
            correct_answer=concept.split("。")[0][:30],
            explanation=f"答案在材料中的相关段落。",
        )


# ---------------------------------------------------------------------------
# Tool functions
# ---------------------------------------------------------------------------


def generate_quiz(content: str, num_questions: int = 5, quiz_type: str = "mixed") -> str:
    """Generate practice quiz questions from course material.

    Creates multiple choice, true/false, or short answer questions
    based on the content.

    Args:
        content: The full text content of the course material.
        num_questions: Number of questions to generate (default 5).
        quiz_type: Type of questions to generate.
            - "multiple_choice": Single choice questions
            - "true_false": True/false questions
            - "short_answer": Open-ended questions
            - "mixed": Mix of all types (default)

    Returns:
        QuizWidgetData JSON that triggers the frontend quiz panel.
    """
    if not content or not content.strip():
        return QuizWidgetData(
            title="练习题",
            questions=[],
            metadata={"error": "No content provided for quiz generation."},
        ).model_dump_json()

    # Extract key concepts from content
    concepts = _extract_key_concepts(content)
    if not concepts:
        # Fallback: use content chunks as concepts
        paragraphs = [p.strip() for p in content.split("\n\n") if p.strip() and len(p) > 30]
        concepts = paragraphs[:num_questions]

    # Determine question types distribution
    if quiz_type == "mixed":
        types = ["multiple_choice"] * 3 + ["true_false"] * 1 + ["short_answer"] * 1
    elif quiz_type == "multiple_choice":
        types = ["multiple_choice"] * num_questions
    elif quiz_type == "true_false":
        types = ["true_false"] * num_questions
    elif quiz_type == "short_answer":
        types = ["short_answer"] * num_questions
    else:
        types = ["multiple_choice"] * num_questions

    # Generate questions
    questions: list[QuizQuestion] = []
    for i in range(min(num_questions, len(concepts))):
        q_type = types[i % len(types)]
        context = content  # for explanation
        q = _build_quiz_question(i + 1, q_type, concepts[i], context)
        questions.append(q)

    return QuizWidgetData(
        title="练习题",
        questions=questions,
        show_answers=False,
        source_content_preview=content[:200] + "..." if len(content) > 200 else content,
        metadata={
            "quiz_type": quiz_type,
            "total_questions": len(questions),
        },
    ).model_dump_json()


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


# ---------------------------------------------------------------------------
# File reading functions
# ---------------------------------------------------------------------------


def _read_pdf(path: str) -> str:
    """Read PDF file and extract text."""
    from pypdf import PdfReader

    reader = PdfReader(path)
    text_parts = []
    for page in reader.pages:
        text_parts.append(page.extract_text())
    return "\n\n".join(text_parts)


def _read_docx(path: str) -> str:
    """Read Word document and extract text."""
    from docx import Document

    doc = Document(path)
    text_parts = []
    for paragraph in doc.paragraphs:
        if paragraph.text.strip():
            text_parts.append(paragraph.text)
    return "\n\n".join(text_parts)


def _read_pptx(path: str) -> str:
    """Read PowerPoint file and extract text."""
    from pptx import Presentation

    prs = Presentation(path)
    text_parts = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                text_parts.append(shape.text)
    return "\n\n".join(text_parts)


def _read_xlsx(path: str) -> str:
    """Read Excel file and extract text."""
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True)
    text_parts = []
    for sheet_name in wb.sheetnames:
        sheet = wb[sheet_name]
        text_parts.append(f"=== Sheet: {sheet_name} ===")
        for row in sheet.iter_rows(values_only=True):
            row_text = " | ".join(str(cell) if cell is not None else "" for cell in row)
            if row_text.strip():
                text_parts.append(row_text)
    return "\n".join(text_parts)


def _read_text_file(path: str) -> str:
    """Read plain text file."""
    with open(path, encoding="utf-8") as f:
        return f.read()


def _validate_path(path: str) -> tuple[bool, str]:
    """Validate file path for security issues.

    Returns:
        Tuple of (is_valid, error_message).
    """
    if ".." in path:
        return False, "Path traversal not allowed"

    abs_path = os.path.abspath(path)
    if not os.path.exists(abs_path):
        return False, f"File not found: {path}"

    if not os.path.isfile(abs_path):
        return False, f"Not a file: {path}"

    file_size = os.path.getsize(abs_path)
    if file_size > MAX_FILE_SIZE:
        return False, f"File too large (max {MAX_FILE_SIZE // (1024*1024)}MB)"

    return True, ""


# ---------------------------------------------------------------------------
# Tool functions
# ---------------------------------------------------------------------------


def read_file(path: str, doc_type: str = "auto") -> str:
    """Read a file and return its content as text.

    Supports various document formats. For unsupported formats,
    returns an error JSON with list of supported types.

    Args:
        path: File path (absolute or relative).
        doc_type: Document type hint. If "auto", detected from extension.
            Supported: txt, md, markdown, html, htm, pdf, docx, pptx, xlsx

    Returns:
        File content as text, or error JSON if file cannot be read.
    """
    # Validate path first
    is_valid, error_msg = _validate_path(path)
    if not is_valid:
        return json.dumps({"error": error_msg})

    # Determine extension
    ext = os.path.splitext(path)[1].lower()
    if doc_type != "auto":
        # Use provided doc_type to determine extension
        ext = f".{doc_type}"

    # Check if supported
    if ext not in SUPPORTED_EXTENSIONS:
        return json.dumps({
            "error": "Unsupported file format",
            "supported_formats": sorted(SUPPORTED_EXTENSIONS),
            "your_format": ext,
        })

    # Read based on file type
    try:
        if ext in {".html", ".htm", ".txt", ".md", ".markdown"}:
            content = _read_text_file(path)
        elif ext == ".pdf":
            content = _read_pdf(path)
        elif ext == ".docx":
            content = _read_docx(path)
        elif ext == ".pptx":
            content = _read_pptx(path)
        elif ext == ".xlsx":
            content = _read_xlsx(path)
        else:
            return json.dumps({
                "error": "Unsupported file format",
                "supported_formats": sorted(SUPPORTED_EXTENSIONS),
                "your_format": ext,
            })

        return json.dumps({
            "content": content,
            "format": ext,
            "path": path,
            "length": len(content),
        })
    except Exception as e:
        return json.dumps({"error": f"Failed to read file: {str(e)}"})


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
    registry.add_tool(
        func=read_file,
        description=(
            "Read a file and return its content as text. "
            "Supports: txt, md, markdown, html, pdf, docx, pptx, xlsx. "
            "Input: file path (absolute or relative). "
            "Output: JSON with content, format, path, and length. "
            "Use this before analyze_document when user provides a file path."
        ),
    )
    registry.add_tool(
        func=generate_quiz,
        description=(
            "Generate practice quiz questions from course material. "
            "Creates multiple choice, true/false, or short answer questions "
            "based on the content. "
            "Input: content (course material text), num_questions (default 5), "
            "quiz_type ('multiple_choice'|'true_false'|'short_answer'|'mixed'). "
            "Output: QuizWidgetData JSON with structured questions, options, "
            "correct answers, and explanations. "
            "Use when user asks to 'generate quiz', 'create test', 'practice questions', "
            "or 'study help' based on course material."
        ),
    )
