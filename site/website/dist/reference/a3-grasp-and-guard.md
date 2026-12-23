# A3 grasp flag, contact and the hold-geometry guard

The A3 pair shown on this site is `live-a945169e54dbdb9c`, recorded in FG-I1 on the Original surface with seed 61023. It supplies the film’s later-controller segment. A later FG-I6 run, `live-60c6dfc85cdf0529`, matches it frame for frame. The traces display observed poses on the native 20 Hz clock.

| Frame | Native grasp flag in both lanes | Finger-link separation | Cube below TCP | Cube drop during the preceding control | Logged finger–cube contacts during the preceding control |
| --- | --- | ---: | ---: | ---: | ---: |
| F46 | true | 37.37 mm | 0.17 mm | 0.05 mm | 10, both fingers during substeps 1–5 |
| F47 | false | 54.47 mm | 9.74 mm | 9.60 mm | 2, both fingers during substep 1 |
| F48 | true | 37.15 mm | 19.52 mm | 9.64 mm | 8, both fingers during substeps 2–5 |

The single 50 ms override at control 46 changed the closing jaw command from −1 to +1. The next control restored −1. Contact events are accumulated within each control. The native grasp flag is sampled at the resulting frame. At F48 the cube remained non-static and had moved down another 9.64 mm. The guarded lane recorded a 19.39 mm hold-offset error; the nominal lane terminated on hold geometry independently of the grasp flag.

The left lane contains no pose, control or measurement after F48. Its last pose remains visible and hatched while the right lane continues. It cannot establish whether the nominal arm would have retained or recovered the cube if stepping had continued. The guarded trajectory withdrew, reapproached after settling, restacked at F137 and held through the recorded retreat at F145.

This is the later demonstration controller at one placement. The frozen M9 benchmark assessed fixed retry, selected DQN and no recovery across 36 disturbed-core episodes. It used a separate detector and controller.

Open the [A3 recorder](/live?run=live-a945169e54dbdb9c), [download its sealed comparison](/api/pair/live-a945169e54dbdb9c), or return to [Methods](/research.html#a3-contact).

