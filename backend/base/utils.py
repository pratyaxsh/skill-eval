from functools import cache
import json
import os
import re
import requests
import random

@cache
def get_repo_description(repo_url):
    def get_raw_url():
        pattern = r'//([^/]+)'
        result = re.sub(pattern, '//raw.githubusercontent.com', repo_url)
        return f"{result.strip('/')}/main/README.md"
    raw_url = get_raw_url()
    response = requests.get(raw_url)
    if response.status_code == 200:
        return response.content.decode('utf-8')
    raise Exception("couldn't get data from URL")

def convert_docs_link_to_direct_download(docs_link,format="txt"):
        # Extract the file ID from the given Google Docs link
        match = re.search(r"/d/([^/]+)/", docs_link)
        if match:
            file_id = match.group(1)
            # Construct the direct download link in text format
            direct_download_link = f"https://docs.google.com/document/d/{file_id}/export?format={format}"
            return direct_download_link
        else:
            return None

@cache
def get_resume_from_url(url):
    
    direct_download_url=convert_docs_link_to_direct_download(url)
    response = requests.get(direct_download_url)
    return response.content.decode('utf-8').replace("\ufeff","").replace("\r","")

def extract_github_urls(text):
    # Define a regular expression to match GitHub URLs
    github_url_pattern = r'https?://github\.com/[\w\-]+/[\w\-]+'

    # Use re.findall to find all matches in the input text
    github_urls = re.findall(github_url_pattern, text)

    return github_urls
def check_for_inclusion_from_resume(interview_minute,resume_info):
    work_experience = " ".join(resume_info["work experience"]) if resume_info["work experience"] else ""
    complete_experience = set([word.lower() for word in work_experience.split(" ") if len(word)>0])
    interview_words = set([word.lower() for word in interview_minute.split(" ") if len(word)>0])
    return len(complete_experience.intersection(interview_words)) > 0

def get_filedata_of_repo(repo_url):
    file_link = get_random_files_from_repo(repo_url)
    res = requests.get(file_link)
    return res.text

CODE_EXTENSIONS = ("py", "js", "jsx", "cpp")


def _github_headers():
    token = os.environ.get("GITHUB_TOKEN")
    return {"Authorization": f"Bearer {token}"} if token else {}


def to_contents_api_url(repo_url):
    """https://github.com/owner/repo -> https://api.github.com/repos/owner/repo/contents"""
    owner, repo = repo_url.strip("/").split("/")[-2:]
    return f"https://api.github.com/repos/{owner}/{repo}/contents"


def list_code_files(api_url):
    """Return download URLs of all code files under a GitHub contents API URL."""
    files = []
    response = requests.get(api_url, headers=_github_headers())
    if response.status_code != 200:
        print(response.text)
        return files
    for item in response.json():
        if item["type"] == "file":
            if item["download_url"] and item["download_url"].rsplit(".", 1)[-1] in CODE_EXTENSIONS:
                files.append(item["download_url"])
        elif item["type"] == "dir":
            files.extend(list_code_files(item["url"]))
    return files


def get_random_files_from_repo(repo_url):
    """Pick one random code file from the repo. The LLM rates only this one file."""
    files = list_code_files(to_contents_api_url(repo_url))
    if not files:
        raise Exception(f"No code files found in {repo_url}")
    return random.choice(files)

@cache
def extract_info_from_resume(resume_url):
    api_key = os.environ.get("EDENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Set the EDENAI_API_KEY environment variable (Eden AI resume parser).")
    headers = {"Authorization": f"Bearer {api_key}"}

    url="https://api.edenai.run/v2/ocr/resume_parser"
    json_payload={
        "show_original_response": False,
        "fallback_providers": "",
        "providers": "affinda", 
        "file_url": convert_docs_link_to_direct_download(resume_url, format="pdf")
        }

    response = requests.post(url, json=json_payload, headers=headers)

    result = json.loads(response.text)
    result = result["affinda"]["extracted_data"]
    
    required_data = {}
    first_name = result['personal_infos']['name']['first_name']
    last_name = result['personal_infos']['name']['last_name']
    required_data["name"] = f"{first_name} {last_name}"
    
    github_profile = None
    for url in result['personal_infos']['urls']:
        if 'github.com' in url:
            github_profile = url
            break
    required_data["github"] = github_profile
    
    work_experience = []
    for entry in result['work_experience']['entries']:
        job_title = entry['title']
        company = entry['company']
        work_experience.append(company)
    required_data["work experience"] = work_experience
    
    required_data["skills"] = [skill['name'] for skill in result['skills']]
    
    required_data["email"] = result["personal_infos"]["mails"][0]
    
    return required_data