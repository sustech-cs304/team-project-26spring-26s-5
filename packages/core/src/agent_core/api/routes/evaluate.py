"""Quiz evaluation route — LLM-assisted grading for short-answer questions."""

import json
from typing import Any

from fastapi import APIRouter, Depends
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from agent_core.api.dependencies import get_llm
from agent_core.models.course_assistant import (
    QuestionEvaluation,
    QuizQuestion,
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
# Evaluation prompt template
# ---------------------------------------------------------------------------

EVALUATION_SYSTEM_PROMPT = """你是一位严谨负责的大学课程助教，负责评估学生的简答题答案。

评分标准（10分制）：
- 9-10分：答案完整准确，涵盖所有核心要点，表达清晰
- 7-8分：答案基本正确，涵盖大部分要点，有轻微遗漏或表述不准确
- 5-6分：答案涵盖部分要点，存在明显遗漏或错误理解
- 3-4分：答案仅涉及少量正确内容，理解偏差较大
- 1-2分：答案基本不相关或严重错误
- 0分：未作答或完全错误

评估要求：
1. 仔细阅读题目、参考答案和用户答案
2. 对照参考答案，分析用户答案的得分点和失分点
3. 给出1-10之间的分数（保留1位小数）
4. 用中文撰写分析，指出：
   - 得分点：用户答案中正确的部分
   - 失分点：用户答案中遗漏、错误或表述不清的部分
   - 改进建议：如何完善答案

请以JSON格式返回结果，不要包含任何其他文字：
{
    "score": 8.0,
    "standard_answer": "标准答案的简要描述",
    "analysis": "得分点/失分点的详细分析"
}

重要：只返回JSON，不要有markdown代码块、不要有其他说明文字。"""


FILL_BLANK_EVALUATION_SYSTEM_PROMPT = (
    "你是一位严谨负责的大学课程助教，负责评估学生的填空题答案。\n\n"
    "评估规则：\n"
    "1. 判断用户答案是否正确，遵循以下原则：\n"
    "   - 意思相同即可，不一定要和参考答案完全相同\n"
    "   - 如果有多个可接受的正确答案，任意一个正确即可\n"
    "   - 忽略首尾空白，不区分全角半角\n"
    "2. 答对：返回 correct=true\n"
    "3. 答错：返回 correct=false，并给出：正确答案是什么、简要改进建议\n\n"
    "请以JSON格式返回，不要有其他文字：\n"
    "{\n"
    '    "correct": true/false,\n'
    '    "analysis": "答错时指出错误原因+正确答案+改进建议；答对时写\'答案正确\'"\n'
    "}\n\n"
    "重要：只返回JSON，不要有markdown代码块。"
)


def build_evaluation_prompt(
    question: QuizQuestion,
    user_answer: str,
) -> str:
    """Build the evaluation prompt for a single question."""
    question_text = question.question
    question_type = question.type
    reference_answer = question.correct_answer
    explanation = question.explanation or "无"

    if question_type == "fill_blank":
        header = "请评估以下填空题："
    else:
        header = "请评估以下简答题："

    return f"""{header}

【题目{question.id}】（{question_type}）
{question_text}

【参考答案】
{reference_answer}

【答题要点/解析】
{explanation}

【学生答案】
{user_answer if user_answer.strip() else "（未作答）"}

请评估："""


# ---------------------------------------------------------------------------
# Route handler
# ---------------------------------------------------------------------------


@router.post("/evaluate", response_model=EvaluateResponse)
async def evaluate_quiz(
    request: EvaluateRequest,
    llm: ChatOpenAI = Depends(get_llm),
) -> EvaluateResponse:
    """Evaluate user quiz answers using LLM.

    Only evaluates short_answer questions. Multiple choice and true/false
    are auto-scored on the frontend.

    Args:
        request: Questions and user answers.
        llm: Injected ChatOpenAI instance.

    Returns:
        Evaluation results for each question with score, standard answer,
        and detailed analysis.
    """
    evaluations: dict[str, QuestionEvaluation] = {}
    use_ai = request.use_ai_grading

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
                analysis="（自动评分）"
                if question.type == "true_false"
                else "（选择题无需人工评分）",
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
                analysis="（自动评分）",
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
            if question.type == "fill_blank":
                evaluations[question_id] = QuestionEvaluation(
                    score=0.0,
                    standard_answer=question.correct_answer,
                    analysis="（未作答）",
                    total_score_included=True,
                )
            else:
                # short_answer: empty answer
                evaluations[question_id] = QuestionEvaluation(
                    score=0.0,
                    standard_answer=question.correct_answer,
                    analysis="（未作答）",
                    total_score_included=True,
                )
            continue

        if question.type == "fill_blank":
            system_prompt = FILL_BLANK_EVALUATION_SYSTEM_PROMPT
        else:
            system_prompt = EVALUATION_SYSTEM_PROMPT

        prompt = build_evaluation_prompt(question, user_answer)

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
                    analysis=parsed.get("analysis", "（暂无分析）"),
                    total_score_included=True,
                )
            else:
                # short_answer
                score = float(parsed.get("score", 0.0))
                score = max(0.0, min(10.0, score))

                evaluations[question_id] = QuestionEvaluation(
                    score=score,
                    standard_answer=parsed.get(
                        "standard_answer",
                        question.correct_answer,
                    ),
                    analysis=parsed.get("analysis", "（暂无分析）"),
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
                    analysis="（评估服务暂时不可用，已按自动评分处理）",
                    total_score_included=True,
                )
            else:
                evaluations[question_id] = QuestionEvaluation(
                    score=0.0,
                    standard_answer=question.correct_answer,
                    analysis="（评估服务暂时不可用，请查看参考答案后自行评判）",
                    total_score_included=True,
                )

    return EvaluateResponse(evaluations=evaluations)
