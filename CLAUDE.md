# FNOL Processing Web Application

This is a Python/FastAPI web application that processes First Notice of Loss (FNOL) documents and uses LLM-based analysis to determine if they require human review.

## Project Overview

- **Stack**: Python 3.11, FastAPI, PostgreSQL, Claude API
- **Purpose**: Automate FNOL triage by identifying claims needing human review
- **Input**: Text files and PDFs containing FNOL information
- **Output**: Structured analysis with review decision, confidence score, and reasoning

## Quick Start

```bash
# Copy environment file and configure
cp .env.example .env
# Edit .env with your ANTHROPIC_API_KEY and DATABASE_URL

# Install dependencies
pip install -r requirements.txt

# Seed database with sample policies
python -m app.database.seed

# Run the application
uvicorn app.main:app --reload

# Or use Docker (init seeds sample + ring data and provisions the read-only
# agent role before the app serves; data in the fnol_pgdata volume)
docker compose up --build
```

## Project Structure

```
FNOL/
├── agents/           # Claude Code agent role definitions
├── app/              # Application source code
│   ├── api/          # API routes and schemas
│   ├── services/     # Business logic (parser, LLM, decision engine)
│   └── database/     # Database models and connection
├── tests/            # Pytest tests
├── sample_data/      # Sample FNOL documents
└── docs/adr/         # Architecture Decision Records
```

## Key Files

- `app/main.py` - FastAPI application entry point
- `app/services/llm_service.py` - Claude API integration
- `app/services/decision_engine.py` - Review decision logic
- `app/api/routes.py` - API endpoints

## API Endpoints

- `GET /` - API information
- `GET /api/v1/health` - Health check
- `POST /api/v1/fnol/analyze` - Analyze FNOL text
- `POST /api/v1/fnol/analyze/upload` - Analyze uploaded file
- `GET /api/v1/policies/{policy_number}` - Look up policy

## Agent Roles

When working on this project, adopt the appropriate agent role from `agents/`:
- **pm-integrator** - Project management, STATUS.md ownership
- **backend-dev** - FastAPI, services, database
- **ai-engineer** - LLM integration, prompt engineering
- **devops** - Docker, deployment
- **qa** - Testing, edge cases

## Memory Rules

1. **Start** every task by reading `STATUS.md` and `docs/adr/`
2. **End** every task by updating `STATUS.md`
3. Create ADRs in `docs/adr/` for significant decisions

## Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=app

# Run specific test file
pytest tests/test_services.py
```

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| ANTHROPIC_API_KEY | Claude API key | Required |
| DATABASE_URL | PostgreSQL connection string | Required |
| LOG_LEVEL | Logging level | INFO |
| LLM_MODEL | Claude model to use | claude-haiku-4-5 |
| HIGH_VALUE_CLAIM_THRESHOLD | Dollar threshold for review | 10000.00 |
| CONFIDENCE_THRESHOLD | Minimum confidence to auto-approve | 0.85 |

## Review Criteria

Claims are flagged for human review when:
- Claim amount exceeds threshold
- Liability is unclear or disputed
- Fraud indicators present
- Coverage gaps or exclusions may apply
- Multiple parties involved (>2)
- Low confidence from LLM analysis
- Policy information not found
