# Predictor: does the component model reproduce the measurements?

Inputs: 4,619 w:1 writes from 4 captures (baseline and warmup writes removed). Constants: turnaround 0.073 ms, broadcast 0.013 ms, client offset 0.016 ms. Seed 1.

## Stale rate

Measured in October: **8.79%**. No input comes from those runs. `run_p2.5` and `run_p97.5` bound a single simulated run; the capture columns give the prediction built from one capture alone.

| variant | predicted | run_p2.5 | run_p97.5 | lowest_capture | highest_capture |
|---|---|---|---|---|---|
| primary absent | 9.11% | 8.90% | 9.34% | 8.93% | 9.22% |
| primary absent, independent secondaries | 9.16% | 8.99% | 9.37% | 9.11% | 9.24% |
| primary flushes like a secondary | 7.88% | 7.67% | 8.08% | 7.77% | 7.92% |
| primary instant | 7.20% | 7.03% | 7.40% | 7.07% | 7.26% |
| primary absent, constants set to 0 | 9.01% |  |  |  |  |

| when | run_id | captured | reads | stale_rate |
|---|---|---|---|---|
| October | 20261019T031041Z__threaded-w1__rs-secondary-majority__r1 | False | 229,631 | 9.11% |
| October | 20261019T033950Z__threaded-w1__rs-secondary-majority__r2 | False | 228,798 | 8.46% |
| November | 20261130T025135Z__wars-w1__rs-secondary-majority__r1 | True | 226,508 | 8.91% |
| November | 20261130T025343Z__wars-w1__rs-secondary-majority__r1 | False | 224,882 | 8.72% |
| November | 20261130T025553Z__wars-w1__direct-27018-majority__r1 | True | 226,741 | 8.94% |
| November | 20261130T030010Z__wars-w1__direct-27019-majority__r1 | True | 227,424 | 9.26% |
| November | 20261130T030222Z__wars-w1__direct-27020-majority__r1 | True | 228,164 | 9.23% |

## Commit times

For w:1 each capture is simulated from the other three, then averaged. For w:majority the inputs are the w:1 captures.

Write by write, without resampling, C falls within 0.2 ms of the slowest secondary's durable report plus the turnaround in 99.3% of w:1 writes. Two measured w:1 captures differ from each other by a KS distance of 0.062 to 0.216, which is the scale to read `ks` against.

| write | variant | ks | measured_mean | simulated_mean | measured_p50 | simulated_p50 | measured_p90 | simulated_p90 |
|---|---|---|---|---|---|---|---|---|
| w:1 | primary absent | 0.130 | 9.711 | 9.719 | 8.983 | 8.998 | 12.698 | 12.721 |
| w:1 | primary absent, independent secondaries | 0.147 | 9.711 | 9.774 | 8.983 | 9.140 | 12.698 | 12.767 |
| w:1 | primary flushes like a secondary | 0.299 | 9.711 | 8.480 | 8.983 | 8.724 | 12.698 | 9.793 |
| w:1 | primary instant | 0.365 | 9.711 | 7.793 | 8.983 | 8.558 | 12.698 | 9.479 |
| w:majority | primary absent | 0.305 | 9.009 | 9.714 | 8.697 | 9.005 | 12.413 | 12.719 |
| w:majority | primary absent, independent secondaries | 0.376 | 9.009 | 9.758 | 8.697 | 9.140 | 12.413 | 12.762 |
| w:majority | primary flushes like a secondary | 0.179 | 9.009 | 8.481 | 8.697 | 8.722 | 12.413 | 9.805 |
| w:majority | primary instant | 0.325 | 9.009 | 7.803 | 8.697 | 8.565 | 12.413 | 9.496 |

## Visibility curves against October

Bounds as in Step 0, produced by the same code from the simulated read log.

The two October runs differ from each other by a KS distance of 0.166 (lo) and 0.163 (hi).

`late` is the share of writes above 11 ms, i.e. decided by the late flush tick. KS alone barely separates the primary assumptions here; the late share and p90 do.

| variant | bound | ks | measured_p50 | simulated_p50 | measured_p90 | simulated_p90 | measured_late | simulated_late |
|---|---|---|---|---|---|---|---|---|
| primary absent | lo | 0.222 | 8.452 | 8.790 | 12.444 | 12.511 | 0.240 | 0.230 |
| primary absent | hi | 0.210 | 9.210 | 9.539 | 13.099 | 13.188 | 0.256 | 0.252 |
| primary absent, independent secondaries | lo | 0.306 | 8.452 | 8.867 | 12.444 | 12.635 | 0.240 | 0.233 |
| primary absent, independent secondaries | hi | 0.304 | 9.210 | 9.553 | 13.099 | 13.308 | 0.256 | 0.266 |
| primary flushes like a secondary | lo | 0.239 | 8.452 | 8.439 | 12.444 | 9.483 | 0.240 | 0.035 |
| primary flushes like a secondary | hi | 0.202 | 9.210 | 9.126 | 13.099 | 10.454 | 0.256 | 0.065 |
| primary instant | lo | 0.317 | 8.452 | 8.390 | 12.444 | 9.290 | 0.240 | 0.022 |
| primary instant | hi | 0.285 | 9.210 | 9.046 | 13.099 | 10.058 | 0.256 | 0.042 |

Each rs-secondary-majority w:1 run on its own:

| run | lo_p25 | lo_p50 | lo_p75 | lo_p90 | hi_p25 | hi_p50 | hi_p75 | hi_p90 | hi_late | ks_lo_vs_simulated |
|---|---|---|---|---|---|---|---|---|---|---|
| 20261019T031041Z__threaded-w1__rs-secondary-majority__r1 | 8.375 | 8.448 | 11.946 | 12.447 | 9.032 | 9.130 | 12.597 | 13.104 | 0.338 | 0.250 |
| 20261019T033950Z__threaded-w1__rs-secondary-majority__r2 | 8.427 | 8.575 | 9.265 | 12.327 | 9.089 | 9.240 | 10.035 | 13.044 | 0.175 | 0.194 |
| 20261130T025135Z__wars-w1__rs-secondary-majority__r1 | 8.440 | 8.940 | 9.563 | 12.440 | 9.153 | 9.641 | 10.431 | 13.199 | 0.198 | 0.171 |
| 20261130T025343Z__wars-w1__rs-secondary-majority__r1 | 8.438 | 8.933 | 9.440 | 12.426 | 9.130 | 9.622 | 10.281 | 13.118 | 0.184 | 0.132 |

## Inputs by capture

| capture | writes | d2_mean | d3_mean | C_mean | ack_mean | client_offset |
|---|---|---|---|---|---|---|
| 20261130T025123Z__wars-w1__rs-secondary-majority__r1 | 1156 | 7.818 | 9.514 | 9.598 | 0.750 | nan |
| 20261130T025548Z__wars-w1__direct-27018-majority__r1 | 1154 | 7.782 | 9.537 | 9.613 | 0.701 | 0.020 |
| 20261130T030005Z__wars-w1__direct-27019-majority__r1 | 1154 | 7.656 | 9.805 | 9.868 | 0.687 | 0.014 |
| 20261130T030217Z__wars-w1__direct-27020-majority__r1 | 1155 | 7.646 | 9.719 | 9.764 | 0.587 | 0.015 |
| 20261130T030429Z__wars-wmaj__rs-primary-local__r1 | 1153 | 8.218 | 10.216 | 9.009 | 9.498 | nan |

## What is and is not independent here

- The turnaround and broadcast constants are medians of measured C and B. The row with them set to 0 shows how little they matter.
- That the primary is absent under w:1 was first noticed in these same November captures. So the November commit times are a consistency check. The October runs are the real test.
- Report times are measured, not predicted: the model takes the flush timing as given and derives commit, visibility and staleness.
