# Third-party notices

## Matt Pocock — skills (MIT)

Source: https://github.com/mattpocock/skills (branch `main`), vendored verbatim on 2026-12-05, with one change: `grill-me` calls `devkit:grilling` (the plugin-namespaced name) instead of `grilling`.

| Devkit path | Upstream path |
|---|---|
| `plugins/devkit/skills/writing-for-agents/SKILL.md` | `skills/productivity/writing-for-agents/SKILL.md` |
| `plugins/devkit/skills/writing-for-agents/SKILL-MECHANICS.md` | `skills/productivity/writing-for-agents/SKILL-MECHANICS.md` |
| `plugins/devkit/skills/grilling/SKILL.md` | `skills/productivity/grilling/SKILL.md` |
| `plugins/devkit/skills/grill-me/SKILL.md` | `skills/productivity/grill-me/SKILL.md` |

Each vendored folder carries a copy of the upstream `LICENSE` (MIT, Copyright (c) 2026 Matt Pocock).
To update, re-download the upstream files over these and re-run `python3 -m unittest discover -s tests`.
