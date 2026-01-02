# APSLens

**Natural Language to SQL Query System with LangGraph**

APSLens is an intelligent data query system that converts natural language questions into SQL queries using LangGraph agents. It features schema vectorization, query validation, automatic visualization, and continuous learning from user feedback.

## Features

- **Natural Language SQL Generation**: Ask questions in plain English, get SQL results
- **Schema-Aware Queries**: Vector search finds relevant tables and columns automatically
- **Query Validation**: Multi-layer validation ensures safe and correct SQL
- **Auto Visualization**: Automatic chart type recommendation and generation
- **Streaming Progress**: Real-time progress updates during query processing
- **Feedback Learning**: Collects user ratings to improve future queries
- **Golden Examples**: Uses successful past queries as few-shot examples

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    Vue 3 Frontend                       │
│              (@aivue/chatbot + ECharts)                 │
└─────────────────────┬───────────────────────────────────┘
                      │ REST API / SSE
┌─────────────────────▼───────────────────────────────────┐
│                   FastAPI Backend                        │
├─────────────────────────────────────────────────────────┤
│  ┌─────────────────────────────────────────────────┐    │
│  │              LangGraph Agent                     │    │
│  │  Schema Search → Query Generate → Validate      │    │
│  │       ↓              ↓              ↓           │    │
│  │  Execute → Evaluate → Visualize → Response      │    │
│  └─────────────────────────────────────────────────┘    │
└───────────┬─────────────────────────┬───────────────────┘
            │                         │
    ┌───────▼───────┐         ┌───────▼───────┐
    │   ChromaDB    │         │  PostgreSQL   │
    │ (Schema Vec)  │         │  (Data)       │
    └───────────────┘         └───────────────┘
```

## Tech Stack

| Layer | Technology |
|-------|------------|
| Frontend | Vue 3 + TypeScript + Tailwind CSS |
| Chatbot UI | @aivue/chatbot |
| Charts | ECharts |
| Backend | FastAPI + Python 3.11+ |
| Agent Framework | LangGraph + LangChain |
| LLM | OpenAI GPT-4 |
| Database | PostgreSQL |
| Vector Store | ChromaDB |

## Quick Start

### Prerequisites

- Docker & Docker Compose
- OpenAI API Key

### 1. Clone and Configure

```bash
git clone https://github.com/goohwan4238/apslens.git
cd apslens

# Copy environment template
cp .env.example .env

# Edit .env and add your OpenAI API key
```

### 2. Start with Docker Compose

```bash
docker-compose up -d
```

### 3. Access the Application

- Frontend: http://localhost:5173
- Backend API: http://localhost:8000
- API Docs: http://localhost:8000/docs

## Development Setup

### Backend

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install dependencies
pip install -e ".[dev]"

# Run development server
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend

# Install dependencies
npm install

# Run development server
npm run dev
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/health` | GET | Health check |
| `/api/chat` | POST | Send chat message (supports streaming) |
| `/api/schema/sync` | POST | Sync database schema to vector store |
| `/api/schema/tables` | GET | List all tables |
| `/api/schema/search` | GET | Search schema by query |
| `/api/query/execute` | POST | Execute SQL query directly |

## Project Structure

```
apslens/
├── backend/
│   ├── app/
│   │   ├── agents/         # LangGraph agent components
│   │   │   ├── graph.py    # Agent graph definition
│   │   │   ├── nodes.py    # Agent nodes
│   │   │   ├── state.py    # Agent state
│   │   │   └── tools/      # Agent tools
│   │   ├── api/            # FastAPI routers
│   │   ├── models/         # Pydantic models
│   │   ├── services/       # Business logic
│   │   ├── config.py       # Configuration
│   │   └── main.py         # Application entry
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/
│   ├── src/
│   │   ├── components/     # Vue components
│   │   ├── views/          # Page views
│   │   ├── stores/         # Pinia stores
│   │   └── router/         # Vue Router
│   ├── Dockerfile
│   └── package.json
├── docs/
│   └── PRD.md             # Product Requirements Document
├── docker-compose.yml
└── README.md
```

## LangGraph Agent Flow

1. **Schema Search**: Vector search for relevant tables/columns
2. **Query Generate**: LLM generates SQL with schema context + few-shot examples
3. **Query Validate**: Safety check (no DML) + syntax validation
4. **Query Execute**: Run SQL against PostgreSQL
5. **Result Evaluate**: LLM self-evaluation of query quality
6. **Visualize**: Auto-recommend and generate chart config
7. **Response Generate**: Natural language summary

On failure at any step, the agent can retry with improved context.

## Security

- Only SELECT queries allowed
- DML statements (INSERT, UPDATE, DELETE, DROP) blocked
- Query timeout limits
- Row count limits
- No SQL injection via parameterized queries

## License

MIT License

## Contributing

Contributions are welcome! Please read our contributing guidelines before submitting PRs.
