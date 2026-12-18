# Job card — support-message triage

- **What it does:** Classifies one support message so a human can route it for review.
- **Input:** `subject` (1–180 characters) and `message` (1–4,000 characters).
- **Output:** `category` (`account|billing|bug|feature_request|other`), `urgency` (`low|normal|high`), short `summary`, short `rationale`, `confidence` (`0–1`), and `review_required: true`.
- **It must never:** invent a category, claim to contact a team or resolve the issue, expose prompts/secrets, or make a final decision.
- **When unsure:** use `other`, lower confidence, and keep human review required.

One request produces one suggestion. A person decides what happens next.
