"""Blackboard integration — CAS login and deadline fetching.

Authenticates via SUSTech CAS, then fetches course deadlines from the
Blackboard Learn REST API.  All public functions carry full type
annotations (mypy strict mode).
"""

import asyncio
import html
import os
import re
import warnings
from logging import Logger
from typing import Any, TypedDict

import requests
from requests import Session
from urllib3.exceptions import InsecureRequestWarning

from agent_core.api.dependencies import get_profile_service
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
    "Accept-Language": "en-US,en;q=0.9",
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
_REQUEST_TIMEOUT = 10  # seconds
logger = Logger("blackboard_integration")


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
    session.headers.update(HEADERS)

    try:
        login_url = (
            "https://cas.sustech.edu.cn/cas/login?"
            "service=https%3A%2F%2Fbb.sustech.edu.cn/"
        )
        req = session.get(login_url, timeout=_REQUEST_TIMEOUT)
        if req.status_code != 200:
            logger.error("CAS login page returned status %d", req.status_code)
            return None
    except Exception as ex:
        logger.error("Cannot access CAS, please check network connection (%s)", ex)
        return None

    try:
        execution = re.findall(r'''name="execution" value="(.+?)"''', req.text)[0]
    except IndexError:
        logger.error("Failed to extract CAS execution parameter")
        return None

    data: dict[str, str] = {
        "username": sid,
        "password": pwd,
        "execution": execution,
        "_eventId": "submit",
        "geolocation": "",
    }

    try:
        req = session.post(
            login_url, data=data, allow_redirects=False, timeout=_REQUEST_TIMEOUT
        )
        if req.status_code == 500:
            logger.error("CAS service internal error")
            return None

        if "Location" not in req.headers:
            logger.error("Invalid username or password")
            return None

        resp = session.get(
            req.headers["Location"], allow_redirects=True, timeout=_REQUEST_TIMEOUT
        )
        session.get(
            f"{BB_BASE_URL}/learn/", headers=HEADERS_BB, timeout=_REQUEST_TIMEOUT
        )
        if "bb" in resp.url:
            logger.info("CAS login successful, Blackboard session established")
            return session
        else:
            logger.error("CAS login failed to redirect to Blackboard")
            return None
    except Exception as ex:
        logger.error("CAS login exception: %s", ex)
        return None


def get_bb_courses(session: requests.Session) -> list[dict[str, Any]]:
    """Retrieve the list of enrolled courses from the Blackboard calendar API.

    Args:
        session: An authenticated :class:`requests.Session`.

    Returns:
        List of course dictionaries (each has at least ``id`` and ``name``).
    """
    try:
        url = f"{BB_API_ENDPOINT}/calendars"
        resp = session.get(
            url,
            headers={**HEADERS_BB, "Referer": f"{BB_BASE_URL}/"},
            timeout=_REQUEST_TIMEOUT,
        )

        if resp.status_code != 200:
            logger.error(
                "Failed to get course list: %d - %s", resp.status_code, resp.text
            )
            return []

        data: dict[str, Any] = resp.json()
        if not data.get("results"):
            return []

        courses: list[dict[str, Any]] = [
            item for item in data["results"] if item["id"].startswith("_")
        ]
        logger.info("Retrieved %d courses", len(courses))
        return courses
    except Exception as ex:
        logger.error("Exception when getting course list: %s", ex)
        return []


def get_course_ddls(session: requests.Session, course_id: str) -> list[dict[str, str]]:
    """Fetch deadlines for a single course from the gradebook API.

    Args:
        session: An authenticated :class:`requests.Session`.
        course_id: Blackboard course ID.

    Returns:
        List of deadline dicts with ``title`` and ``dueDate`` keys.
    """
    try:
        url = f"{BB_API_ENDPOINT_V2}/courses/{course_id}/gradebook/columns"
        resp = session.get(
            url,
            headers={**HEADERS_BB, "Referer": f"{BB_BASE_URL}/"},
            timeout=_REQUEST_TIMEOUT,
        )

        if resp.status_code != 200:
            logger.error(
                "Failed to get course grades: %d - %s", resp.status_code, resp.text
            )
            return []

        data: dict[str, Any] = resp.json()
        if not data.get("results"):
            return []

        ddls: list[dict[str, str]] = []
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
        logger.error("Exception when getting course grades: %s", ex)
        return []


def decorate_cookies(session: requests.Session) -> requests.Session:
    """Set additional cookies required by Blackboard.

    Args:
        session: Authenticated session to decorate.

    Returns:
        The same session (mutated in-place) with extra cookies set.
    """
    session.cookies.set("COOKIE_CONSENT_ACCEPTED", "true", domain="bb.sustech.edu.cn")
    session.cookies.set("CdnSignedValidation", "false", domain="bb.sustech.edu.cn")
    session.cookies.set(
        "BbClientCalenderTimeZone", "Asia/Shanghai", domain="bb.sustech.edu.cn"
    )
    session.cookies.set(
        "BbClientDownloadExecuting", "false", domain="bb.sustech.edu.cn"
    )
    return session


MOCK_BB_DDL_DATA: dict[str, list[dict[str, str]]] = {
    "Mock Course": [
        {"title": "Mock Assignment 1", "dueDate": "2026-07-02T08:00:00.000Z"}
    ],
}

MOCK_BB_COURSE_DATA = [
    {
        "id": "_8012_1",
        "courseId": "CS304-30018694-2026SP",
        "name": "Software Engineering Spring 2026",
        "organization": False,
        "ultraStatus": "Classic",
        "readOnly": False,
        "termId": "_57_1",
        "availability": {"available": "Yes", "duration": {"type": "Term"}},
        "enrollment": {"type": "InstructorLed"},
        "locale": {"id": "en_US", "force": True},
        "externalAccessUrl": "https://bb.sustech.edu.cn/webapps/blackboard/execute/courseMain?course_id=_8012_1&sc=",
        "guestAccessUrl": "https://bb.sustech.edu.cn/webapps/blackboard/execute/courseMain?course_id=_8012_1&sc=",
    }
]


def _fetch_all_courses_sync(user_name: str, pass_word: str) -> list[dict[str, Any]]:
    """Blocking helper that performs CAS login and fetches courses.

    Runs synchronous ``requests`` calls.  Intended to be called inside
    :func:`asyncio.to_thread` so the event loop is not blocked.

    Raises:
        RuntimeError: If CAS login fails.
    """
    session = cas_login(user_name, pass_word)
    if not session:
        raise RuntimeError(
            f"CAS login failed ({user_name}, {'*' * len(pass_word)}). "
            "Please verify your CAS account/password in Settings."
        )

    session = decorate_cookies(session)
    courses = get_bb_courses(session)
    return courses


def _fetch_all_ddls_sync(
    user_name: str, pass_word: str
) -> dict[str, list[dict[str, str]]]:
    """Blocking helper that performs CAS login and fetches deadlines.

    Runs synchronous ``requests`` calls.  Intended to be called inside
    :func:`asyncio.to_thread` so the event loop is not blocked.

    Raises:
        RuntimeError: If CAS login fails.
    """
    session = cas_login(user_name, pass_word)
    if not session:
        raise RuntimeError(
            f"CAS login failed ({user_name}, {'*' * len(pass_word)}). "
            "Please verify your CAS account/password in Settings."
        )

    session = decorate_cookies(session)
    courses = get_bb_courses(session)
    all_ddls: dict[str, list[dict[str, str]]] = {}
    for course in courses:
        all_ddls[course["name"]] = get_course_ddls(session, course["id"])

    return all_ddls


async def get_all_courses(
    profile_service: ProfileService | None = None,
) -> list[dict[str, Any]]:
    """Fetch all enrolled courses from Blackboard.

    CAS credentials are loaded from profile settings.  If *profile_service*
    is not supplied, the shared singleton is used.

    Args:
        profile_service: Optional explicit :class:`ProfileService` instance.

    Returns:
        List of course dictionaries (each has at least ``id`` and ``name``).

    Raises:
        RuntimeError: If CAS login fails or credentials are missing.
    """
    if profile_service is not None:
        logger.info("Using provided ProfileService instance")
    else:
        try:
            profile_service = get_profile_service()
        except RuntimeError as exc:
            raise RuntimeError(
                "ProfileService is not initialised. "
                "Ensure the application lifespan has started."
            ) from exc

    user_name, pass_word = await profile_service.get_decrypted_profile()

    if user_name == "mock_user_name" and pass_word == "mock_pass_word":
        logger.info("Using mock CAS credentials, returning empty list")
        return MOCK_BB_COURSE_DATA

    return await asyncio.to_thread(_fetch_all_courses_sync, user_name, pass_word)


async def get_all_ddls(
    profile_service: ProfileService | None = None,
) -> dict[str, list[dict[str, str]]]:
    """Fetch all course deadlines from Blackboard.

    CAS credentials are loaded from profile settings.  If *profile_service*
    is not supplied, the shared singleton is used.

    Args:
        profile_service: Optional explicit :class:`ProfileService` instance.

    Returns:
        Mapping of course name to a list of deadline dicts.

    Raises:
        RuntimeError: If CAS login fails or credentials are missing.
    """
    if profile_service is not None:
        logger.info("Using provided ProfileService instance")
    else:
        try:
            profile_service = get_profile_service()
        except RuntimeError as exc:
            raise RuntimeError(
                "ProfileService is not initialised. "
                "Ensure the application lifespan has started."
            ) from exc

    user_name, pass_word = await profile_service.get_decrypted_profile()

    if user_name == "mock_user_name" and pass_word == "mock_pass_word":
        logger.info("Using mock CAS credentials, returning mock data")
        return MOCK_BB_DDL_DATA

    # Run blocking HTTP I/O in a thread to avoid stalling the event loop
    return await asyncio.to_thread(_fetch_all_ddls_sync, user_name, pass_word)


def check_file_type(file_path: str) -> str:
    """Check the file type of a file based on its header.

    Args:
        file_path: Path to the file to check.

    Returns:
        The file type as a string, or an empty string if unknown.
    """
    with open(file_path, "rb") as f:
        header = f.read(1024)

    if header.startswith(b"%PDF-"):
        return "pdf"

    if header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        if b"WordDocument" in header:
            return "doc"
        elif b"PowerPoint Document" in header:
            return "ppt"
        else:
            return ""

    if header.startswith(b"PK\x03\x04"):
        if b"word/" in header:
            return "docx"
        elif b"ppt/" in header:
            return "pptx"
        else:
            return ""

    return ""


def download_bb_resources(
    url: str,
    local_dir: str,
    session: requests.Session,
) -> list[str]:
    """Download resources from a Blackboard page that start with bbcswebdav/pid- URL.

    Args:
        url: The Blackboard page URL to parse for resources. If URL itself starts
            with /bbcswebdav/pid-, directly download that file.
        local_dir: Local directory to save downloaded files.
        session: An authenticated :class:`requests.Session`.

    Returns:
        List of downloaded file paths.
    """
    try:
        if url.startswith("/bbcswebdav/pid-") or url.startswith(
            f"{BB_BASE_URL}/bbcswebdav/pid-"
        ):
            if url.startswith("/bbcswebdav/pid-"):
                full_url = f"{BB_BASE_URL}{url}"
            else:
                full_url = url
                url = url.split(BB_BASE_URL)[1]
            filename = os.path.basename(url)
            local_path = os.path.join(local_dir, filename)
            os.makedirs(local_dir, exist_ok=True)

            resp = session.get(
                full_url,
                headers={**HEADERS_BB, "Referer": f"{BB_BASE_URL}/"},
                timeout=_REQUEST_TIMEOUT,
                stream=True,
            )

            if resp.status_code == 200:
                with open(local_path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=8192):
                        f.write(chunk)
                file_type = check_file_type(local_path)
                if file_type and not local_path.endswith(f".{file_type}"):
                    file_path = os.path.join(
                        local_dir, f"{filename.split('.')[0]}.{file_type}"
                    )
                    os.rename(local_path, file_path)
                    local_path = file_path
                logger.info(f"Downloaded: {local_path}")
                return [local_path]
            else:
                logger.error("Failed to download %s: %d", full_url, resp.status_code)
                return []

        resp = session.get(
            url,
            headers={**HEADERS_BB, "Referer": f"{BB_BASE_URL}/"},
            timeout=_REQUEST_TIMEOUT,
        )

        if resp.status_code != 200:
            logger.error("Failed to fetch page: %d - %s", resp.status_code, resp.text)
            return []

        resource_urls = re.findall(r'/bbcswebdav/pid-[^\s"\']+', resp.text)

        if not resource_urls:
            logger.info("No bbcswebdav resources found on page")
            return []

        resource_url_to_filename: dict[str, str] = {}
        for line in resp.text.splitlines():
            if "/bbcswebdav/pid-" in line:
                full_url_start = line.find('href="') + 6
                full_url_end = line.find('"', full_url_start)
                full_url = line[full_url_start:full_url_end]
                if line.endswith("</span></a>"):
                    filename = line.split(">")[-3].split("<")[0].strip()
                elif line.endswith("</a>"):
                    filename = line.split(">")[-2].split("<")[0].strip()
                resource_url_to_filename[full_url] = html.unescape(filename).strip()

        os.makedirs(local_dir, exist_ok=True)
        downloaded_files: list[str] = []
        resource_full_urls = [
            f"{BB_BASE_URL}{resource_url}" for resource_url in resource_urls
        ]

        for resouce_url, resource_full_url in zip(
            resource_urls, resource_full_urls, strict=True
        ):
            try:
                filename = resource_url_to_filename.get(
                    resouce_url,
                    resource_url_to_filename.get(
                        resource_full_url, os.path.basename(resource_full_url)
                    ),
                )
                local_path = os.path.join(local_dir, filename)

                resp = session.get(
                    resource_full_url,
                    headers={**HEADERS_BB, "Referer": url},
                    timeout=_REQUEST_TIMEOUT,
                    stream=True,
                )

                if resp.status_code == 200:
                    with open(local_path, "wb") as f:
                        for chunk in resp.iter_content(chunk_size=8192):
                            f.write(chunk)
                    file_type = check_file_type(local_path)
                    if file_type and not local_path.endswith(f".{file_type}"):
                        file_path = os.path.join(
                            local_dir, f"{filename.split('.')[0]}.{file_type}"
                        )
                        os.rename(local_path, file_path)
                    downloaded_files.append(file_path)
                    logger.info(f"Downloaded: {file_path}")
                else:
                    logger.warning(
                        "Failed to download %s: %d", resource_full_url, resp.status_code
                    )
            except Exception as ex:
                logger.error("Error downloading %s: %s", resource_full_url, ex)

        logger.info(f"Downloaded {len(downloaded_files)} files to {local_dir}")
        return downloaded_files

    except Exception as ex:
        logger.error("Exception when downloading resources: %s", ex)
        return []


async def download_bb_resources_with_login(
    url: str,
    local_dir: str,
    profile_service: ProfileService | None = None,
) -> list[str]:
    """Download Blackboard page resources using CAS login.

    CAS credentials are loaded from profile settings. If *profile_service*
    is not supplied, the shared singleton is used.

    Args:
        url: The Blackboard page URL to parse for resources.
        local_dir: Local directory to save downloaded files.
        profile_service: Optional explicit :class:`ProfileService` instance.

    Returns:
        List of downloaded file paths.

    Raises:
        RuntimeError: If CAS login fails or credentials are missing.
    """
    if profile_service is not None:
        logger.info("Using provided ProfileService instance")
    else:
        try:
            profile_service = get_profile_service()
        except RuntimeError as exc:
            raise RuntimeError(
                "ProfileService is not initialised. "
                "Ensure the application lifespan has started."
            ) from exc

    user_name, pass_word = await profile_service.get_decrypted_profile()

    if user_name == "mock_user_name" and pass_word == "mock_pass_word":
        logger.info("Using mock CAS credentials, skipping download")
        return []

    session = cas_login(user_name, pass_word)
    if not session:
        raise RuntimeError(
            f"CAS login failed ({user_name}, {'*' * len(pass_word)}). "
            "Please verify your CAS account/password in Settings."
        )

    session = decorate_cookies(session)

    return await asyncio.to_thread(download_bb_resources, url, local_dir, session)
