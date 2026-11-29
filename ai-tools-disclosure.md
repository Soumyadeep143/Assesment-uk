# AI tool disclosure

> **DRAFT: the candidate must complete the marked fields before submission.**

## Tools used
| Tool | How it was used |
|---|---|
| **Claude Code** (Anthropic) | Coding assistant working in the project folder |
| **ChatGPT** (OpenAI) | `[CANDIDATE TO CONFIRM: what you used it for, or remove this row if you did not use it]` |

## What Claude Code did
- Read the assessment brief and proposed the architecture and technology choices.
- Wrote the application code, tests, synthetic sample documents, labelled evaluation cases and scripts for both projects.
- Wrote the documentation, including the technical decision logs, reasoning answers and evaluation reports.
- Ran the tests and live Gemini evaluations, audited the code, and fixed defects found.
- Read the live answers when summarising results. This is not an independent human review.
- Tested the running applications in a browser (Claude in Chrome) and fixed defects found that way.

## AI used inside the applications
Both applications call a configurable LLM (`gemini-3.5-flash-lite` in the recorded runs). Project 1 also runs local
Sentence Transformers models for embeddings and optional reranking.

## My contribution
Fill in only what you actually did. Delete lines that do not apply.

- Problem selection: `[CONFIRM]`
- Requirements and direction given to the AI tools: `[CONFIRM]`
- Code or documents I read and can explain: `[LIST FILES, OR "none yet"]`
- Things I ran myself (apps, tests, evaluations): `[LIST]`
- Changes I made by hand: `[LIST, OR "none"]`
- Decisions I made or changed: `[LIST]`
- Demonstration recorded by me: `[YES / NO]`
