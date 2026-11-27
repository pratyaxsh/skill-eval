# Skill-Eval: LLM agents that pre-screen job applicants

Skill-Eval is a small web app for HR teams. An HR user posts a job and adds applicants by resume link. A group of LLM agents then reads each resume, runs a short mock interview, and scores the applicant. It also rates the applicant's GitHub projects.

It was built in two days (4–5 Nov 2023) by a team of four. The LLM runs locally (Mistral 7B served by LM Studio), so no paid LLM API is needed.

## The problem

Keyword-based ATS scores are easy to game: a resume that repeats the right words gets a high score. Skill-Eval tries a different signal. It asks job-specific questions and gives more credit when an answer points to **evidence**: a real GitHub repo, or a company from the work history.

## How it works

```mermaid
flowchart TD
    JD[Job description] --> HR[HR Manager agent<br/>writes 5 screening questions]
    R[Resume<br/>public Google Docs link] --> TXT[Resume text]
    R --> EDEN[Eden AI resume parser<br/>name, email, GitHub, companies]
    HR --> Q{for each question}
    TXT --> C
    Q --> I[Interviewer agent asks] --> C[Candidate agent answers<br/>using only the resume]
    C --> J[Interview Evaluator agent<br/>LLM judge, JSON scores 0-10]
    C --> W{Does the answer cite evidence?}
    W -- GitHub link --> P[Project Evaluator agent<br/>rates that repo's README]
    W -- company from resume --> W1[weight = 1.0]
    W -- nothing --> W2[weight = 0.4]
    P --> WP["weight = (complexity + uniqueness) / 20"]
    J --> S[weighted score]
    WP --> S
    W1 --> S
    W2 --> S
    TXT --> G[GitHub links in resume]
    G --> PR[Project Evaluator: README<br/>Code Evaluator: one random code file]
    S --> D[Dashboard]
    PR --> D
```

Important: the applicant does **not** chat with the bot. The "Candidate" agent is an LLM that answers *for* the applicant, using only facts from the resume. So the interview checks what the resume can back up.

### The agents

All agents are [AutoGen](https://github.com/microsoft/autogen) `AssistantAgent`s that talk to a local OpenAI-compatible server (`backend/base/agents/`).

| Agent | Input | Output |
|---|---|---|
| HR Manager | job description | 5 questions that can be answered from a resume |
| Interviewer | one question | asks it (one turn) |
| Candidate | resume text | one answer, facts from the resume only |
| Interview Evaluator (judge) | the Q&A | `{"technical_skill", "relevance", "leadership", "collaberation": 0-10 or null, "reason"}` |
| Project Evaluator | a repo README | `{"complexity", "uniqueness": 0-10, "reason"}` |
| Code Evaluator | one random `.py/.js/.jsx/.cpp` file | `{"readability", "modularity", "efficiency": 0-10}` |

Temperature is 0 and the seed is fixed (42). AutoGen caches LLM replies on disk, so a repeated run is fast.

### The scoring rule, with real numbers

For each question, the judge's `technical_skill` and `relevance` are multiplied by an **evidence weight**:

| What the answer cites | Weight | Judge score | Final score |
|---|---|---|---|
| GitHub repo rated complexity 8, uniqueness 7 | (8 + 7) / 20 = 0.75 | technical 9 | 9 × 0.75 = **6.75** |
| A company from the resume | 1.0 | technical 9 | **9.0** |
| Nothing | (4 + 4) / 20 = 0.4 | technical 9 | **3.6** |

These rows come from one real run, saved in [`docs/sample_run.txt`](docs/sample_run.txt). The same judge score (9) becomes 3.6 or 9.0 depending only on the evidence.

The applicant's rating is the average over all questions of `(technical_skill + relevance) / 2`. Project scores are shown on the dashboard but are not part of this rating.

## Sample output

An excerpt from [`docs/sample_run.txt`](docs/sample_run.txt) (answers shortened):

```text
Interviewer: How do you approach problem-solving in software development?
Candidate: As a software engineering intern, I have worked on various projects ... 1. Understanding the problem ...
Evaluator: {'technical_skill': 9, 'relevance': 10, ...},
weightage: {'complexity': 4, 'uniqueness': 4, 'reason': "Candidate didn't refer anything"},
final score = {'technical_skill': 3.6, 'relevance': 4.0, ...}
```

TODO: add a screenshot of the dashboard (`docs/dashboard.png`).

## Results

No formal evaluation has been done yet. The judge has not been compared with human ratings.

TODO: results table — for N resumes, agreement between the LLM rating and a human recruiter's rating (for example Spearman correlation), and run time per applicant.

## Tech stack

- **LLM**: Mistral 7B (per the original team), served by LM Studio at `http://localhost:1234/v1`
- **Agents**: pyautogen 0.1.14
- **Backend**: Django 4.2, Django REST Framework, SimpleJWT, SQLite
- **Resume parsing**: Eden AI (Affinda provider)
- **Frontend**: React 18, Redux, axios

## How to run

You need Python 3.10, Node 18+, [LM Studio](https://lmstudio.ai/) and an [Eden AI](https://www.edenai.co/) API key.

1. **Start the LLM.** In LM Studio, load a chat model (the team used Mistral 7B Instruct) and start the local server on port 1234.

2. **Backend**
   ```bash
   cd backend
   python3.10 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env              # then fill in the values
   set -a && source .env && set +a   # load them into the shell
   python manage.py migrate
   python manage.py runserver        # http://127.0.0.1:8000/api/
   ```

3. **Frontend**
   ```bash
   cd frontend
   npm install
   npm start                         # http://localhost:3000
   ```
   To use another backend URL, set `REACT_APP_API_URL`.

4. Register, log in, create a job, then add an applicant with a **public Google Docs** resume link.

### Tests

The tests run offline. All LLM and network calls are mocked.

```bash
cd backend && python manage.py test
```

They cover the helper functions, the scoring rule above, and the access checks on jobs and applications.

### API

| Method | Path | What it does |
|---|---|---|
| POST | `/api/users/create` | register |
| POST | `/api/login/` | get a JWT |
| GET | `/api/jobs` | your jobs |
| POST | `/api/jobs/create` | create a job; the HR Manager agent writes the questions |
| GET | `/api/jobs/<id>` | applicants for one job |
| POST | `/api/applications/create/<job_id>` | add an applicant; runs the full pipeline |
| GET | `/api/applications/<id>` | scores and transcript |

## Limitations

- **The judge is not validated.** Scores are not checked against human ratings.
- **The interview is simulated.** The Candidate agent answers from the resume, so it measures how well the resume backs up the job's needs, not the person.
- **One LLM judges one LLM.** The same model writes the answers and grades them, which can inflate scores.
- **Simple evidence check.** "Mentions a company" is a word overlap with company names from the resume.
- **Code quality comes from one random file**, and the README is read only from the `main` branch.
- **Slow and blocking.** Adding an applicant runs every agent inside one HTTP request.
- **Input format.** The resume must be a public Google Docs link.
- Unauthenticated GitHub API calls are limited to 60 per hour. Set `GITHUB_TOKEN` to raise this.

## Team

Built by Pratyaksh Singh (agents, scoring, backend–frontend wiring), with Abhay Singh, Janhavi and Harsh Kant Bhatnagar.
