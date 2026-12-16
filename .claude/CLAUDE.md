# Repository working rules

## Commit timestamps

- Record every commit in UTC: `TZ=UTC git commit ...`. A commit made without it stores the local timezone
  offset in the commit object, which is not part of the project's data.
- When rewriting history, keep the same instants and write the offset as `+0000`.
- Never store a timezone offset other than `+0000` in a commit.
