<p><img src="logo.png" alt="Datacolor" width="220"></p>

# Employee Onboarding Agent

An AI assistant that gets a new hire ready for day one. It checks what is really set up, sends missing access back to IT,
answers questions from approved guides and course videos, and shows its sources.

**The AI suggests and explains. Fixed rules in code decide.**

> Proof of concept. All people, records, guides and courses are fictional. There is no login, so run it only on your own
> machine. See [Limits](#limits).

![The new hire's welcome page](docs/screenshots/welcome.png)

## Contents

- [The problem it solves](#the-problem-it-solves)
- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [The rules](#the-rules)
- [Get started](#get-started)
- [Settings](#settings)
- [Try the story](#try-the-story)
- [Tests and checks](#tests-and-checks)
- [Project layout](#project-layout)
- [Limits](#limits)

## The problem it solves

Jordan joins Finance on Monday. It is Friday, and IT has closed the setup ticket. But one of the four tools Jordan needs
was never assigned. No single system shows a problem: HR has the role, the service desk says "Done", and the identity
system simply lists three tools. The gap appears only when someone compares them.

The agent makes that comparison, reopens the original ticket with the evidence, and tells Jordan what happens next.

## What it does

### Finds missing access and tells IT

The agent checks HR, the role's access profile, the identity system and the ticket. If a required tool is confirmed
missing, it writes a message to IT and reopens the same ticket, rather than creating a duplicate.

![The agent finds a missing tool and reopens the ticket](docs/screenshots/fix-missing-access.png)

### Shows its work

Every tool call appears as it happens. Open one to see what was sent and what came back.

![An opened tool call with its request details](docs/screenshots/tool-call.png)

### Answers from guides and course videos, with sources

Answers cite the exact guide section, or the exact moment in a video. The server checks that every cited source was
really retrieved, and flags any that was not. If nothing covers the question, the agent says so and names the right team.

![An answer that links to a moment in a video](docs/screenshots/video-answer.png)

Opening a video link starts it at that moment, with captions and a clickable transcript.

![A course video with its transcript](docs/screenshots/course-video.png)

### Gives each person their own view

| View | Can do |
|---|---|
| **New hire** | Report missing access, plan the first day, watch courses, ask questions. Sees only their own records |
| **IT and People team** | Check whether someone is ready, see open items and owners, read the activity log |
| **Manager** | Request access for the new hire, and see what has to wait |

![The IT and People team checks readiness](docs/screenshots/team-readiness.png)

### Blocks risky access

No one may both prepare and approve a journal. A manager who asks for both is refused, with the reason and the owner.

![A manager's request is blocked](docs/screenshots/manager-blocked.png)

### Keeps a record

Checks, decisions and changes are logged with the rule and reference behind them.

![The activity log](docs/screenshots/activity-log.png)

## How it works

```mermaid
flowchart LR
    UI["React app"] <-->|"question / streamed answer"| Agent
    subgraph API["FastAPI app"]
        Agent["Onboarding agent"] --> Tools["9 tools, limited by view"]
        Tools --> Service["Onboarding service"]
        Service <--> Rules["Rules engine"]
        Tools --> Search["Guide and video search"]
        Service --> Log[("Activity log")]
    end
    Agent <-->|"prompt / tool choice"| Gemini["Gemini on Vertex AI"]
    Service --> HR["HR (mock)"]
    Service --> Identity["Identity (mock)"]
    Service --> Learning["Learning (mock)"]
    Service -->|"allowed changes only"| Tickets["Jira, or mock tickets"]
    Search --> Index[("Vectors in SQLite")]
```

1. A question goes to the agent with the person's view and employee ID. The server applies these limits, not the model.
2. Gemini picks tools. The app runs them and returns the results, until Gemini can answer.
3. Before any change, the service reads fresh facts and the rules engine allows, holds or blocks it.
4. The answer and tool calls stream to the screen as server-sent events.

**Search.** Each guide section and each video slide is one searchable part: 56 guide sections and 32 video parts. Search
combines meaning (embeddings) with keywords, and first filters by role and work state, so an engineer never gets finance
guidance. Video parts are added on top of the guide results, so they never push out an approved guide.

| Part | Built with |
|---|---|
| Model | `gemini-3.8-flash` |
| Embeddings | `gemini-embedding-2`, 768 dimensions |
| Backend | Python 3.12, FastAPI, SQLite |
| UI | React 19, TypeScript, Vite, Tailwind CSS 4, Radix UI |
| Tickets | Jira Service Management, or built-in mock tickets |

## The rules

These live in [`backend/app/domain/rules.py`](backend/app/domain/rules.py). A prompt cannot change them.

- The job code decides which tools are needed. An unknown code goes to People Operations; the agent never guesses a role.
- A closed ticket is not proof of access. The identity system is checked.
- Confirmed missing access reopens the existing ticket.
- If a system does not respond, access is "unverified" and nothing is changed.
- Assigned access is not proven until the person signs in on or after the start date.
- A course counts only with its own completion ID. Watching a video does not complete it.
- Some permissions can never be combined, whoever asks.
- The agent never grants access. At most it sends a request to the owner.

## Get started

You need:

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- Node.js 22 or later
- The [gcloud CLI](https://cloud.google.com/sdk/docs/install), and a Google Cloud project with billing and the Vertex AI
  API turned on. Model calls cost a small amount

**1. Get the code**

```bash
git clone https://github.com/Datacolor-Inc/employee-onboarding-agent.git
cd employee-onboarding-agent
cp .env.example .env
```

**2. Sign in to Google Cloud**

The app uses its own named gcloud configuration, so it does not pick up another project by accident.

```bash
gcloud config configurations create onboarding-agent
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
```

Creating a configuration also makes it the active one. To go back, run `gcloud config configurations activate default`.

**3. Fill in `.env`**

Set `GCP_PROJECT` and `GCP_ALLOWED_PROJECTS` to your project ID. To start without Jira, set `TICKETS_BACKEND=mock`.

**4. Build and run**

```bash
cd frontend && npm install && npm run build
cd ../backend && uv sync
uv run python -m scripts.build_index
uv run uvicorn app.main:app --port 8000
```

Open http://127.0.0.1:8000.

## Settings

| Setting | What it is |
|---|---|
| `GCP_PROJECT` | The Google Cloud project that runs Gemini |
| `GCP_ALLOWED_PROJECTS` | Projects the app may use, separated by commas. Any other is refused |
| `GCLOUD_CONFIGURATION` | The gcloud configuration to sign in with |
| `TICKETS_BACKEND` | `jira` or `mock` |
| `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN` | Your Jira site and an [API token](https://id.atlassian.com/manage-profile/security/api-tokens) |
| `JIRA_PROJECT_KEY` | The Jira project for IT requests, such as `IT` |

Never commit `.env`. With Jira on, the app creates, reopens and closes real tickets in that project, so use a test site.

## Try the story

Open the app in one tab and the presenter controls at http://127.0.0.1:8000/#presenter in another. The app follows the
controls by itself.

1. **New hire:** click **Fix missing access**. The agent finds that Ledger reports is missing and reopens the ticket.
2. **Presenter:** run **IT assigns Ledger reports**, then ask again. Access is assigned, but not yet proven.
3. **Presenter:** run **Start day one**. As the new hire, click **Know what you can do**.
4. **Manager:** click **Request access**. The rules block journal approval.
5. **Presenter:** run the course and ledger steps. Jordan can now prepare journals, but never approve them.
6. **Activity log:** see each check, decision and change.
7. **When a system is down:** reset, take Identity offline and ask again. The ticket stays closed.

Questions to try:

- "How do I spot a suspicious message?"
- "My manager wants me to approve my own journal because of a deadline. Can I?"
- "What is my relocation allowance?" No guide covers this, so the agent says so.
- As Alex: "Can an urgent fix skip review?"

## Tests and checks

```bash
cd backend
uv run pytest                              # rules, tools, Jira, search and API; no network needed
uv run python -m scripts.check_search      # search quality, with real embeddings
uv run python -m scripts.check_agent       # 30 live Gemini scenarios, with mock tickets

cd ../frontend
npx vitest run
```

The live scenarios include outages, attempts to talk the agent past the rules, questions about other people, and requests
for quiz answers.

**Changing content**

- After editing `knowledge/docs`, run `uv run python -m scripts.build_index`.
- After editing `frontend/src/courses.json`, run `uv run python -m scripts.build_course_videos` (needs ffmpeg and a
  Chromium browser; tested on macOS), then build the UI and the index again.

## Project layout

| Folder | What it holds |
|---|---|
| `backend/app/domain` | Access profiles and rules |
| `backend/app/agent` | Gemini, tools, instructions, citation check and the streaming loop |
| `backend/app/connectors` | HR, identity, learning and ticket connections, including Jira |
| `backend/app/mocks` | Mock systems, one SQLite file each |
| `backend/app/knowledge` | Splitting, embedding and searching the guides and videos |
| `backend/app/service.py` | Reads fresh facts and applies the rules before any change |
| `backend/scripts` | Index, video and quality-check scripts |
| `frontend/src` | Screens |
| `frontend/public/courses` | Course videos, captions and posters |
| `knowledge/docs` | The nine sample guides |

## Limits

- **No login.** Anyone who can reach the app can choose any view. Add sign-in and server-side roles before hosting it.
- **Mock systems.** HR, identity and learning are simulated. Only Jira is a real connection.
- **Part of onboarding.** It covers access, training and questions. It does not cover equipment, payroll, Form I-9,
  policy sign-offs or check-ins.
- **Sample content.** The guides and courses are not legal, HR, security or compliance advice.
- **Wording varies.** The model phrases answers differently each time. The rules do not vary.
