# Page source

This folder builds Rescue Lab (`lab.html`) and Placement Archive (`experiment.html`).

```text
npm ci
npm run build
```

`npm run build` writes `build/`, then `publish.mjs` replaces `../dist/assets` and those two pages. Do not edit files in `../dist/assets` by hand.

- The home, You decide, Film, Study and Methods pages (`index.html`, `decide.html`, `film.html`, `study.html`, `research.html` in `../dist`) are written by hand. Their styles and scripts are in `../dist/field/shared-clock`. `npm test` compares their figures with the evidence files.
- `src/recording-index.json` lists the 35 recordings on the Placement Archive. `node recordings.mjs` writes it from the recording files, and `npm test` fails if the two differ.
- `render-m9/` made the six Rescue Lab clips in `../dist/field/m9`. `poses.py` turns the frozen joint angles into robot poses, `draw.mjs` draws them in the Experimental Lab's scene, and `check.py` compares the finished videos with the saved cube positions. None of them runs physics. `receipt.json`, beside the clips, lists what went in.
- `recovery-288/export.py` writes `../dist/study-288` from the raw 288-case recordings. It needs NumPy: `python -I export.py <study folder> <output folder>`. It keeps the joint angles and cube poses, rounded for the web, and runs no physics. `../dist/study-288/recount.json` is a copy of the data package's `expected.json`, and `npm test` fails if the site's figures differ from it.
- `recovery-600/export.py` writes `../dist/study-600` from the [published recordings](https://github.com/peeta-devaraj/FailGuard-missing-moves-data) of the 600-case study: `python -I export.py <data repository> <output folder>`. It needs NumPy, runs no physics, and keeps the 126 cases the fixed rule failed. `missing-moves-pair.jpg` and its narrow version are stills of the page's own replay, at the last recorded frames of the first case.
- After changing wording on a page, read it, then run `node refresh-copy.mjs` so `npm test` accepts the new text.
- `documents.mjs` turns the Markdown files in `../dist/reference` into readable pages. Run it with `npm run documents`.
- The source came from `fg-i2-refined`. An unmodified build of that source reproduced all 17 of its files byte for byte on 2026-12-22. Two later edits that had been made directly in the compiled files are now in `ProjectHeader.jsx` and `main.jsx`.
