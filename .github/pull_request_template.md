Closes #

### What changed

### How it was tested
- [ ] `pytest` / `npm test` for the touched module
- [ ] `python -m idea_schemas.export --check` (if `schemas/` changed)

### Checklist
- [ ] Inputs/outputs validated against `idea_schemas`
- [ ] No secrets, no hard-coded `localhost`, no model weights
- [ ] AI-usage log line added (`docs/ai-usage-log.md`) if AI wrote any of it
- [ ] Contract change? Title says "schema change"
