import re
import warnings
from getpass import getpass
from urllib3.exceptions import InsecureRequestWarning
import requests
import json
import os


warnings.filterwarnings('ignore', category=InsecureRequestWarning)

SUCCESS = "[\x1b[0;32m+\x1b[0m] "
ERROR = "[\x1b[0;31mx\x1b[0m] "
INFO = "[\x1b[0;36m!\x1b[0m] "
FAIL = "[\x1b[0;33m-\x1b[0m] "

# UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
HEADERS = {
    "user-agent": UA,
    "x-requested-with": "XMLHttpRequest"
}
HEADERS_BB = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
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
    "sec-ch-ua-platform": '"Linux"'
}

BB_BASE_URL = "https://bb.sustech.edu.cn"
BB_API_ENDPOINT = f"{BB_BASE_URL}/learn/api/public/v1"
BB_API_ENDPOINT_V2 = f"{BB_BASE_URL}/learn/api/public/v2"
BB_API_VERSION = "3900.0.0"
PAGE_SIZE = 100

def cas_login(sid, pwd):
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
        login_url = "https://cas.sustech.edu.cn/cas/login?service=https%3A%2F%2Fbb.sustech.edu.cn/"
        req = session.get(login_url)
        assert req.status_code == 200
    except Exception as ex:
        print(ERROR + f"Cannot access CAS, please check network connection ({ex})")
        return None

    try:
        execution = re.findall(r'''name="execution" value="(.+?)"''', req.text)[0]
    except IndexError:
        print(ERROR + "Failed to extract CAS execution parameter")
        return None

    data = {
        'username': sid,
        'password': pwd,
        'execution': execution,
        '_eventId': 'submit',
        'geolocation': ''
    }

    try:
        req = session.post(login_url, data=data, allow_redirects=False)
        if req.status_code == 500:
            print(ERROR + "CAS service internal error")
            return None
        
        if "Location" not in req.headers:
            print(ERROR + "Invalid username or password")
            return None
        
        resp = session.get(req.headers["Location"], allow_redirects=True)
        session.get(f"{BB_BASE_URL}/learn/", headers=HEADERS_BB)
        if "bb" in resp.url and resp.status_code == 200:
            print(SUCCESS + "CAS login successful, Blackboard session established")
            return session
        else:
            print(ERROR + "CAS login failed to redirect to Blackboard")
            return None
    except Exception as ex:
        print(ERROR + f"CAS login exception: {ex}")
        return None

def get_bb_courses(session):
    try:
        url = f"{BB_API_ENDPOINT}/calendars"
        resp = session.get(
            url,
            headers={**HEADERS_BB, "Referer": f"{BB_BASE_URL}/"}
        )
            
        if resp.status_code != 200:
            print(ERROR + f"Failed to get course list: {resp.status_code} - {resp.text}")
            return []
        
        data = resp.json()
        if not data.get("results"):
            return []

        courses = [_ for _ in data["results"] if _['id'].startswith('_')]
        print(SUCCESS + f"Retrieved {len(courses)} courses")
        return courses
    except Exception as ex:
        print(ERROR + f"Exception when getting course list: {ex}")
        return []

def get_course_ddls(session, course_id):
    """
    Get all deadlines (assignments, quizzes, due dates, etc.) for a single course
    :param session: Logged-in Session object
    :param course_id: Course ID
    :return: List of deadlines for the course
    """
    try:
        url = f"{BB_API_ENDPOINT_V2}/courses/{course_id}/gradebook/columns"
        resp = session.get(
            url,
            headers={**HEADERS_BB, "Referer": f"{BB_BASE_URL}/"}
        )
            
        if resp.status_code != 200:
            print(ERROR + f"Failed to get course grades: {resp.status_code} - {resp.text}")
            return []
        
        data = resp.json()
        if not data.get("results"):
            return []
        
        ddls = []
        for item in data["results"]:
            if 'name' in item and 'grading' in item and 'due' in item['grading']:
                ddls.append({
                    "title": item['name'],
                    "dueDate": item['grading']['due']
                })
        return ddls
    except Exception as ex:
        print(ERROR + f"Exception when getting course grades: {ex}")
        return []

def decorate_cookies(session):
    session.cookies.set('COOKIE_CONSENT_ACCEPTED', 'true', domain='bb.sustech.edu.cn')
    session.cookies.set('CdnSignedValidation', 'false', domain='bb.sustech.edu.cn')
    session.cookies.set('BbClientCalenderTimeZone', 'Asia/Shanghai', domain='bb.sustech.edu.cn')
    session.cookies.set('BbClientDownloadExecuting', 'false', domain='bb.sustech.edu.cn')
    return session

def get_all_ddls():
    """
    Get all deadlines for all courses. If CAS login fails 3 times, load from cached JSON.
    :return: Dictionary of all courses' deadlines
    """
    # First check if cached data exists
    if os.path.exists("bb_cached_ddls.json"):
        try:
            return json.load(open("bb_cached_ddls.json", "r"))
        except Exception as e:
            print(ERROR + f"Failed to load cached data: {e}")
    
    # Try to login with CAS (max 3 attempts)
    session = None
    attempt_count = 0
    max_attempts = 3
    
    while not session and attempt_count < max_attempts:
        user_name = input("Please enter student ID: ")
        pass_word = getpass("Please enter CAS password (press enter when done): ")
        session = cas_login(user_name, pass_word)
        attempt_count += 1
        
        if not session:
            print(FAIL + f"Login failed (attempt {attempt_count}/{max_attempts}), please try again...")
    
    # If login failed after all attempts, try to load from cached data
    if not session:
        print(INFO + "CAS login failed after maximum attempts. Trying to load cached data...")
        if os.path.exists("bb_cached_ddls.json"):
            try:
                cached_data = json.load(open("bb_cached_ddls.json", "r"))
                print(SUCCESS + "Loaded cached data successfully")
                return cached_data
            except Exception as e:
                print(ERROR + f"Failed to load cached data: {e}")
                return {}
        else:
            print(ERROR + "No cached data available")
            return {}
    
    # If login successful, fetch data and save to cache
    session = decorate_cookies(session)
    courses = get_bb_courses(session)
    all_ddls = {}
    for course in courses:
        all_ddls[course['name']] = get_course_ddls(session, course['id'])
    
    # Save to cache
    try:
        with open("bb_cached_ddls.json", "w", encoding="utf-8") as f:
            json.dump(all_ddls, f, ensure_ascii=False, indent=4)
        print(SUCCESS + "Saved data to cache successfully")
    except Exception as e:
        print(ERROR + f"Failed to save data to cache: {e}")
    
    return all_ddls

if __name__ == "__main__":
    get_all_ddls()
