## #32

Thread: `6a9f147df8b09d6399000001`

tribhi — 07/09/2026, 20:46:05

better: is limited by speed of movement of the probes internal stage

## #33

Thread: `6a9f14ce94e45c1c4b000001`

tribhi — 07/09/2026, 20:47:26

Talk a little more about the Use of Terahertz, clinical side. The robotics audience has probably never heard of this. Explain the application and get them excited about it

## #34

Thread: `6a9f1c31229e8b0cab000001`

tribhi — 07/09/2026, 21:18:57

Unclear and unwarranted here. you can explain in methods just big picture in the abstract

## #35

Thread: `6a9f1c9ad989bc538d000001`

tribhi — 07/09/2026, 21:20:42

If we predict an air-gap reliably, we do an early stop and make the correction in probe position based on the predicted air-gap location.

## #36

Thread: `6a9f1f3e633ec91e03000001`

tribhi — 07/09/2026, 21:31:58

We successfullly corrected with the early x% of of times.

## #37

Thread: `6a9f1f5ea59c781091000001`

tribhi — 07/09/2026, 21:32:31

We reuced scan time by x%

## #38

Thread: `6a9f1f7267c87802b9000001`

tribhi — 07/09/2026, 21:32:50

Unnecessary

## #39

Thread: `6a9f201e9aa6fa6ee8000001`

tribhi — 07/09/2026, 21:35:42

Add another sentence about the application maybe with the correct citations. Say that it is heavily studied in so-and-so field and promising clinical data etc.

## #40

Thread: `6a9f2067049cf86187000001`

tribhi — 07/09/2026, 21:36:56

The sensor is a contact based sensor sensor and need very good cntact with eskin to give meaning data.
It is sensititive to air gaps etc. so we need to make sure it is help properly or somethings. then go into the rest

## #41

Thread: `6a9f20c3e1c2dd472e000001`

tribhi — 07/09/2026, 21:38:27

Still reads AI generated. Picobot adresses these by using aporbe attached to a medcal Kuka lbr arm. Then explain the rest and cite

## #42

Thread: `6a9f20e8c413605624000001`

tribhi — 07/09/2026, 21:39:05

Still a little unclear. What is a normal contact force?

## #43

Thread: `6a9f217a1b3f566488000001`

tribhi — 07/09/2026, 21:41:30

Explain the full pipeline. The surgeon marks the area of interest, then you do claibration reading whatever. Then you calculate surface normal from the RGB D data. Then go into our main point that it is not sufficient to just use the surface normal. We even tried the force sensorr, then describe the force sensor and find other works, not necesaarily picobot that use this force sensor to do the correction. But then say our setup was too sensitive for the simple force based correction so we had to use it as prior and use the Thz sensor instead.

## #44

Thread: `6a9f2d55e2d1bc32e6000001`

tribhi — 07/09/2026, 22:32:05

No this needs a major rewrite. The idea is correct but break it down. Contribution one is a prediction and early stop piplein. And two is the feedback control to close the gap, that reduces the time for a scan by x%.
Previous work you do not develop, you can say in the setup about the markeless stuff and other engineering work done for the setup.

## #45

Thread: `6a9f2daf3897294620000001`

tribhi — 07/09/2026, 22:33:35

Rewrite, say we do quantitatve evaluation on x hospital bed setup, as well as test the deployment on two human particiapnts. Seprately we test the prediction piepline on real data collected in the hospital

