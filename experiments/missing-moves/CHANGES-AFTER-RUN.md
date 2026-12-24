# What changed after the main run

24 December 2026. The pass marks, the run code, the analysis, every recorded outcome, every range and every pass or fail are as they were. Only the reporting changed.

## A departure from the plan

The plan allowed a run to be repeated only after a system error. The main run was split into three batches at the owner's request, and one planned stop cut off one run at step 188 (slot 5469). It was repeated from its start (slot 5470). The run's log calls planned stops "Stopped by the memory watchdog", because that is the only stop message the locked code has. `code/batch.py` sent the stop signals.

By the authors' account, only counts and errors were checked between batches. The files cannot prove that.

## Corrections after an outside audit

A separate AI tool audited the study after the run. It rebuilt the totals with its own code and got the same numbers. It asked for these corrections, and each was confirmed from the recordings before the text was changed.

1. With exact sensing, recovery waits until the simulator says the planned fault has fully struck. This is now explained.
2. The fault struck in different numbers of cases in different versions, and 17 of the 87 rescues repaired the policy before any fault. Both are now stated, with the gain for the other cases.
3. The dummy moves were described as "of the same length". They last a typical time, which usually differs from the move they replace.
4. The script was in control at the moment of success in 48 of the 87 rescues. This was not stated.
5. The pickup move sometimes shifts the target cube. This was not stated.
6. The timing result is for our own delay rule, not for slow reactions in general.
7. The repeated run is now called a departure from the plan. The locked text blamed "a system error", which was not true.
8. All six locked run files are now in `code/`.

The title and main sentence were also narrowed. The locked title was "Were missing moves the limit? A test on 100 new layouts". The locked sentence was "This is good evidence that missing moves were the limit in this task."

`recount.py` now also counts the figures behind points 2 to 6, under `after_the_run`. They were chosen after the results were known, so they carry no pass mark.

## Fingerprints (SHA-256)

| Reporting file | Locked before the run | Now |
|---|---|---|
| `report.py` | `8501c605089c91ec6270877860d1fbdac0de454ecdea011b6318ff336005f5cd` | `3625099469e3b249975c0e546e3fd6bc139ac282b581609efe4c9f3c4d1ee3fe` |
| `recount.py` | `1f1a3c328983ab089d90eb697560b6db797bc983ab2b4e4c92ba2f9687da171d` | `e457623dc830f87b539bfa6b12fa31d185e127b5520e36d3f96925518e8bd301` |
| `pack.py` | `0975e250dc8586d002ac254b4ad288d5c18cab1d05819009cb7ce2f68eb9594a` | `9b22319360b10125fb1aaf27e46ae726cbd236306cd10b5bd30f5612c872bec8` |
| `test_reporting.py` | `01166afacc44587c0ff7bc9260c424a7254d81f65a92ce5c57ee4ff53ae56368` | `956b8d026f78fafac2c69634dff42f85688192f4e2313e39c0a39f8cfd3eb103` |
