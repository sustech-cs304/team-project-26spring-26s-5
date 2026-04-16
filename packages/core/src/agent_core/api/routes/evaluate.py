"""Quiz evaluation route — LLM-assisted grading for short-answer questions."""

import json
from typing import Any

from fastapi import APIRouter, Depends, Request
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from agent_core.api.dependencies import get_llm
from agent_core.models.course_assistant import (
    QuestionEvaluation,
    QuizQuestion,
)
from agent_core.prompts_loader import (
    DEFAULT_LANGUAGE,
    build_evaluation_prompt,
    get_evaluation_prompt,
    get_fallback_message,
)

router = APIRouter()


class EvaluateRequest(BaseModel):
    """Request body for quiz evaluation.

    Attributes:
        questions: List of quiz questions with correct answers.
        user_answers: Dict mapping question id (str) to user's answer.
        use_ai_grading: Whether to use LLM for fill_blank/short_answer questions.
            When False, fill_blank uses exact match scoring and short_answer
            is not scored (total_score_included=False).
    """

    questions: list[QuizQuestion]
    user_answers: dict[str, str]
    use_ai_grading: bool = True


class EvaluateResponse(BaseModel):
    """Response body for quiz evaluation.

    Attributes:
        evaluations: Dict mapping question id (str) to evaluation result.
    """

    evaluations: dict[str, QuestionEvaluation]


# ---------------------------------------------------------------------------
# Route handler
# ---------------------------------------------------------------------------


def _get_language_from_request(request: Request) -> str:
    """Extract language from X-Language header or default to English.

    Args:
        request: The FastAPI request object.

    Returns:
        Language code (e.g., "en" or "zh").
    """
    return request.headers.get("X-Language", DEFAULT_LANGUAGE)


@router.post("/evaluate", response_model=EvaluateResponse)
async def evaluate_quiz(
    http_request: Request,
    request: EvaluateRequest,
    llm: ChatOpenAI = Depends(get_llm),
) -> EvaluateResponse:
    """Evaluate user quiz answers.

    Scoring strategy per question type:
    - **multiple_choice / true_false**: always auto-scored against correct_answer
      (no LLM call, no use_ai_grading effect).
    - **fill_blank**: when use_ai_grading=true the LLM decides correctness; when
      false (or the LLM returns unparseable output) an exact-match fallback is
      applied.
    - **short_answer**: when use_ai_grading=true the LLM returns a 0–10 score which
      is scaled to the question's max score; when false the question is not scored
      (score=0, total_score_included=False) so the answer is shown to the student
      without a computed grade.

    When the LLM is unavailable or returns malformed JSON for fill_blank, the
    exact-match fallback is used and the analysis field carries a service-
    unavailable message. For short_answer the fallback always yields score=0.

    The language for prompts is determined by the X-Language header
    sent from the frontend (defaults to English).

    Args:
        http_request: FastAPI request object (for header access).
        request: Questions and user answers.
        llm: Injected ChatOpenAI instance.

    Returns:
        Evaluation results for each question with score, standard answer,
        and detailed analysis.
    """
    evaluations: dict[str, QuestionEvaluation] = {}
    use_ai = request.use_ai_grading
    language = _get_language_from_request(http_request)

    for question in request.questions:
        question_id = str(question.id)

        if question.type not in ("short_answer", "fill_blank"):
            # multiple_choice / true_false: auto-scored (always)
            max_score = (
                question.score
                if question.score is not None
                else (
                    3.0
                    if question.type == "multiple_choice"
                    else 1.0
                    if question.type == "true_false"
                    else 5.0
                    if question.type == "fill_blank"
                    else 10.0
                )
            )
            user_answered = (
                request.user_answers.get(question_id) == question.correct_answer
            )
            evaluations[question_id] = QuestionEvaluation(
                score=max_score if user_answered else 0.0,
                standard_answer=question.correct_answer,
                analysis=get_fallback_message(
                    (
                        "auto_scored"
                        if question.type == "true_false"
                        else "choice_no_manual"
                    ),
                    language,
                ),
                total_score_included=True,
            )
            continue

        # fill_blank or short_answer
        user_answer = request.user_answers.get(question_id, "")

        if question.type == "fill_blank" and not use_ai:
            # No AI: exact match scoring for fill_blank
            max_score = question.score if question.score is not None else 5.0
            correct = user_answer.strip() == question.correct_answer.strip()
            evaluations[question_id] = QuestionEvaluation(
                score=max_score if correct else 0.0,
                standard_answer=question.correct_answer,
                analysis=get_fallback_message("auto_scored", language),
                total_score_included=True,
            )
            continue

        if question.type == "short_answer" and not use_ai:
            # No AI: short_answer not scored, shown only
            evaluations[question_id] = QuestionEvaluation(
                score=0.0,
                standard_answer=question.correct_answer,
                analysis="",
                total_score_included=False,
            )
            continue

        # AI grading enabled: call LLM
        # Empty answer: skip LLM, mark as wrong directly
        if not user_answer.strip():
            evaluations[question_id] = QuestionEvaluation(
                score=0.0,
                standard_answer=question.correct_answer,
                analysis=get_fallback_message("no_answer", language),
                total_score_included=True,
            )
            continue

        system_prompt = get_evaluation_prompt(question.type, language)
        prompt = build_evaluation_prompt(
            question.id,
            question.type,
            question.question,
            question.correct_answer,
            question.explanation or "",
            user_answer,
            language,
        )

        response = await llm.ainvoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=prompt),
            ],
        )

        content = response.content if hasattr(response, "content") else str(response)

        try:
            json_start = content.find("{")
            json_end = content.rfind("}") + 1
            if json_start != -1 and json_end > json_start:
                parsed: dict[str, Any] = json.loads(content[json_start:json_end])
            else:
                parsed = json.loads(content)

            if question.type == "fill_blank":
                correct = parsed.get("correct", False)
                max_score_for_q = question.score if question.score is not None else 5.0
                evaluations[question_id] = QuestionEvaluation(
                    score=max_score_for_q if correct else 0.0,
                    standard_answer=question.correct_answer,
                    analysis=parsed.get(
                        "analysis", get_fallback_message("no_analysis", language)
                    ),
                    total_score_included=True,
                )
            else:
                # short_answer
                raw_score = float(parsed.get("score", 0.0))
                raw_score = max(0.0, min(10.0, raw_score))
                max_score_for_q = question.score if question.score is not None else 10.0
                max_score_for_q = max(0.0, max_score_for_q)
                score = (raw_score / 10.0) * max_score_for_q

                evaluations[question_id] = QuestionEvaluation(
                    score=score,
                    standard_answer=parsed.get(
                        "standard_answer",
                        question.correct_answer,
                    ),
                    analysis=parsed.get(
                        "analysis", get_fallback_message("no_analysis", language)
                    ),
                    total_score_included=True,
                )
        except (json.JSONDecodeError, ValueError, TypeError, Exception):
            # LLM unavailable: fill_blank falls back to exact match
            if question.type == "fill_blank":
                max_score_fb = question.score if question.score is not None else 5.0
                correct_fb = user_answer.strip() == question.correct_answer.strip()
                evaluations[question_id] = QuestionEvaluation(
                    score=max_score_fb if correct_fb else 0.0,
                    standard_answer=question.correct_answer,
                    analysis=get_fallback_message("service_unavailable_auto", language),
                    total_score_included=True,
                )
            else:
                evaluations[question_id] = QuestionEvaluation(
                    score=0.0,
                    standard_answer=question.correct_answer,
                    analysis=get_fallback_message(
                        "service_unavailable_manual", language
                    ),
                    total_score_included=True,
                )

    return EvaluateResponse(evaluations=evaluations)
