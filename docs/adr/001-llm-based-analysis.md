# ADR-001: LLM-Based FNOL Analysis

## Status
Accepted

## Date
2026-01-30

## Context
We need to build a system that can analyze First Notice of Loss (FNOL) documents and determine which ones require human review. Traditional approaches would require:
1. Labeled training data (thousands of FNOLs with human decisions)
2. Custom ML model training and maintenance
3. Feature engineering for each review criterion

We don't have access to historical FNOL data with labels.

## Decision
Use an LLM (Claude API) for FNOL analysis with prompt-based criteria definition.

The LLM will:
- Analyze FNOL content using natural language understanding
- Apply review criteria defined in the prompt
- Extract structured data from unstructured text
- Provide confidence scores and reasoning

## Rationale
1. **No training data required**: LLM can analyze FNOLs using prompt instructions
2. **Flexible criteria**: Review rules can be updated by changing the prompt
3. **Explainable decisions**: LLM provides reasoning for each decision
4. **Structured extraction**: LLM can extract key fields (date, amount, parties)
5. **Fast iteration**: Criteria changes don't require model retraining

## Consequences

### Positive
- Rapid development without historical data
- Transparent decision-making with explanations
- Easy to adjust criteria without code changes
- Good handling of edge cases and nuanced situations

### Negative
- Per-request API costs (manageable at <100 FNOLs/day)
- Latency from API calls (~1-3 seconds per analysis)
- Dependency on external API availability
- Need to handle API rate limits and errors

### Mitigations
- Implement retry logic with exponential backoff
- Cache policy lookups to reduce processing time
- Business rules layer can override LLM decisions for certain cases
- Confidence threshold ensures low-confidence decisions get human review

## Alternatives Considered

### 1. Rule-based system
- Pros: Fast, no API costs, deterministic
- Cons: Brittle, requires extensive rule maintenance, poor on edge cases
- Rejected: Too rigid for nuanced FNOL analysis

### 2. Train custom ML model
- Pros: No per-request costs after training, full control
- Cons: Requires labeled training data we don't have
- Rejected: Infeasible without historical data

### 3. Hybrid approach
- Description: Rules for clear cases, LLM for ambiguous ones
- Status: Future enhancement - can be added if needed

## Review Criteria (defined in prompt)
1. High-value claims (>$10,000 default)
2. Ambiguous or disputed liability
3. Fraud indicators
4. Coverage gaps or exclusions
5. Multiple parties (>2)
6. Missing critical information
7. Special circumstances (commercial, uninsured motorist, etc.)
