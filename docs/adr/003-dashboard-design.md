# ADR-003: Admin Dashboard Design

## Status
Accepted

## Date
2026-02-01

## Context
The FNOL processing system needs an administrative interface for:

1. Reviewing claims flagged for human review
2. Overriding AI decisions when necessary
3. Monitoring system performance and claim status
4. Configuring guardrail rules and thresholds

## Decision
Build a server-rendered admin dashboard using Jinja2 templates and HTMX for interactivity.

### Technology Stack
- **Jinja2 Templates**: Server-side rendering with FastAPI
- **HTMX**: Partial page updates without full SPA complexity
- **Pico CSS**: Classless CSS framework for minimal styling effort
- **No JavaScript Framework**: Keep it simple, progressive enhancement only

### Pages Structure

| Route | Purpose |
|-------|---------|
| `/dashboard` | Overview with stats and alerts |
| `/dashboard/claims` | Paginated claims list with filters |
| `/dashboard/claims/{id}` | Claim detail with override controls |
| `/dashboard/config` | Guardrails configuration editor |
| `/dashboard/analytics` | Performance metrics and charts |

### Claim Workflow States
```
pending_review → in_review → approved
                          → rejected
                          → escalated
```

### Override Actions
- **Approve**: Mark claim as approved
- **Reject**: Mark claim as rejected
- **Escalate**: Send to supervisor
- **Request Info**: Need more information
- **Reopen**: Return to in_review from terminal state

## Rationale

### Why Jinja2 + HTMX over SPA?
1. **Simpler Architecture**: No separate frontend build, no API versioning concerns
2. **Faster Development**: Templates are quick to create and modify
3. **Progressive Enhancement**: Works without JavaScript, better accessibility
4. **Lower Maintenance**: No frontend dependencies to update
5. **Team Familiarity**: Python developers can work on UI without learning React/Vue

### Why HTMX?
1. **Minimal JavaScript**: Declarative approach using HTML attributes
2. **Partial Updates**: Smooth UX without full page reloads
3. **Server-Driven**: Business logic stays on server
4. **Small Footprint**: ~14KB gzipped, no build step

### Why Pico CSS?
1. **Classless**: Works out of the box with semantic HTML
2. **Modern Design**: Clean, professional appearance
3. **Responsive**: Mobile-friendly by default
4. **Lightweight**: ~10KB gzipped
5. **Dark Mode**: Built-in theme support

## Consequences

### Positive
- Rapid development with minimal frontend complexity
- Easy to maintain by backend developers
- Good performance (server rendering is fast)
- No build step required
- Works well with existing FastAPI patterns

### Negative
- Limited interactivity compared to full SPA
- Template management can get complex with many partials
- No offline support
- Real-time updates require polling or SSE (not implemented)

### Mitigations
- Use HTMX for most interactive needs
- Organize templates with clear component structure
- Add real-time features incrementally if needed

## Component Templates

```
templates/
├── base.html                    # Base layout with nav
├── dashboard/
│   ├── index.html              # Overview page
│   ├── claims.html             # Claims list
│   ├── claim_detail.html       # Single claim view
│   ├── config.html             # Configuration page
│   └── analytics.html          # Analytics page
└── components/
    ├── claims_table.html       # Claims list partial (HTMX target)
    ├── claim_status.html       # Status/actions partial
    ├── notes_section.html      # Notes partial
    └── keyword_category.html   # Keyword config partial
```

## Future Enhancements

### Authentication (Not This Sprint)
- Session-based auth with login page
- Role-based permissions (admin vs reviewer)
- Audit log tied to authenticated user

### Real-Time Updates
- Server-Sent Events (SSE) for live claim updates
- WebSocket for collaborative features

### Enhanced Analytics
- Integration with Chart.js for visualizations
- Historical trend analysis
- Export capabilities

## Related Documents
- ADR-001: LLM-Based FNOL Analysis
- ADR-002: Guardrails Design
