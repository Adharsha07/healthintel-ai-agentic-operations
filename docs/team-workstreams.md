# Team workstreams

The project is split across four implementation workstreams, independent review, and lead integration:

- **Frontend:** executive dashboard, capacity scenario, copilot, agent activity, approval view, and working navigation between these areas.
- **Backend:** API contract, synthetic operations service, forecast/scenario calculations, policy evidence, approval/audit behavior, optional local LLM adapter.
- **Data research:** public dataset comparison and recommended source, with access and licensing caveats.
- **QA:** independently exercise every navigation item and key user flow, check responsive behavior and API/offline states, reproduce defects, and verify fixes before a feature is marked complete. A successful build alone is not a functional sign-off.
- **Product/logic judge:** separately challenge whether the user-facing claims match actual behavior, whether calculations and evidence are sound, and whether a workflow makes sense to an operations user. This reviewer should disagree when warranted, report concrete evidence, and recommend rework before sign-off; it does not implement its own review findings.
- **Lead integration:** architecture, deployment, documentation, integration checks, safety boundaries, and issue routing.

All workstreams use synthetic data for the demo, avoid real patient information, keep recommendations advisory, and report blockers early. An agent asked to fix an issue should make the correction and report what changed and how it was checked.
