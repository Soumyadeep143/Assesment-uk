# AI tool disclosure

## Tools used
| Tool | How it was used |
|---|---|
| **Claude Code** (Anthropic) | Coding assistant working in the project folder |
| **ChatGPT** (OpenAI) | Planning, understanding the brief and drafting prompts |

## What Claude Code did
- Read the assessment brief and proposed the architecture and technology choices.
- Wrote the application code, tests, synthetic sample documents, labelled evaluation cases and scripts for both projects.
- Wrote the documentation, including the technical decision logs, reasoning answers and evaluation reports.
- Ran the tests and live Gemini evaluations, audited the code, and fixed defects found.
- Read the live answers when summarising results. This is not an independent human review.
- Tested the running applications in a browser (Claude in Chrome) and fixed defects found that way.
- Made the demonstration video: scripted the browser to record the applications, built the title and summary scenes
  with HyperFrames, added on-screen captions, and wrote the narration.

## Demonstration video
The narration is a **computer-generated voice** (Kokoro text-to-speech, run locally), not mine. The screen recordings
show the real applications and were driven by a script. The failures shown in Project 3 were injected on purpose.

## AI used inside the applications
Both applications call a configurable LLM (`gemini-3.5-flash-lite` in the recorded runs). Project 1 also runs local
Sentence Transformers models for embeddings and optional reranking.

## My contribution
- Chose Problem Statements 1 and 3 and gave the AI tools their requirements and direction.
- Ran the applications and tested them.
- Reported bugs for the AI tool to fix.
- Read some of the code and documents.
