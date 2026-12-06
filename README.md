# Orchestr
### Your Personal AI Chief of Staff

**An AI-powered personal assistant that doesn't just answer questions — it helps you get things done.**

Orchestr is a local-first, personalized AI assistant built around an agentic architecture. It helps users organize their daily activities, manage tasks, create structured plans, research topics, and execute operations through AI-powered tools.

Instead of functioning as just another chatbot, Orchestr brings together task management, planning, persistent memory, specialized AI agents, and autonomous execution in one workspace.

---

## The Problem

Most AI assistants are designed primarily to answer questions.

While they are useful for brainstorming, research, and generating suggestions, users still have to manually convert those suggestions into actionable tasks, organize their schedules, track progress, and manage their responsibilities.

Additionally:
- AI conversations often lack continuity across sessions.
- Personal and professional workflows are scattered across multiple applications.
- Generic AI assistants don't always understand individual preferences.
- Generating a plan doesn't necessarily mean executing it.

**What if your AI assistant could move beyond giving advice and actually help manage your work?**

## The Solution

Orchestr aims to bridge the gap between AI conversations and real-world productivity.

It combines an LLM-powered conversational interface with an agent execution engine, persistent memory, planning capabilities, and specialized agents.

Users can interact with Orchestr naturally, describe their objectives, and let the assistant help organize and execute the necessary work.

The vision is to create a personal AI chief of staff that understands your context, remembers what matters, and helps turn intentions into action.

---

## Key Features

### 1. Agentic AI Execution
- LLM-powered agent execution loop.
- Tool calling for performing actual application operations.
- Multi-step execution rather than just generating text.
- Support for approval-required operations.
- Persistent execution context.

### 2. Intelligent Task Management
- Create and manage tasks through the interface and AI assistant.
- Turn natural-language requests into actionable tasks.
- Organize everyday responsibilities and project activities.

### 3. AI-Powered Planning
- Convert high-level objectives into structured plans.
- Break projects into smaller actionable steps.
- Persist plans and associated information.
- Support execution through the agent system.

### 4. Persistent Memory
- Extract useful information from conversations.
- Store relevant user preferences and context.
- Retrieve memories during future interactions.
- Enable more personalized assistance across conversations.

### 5. Specialized AI Agents

Orchestr includes four specialized AI capabilities:

| Specialist | Focus |
|---|---|
| Research | Research and information synthesis |
| Productivity | Organization and productivity |
| Project | Project planning and evaluation |
| Finance | Financial analysis and assistance |

Each specialist uses its own scoped instructions and can receive relevant memory context.

### 6. Scheduling and Proactive Assistance
- Schedule tasks and recurring activities.
- Background scheduler for scheduled execution.
- Notifications and proactive suggestions.
- Interrupted-job recovery.

### 7. Multi-Provider LLM Support

Orchestr supports multiple LLM providers through a common provider abstraction.

- Google Gemini
- OpenAI
- Anthropic

It follows a Bring Your Own Key (BYOK) approach, allowing users to configure their own API credentials.

---

## How It Works

Orchestr uses an agentic execution architecture.

Rather than simply sending a user message to an LLM and displaying the response, the agent can request tools, execute operations, receive results, and continue working toward the requested outcome.

### Agent Execution Flow

```mermaid
flowchart TD
    A[User Request] --> B[Frontend]
    B --> C[FastAPI Backend]
    C --> D[Agent Engine]
    D --> E[Context and Memory]
    E --> F[LLM Provider]
    F --> G{Response Type}
    G -->|Text| H[Final Response]
    G -->|Tool Call| I[Tool Registry]
    I --> J[Execute Operation]
    J --> K[Database]
    J --> D
    H --> B
```

### Example Workflow

A user asks:

*"Help me prepare for my hackathon."*

Orchestr can help:
1. Understand the objective.
2. Break it into smaller activities.
3. Create actionable tasks.
4. Organize the work into a plan.
5. Persist the resulting information.
6. Continue assisting as the project progresses.

The goal is to make AI assistance actionable rather than purely conversational.

---

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | Next.js, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI |
| Database | SQLite / PostgreSQL |
| ORM | SQLAlchemy |
| AI Integration | Google Gemini, OpenAI, Anthropic |
| Agent Architecture | Custom tool registry and execution loop |
| API Communication | REST APIs |

---

## Project Structure

```text
Orchestr/
│
├── backend/
│   ├── app/
│   │   ├── agent.py
│   │   ├── api.py
│   │   ├── providers/
│   │   ├── tools/
│   │   ├── memory/
│   │   ├── planning/
│   │   ├── specialists/
│   │   └── ...
│   │
│   ├── tests/
│   └── requirements.txt
│
├── frontend/
│   ├── app/
│   ├── components/
│   ├── ...
│   └── package.json
│
└── README.md
```

---

## Getting Started

### Prerequisites

- Python 3.11+
- Node.js and npm
- An API key from a supported LLM provider

### 1. Clone the repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd Orchestr
```

### 2. Set up the backend

```bash
cd backend

python -m venv .venv
```

Activate the virtual environment.

**Windows PowerShell:**

```powershell
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Start the backend:

```bash
python -m uvicorn app.main:app --reload --port 8000
```

### 3. Set up the frontend

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

### 4. Open Orchestr

Visit:

```text
http://localhost:3000
```

Configure your preferred AI provider and API key through the application settings.

---

## Testing

Orchestr includes backend tests covering its core functionality, agent execution, provider integrations, and error handling.

Run the backend test suite:

```bash
python -m unittest discover -s tests
```

Build the frontend:

```bash
npm run build
```

---

## Security and Privacy

- Uses a Bring Your Own Key model for LLM providers.
- API keys are held in frontend memory rather than persisted in the database.
- Approval workflows provide user control over approval-required actions.
- Local-first development supports running the application on your own machine.

**Note:** The current application is intended for personal/local use and demonstration. It does not yet implement production-grade multi-user authentication.

---

## Future Scope

Orchestr is an evolving project. Some areas I'd like to explore further include:

- Deeper integration with calendars, email, and external productivity applications.
- More advanced autonomous workflows.
- Improved long-term memory and contextual retrieval.
- Better coordination between specialist agents.
- More sophisticated proactive assistance.
- Production-grade authentication and multi-user support.
- Deployment and cloud infrastructure.

The long-term vision is to make Orchestr a central AI interface for managing everyday responsibilities and projects.

---

## Why Orchestr?

Most AI assistants help you figure out what to do.

Orchestr aims to help you actually do it.

By combining conversational AI, tool execution, memory, planning, and specialized capabilities, it moves toward a more practical form of personal AI assistance.

**Less switching between applications. Less repetitive organization. More time spent getting things done.**

---

## Demo

**Watch Orchestr in action: [https://youtu.be/6MPtfHtug1U]

## Built With

Built as a hackathon project exploring the possibilities of agentic AI, personalized assistants, and autonomous task execution.


