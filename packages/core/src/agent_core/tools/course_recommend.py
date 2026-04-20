"""Course recommendation tools - mock catalog, matching, and comparisons.

Course data is currently mocked so the recommendation flow can be tested
without integrating a real course catalog. All tools follow the
``register_*_tools(registry)`` convention so they are auto-discovered by
``agent_core.tools.auto_discover_and_register``.
"""

import json
from typing import Any

from agent_core.tools.registry import ToolRegistry, ToolSensitivity

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_DEFAULT_LIMIT = 5


# ---------------------------------------------------------------------------
# Mock course catalog
# ---------------------------------------------------------------------------

_MOCK_COURSES: list[dict[str, Any]] = [
    {
        "id": "CS101",
        "code": "CS101",
        "name": "Introduction to Programming",
        "department": "Computer Science",
        "level": "introductory",
        "credits": 3,
        "workload": "medium",
        "difficulty": "medium",
        "rating": 4.6,
        "tags": ["programming", "python", "software", "beginner"],
        "prerequisites": [],
        "recommended_for": ["freshman", "cs_major", "beginner"],
        "description": (
            "Learn programming fundamentals, problem solving, and basic software "
            "development using Python."
        ),
    },
    {
        "id": "CS240",
        "code": "CS240",
        "name": "Data Structures and Algorithms",
        "department": "Computer Science",
        "level": "intermediate",
        "credits": 4,
        "workload": "high",
        "difficulty": "high",
        "rating": 4.7,
        "tags": ["algorithms", "data structures", "coding interview", "software"],
        "prerequisites": ["CS101"],
        "recommended_for": ["sophomore", "cs_major", "software_engineering"],
        "description": (
            "Study core data structures, algorithm design strategies, and "
            "complexity analysis through implementation-heavy assignments."
        ),
    },
    {
        "id": "CS360",
        "code": "CS360",
        "name": "Machine Learning",
        "department": "Computer Science",
        "level": "advanced",
        "credits": 3,
        "workload": "high",
        "difficulty": "high",
        "rating": 4.8,
        "tags": ["ai", "machine learning", "data science", "python"],
        "prerequisites": ["CS101", "MATH201"],
        "recommended_for": ["junior", "senior", "cs_major", "ai_interest"],
        "description": (
            "Introduction to supervised and unsupervised learning, model "
            "evaluation, and practical machine learning workflows."
        ),
    },
    {
        "id": "DS210",
        "code": "DS210",
        "name": "Data Visualization",
        "department": "Data Science",
        "level": "intermediate",
        "credits": 3,
        "workload": "medium",
        "difficulty": "medium",
        "rating": 4.5,
        "tags": ["data science", "visualization", "analytics", "design"],
        "prerequisites": ["CS101"],
        "recommended_for": ["sophomore", "data_interest", "design_interest"],
        "description": (
            "Use visual encodings, dashboards, and storytelling techniques to "
            "communicate data-driven insights."
        ),
    },
    {
        "id": "BUS180",
        "code": "BUS180",
        "name": "Innovation and Entrepreneurship",
        "department": "Business",
        "level": "introductory",
        "credits": 2,
        "workload": "low",
        "difficulty": "low",
        "rating": 4.3,
        "tags": ["entrepreneurship", "startup", "business", "innovation"],
        "prerequisites": [],
        "recommended_for": ["freshman", "startup_interest", "general_elective"],
        "description": (
            "Explore startup thinking, opportunity discovery, and early-stage "
            "business model design through team projects."
        ),
    },
    {
        "id": "HUM220",
        "code": "HUM220",
        "name": "Technology, Ethics, and Society",
        "department": "Humanities",
        "level": "intermediate",
        "credits": 2,
        "workload": "medium",
        "difficulty": "medium",
        "rating": 4.4,
        "tags": ["ethics", "technology", "society", "writing"],
        "prerequisites": [],
        "recommended_for": ["general_elective", "cs_major", "writing_interest"],
        "description": (
            "Discuss ethical questions around computing, data, automation, and "
            "technology's impact on society."
        ),
    },
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _normalize(value: str) -> str:
    """Normalize free-text matching input."""
    return value.strip().lower()


def _split_terms(value: str) -> list[str]:
    """Split comma-separated or whitespace-separated input into search terms."""
    normalized = value.replace(",", " ").replace(";", " ").lower()
    return [term for term in normalized.split() if term]


def _limit_items(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Return at most ``limit`` items, with a safe fallback for invalid limits."""
    safe_limit = limit if limit > 0 else _DEFAULT_LIMIT
    return items[:safe_limit]


def _public_course_fields(course: dict[str, Any]) -> dict[str, Any]:
    """Return compact course fields suitable for catalog/recommendation lists."""
    return {
        "id": course["id"],
        "code": course["code"],
        "name": course["name"],
        "department": course["department"],
        "level": course["level"],
        "credits": course["credits"],
        "workload": course["workload"],
        "difficulty": course["difficulty"],
        "rating": course["rating"],
        "tags": course["tags"],
        "prerequisites": course["prerequisites"],
        "description": course["description"],
    }


def _course_search_text(course: dict[str, Any]) -> str:
    """Build searchable text for a course."""
    return " ".join(
        [
            course["code"],
            course["name"],
            course["department"],
            course["level"],
            course["workload"],
            course["difficulty"],
            course["description"],
            " ".join(course["tags"]),
            " ".join(course["recommended_for"]),
        ]
    ).lower()


def _completed_set(completed_courses: str) -> set[str]:
    """Parse completed course codes into an uppercase set."""
    return {term.upper() for term in _split_terms(completed_courses)}


def _score_course(
    course: dict[str, Any],
    interests: str,
    major: str,
    year: str,
    completed_courses: str,
) -> tuple[int, list[str]]:
    """Score a course against a student's profile and return reasons."""
    score = 0
    reasons: list[str] = []
    search_text = _course_search_text(course)

    for term in _split_terms(interests):
        if term in search_text:
            score += 3
            reasons.append(f"matches interest '{term}'")

    normalized_major = _normalize(major)
    if normalized_major:
        if normalized_major in course["department"].lower():
            score += 2
            reasons.append(f"fits major '{major}'")
        elif normalized_major.replace(" ", "_") in course["recommended_for"]:
            score += 2
            reasons.append(f"recommended for {major}")

    normalized_year = _normalize(year)
    if normalized_year and normalized_year in course["recommended_for"]:
        score += 2
        reasons.append(f"appropriate for {year}")

    completed = _completed_set(completed_courses)
    prerequisites = {item.upper() for item in course["prerequisites"]}
    if prerequisites:
        if prerequisites.issubset(completed):
            score += 1
            reasons.append("prerequisites appear satisfied")
        else:
            missing = sorted(prerequisites - completed)
            score -= 2
            reasons.append(f"missing prerequisite(s): {', '.join(missing)}")
    else:
        score += 1
        reasons.append("no prerequisites")

    return score, reasons


# ---------------------------------------------------------------------------
# Tool functions
# ---------------------------------------------------------------------------


def get_course_catalog(
    department: str = "",
    level: str = "",
    limit: int = _DEFAULT_LIMIT,
) -> str:
    """Fetch courses from the mock course catalog.

    Args:
        department: Optional department filter, such as Computer Science.
        level: Optional level filter: introductory, intermediate, or advanced.
        limit: Maximum number of courses to return.

    Returns:
        JSON array of compact course objects.
    """
    normalized_department = _normalize(department)
    normalized_level = _normalize(level)
    courses = []
    for course in _MOCK_COURSES:
        if (
            normalized_department
            and normalized_department not in course["department"].lower()
        ):
            continue
        if normalized_level and normalized_level != course["level"].lower():
            continue
        courses.append(_public_course_fields(course))

    return json.dumps(_limit_items(courses, limit), ensure_ascii=False)


def recommend_courses(
    interests: str = "",
    major: str = "",
    year: str = "",
    completed_courses: str = "",
    limit: int = _DEFAULT_LIMIT,
) -> str:
    """Recommend courses for a student profile using mock scoring.

    Args:
        interests: Student interests, such as AI, software, design, startup.
        major: Student major or intended department.
        year: Student year, such as freshman, sophomore, junior, or senior.
        completed_courses: Completed course codes, separated by comma or space.
        limit: Maximum number of recommendations to return.

    Returns:
        JSON object containing the input profile and ranked recommendations.
    """
    scored_courses = []
    for course in _MOCK_COURSES:
        score, reasons = _score_course(
            course=course,
            interests=interests,
            major=major,
            year=year,
            completed_courses=completed_courses,
        )
        if score > 0:
            item = _public_course_fields(course)
            item["score"] = score
            item["reasons"] = reasons
            scored_courses.append(item)

    scored_courses.sort(key=lambda item: (item["score"], item["rating"]), reverse=True)
    recommendations = _limit_items(scored_courses, limit)

    return json.dumps(
        {
            "profile": {
                "interests": interests,
                "major": major,
                "year": year,
                "completed_courses": completed_courses,
            },
            "count": len(recommendations),
            "recommendations": recommendations,
        },
        ensure_ascii=False,
    )


def get_course_detail(course_id: str) -> str:
    """Fetch detailed information for a single course.

    Args:
        course_id: Course id or code, such as CS360.

    Returns:
        JSON object for the matching course, or an error object if not found.
    """
    normalized_id = course_id.strip().upper()
    for course in _MOCK_COURSES:
        if (
            course["id"].upper() == normalized_id
            or course["code"].upper() == normalized_id
        ):
            return json.dumps(course, ensure_ascii=False)
    return json.dumps(
        {"error": f"Course not found: {course_id}"},
        ensure_ascii=False,
    )


def compare_courses(course_ids_json: str) -> str:
    """Compare multiple courses side by side.

    Args:
        course_ids_json: JSON array of course ids/codes, such as
            ``["CS240", "CS360"]``.

    Returns:
        JSON object with comparable course fields and missing ids.
    """
    try:
        raw_ids = json.loads(course_ids_json)
    except (json.JSONDecodeError, TypeError):
        raw_ids = [course_ids_json]

    if not isinstance(raw_ids, list):
        raw_ids = [raw_ids]

    requested_ids = [str(item).strip().upper() for item in raw_ids if str(item).strip()]
    found = []
    missing = []
    for course_id in requested_ids:
        course = next(
            (
                item
                for item in _MOCK_COURSES
                if item["id"].upper() == course_id or item["code"].upper() == course_id
            ),
            None,
        )
        if course is None:
            missing.append(course_id)
            continue
        found.append(
            {
                "code": course["code"],
                "name": course["name"],
                "credits": course["credits"],
                "workload": course["workload"],
                "difficulty": course["difficulty"],
                "rating": course["rating"],
                "prerequisites": course["prerequisites"],
                "best_for": course["recommended_for"],
                "tags": course["tags"],
            }
        )

    return json.dumps(
        {
            "courses": found,
            "missing": missing,
        },
        ensure_ascii=False,
    )


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

_TOOL_DESCRIPTIONS: list[tuple[Any, str, ToolSensitivity]] = [
    (
        get_course_catalog,
        "Fetch courses from the mock catalog. Optionally filter by department "
        "and level. Returns a JSON array of courses with code, name, credits, "
        "workload, rating, prerequisites, tags, and description.",
        ToolSensitivity.SAFE,
    ),
    (
        recommend_courses,
        "Recommend courses for a student profile. Pass interests, major, year, "
        "completed_courses, and limit. Returns ranked recommendations with "
        "scores and reasons.",
        ToolSensitivity.SAFE,
    ),
    (
        get_course_detail,
        "Fetch detailed information for one course by course_id or course code.",
        ToolSensitivity.SAFE,
    ),
    (
        compare_courses,
        "Compare multiple courses side by side. Pass course_ids_json as a JSON "
        "array of course ids/codes. Returns workload, difficulty, credits, "
        "rating, prerequisites, tags, and missing ids.",
        ToolSensitivity.SAFE,
    ),
]


def register_course_recommend_tools(registry: ToolRegistry) -> None:
    """Register all course recommendation tools with the given registry."""
    for func, description, sensitivity in _TOOL_DESCRIPTIONS:
        registry.add_tool(func=func, description=description, sensitivity=sensitivity)
