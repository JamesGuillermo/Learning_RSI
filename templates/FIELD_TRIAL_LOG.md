# CRSI + SIM Real-Project Field Trial Log

Use this lightweight log whenever you test `crsi-kit` on real projects (especially across fresh chats, model switches, or multiple devices). Honest observations — including friction and misses — feed directly into improving the system.

## Trial Entries

| Date | Project / Stack | Model(s) Used | Task Summary | Orientation Used (`crsi-status` / Box 0)? | `crsi-run` Mode (`snapshot` / `worktree`) | Repeat Mistake Prevented? | Friction / Bugs Noticed |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| YYYY-MM-DD | Example: `my-web-app` (`nextjs`, `supabase`) | Model A → Model B | Fix RLS policy on `orders` | Yes / No | `snapshot` | Yes (`SIM-0003`) / No / N/A | e.g. Eval took 40s; needed `--fast-eval-cmd` |
| | | | | | | | |

## End-of-Day Reflection (2 Minutes)
1. **Did `crsi-status --query` save time on a fresh chat or model switch?**
2. **Did `crsi-sim advise` or the duplicate guard catch a real mistake (or give a false alarm)?**
3. **Did any step feel annoying enough that you were tempted to skip `crsi-run`?**
4. **Top 1 fix to log into `Learning_RSI` next:**
