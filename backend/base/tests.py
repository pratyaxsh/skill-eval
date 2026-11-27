"""Offline tests. No LLM, no network: every outside call is mocked."""
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase
from rest_framework.test import APIClient

from . import bot_utils
from .agents.json_agent import JsonAgent
from .models import Application, Job, User
from .utils import (
    check_for_inclusion_from_resume,
    convert_docs_link_to_direct_download,
    extract_github_urls,
    to_contents_api_url,
)


class HelperTests(TestCase):
    def test_extract_github_urls(self):
        text = "See https://github.com/a/b and http://github.com/c-d/e_f. Not https://gitlab.com/x/y"
        self.assertEqual(extract_github_urls(text), ["https://github.com/a/b", "http://github.com/c-d/e_f"])

    def test_docs_link_to_export_url(self):
        link = "https://docs.google.com/document/d/ABC123/edit?usp=sharing"
        self.assertEqual(
            convert_docs_link_to_direct_download(link, format="pdf"),
            "https://docs.google.com/document/d/ABC123/export?format=pdf",
        )
        self.assertIsNone(convert_docs_link_to_direct_download("https://example.com"))

    def test_contents_api_url(self):
        self.assertEqual(
            to_contents_api_url("https://github.com/owner/repo/"),
            "https://api.github.com/repos/owner/repo/contents",
        )

    def test_inclusion_from_resume(self):
        info = {"work experience": ["Acme Corp"]}
        self.assertTrue(check_for_inclusion_from_resume("I worked at acme on APIs", info))
        self.assertFalse(check_for_inclusion_from_resume("I like puzzles", info))

    def test_json_parsing_ignores_extra_text(self):
        fake = SimpleNamespace(last_message=lambda: {"content": 'Sure! {"complexity": 7, "uniqueness": 5} Hope this helps.'})
        self.assertEqual(JsonAgent.get_last_message_as_json(fake), {"complexity": 7, "uniqueness": 5})


class ScoringTests(TestCase):
    """The judge score is scaled by weightage = (complexity + uniqueness) / 20."""

    def _rate(self, interview, judge, project=None, work=("Acme",)):
        with mock.patch.object(bot_utils, "get_resume_from_url", return_value="resume"), \
             mock.patch.object(bot_utils, "get_interview_minute", return_value=interview), \
             mock.patch.object(bot_utils, "get_interview_score", return_value=dict(judge)), \
             mock.patch.object(bot_utils, "extract_info_from_resume", return_value={"work experience": list(work)}), \
             mock.patch.object(bot_utils, "get_repo_description", return_value="readme"), \
             mock.patch.object(bot_utils, "get_project_rating", return_value=project):
            return bot_utils.get_question_rating("Q?", "url")["score"]

    def test_answer_citing_repo(self):
        # complexity 8 + uniqueness 7 -> weightage 0.75 -> 9 * 0.75 = 6.75
        score = self._rate(
            "Candidate: see https://github.com/a/b",
            {"technical_skill": 9, "relevance": 10, "leadership": None},
            project={"complexity": 8, "uniqueness": 7, "reason": ""},
        )
        self.assertAlmostEqual(score["technical_skill"], 6.75)
        self.assertAlmostEqual(score["relevance"], 7.5)

    def test_answer_citing_work_experience(self):
        score = self._rate("Candidate: at Acme I built X", {"technical_skill": 9, "relevance": 10})
        self.assertAlmostEqual(score["technical_skill"], 9.0)

    def test_answer_citing_nothing(self):
        score = self._rate("Candidate: I am a hard worker", {"technical_skill": 9, "relevance": 10})
        self.assertAlmostEqual(score["technical_skill"], 3.6)

    def test_null_score_does_not_crash(self):
        score = self._rate("Candidate: nothing", {"technical_skill": None, "relevance": 5})
        self.assertIsNone(score["technical_skill"])
        self.assertAlmostEqual(score["relevance"], 2.0)


class PermissionTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner", password="pw")
        self.other = User.objects.create_user(username="other", password="pw")
        self.job = Job.objects.create(creator=self.owner, title="t", description="d", location="l")
        self.app = Application.objects.create(job_id=self.job, resume_url="u")
        self.client = APIClient()

    def test_owner_can_read(self):
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(f"/api/jobs/{self.job.id}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/applications/{self.app.id}").status_code, 200)

    def test_other_user_is_blocked(self):
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f"/api/jobs/{self.job.id}").status_code, 403)
        self.assertEqual(self.client.get(f"/api/applications/{self.app.id}").status_code, 403)
