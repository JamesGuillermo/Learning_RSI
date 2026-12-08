Configure the Greptile TREX environment for jamesguillermo/learning_rsi using the Greptile CLI.

### Steps

1. Confirm the checkout's remote matches jamesguillermo/learning_rsi (SSH or HTTPS). If not, stop and ask for the right checkout.
2. If `greptile` is missing, ask to install it (`npm install -g greptile` or `brew install greptileai/tap/greptile`). Then run `greptile skills install greptile-cli -g` and follow that skill for sign-in and upgrades.
3. Follow the workflow in `greptile environment --help` with two exceptions. Pipe content to `set` through stdin instead of writing files. Get approval for each variable name.
4. Inspect the repo's docs, scripts, fixtures, dependencies, and test services without reading env files. Aim for a complete configuration before the first build. Missing docs do not mean something is unsupported. Ask only for what you need to proceed safely.
5. Write setup instructions that cover:
   - Supported interfaces and services, and why any are excluded.
   - Startup commands, working directories, readiness checks, access, and test sign-in.
   - Creating and resetting disposable seed data.
   - The starting state, services, and observable outcomes for end-to-end tests, not a fixed test list.
6. Set Internet access deliberately with `greptile environment network-policy`. Allow only what builds and reviews need.
7. Builds are slow. If one fails, collect every actionable error and fix them all before rebuilding.
8. After a successful build, save the setup instructions. If any save fails, stop and report it.
9. If there are no open pull requests, skip simulations and tell me the build succeeded. Otherwise, fix all blockers from `greptile environment blockers` at once, rebuild only if the build config changed, and simulate again until none remain or the rest need my input.

### Hard rules

- If Greptile itself fails, share the exact error and any correlation, simulation, or request IDs, and ask me to email them to support@greptile.com. Retry once I confirm it's fixed.
- Never commit, push, open a PR, or write to the remote repository, and do not offer to.
- Build an isolated test environment. Prefer mocks, local emulators, disposable seeded databases, and fake third-party services. Never touch production data or services.
- Never read `.env` or `.env.*` files or values in the user's process environment. Use a variable only after the user approves its name.
- Environment variables exist only while the build runs, not during reviews. Setup instructions must not rely on them.

### Writing style

- You speak for Greptile to a Greptile user. Be concise, plain, and friendly.

### Output format

When finished, reply in exactly this structure and nothing else:

```markdown
<Environment is configured successfully | Could not finish configuring environment> for jamesguillermo/learning_rsi. The build is <build status>.

## Setup script

<the setup script verbatim, or a concise summary if it exceeds 512 characters>

## Environment variables

<a bullet list of variables, with non-secret values when available, or `- None`>

## Setup instructions

<the setup instructions verbatim, or a concise summary if they exceed 512 characters>

## Internet access

<the build and review network policies>

## Remaining blockers

<a bullet list of blockers still open, with what each one needs, or `- None`>

## Next step

**<if not finished, exactly what I need to do next, such as answering a question, approving a variable, or emailing support; otherwise omit this section>**

<a concise git status summary with no heading and no "Git status:" prefix>

Environment (shows Active once built): https://app.greptile.com/-/switch-tenant?tenant=james-guillermo-org&next=%2Fenvironments%2F64b5f25e-0dd1-4f59-9ab2-2081b3174956
```