# Interview walkthrough

## Your on-camera introduction · about 30 seconds

“Hi, I'm Kora Omkareswar. I built this version of ATLAS around one problem. A support team and a project team often answer the same product questions, but a wrong answer can become a promise to a customer. In ATLAS, both teams call one knowledge service. I'll show you a sourced answer, an email that a person reviews, and a follow-up meeting that changes an approved proposal.”

## Screen recording

The browser walkthrough is captioned. It uses an isolated database, real HTTP requests and the offline backend. It shows a successful knowledge query, an unsupported billing question, an edited reply and the Cedar Guild baseline and revision. To regenerate from the repository root:

```bash
python -m pip install -r requirements.txt playwright imageio-ffmpeg
python -m playwright install chromium
python -m scripts.record_demo
```

The output is `demo/ATLAS-walkthrough.mp4`. Prepend your own 30-second introduction for the final employer video. If recording the demonstration yourself, spend a minute on each workspace, open the proposal preview and finish with one measured failure in EVALS.md. The complete submission video should stay under ten minutes.

## Live-review questions

**How do you know where an answer came from?** Open the cited article section. For the screenshot example, ask “Which button beside the default member search URL opens the results page?” and inspect its image link.

**What happens after a restart?** Restart the local API. Open the same project ID and inspect its version history. The decision and reviewer remain in SQLite.

**What happens when the client changes their mind?** Approve discovery, then load the supplied follow-up. Inspect the extra analytics work and the removed mobile deliverable. Compare the deadline and effort before approving v2.

**What do the hours mean?** Open the task table. For unverified development the range funds discovery and dependency checks. It becomes a delivery estimate only after review.

**What does the evaluation establish?** Explain the exact scoring rules and failure cases in EVALS.md. Distinguish local retrieval benchmarks, automated policy checks and live Claude measurements.
