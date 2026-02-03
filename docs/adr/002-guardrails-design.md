# ADR-002: Guardrails Design for Automated Decision Rules

## Status
Accepted

## Date
2026-02-01

## Context
The FNOL processing system uses an LLM (Claude) to analyze claims and recommend actions. While the LLM provides intelligent analysis, we need additional safeguards to:

1. Ensure consistent application of business rules
2. Allow business users to configure rules without code changes
3. Override LLM decisions when specific conditions are met
4. Provide audit trail for why decisions were made

## Decision
Implement a configurable guardrails system that sits between the LLM analysis and final decision output.

### Architecture

```
FNOL Input → LLM Analysis → Guardrails Service → Final Decision
                                    ↑
                          guardrails.yaml
```

### Key Components

1. **GuardrailsConfig**: Loads and manages configuration from `config/guardrails.yaml`
2. **GuardrailService**: Applies rules and modifies LLM output based on configuration
3. **YAML Configuration**: Business-editable file for keywords, thresholds, and rules

### Rules Priority
1. **Escalate** (highest priority) - Triggered by:
   - Confidence below threshold (default: 0.7)
   - Detection of escalation keywords (fraud, legal, injury, liability dispute)

2. **Request Info** - Triggered by:
   - Missing required fields (incident_date, incident_type, location, policy_number)

3. **Auto-Acknowledge** - Triggered when:
   - High confidence (above 0.85)
   - No review flags
   - All required fields present

4. **Route to Adjuster** - Default action for all other cases

### Severity Classification
- **Critical**: Injury, legal involvement, fatalities, claims >$100K, >4 parties
- **High**: Fraud indicators, liability disputes, claims $50K-$100K, >3 parties
- **Medium**: Coverage concerns, claims $10K-$50K, confidence <0.85
- **Low**: Everything else (default)

## Rationale

1. **YAML Configuration**: Allows business users to modify rules without developer involvement
2. **Layered Approach**: LLM provides intelligence, guardrails provide consistency
3. **Priority System**: Clear escalation path prevents conflicting decisions
4. **Keyword Categories**: Flexible categorization allows fine-tuned control
5. **Toggle Support**: Categories can be enabled/disabled independently

## Consequences

### Positive
- Business users can tune system behavior without code changes
- Consistent application of critical business rules
- Clear audit trail showing why guardrails triggered
- Reduced risk of missing critical claims (fraud, legal, injury)
- Easy to add new keyword categories

### Negative
- Additional processing step adds latency (negligible)
- Configuration drift possible if not managed
- Keyword matching may have false positives
- YAML file requires protection (not user-facing by default)

### Mitigations
- Dashboard provides UI for configuration management
- Configuration changes are logged
- Word boundary matching reduces false positives
- Future: Version control for configuration changes

## Alternatives Considered

### 1. Hardcoded Rules in Code
- Pros: Simpler, no config file management
- Cons: Requires code deployment for rule changes
- Rejected: Too inflexible for business needs

### 2. Database-Stored Configuration
- Pros: Easier management, supports versioning
- Cons: More complex to implement, requires migrations
- Status: Future enhancement if needed

### 3. No Guardrails (Trust LLM Only)
- Pros: Simpler architecture
- Cons: No override capability, inconsistent rule application
- Rejected: Too risky for production use

## Configuration Schema

```yaml
thresholds:
  escalation_confidence: 0.7
  high_value_amount: 10000.00
  auto_approve_confidence: 0.85

required_fields:
  - incident_date
  - incident_type
  - location
  - policy_number

keyword_categories:
  fraud:
    enabled: true
    keywords: [fraud, suspicious, staged, ...]
  legal:
    enabled: true
    keywords: [lawsuit, attorney, litigation, ...]
  # ... more categories
```

## Related Documents
- ADR-001: LLM-Based FNOL Analysis
- ADR-003: Dashboard Design
