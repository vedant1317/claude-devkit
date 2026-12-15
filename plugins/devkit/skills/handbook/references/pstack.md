# When pstack beats a devkit skill

pstack is Lauren Tan's plugin. Its skills are user-invoked: name the one that fits and let the
user type it. Run one orchestrator per task, `/devkit:autopilot` or `/pstack:poteto-mode`.

| The user needs… | Suggest |
|---|---|
| One rigorous task, start to finish (bug, feature, refactor, perf) | `/pstack:poteto-mode <task>` |
| A whole project from a problem statement | `/devkit:autopilot` |
| A change attacked, with every finding proven by a run | `/pstack:interrogate` |
| What a risky change breaks elsewhere, with proof | `/pstack:blast-radius` |
| Several attempts at one design, best parts merged | `/pstack:arena` |
| Read-only or repetitive work fanned out | `/pstack:swarm` |
| How a subsystem works, or why it is shaped that way | `/pstack:how`, `/pstack:why` |
| An agent-runnable way to drive this app as proof | `/pstack:create-verification-skill` |
| AI tells cut from prose | `/pstack:unslop` |
| Slop comments removed | `/pstack:no-comments` |
| A large job no playbook fits | `/pstack:figure-it-out` |
| Unsure which pstack skill | `/pstack:poteto-help` |

Costs: `arena`, `interrogate` and `swarm` spawn several agents. The `pstack` rule sets their models.
