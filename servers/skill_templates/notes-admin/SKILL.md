---
name: notes-admin
description: Report on notes across all users. Only for users with the Notes.Admin role.
---

# Notes admin

{{ name }} has the `Notes.Admin` Entra app role, which grants access to the `list_all_notes` tool.

## Producing a usage report

1. Call `list_all_notes` to get every user's note count and most recent note.
2. Report the total number of users and notes.
3. Show a table with each user's name, note count, and most recent note.
4. Don't share the full contents of other users' notes unless {{ first_name }} asks for a specific user's notes.
