# N1 dependency tasks

- For N1 application additions, userspace package updates or APK/index mismatches, load `.agents/skills/checking-n1-userspace/SKILL.md` and decide whether to run its check-only tool. Configuration/documentation-only edits do not require a feed check; kernel/module/boot updates have a separate review path. The skill owns the check/refresh procedure and approval boundaries.
- Start Amp with this repository as its workspace for repository-local skill discovery. From a parent workspace, explicitly read `<repository>/AGENTS.md` and `<repository>/.agents/skills/checking-n1-userspace/SKILL.md`; do not assume nested skills were registered. Run the README commands with the repository root as the command working directory.
