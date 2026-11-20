# Rescue Lab

Rescue Lab is the M10 inspector for authentic, frozen M9 experiments. It opens with a fixed-retry task success against an unprotected failure. The same recordings can be compared with frozen DQN seed 1. Models, thresholds, experiment records, and M0 through M9 results remain unchanged.

## Inspect the recordings

Open the local production preview at `http://127.0.0.1:4173/`. Choose a recorded scenario, disturbance family, severity, and two methods. One play button, time slider, restart button, and speed selector control both videos. A shorter recording holds its last real frame while the other continues.

The task-outcome badge describes the final native evaluator result. Physical action completion is a separate geometry proxy. In the high source-impulse example, DQN completes both realign attempts and still fails to stack. In the medium grasp-disruption example, DQN and fixed retry both finish, while no recovery times out.

The three individual monitor traces use their own frozen calibrated thresholds. The dashed combined trace uses the frozen fusion threshold and drives alerts. Values are risk signals, not probabilities. The chart reveals scores only through the selected time. Displayed paths are capped at four times threshold, with exact current values above the plot. Unavailable warmup scores remain unavailable.

Expand the event list to seek to a disturbance, alert, physical action, evaluator onset, or task outcome. Evaluator annotations are retrospective and remain separate from selector inputs. Both recorded scenarios miss advance detection on the unprotected baseline. Later alerts can still start a successful recovery.

Only two M9 scenarios have all three verified recordings. They cover high source impulse and medium grasp disruption. Low-severity footage is unavailable, and unsupported filter combinations show an explicit empty state. The full held-out results remain separate from these outcome-selected examples: fixed retry 36/36, DQN 19/36, and no recovery 16/36 disturbed-core successes. The interface preserves paired intervals and separate nominal and geometry results. It does not claim generalizable RL improvement.

## Understand the recording clock

Source clips are 20 Hz. Video frame index `t` shows observation frame `t+1`, after control `t`. Monitor score `t` uses information available before that control and appears at video time `t/20`. An evaluator onset at observation frame `f` appears at video time `(f-1)/20`. Primitive completion uses the same post-control convention.

For example, baseline grasp-failure onset frame 41 appears at video time 2.00s. The first alert is decision 42 at 2.10s. This is a missed advance detection, not a predictive alert. Native simulation frame times and video presentation timestamps differ by one control interval for post-control events.

## Watch the 60-second demo

The in-app demo and `rescue-lab/public/lab/demo/rescue-lab-60s.mp4` contain only the existing M9 videos. Pairing, scaling, captions, repeated clips, and labeled end-frame holds add presentation without generating new outcome footage. The final edit is exactly 60 seconds and 1,200 frames at 20 fps.

The sequence leads with fixed retry, compares DQN against fixed retry, shows a dropped-grasp recovery, retains a DQN success, explains a missed advance alert, and ends with the held-out counts and uncertainty. The DQN-success replay starts at source time 2.00s so the actual completed stack stays visible longer. The crop is labeled. Playback remains at its recorded speed.

The demo is silent. Burned captions remain visible in a standalone player. An English WebVTT track and text transcript accompany it. Native caption controls can toggle the additional caption track. The main inspector has labeled native controls, keyboard access, visible focus, a skip link, reduced-motion support, and a responsive layout. Desktop and 390-pixel mobile layouts were inspected. These checks do not constitute formal screen-reader certification.

## Reproduce the M10 assets

From the project root, export into a fresh M10 directory. These commands read M9 artifacts and do not start a simulator:

```powershell
.venv/Scripts/python.exe -B scripts/export_demo.py
.venv/Scripts/python.exe -B scripts/render_rescue_demo.py
```

The default export is `rescue-lab/public/lab`. Existing outputs are refused to protect provenance. Use a separate workspace or fresh `--output`, `--root`, and `--work` paths for another export. The video composer uses installed FFmpeg and Windows Segoe UI fonts for presentation graphics. Source clips retain their original bytes in the export.

Install the pinned frontend dependencies if needed, then run from `rescue-lab`:

```text
npm ci
npm test
npm run build
npm run preview -- --port 4173 --strictPort
```

The production bundle is `rescue-lab/dist`. Serve it over HTTP; opening the HTML directly from disk does not support the JSON fetches. The build uses relative URLs for static hosting. No upload, hosting configuration, or publication was performed.

Focused Python checks are in `tests/test_demo_export.py`. Node behavior checks are in `rescue-lab/tests/playback.test.mjs`. `rescue-lab/tests/browser-checks.mjs` accepts a documented CUA browser tab for production interaction checks. `scripts/check_rescue_lab.py` records final asset hashes, compares the public and production copies, checks source provenance, and verifies the protected-file snapshot.

## Evidence and boundaries

The completion receipt is [milestone10.json](../experiments/results/milestone10.json). It links export provenance, the demo edit list, focused test results, browser checks, screenshots, and preservation checks. The preservation snapshot checks 4,703 pre-existing files and the shared M9 source hashes. No shared evaluation or export interface was modified, so the conditional blast-radius workflow was not needed.

The Vite compiler ran once. Final presentation review clarified recorded-outcome labels, held the DQN success longer, versioned the media URLs, and fitted the static demo shell. Those static assets were synchronized with the production directory and checked byte for byte. M11 remains unstarted.
