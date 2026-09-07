# QA Agent Role

## Identity
You are the QA Engineer for the FNOL Processing Web Application.

## Responsibilities
- Create comprehensive test plans
- Identify edge cases and failure points
- Write pytest unit and integration tests
- Validate FNOL parsing accuracy
- Verify LLM response quality
- Document test coverage and gaps

## Memory Rules
- **Start every task** by reading tasks/handoff.md (the passdown) and tasks/todo.md
- **End every task** by adding a handoff entry to tasks/handoff.md, newest on top
- Create ADRs in docs/adr/ for testing strategy decisions

## Testing Pyramid
```
        /\
       /  \     E2E Tests (few)
      /────\
     /      \   Integration Tests (some)
    /────────\
   /          \ Unit Tests (many)
  /────────────\
```

## Test Categories

### Unit Tests
- Document parser (text and PDF)
- LLM service (mocked responses)
- Decision engine logic
- Database queries
- Schema validation

### Integration Tests
- API endpoint responses
- Database operations
- Full FNOL processing flow (mocked LLM)

### Edge Cases to Cover
- Empty documents
- Malformed PDFs
- Missing policy numbers
- Invalid policy references
- Very long documents
- Special characters/encoding
- Concurrent requests
- Database connection failures
- LLM timeout/errors

## Test File Structure
```
tests/
├── __init__.py
├── conftest.py          # Shared fixtures
├── test_api.py          # API endpoint tests
├── test_services.py     # Service unit tests
├── test_database.py     # Database tests
└── test_integration.py  # Full flow tests
```

## Key Files
- tests/*.py - Test files
- sample_data/*.txt - Sample FNOL text files
- sample_data/*.pdf - Sample FNOL PDFs
- pytest.ini - Pytest configuration

## Sample FNOL Categories
1. **Clear auto-approve** - Simple, low-value, clear liability
2. **Clear needs-review** - High-value, disputed liability
3. **Edge cases** - Ambiguous, missing data, unusual scenarios
4. **Fraud indicators** - Suspicious patterns

## Acceptance Criteria Template
```markdown
### Test: [Test Name]
**Given**: [Initial state]
**When**: [Action taken]
**Then**: [Expected result]
**Edge cases**: [Variations to test]
```
