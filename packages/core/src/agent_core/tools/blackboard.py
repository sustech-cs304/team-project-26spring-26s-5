import json
import re
import warnings
from typing import Any, TypedDict

import requests
from requests import Session
from urllib3.exceptions import InsecureRequestWarning

from agent_core.api.dependencies import get_profile_service, get_profile_store
from agent_core.services.profile_service import ProfileService

warnings.filterwarnings("ignore", category=InsecureRequestWarning)

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
HEADERS: dict[str, str] = {"user-agent": UA, "x-requested-with": "XMLHttpRequest"}
HEADERS_BB: dict[str, str] = {
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8,"
        "application/signed-exchange;v=b3;q=0.7"
    ),
    "Accept-Encoding": "gzip, deflate, br, zstd",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Cache-Control": "max-age=0",
    "Connection": "keep-alive",
    "Host": "bb.sustech.edu.cn",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
    "User-Agent": UA,
    "sec-ch-ua": '"Not;A=Brand";v="99", "Google Chrome";v="139", "Chromium";v="139"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Linux"',
}

BB_BASE_URL = "https://bb.sustech.edu.cn"
BB_API_ENDPOINT = f"{BB_BASE_URL}/learn/api/public/v1"
BB_API_ENDPOINT_V2 = f"{BB_BASE_URL}/learn/api/public/v2"
BB_API_VERSION = "3900.0.0"
PAGE_SIZE = 100


class CourseItem(TypedDict):
    id: str
    name: str


class DeadlineItem(TypedDict):
    title: str
    dueDate: str


BlackboardDeadlines = dict[str, list[DeadlineItem]]


def cas_login(sid: str, pwd: str) -> Session | None:
    """
    Reuse CAS login logic to obtain valid cookies for accessing Blackboard
    :param sid: Student ID
    :param pwd: CAS password
    :return: Logged-in Session object, returns None on failure
    """
    session = requests.Session()
    session.verify = False
    session.headers.update(HEADERS)

    try:
        login_url = (
            "https://cas.sustech.edu.cn/cas/login?"
            "service=https%3A%2F%2Fbb.sustech.edu.cn/"
        )
        req = session.get(login_url)
        assert req.status_code == 200
    except Exception as ex:
        print(f"Cannot access CAS, please check network connection ({ex})")
        return None

    try:
        execution = re.findall(r'''name="execution" value="(.+?)"''', req.text)[0]
    except IndexError:
        print("Failed to extract CAS execution parameter")
        return None

    data = {
        "username": sid,
        "password": pwd,
        "execution": execution,
        "_eventId": "submit",
        "geolocation": "",
    }

    try:
        req = session.post(login_url, data=data, allow_redirects=False)
        if req.status_code == 500:
            print("CAS service internal error")
            return None

        if "Location" not in req.headers:
            print("Invalid username or password")
            return None

        resp = session.get(req.headers["Location"], allow_redirects=True)
        session.get(f"{BB_BASE_URL}/learn/", headers=HEADERS_BB)
        if "bb" in resp.url:
            print("CAS login successful, Blackboard session established")
            return session
        else:
            print("CAS login failed to redirect to Blackboard")
            return None
    except Exception as ex:
        print(f"CAS login exception: {ex}")
        return None


def get_bb_courses(session: Session) -> list[CourseItem]:
    try:
        url = f"{BB_API_ENDPOINT}/calendars"
        resp = session.get(url, headers={**HEADERS_BB, "Referer": f"{BB_BASE_URL}/"})

        if resp.status_code != 200:
            print(
                f"Failed to get course list: {resp.status_code} - {resp.text}"
            )
            return []

        data: Any = resp.json()
        if not isinstance(data, dict) or not data.get("results"):
            return []

        courses: list[CourseItem] = [
            item
            for item in data["results"]
            if isinstance(item, dict)
            and isinstance(item.get("id"), str)
            and isinstance(item.get("name"), str)
            and item["id"].startswith("_")
        ]
        print(f"Retrieved {len(courses)} courses")
        return courses
    except Exception as ex:
        print(f"Exception when getting course list: {ex}")
        return []


def get_course_ddls(session: Session, course_id: str) -> list[DeadlineItem]:
    """
    Get all deadlines (assignments, quizzes, due dates, etc.) for a single course
    :param session: Logged-in Session object
    :param course_id: Course ID
    :return: List of deadlines for the course
    """
    try:
        url = f"{BB_API_ENDPOINT_V2}/courses/{course_id}/gradebook/columns"
        resp = session.get(url, headers={**HEADERS_BB, "Referer": f"{BB_BASE_URL}/"})

        if resp.status_code != 200:
            print(
                f"Failed to get course grades: {resp.status_code} - {resp.text}"
            )
            return []

        data: Any = resp.json()
        if not isinstance(data, dict) or not data.get("results"):
            return []

        ddls: list[DeadlineItem] = []
        for item in data["results"]:
            if (
                isinstance(item, dict)
                and isinstance(item.get("name"), str)
                and isinstance(item.get("grading"), dict)
                and isinstance(item["grading"].get("due"), str)
            ):
                ddls.append({"title": item["name"], "dueDate": item["grading"]["due"]})
        return ddls
    except Exception as ex:
        print(f"Exception when getting course grades: {ex}")
        return []


def decorate_cookies(session: Session) -> Session:
    session.cookies.set("COOKIE_CONSENT_ACCEPTED", "true", domain="bb.sustech.edu.cn")
    session.cookies.set("CdnSignedValidation", "false", domain="bb.sustech.edu.cn")
    session.cookies.set(
        "BbClientCalenderTimeZone", "Asia/Shanghai", domain="bb.sustech.edu.cn"
    )
    session.cookies.set(
        "BbClientDownloadExecuting", "false", domain="bb.sustech.edu.cn"
    )
    return session


MOCK_BB_DATA: BlackboardDeadlines = {
    "Mock Course": [
        {"title": "Mock Assignment 1", "dueDate": "2026-07-02T08:00:00.000Z"}
    ],
}


async def get_all_ddls(
    profile_service: ProfileService | None = None,
) -> BlackboardDeadlines:
    """
    Get all deadlines for all courses.

    CAS credentials are loaded from profile settings.
    If credentials are missing or CAS login fails, raise directly.
    :return: Dictionary of all courses' deadlines
    """
    if profile_service is not None:
        print("Using provided CAS credentials")
    else:
        try:
            profile_service = get_profile_service()
        except Exception:
            profile_service = ProfileService(get_profile_store())
    user_name, pass_word = await profile_service.get_decrypted_profile()
    if user_name == "mock_user_name" and pass_word == "mock_pass_word":
        print("Using mock CAS credentials, returning mock data")
        return MOCK_BB_DATA
    session = cas_login(user_name, pass_word)

    if not session:
        raise RuntimeError(
            f"CAS login failed ({user_name}, {'*' * len(pass_word)}). "
            "Please verify your CAS account/password in Settings."
        )

    # If login successful, fetch data
    session = decorate_cookies(session)
    courses = get_bb_courses(session)
    all_ddls: BlackboardDeadlines = {}
    for course in courses:
        all_ddls[course["name"]] = get_course_ddls(session, course["id"])

    return all_ddls
