# FNOL Processing Web Application

A Python/FastAPI web application that automates First Notice of Loss (FNOL) triage using LLM-based analysis with Claude API. The system analyzes insurance claims and determines which ones require human review based on configurable criteria.

## Features

- **LLM-Based Claim Analysis** - Uses Claude API for intelligent analysis of FNOL documents with natural language understanding
- **Automatic Review Flagging** - Configurable criteria to flag high-risk claims for human review
- **Token Usage & Cost Tracking** - Tracks API token consumption and costs for each analysis
- **PostgreSQL Persistence** - Stores analysis results, policies, and FNOL records
- **REST API with File Upload** - Supports both text input and file uploads (TXT, PDF)
- **Policy Lookup** - Cross-references claims with stored policy information
- **Structured Data Extraction** - Automatically extracts incident date, location, estimated amount, and parties involved
- **Confidence Scoring** - Provides confidence scores and detailed reasoning for each decision

## Quick Start

### Prerequisites

- Python 3.11+
- Docker and Docker Compose
- Anthropic API key

### Environment Setup

1. Clone the repository and navigate to the project directory:

```bash
cd FNOL
```

2. Create and configure your environment file:

```bash
cp .env.example .env
```

3. Edit `.env` with your configuration:

```env
ANTHROPIC_API_KEY=your-api-key-here
DATABASE_URL=postgresql://postgres:postgres@localhost:5433/fnol
LOG_LEVEL=INFO
LLM_MODEL=claude-haiku-4-5
HIGH_VALUE_CLAIM_THRESHOLD=10000.00
CONFIDENCE_THRESHOLD=0.85
```

### Running with Docker (Recommended)

Bring up the whole stack — Postgres, a one-shot `init` (schema + sample policies +
the seeded fraud ring + provisioning the read-only agent role), then the app:

```bash
docker compose up --build
```

`init` runs to completion before the app serves, so the Track 2 investigation-agent
endpoints are ready (not `503`) on first boot. API on `:8000`, dashboard at
`/dashboard`, pgAdmin on `:8080`. Data lives in the `fnol_pgdata` volume.

To cold-start from an empty database:

```bash
docker compose down -v && docker compose up --build
```

Or start only the database and pgAdmin for host-based development:

```bash
docker compose up -d db pgadmin
```

### Running Locally

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Start PostgreSQL via Docker:

```bash
docker compose up -d db
```

3. Seed the database, seed the fraud ring, and provision the read-only agent role:

```bash
python -m app.database.seed
python -m app.database.seed_ring       # Track 2 fraud-ring fixtures
python -m app.agent.provision          # read-only agent DB role (else agent endpoints 503)
```

4. Run the application:

```bash
uvicorn app.main:app --reload
```

### Accessing the Application

- **API Documentation**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/api/v1/health
- **pgAdmin**: http://localhost:8080 (admin@admin.com / admin)

## API Documentation

### Health Check

Check the status of the application and its dependencies.

```bash
GET /api/v1/health
```

**Response:**

```json
{
  "status": "healthy",
  "database": "healthy",
  "llm_service": "healthy",
  "version": "0.1.0"
}
```

### Analyze FNOL Text

Submit FNOL content as text for analysis.

```bash
POST /api/v1/fnol/analyze
Content-Type: application/json
```

**Request:**

```json
{
  "content": "FIRST NOTICE OF LOSS\n\nDate of Report: January 25, 2026\nPolicy Number: AUTO-001234\n...",
  "policy_number": "AUTO-001234"
}
```

**Response:**

```json
{
  "success": true,
  "analysis": {
    "needs_review": false,
    "confidence": 0.95,
    "reasoning": "Standard collision claim with clear liability. The other driver admitted fault and police report confirms. Estimated damage ($7,500) is below the high-value threshold.",
    "risk_factors": [],
    "extracted_data": {
      "incident_date": "2026-01-24",
      "incident_type": "collision",
      "estimated_amount": 7500.0,
      "parties_involved": 2,
      "location": "Intersection of Oak Street and Maple Avenue, Springfield",
      "description": "Vehicle collision at intersection, other driver ran red light"
    },
    "usage": {
      "input_tokens": 892,
      "output_tokens": 456,
      "total_tokens": 1348,
      "input_cost_usd": 0.0009,
      "output_cost_usd": 0.0023,
      "total_cost_usd": 0.0032,
      "model": "claude-haiku-4-5"
    }
  },
  "policy_found": true,
  "processing_time_ms": 2345.67
}
```

### Upload FNOL File

Upload a text or PDF file for analysis.

```bash
POST /api/v1/fnol/analyze/upload
Content-Type: multipart/form-data
```

**cURL Example:**

```bash
curl -X POST "http://localhost:8000/api/v1/fnol/analyze/upload" \
  -F "file=@sample_data/sample_fnol.txt" \
  -F "policy_number=AUTO-001234"
```

**Supported File Types:**
- `text/plain` (.txt)
- `application/pdf` (.pdf)

### Policy Lookup

Retrieve policy information by policy number.

```bash
GET /api/v1/policies/{policy_number}
```

**Example:**

```bash
curl http://localhost:8000/api/v1/policies/AUTO-001234
```

**Response:**

```json
{
  "policy_number": "AUTO-001234",
  "holder_name": "John Smith",
  "coverage_type": "auto",
  "coverage_limits": {
    "bodily_injury": 100000,
    "property_damage": 50000,
    "collision": 50000,
    "comprehensive": 50000
  },
  "deductible": 500.0,
  "effective_date": "2025-01-01",
  "expiration_date": "2026-01-01",
  "exclusions": ["racing", "commercial_use"],
  "is_active": true
}
```

## Configuration

| Variable | Description | Default |
|----------|-------------|---------|
| `ANTHROPIC_API_KEY` | Claude API key | **Required** |
| `DATABASE_URL` | PostgreSQL connection string | **Required** |
| `LOG_LEVEL` | Logging level (DEBUG, INFO, WARNING, ERROR) | `INFO` |
| `LLM_MODEL` | Claude model to use | `claude-haiku-4-5` |
| `LLM_MAX_TOKENS` | Maximum tokens for LLM response | `4096` |
| `HIGH_VALUE_CLAIM_THRESHOLD` | Dollar threshold for automatic review flag | `10000.00` |
| `CONFIDENCE_THRESHOLD` | Minimum confidence to auto-approve | `0.85` |

## Review Criteria

Claims are automatically flagged for human review when any of the following conditions are met:

- **High-Value Claim** - Estimated claim amount exceeds the configured threshold (default $10,000)
- **Unclear Liability** - Fault is disputed or cannot be determined
- **Fraud Indicators** - Suspicious patterns or inconsistencies detected
- **Coverage Gaps** - Potential exclusions or coverage limitations may apply
- **Multiple Parties** - More than 2 parties involved in the incident
- **Low Confidence** - LLM analysis confidence score below threshold
- **Policy Not Found** - No matching policy in the database
- **Missing Information** - Critical claim details are incomplete

## Project Structure

```
FNOL/
├── agents/                     # Claude Code agent role definitions
│   ├── pm-integrator.md        # Project management role
│   ├── backend-dev.md          # Backend developer role
│   ├── ai-engineer.md          # AI engineer role
│   ├── devops.md               # DevOps role
│   └── qa.md                   # QA role
├── app/                        # Application source code
│   ├── api/                    # API layer
│   │   ├── routes.py           # API endpoints
│   │   └── schemas.py          # Pydantic models
│   ├── services/               # Business logic
│   │   ├── document_parser.py  # PDF/text parsing
│   │   ├── llm_service.py      # Claude API integration
│   │   └── decision_engine.py  # Review decision logic
│   ├── database/               # Database layer
│   │   ├── connection.py       # DB connection
│   │   ├── models.py           # SQLAlchemy models
│   │   ├── seed.py             # Sample data seeder
│   │   └── seed_ring.py        # Track 2 fraud-ring fixtures
│   ├── agent/                  # Track 2 governed investigation agent
│   │   ├── permissions.py      # Tool allowlist and denial logging
│   │   ├── runner.py           # Bounded loop and kill switch
│   │   ├── provision.py        # Read-only agent DB role
│   │   └── tools/              # The agent's registered tools
│   ├── templates/              # Jinja2 dashboard templates
│   ├── config.py               # Settings management
│   └── main.py                 # FastAPI application entry
├── tests/                      # Pytest tests
│   ├── conftest.py             # Test fixtures
│   ├── test_api.py             # API endpoint tests
│   ├── test_services.py        # Service unit tests
│   └── test_agent_permissions.py  # Blast-radius canaries
├── sample_data/                # Sample FNOL documents
│   ├── sample_fnol.txt         # Standard claim example
│   └── high_value_fnol.txt     # High-value claim example
├── docs/                       # Documentation, read on demand
│   ├── adr/                    # Architecture Decision Records
│   ├── governance/             # AI-governance exhibit and evidence
│   ├── project-history.md      # Milestone record and past bug root causes
│   └── user-guide.md           # Dashboard user guide and glossary
├── tasks/                      # handoff.md, todo.md, lessons.md
├── docker-compose.yml          # Service orchestration
├── Dockerfile                  # Container definition
├── Makefile                    # Front door: make help
├── requirements.txt            # Python dependencies
├── AGENTS.md                   # Canonical instructions for coding agents
└── CLAUDE.md                   # Claude Code adapter for AGENTS.md
```

## Testing

`make check` is the gate — it byte-compiles the source and runs the full suite. The
tests make no live API calls, but they do need Postgres up (`make db`).

Run all tests:

```bash
make test        # or: pytest
```

Run tests with coverage report:

```bash
pytest --cov=app
```

Run a specific test file:

```bash
pytest tests/test_api.py
```

Run tests with verbose output:

```bash
pytest -v
```

## Architecture

This project uses an LLM-based approach for FNOL analysis rather than traditional rule-based systems or custom ML models. Key architectural decisions:

- **No Training Data Required** - Claude can analyze FNOLs using prompt instructions without historical labeled data
- **Flexible Criteria** - Review rules can be updated by changing the prompt without code changes
- **Explainable Decisions** - Every analysis includes reasoning and confidence scores
- **Hybrid Approach** - Business rules layer can override LLM decisions for specific cases

For more details, see [ADR-001: LLM-Based FNOL Analysis](docs/adr/001-llm-based-analysis.md).

## License

MIT License

Copyright (c) 2026

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
