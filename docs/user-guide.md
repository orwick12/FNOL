# FNOL Processing Dashboard - User Guide

This guide covers how to use the FNOL Processing Dashboard to review, manage, and process insurance claims.

## Table of Contents

1. [Dashboard Overview](#dashboard-overview)
2. [Claims List](#claims-list)
3. [Claim Detail](#claim-detail)
4. [Override Workflow](#override-workflow)
5. [Configuration](#configuration)
6. [Analytics](#analytics)
7. [Glossary](#glossary)

---

## Dashboard Overview

**URL:** `/dashboard`

The main dashboard provides a high-level view of all claims in the system.

### Stats Cards

| Stat | Description |
|------|-------------|
| **Total Claims** | All claims submitted to the system |
| **Pending Review** | Claims awaiting human review |
| **In Review** | Claims currently being reviewed by an adjuster |
| **Approved** | Claims that have been approved for processing |
| **Escalated** | Claims requiring supervisor or specialist attention |

### Alerts Section

Displays high-priority claims that need immediate attention. Claims appear here when:
- Severity is **critical** or **high**
- Recommended action is **escalate**

Click "View Details" to open the full claim detail page.

### Recent Claims

Shows the most recently submitted claims with:
- **Claim ID** - Unique identifier
- **Status badge** - Current review status
- **Severity badge** - Risk level (low/medium/high/critical)
- **Action badge** - AI-recommended action
- **Policy number** - Associated policy (if found)
- **Confidence** - AI confidence percentage

Click any claim card to view its details.

---

## Claims List

**URL:** `/dashboard/claims`

A filterable list of all claims in the system.

### Filters

| Filter | Options | Description |
|--------|---------|-------------|
| **Status** | All, Pending Review, In Review, Approved, Rejected, Escalated | Filter by review workflow status |
| **Severity** | All, Low, Medium, High, Critical | Filter by AI-assigned severity level |

Click **Apply Filters** to update the list, or **Clear** to reset all filters.

### Claims Table

Each row displays:
- **ID** - Click to view claim details
- **Policy** - Associated policy number
- **Status** - Current review status
- **Severity** - Risk classification
- **Action** - AI-recommended action
- **Confidence** - AI confidence score
- **Submitted** - Date/time of submission

### Pagination

Use the pagination controls at the bottom to navigate through large claim lists.

---

## Claim Detail

**URL:** `/dashboard/claims/{id}`

The full detail view for a single claim.

### Sections

#### Header
- Claim ID and submission timestamp
- Current status, severity, and action badges

#### AI Analysis

| Field | Description |
|-------|-------------|
| **Needs Review** | Whether AI flagged this for human review |
| **Confidence** | How confident the AI is in its analysis (0-100%) |
| **Reasoning** | AI's explanation for its decision |
| **Rationale** | Short summary of recommended action |

#### Risk Factors

List of concerns identified by the AI, such as:
- `high_value_claim` - Estimated amount exceeds threshold
- `multiple_parties` - More than 2 parties involved
- `no_policy_info` - Policy could not be verified
- `fraud_keywords` - Suspicious language detected
- `legal_keywords` - Attorney or lawsuit mentioned
- `injury_keywords` - Injuries reported

#### Extracted Data

Information automatically extracted from the FNOL document:
- Incident date and type
- Location
- Estimated amount
- Number of parties involved
- Brief description

#### Policy Information

If a policy was found:
- Policy number and holder name
- Coverage type and limits
- Deductible amount
- Policy exclusions

#### Missing Information

Fields the AI could not extract from the document. Consider requesting this information from the claimant.

#### Policy Questions

Questions about coverage that may need clarification, such as:
- Does coverage apply to this incident type?
- Are there applicable exclusions?

#### Compliance Flags

Regulatory or compliance concerns identified, such as:
- State-specific requirements
- Reporting deadlines
- Documentation requirements

#### Notes

Internal notes added by reviewers. Use this to document your review process and decisions.

---

## Override Workflow

From the claim detail page, you can override the AI's recommendation.

### Available Actions

| Action | When to Use |
|--------|-------------|
| **Approve** | Claim is valid and ready for processing |
| **Reject** | Claim should be denied |
| **Escalate** | Needs supervisor or specialist review |
| **Request Info** | Additional information needed from claimant |

### How to Override

1. Navigate to the claim detail page
2. Review the AI analysis and extracted data
3. Select an action from the **Actions** section
4. Add notes explaining your decision (recommended)
5. Click the action button to apply

### Adding Notes

1. Scroll to the **Notes** section
2. Enter your note in the text area
3. Click **Add Note**

Notes are timestamped and permanent. Use them to document:
- Why you overrode the AI decision
- Additional context discovered during review
- Communications with the claimant

---

## Configuration

**URL:** `/dashboard/config`

Adjust system thresholds and guardrail settings.

### Thresholds

| Setting | Description | Default |
|---------|-------------|---------|
| **High Value Threshold** | Claims above this amount are flagged for review | $10,000 |
| **Confidence Threshold** | AI confidence below this triggers review | 0.85 (85%) |

### Required Fields

Select which fields must be present in an FNOL for auto-approval:
- Incident date
- Incident type
- Location
- Estimated amount
- Description

Missing required fields will trigger a "Request Info" recommendation.

### Keyword Categories

Configure keywords that trigger escalation:

| Category | Purpose | Examples |
|----------|---------|----------|
| **Fraud** | Detect potential fraud indicators | staged, fake, suspicious, exaggerated |
| **Legal** | Detect legal involvement | attorney, lawyer, lawsuit, litigation |
| **Injury** | Detect serious injuries | hospitalized, surgery, fatality, ambulance |
| **Liability** | Detect disputed liability | disputed, unclear, both at fault |

For each category, you can:
- **Enable/Disable** - Toggle whether the category is active
- **Add keywords** - Add new keywords to detect
- **Remove keywords** - Remove keywords from the list

---

## Analytics

**URL:** `/dashboard/analytics`

View metrics and trends for claim processing.

### Available Metrics

| Metric | Description |
|--------|-------------|
| **Claims by Status** | Distribution of claims across review statuses |
| **Claims by Severity** | Distribution across severity levels |
| **Claims by Action** | Distribution of AI-recommended actions |
| **Processing Volume** | Claims processed over time |
| **Average Confidence** | Mean AI confidence score |

Use these metrics to:
- Identify bottlenecks in the review process
- Monitor AI performance
- Adjust thresholds based on outcomes

---

## Glossary

### Review Statuses

| Status | Description |
|--------|-------------|
| **pending_review** | Awaiting human review |
| **in_review** | Currently being reviewed |
| **approved** | Approved for claim processing |
| **rejected** | Claim denied |
| **escalated** | Sent to supervisor/specialist |

### Severity Levels

| Severity | Criteria |
|----------|----------|
| **low** | Simple claims under $10,000 with clear liability |
| **medium** | Claims $10,000-$50,000 or minor complications |
| **high** | Claims $50,000-$100,000 or fraud/liability concerns |
| **critical** | Claims >$100,000, injuries, legal involvement, or fatalities |

### Recommended Actions

| Action | Description |
|--------|-------------|
| **auto_acknowledge** | Low-risk claim, can be auto-processed |
| **route_to_adjuster** | Standard claim requiring adjuster review |
| **request_info** | Missing critical information |
| **escalate** | Requires immediate supervisor attention |

### Risk Factors

| Factor | Trigger |
|--------|---------|
| `high_value_claim` | Estimated amount exceeds threshold |
| `multiple_parties` | More than 2 parties involved |
| `no_policy_info` | Policy not found in system |
| `low_confidence` | AI confidence below threshold |
| `fraud_keywords` | Fraud-related keywords detected |
| `legal_keywords` | Legal-related keywords detected |
| `injury_keywords` | Injury-related keywords detected |
| `liability_disputed` | Liability is unclear or contested |
| `coverage_concern` | Potential exclusion or coverage gap |

---

## Quick Reference

### Keyboard Shortcuts

Currently, no keyboard shortcuts are configured. Navigate using mouse/touch.

### Support

For technical issues or questions:
- Check the API health: `/api/v1/health`
- View API documentation: `/docs`
- Review system logs for errors

### Common Tasks

| Task | Steps |
|------|-------|
| Review a pending claim | Dashboard → Click claim → Review analysis → Take action |
| Filter by severity | Claims → Select severity → Apply Filters |
| Adjust high-value threshold | Config → Update threshold → Save |
| Add a fraud keyword | Config → Fraud category → Add keyword |
