# GitHub Integration Guide

`Javad & Amir` integrates with GitHub via the official GitHub CLI (`gh`) OAuth session.

## Authentication (Independent per User)
Each collaborator authenticates independently on their own computer:
```bash
gh auth login --scopes repo,read:org,workflow
gh auth status
```
- Optional custom tokens are stored in your OS keyring (`libsecret` / Windows Credential Manager), never in SQLite.
- Raw tokens are redacted from all logs and error messages.

## Recommended Collaboration Structure
1. Create a shared GitHub Organization (e.g., `javad-and-amir`) or invite Amir as a collaborator on shared repositories.
2. Each user clones repositories locally and links them inside **My Projects**.
3. **Never** automatically push unreviewed AI-generated changes — always review diffs in the **GitHub** section before committing and pushing.

## Verified on Linux
- `gh v2.23.0` authenticated via OAuth with minimum scopes (`repo`, `read:org`, `workflow`).
- Git operations (`status`, `diff`, `branch`, `commit`, `fetch`, `pull`, `push`) execute safely with `shell=False`.
