# pigeon
Email Retrieval Engine and MCP Server

Pigeon indexes a Gmail inbox and lets an AI assistant search it by keyword and by meaning.

## Problem

Email connectors can miss the right email when a prompt is vague or uses different words than the email does. The user then has to retry with more details, which takes longer.

## Objective

Find the right email faster than the Gmail and Outlook connectors, including when the prompt is vague or unclear.

## Setup

You need Docker, uv, and a Google OAuth client of type "Desktop app" in a project with the Gmail API turned on. Save the client file as `client_secret.json` in this folder.

```
docker compose up -d
uv run pigeon login
uv run pigeon sync
```

Pigeon asks for read-only access. Run `pigeon sync` again at any time to fetch only what changed.

## v1.0 Launch

- [ ] Sync a Gmail inbox to Postgres, then fetch only new changes.
- [ ] Separate new text in each reply from quoted history and signatures.
- [ ] Extract text from PDF, Word, and Excel attachments.
- [ ] Add keyword search (BM25) for exact names, numbers, and phrases.
- [ ] Add vector search to find emails by meaning.
- [ ] Merge both result lists, then rerank the top matches.
- [ ] Support embedding and reranking models that run on the user's PC or through a hosted provider with an API key. Local is the default, because a hosted provider receives the email text.
- [ ] Serve search and get_thread through a local API.
- [ ] Expose both as tools through an MCP server that calls the API.
- [ ] Import the same Enron emails into test Gmail and Outlook accounts.
- [ ] Write and label 40 to 60 questions, from clear to vague.
- [ ] Benchmark against Gmail search, the Gmail connector, and the Outlook connector.
- [ ] Measure recall, ranking quality, time to find, and tokens, with significance tests.
- [ ] Publish the code and results, including where the connectors perform better.