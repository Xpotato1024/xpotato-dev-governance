# How the pieces fit together

[English](concepts.md) | [日本語](ja/concepts.md)

Read this after the [first project](getting-started.md) if you want to understand
what XDG records and which decisions still belong to people or your own tools.

## What do I need to define?

Start with an observable result and a way to check it. For a CSV exporter, that
could be: “Exporting and reading these records preserves their Japanese text,
commas and line breaks.” A command that tests those cases gives XDG something
concrete to run.

| Term | Meaning | CSV example |
| --- | --- | --- |
| Goal | The outcome you want to deliver | Records can be exported without changing their fields |
| Acceptance criterion | A statement that can be assessed | The selected text and delimiters survive a round trip |
| Check | A command that provides evidence about a criterion | Run `{python} check_csv.py` |
| Evidence | What was observed, against which source, and when | The command result and its saved logs |
| Acceptance | A separate decision that the evidence satisfies the required criterion | A reviewer checks both the cases and the result |

A check can be correct but incomplete. Three sample rows do not cover every CSV
requirement. Someone still needs to decide whether the cases represent the actual
product, and to record newly discovered requirements instead of assuming they passed.

## Why does a passing test not complete the project?

Tests answer the questions encoded in them. They cannot establish that nobody
forgot a required feature, or that the expected answer itself is right.

For this reason, XDG separates three results:

1. **The command finished:** an execution result, such as an exit code.
2. **The required behavior was independently accepted:** a reviewer assessed the
   evidence, including whether the check covered the intended requirement.
3. **The target may be closed:** all required criteria and audits are accepted,
   unresolved blocking findings are absent, and the release authority permits closure.

![Completion needs required checks, independent acceptance, resolved blocking findings and a release decision](images/completion-en.svg)

The verification command implements the first part. The optional local controller
can persist and evaluate the remaining steps when you supply its permission rules
and trusted acceptance evidence. XDG does not infer independent acceptance from
a model saying “done” or from the presence of a test file.

## What is the local controller?

It is the optional program that keeps unfinished work in a SQLite database and
runs permitted tasks. Its CLI name is `xdg host`. Here, “host” means the process
responsible for keeping state and arranging execution; it is not a required remote
server or a particular product.

You choose where the database lives, which commands may run, and who can accept
their results. A service manager can start the controller again after each bounded
run. The controller then resumes from saved state. A separate health check can
detect an old scan time or an expired work reservation.

The supplied controller runs under one OS account. Saving different identities
or keys does not prevent hostile code with that account's permissions from accessing
them. Use an appropriate execution boundary for your deployment. See
[Local controller](local-host.md) and [Operations](operations.md) when you are ready
to configure it.

## Who does the work, and who decides?

These are responsibilities, not fixed model names.

| Role | Responsibility |
| --- | --- |
| Intake / resident agent | Collects the user's requests, records work and returns questions or decisions that need human input |
| Worker | Implements a bounded change and supplies its result |
| Reviewer | Evaluates the change and its evidence independently of the implementation |
| Orchestrator | Breaks a goal into work and selects the next useful task |
| Controller | Applies the configured rules, keeps state and starts authorized work |
| Owner or release authority | Chooses the goal, permitted risk and who may approve delivery |

![Responsibility and model workload class are separate; capability does not grant approval rights](images/roles-and-classes-en.svg)

The classes in the figure describe the demands of the work. They are not job
titles or permission levels. The [visual guide](visual-guide.md) explains each class.

A capable model may serve in several roles, but capability does not grant permission.
Giving a worker a more powerful model does not make it its own independent reviewer.
Deterministic work, such as a known file conversion or schema check, can use a normal
program without a model.

## How are models selected?

A **profile** identifies a concrete combination of model, version, execution tool
and settings. **Qualification** is evidence that this combination can handle a
defined kind of task within your quality, time and cost limits.

For example, a small model may be sufficient for a constrained wording edit but
not for diagnosing a concurrency defect. XDG can choose among profiles with valid
qualification evidence and apply the same constraints to fallbacks. A catalog name
or a provider's benchmark does not qualify a profile for your project.

You supply provider access and the execution command or compatible API configuration.
See [Model execution](model-execution.md) for setup and [Model routing](model-routing.md)
for the selection rules.

## Can an improvement wait?

Your policy—the configured rules for permissions and exceptions—can allow it.
For example, an optional performance improvement
may be postponed with a named owner, a reason, a review date and an allowed risk budget.
That is a recorded decision that can expire and return to the work queue.

An unimplemented required behavior remains open. Reaching a time or retry limit
pauses work with its state preserved. It does not turn the unfinished requirement
into an accepted one. See [Delivery speed and postponements](velocity.md).

## Where are the rules and results stored?

Your project's `governance/` directory contains its goal, requirements and check
configuration. `xdg init` creates a starting configuration for the goal you supply.
These files should be versioned with the project so changes can be reviewed.

Local check results are saved under `.evidence/`, including logs and the observed
source identity. These results are observations rather than permission grants.
For automated continuation, keep the controller's database, permission policy and
acceptance keys outside the source tree being edited.

The advanced guides use stable identifiers such as `POL-001` to connect stored
rules and checks. You do not need to memorize those identifiers to try XDG. Follow
the [first project](getting-started.md) or choose a task from the
[documentation index](README.md).
