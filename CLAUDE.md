@AGENTS.md

## Claude Code
- Current state and next action: `.pi/HANDOFF.md` (local, untracked).
- Hard implementation goes to ChatGPT through @deskmcp. A browser-operator agent pastes the task message into a new chat and nudges it until the task's done file exists.
- Commit identity: `git -c user.name="Claude Code" -c user.email="claude-code@local.invalid" commit -- <paths>`, with a `Co-Authored-By` trailer.
- Push with `git -c credential.helper= -c "credential.helper=!gh auth git-credential" push origin <branch>`, then run `gh run watch` and `git ls-remote`.
- Never use Fable 5.1.
