# Workflow Skill: wf_file_lock_delete_pending

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0018
- **Gist Refs:** GIST-0004, GIST-0011, GIST-0014, GIST-0019, GIST-0031

## Summary
Verified workflow for FILE_LOCK_DELETE_PENDING: Retry transient PermissionError (DELETE_PENDING race) in file_lock acquire and unlock on Windows

## When To Use
When resolving FILE_LOCK_DELETE_PENDING touching crsi_kit/sim_store.py

## Steps
1. Retry transient PermissionError (DELETE_PENDING race) in file_lock acquire and unlock on Windows

## Avoid (Paired Rejected Pitfalls)
- Only catch FileExistsError in file_lock O_CREAT|O_EXCL loop on Windows NTFS
- PermissionError: DELETE_PENDING
