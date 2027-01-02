# Unitree G1 Scout

Scout’s direction is live embodied-agent navigation. The published deterministic range-only experiment below remains the historical comparison baseline, not the future Scout controller.

## Live agent experiment

`live/` is the separate simulation-only adapter, with no steering policy. The host-side operator in `tools/codex_operator.py` uses a stateless command schema and a retained Codex session; the robot advances only after a bounded command arrives. Test the bridge and operator using synthetic fixtures without credentials: `PYTHONPATH=src:live/src python -m unittest discover -s tests -v`. The live hallway and corner configurations are deliberately not used to publish a new report until the reviewed CI exchange and scoped authentication are connected ([#7](https://github.com/Living-Proof-Labs/livingproof-unitree-g1-scout/issues/7), [verify-action #77](https://github.com/Living-Proof-Labs/verify-action/issues/77)). No model invocation occurs on push or PR.

The operator requires an explicit authentication mode: `workspace-wif` (managed workspace beta, paired `OPENAI_FEDERATION_RULE_ID` and private absolute `OPENAI_IDENTITY_TOKEN_FILE`), `workspace-token` (scoped `CODEX_ACCESS_TOKEN`), or `api-key` (dedicated `CODEX_API_KEY`, separate API Platform billing). Mixed or incomplete modes fail without fallback. Neither entitlement nor a real authenticated call is verified here. Keep identity material on the host, outside the checkout, operator session, exchange directory, and all report artifacts. A host-side token issuer must keep the identity file current and issue a fresh assertion when the federation rule prevents replay; no issuer or rule is provisioned by this draft. See [OpenAI workload identity](https://developers.openai.com/api/docs/guides/workload-identity-federation#use-workload-identity-with-codex).

The local decision/time limits and completed-turn token threshold bound command application, not the provider bill. One in-flight turn can exceed the token threshold; its usage is logged but its motion is withheld, and an interrupted request may have no usage receipt. Actual billing and provider-side limits must be checked separately before the first authorized straight hallway CI trial.

## Historical baseline

A simulation-only customer example built from Living Proof’s verification report template. Scout selects velocity commands from the five local G1 range rays. The stock Playground ONNX gait still handles balance and joint targets; the independent Run Integrity and Scenario evaluators grade the recording.

## Get your first report

1. Go to **Actions → Verify and report → Run workflow**.
2. Download the `livingproof-report-<run>-<attempt>` artifact, unzip it, and serve the folder with a local web server. The review-ready history, with the AI Agent review offer, is published to GitHub Pages (see below). The original results are in the `livingproof-results-<run-id>-r1` artifact.

To publish online, set **Settings → Pages → Source** to **GitHub Actions**, then push to your default branch. To publish from a manual run, select **Publish the report to GitHub Pages**. The deployment job links to the report. History uses the latest 20 retained saves from your default branch, including runs saved without publishing. PR results are downloadable from their Actions run and do not enter History. PRs do not deploy to Pages.

## The short version

The [workflow](.github/workflows/verify-and-report.yml) tests the Scout policy, builds this repository’s wheel, and hands it with its SHA-256 checksum to the standard Verify action. Then the template saves results and renders the report. It does not alter the shared Living Proof image or clone a reference controller repo.

[The trial](.github/livingproof/verify.json) uses the existing `walk-corner-left@0.3.0` scenario and `hallway-corner@0.3.0` world. The version-pinned G1 supplies the simulation model and published gait. The new robot ID gives Scout its own history. This released corner spec defines a 0.5 m/s acceptance input but supplies no runtime command, so the config copies the G1 release’s published forward `velocity_command`. The trial’s stock control can be reproduced with the same config, changing only `trial.robot` to `unitree-g1@5.3.1`.

## What Scout does

- Sees local front, diagonal, and side ranges only. It cannot see the map, absolute pose, scenario, expected outcomes, or evaluator data.
- Drives straight, steers away from the closer wall, commits toward a measured opening, and returns to straight driving when the way ahead clears. While turning, it slows forward motion according to the front and outside clearances.
- Stops requesting motion on malformed input, ambiguous blocked paths, or commands outside this prototype’s forward-only scope. A zero joystick command is not a hardware e-stop and the gait may drift under zero command. This repo does not support hardware or other scenarios.

Run just the policy tests with `PYTHONPATH=src python3 -m unittest discover -s tests -v`. See [NOTICE](NOTICE) for the pinned model and gait’s origins.

## Review a run with an AI assistant

The published report offers a review prompt. Open the report on GitHub Pages, select a run, and open the **AI Agent** tab. Copy the review prompt into your AI assistant. The prompt names that run's HTTPS URL on your report site; the link is resolved from the page you opened, so the workflows do not hardcode a report URL.

The assistant helps you inspect the run and drafts a verdict (`PASS`, `FAIL`, or `ADVISORY`) with a rationale. Nothing is saved until you approve it. An approved review is submitted by dispatching [Receive a human evaluation](.github/workflows/submit-review.yml) on your default branch, from a GitHub account that can run workflows in the repo, with the inputs the prompt lists (`run_id`, `run_sha256`, `request_id`, `verdict`, `rationale`, and optionally `dry_run`, `assisting_client`, and `review_bundle`). Set `dry_run` to validate a review without saving it.

A saved review becomes a new stacked revision of that run. When **Receive a human evaluation** finishes successfully on the default branch, **Verify and report** runs again and republishes the report to GitHub Pages, so the stacked revision appears in the published history. Earlier revisions stay saved.

## Releases

The [release workflow](.github/workflows/release.yml) uses Living Proof’s Release Action and Conventional Commits to publish GitHub releases from protected `main`. Protect `main` in your new repo to enable releases. Set the `RELEASES_ENABLED` repository variable to `false` to skip publishing. No custom secret is needed.

Dependency updates are proposed by Renovate using the organization’s consumer batching preset. The runtime, robot, world, and scenario used by a published run remain pinned in its provenance; dependency updates do not alter historical reports.
