"""Tests for course recommendation tools."""

import json

from agent_core.tools.course_recommend import (
    compare_courses,
    get_course_catalog,
    get_course_detail,
    recommend_courses,
    register_course_recommend_tools,
)
from agent_core.tools.registry import ToolRegistry


class TestCourseRecommendTools:
    """Test suite for mocked course recommendation tools."""

    def setup_method(self) -> None:
        """Register course recommendation tools for each test."""
        self.registry = ToolRegistry()
        register_course_recommend_tools(self.registry)

    def test_all_tools_registered(self) -> None:
        """Test that all course recommendation tools are registered."""
        tools = self.registry.list_tools()
        names = {t.name for t in tools}
        assert names == {
            "get_course_catalog",
            "recommend_courses",
            "get_course_detail",
            "compare_courses",
        }

    def test_get_course_catalog(self) -> None:
        """Test fetching filtered courses from the mock catalog."""
        result = get_course_catalog(department="Computer Science", limit=10)
        courses = json.loads(result)

        assert len(courses) >= 3
        assert {course["code"] for course in courses}.issuperset(
            {"CS101", "CS240", "CS360"}
        )

    def test_recommend_courses_for_ai_interest(self) -> None:
        """Test recommending courses using interest and profile matching."""
        result = recommend_courses(
            interests="AI machine learning",
            major="Computer Science",
            year="junior",
            completed_courses="CS101, MATH201",
            limit=3,
        )
        payload = json.loads(result)

        assert payload["count"] >= 1
        assert payload["recommendations"][0]["code"] == "CS360"
        assert payload["recommendations"][0]["score"] > 0
        assert payload["recommendations"][0]["reasons"]

    def test_recommend_courses_penalizes_missing_prerequisites(self) -> None:
        """Test recommendations expose missing prerequisites in reasons."""
        result = recommend_courses(
            interests="machine learning",
            major="Computer Science",
            year="junior",
            completed_courses="CS101",
            limit=5,
        )
        payload = json.loads(result)
        ml_course = next(
            item for item in payload["recommendations"] if item["code"] == "CS360"
        )

        assert any("missing prerequisite" in reason for reason in ml_course["reasons"])

    def test_get_course_detail(self) -> None:
        """Test fetching full detail for one course."""
        result = get_course_detail(course_id="CS360")
        course = json.loads(result)

        assert course["code"] == "CS360"
        assert "description" in course
        assert "machine learning" in course["name"].lower()

    def test_get_course_detail_missing(self) -> None:
        """Test missing course lookup returns an error object."""
        result = get_course_detail(course_id="MISSING101")
        payload = json.loads(result)

        assert "error" in payload

    def test_compare_courses(self) -> None:
        """Test side-by-side course comparison."""
        result = compare_courses(course_ids_json='["CS240", "CS360", "NOPE101"]')
        payload = json.loads(result)

        assert [course["code"] for course in payload["courses"]] == ["CS240", "CS360"]
        assert payload["missing"] == ["NOPE101"]
