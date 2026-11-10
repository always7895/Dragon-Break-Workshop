@AGENTS.md

## Claude Code

- Current state and next action: `.pi/HANDOFF.md` (local, untracked).
- The subscribed Claude Code Opus 5.5 controller handles integration and commits.
- A separate subscribed Claude Code Opus 5.5 reviewer operates read-only in its own Herdr pane.
- Hard implementation goes to ChatGPT through `@deskmcp`; take over if its quota is exhausted.
- Commit identity (with a `Co-Authored-By` trailer):
  `git -c user.name="Claude Code" -c user.email="claude-code@local.invalid" commit -- <paths>`
- Push and verify CI:
  `git -c credential.helper= -c "credential.helper=!gh auth git-credential" push origin <branch>`
  Then run `gh run watch` and `git ls-remote`.
- Never use Fable 5.1.
