# Step 1: component timings

Captures: 20261130T025123Z__wars-w1__rs-secondary-majority__r1, 20261130T025548Z__wars-w1__direct-27018-majority__r1, 20261130T030005Z__wars-w1__direct-27019-majority__r1, 20261130T030217Z__wars-w1__direct-27020-majority__r1, 20261130T030429Z__wars-wmaj__rs-primary-local__r1. 6,022 writes. Secondaries: 27018, 27019, 27020.

## Percentiles (ms after write sent)

```
                 count     10%     50%      90%      99%
t_in_capture_s  6022.0  12.084  60.283  108.402  119.286
ack             6022.0   0.152   0.223    8.756   12.757
C               6022.0   8.333   8.909   12.668   14.551
F_27018         6022.0   0.167   0.239    0.357    0.481
Ra_27018        6022.0   0.701   0.830    1.002    1.324
Rw_27018        6022.0   0.432   0.568    0.717    0.985
Rd_27018        6022.0   4.572   8.326   11.210   13.652
B_27018         6022.0   8.353   8.934   12.691   14.581
Vhi_27018       2406.0   8.952   9.966   13.494   18.534
Vlo_27018       2406.0   6.058   8.547   12.044   14.418
Lhi_27018          0.0     NaN     NaN      NaN      NaN
Llo_27018          0.0     NaN     NaN      NaN      NaN
F_27019         6022.0   0.166   0.238    0.358    0.489
Ra_27019        6022.0   0.697   0.828    1.007    1.325
Rw_27019        6022.0   0.430   0.568    0.722    0.973
Rd_27019        6022.0   4.568   8.383   10.753   13.647
B_27019         6022.0   8.351   8.936   12.689   14.557
Vhi_27019       2407.0   8.602   9.983   13.496   17.648
Vlo_27019       2407.0   6.446   8.538   12.442   14.430
Lhi_27019          0.0     NaN     NaN      NaN      NaN
Llo_27019          0.0     NaN     NaN      NaN      NaN
F_27020         6022.0   0.167   0.238    0.356    0.492
Ra_27020        6022.0   0.698   0.828    1.006    1.340
Rw_27020        6022.0   0.429   0.566    0.723    0.988
Rd_27020        6022.0   4.571   8.512   12.016   13.774
B_27020         6022.0   8.351   8.934   12.682   14.573
Vhi_27020       2408.0   8.705   9.965   13.500   17.414
Vlo_27020       2408.0   6.435   8.440   12.425   14.040
Lhi_27020          0.0     NaN     NaN      NaN      NaN
Llo_27020          0.0     NaN     NaN      NaN      NaN
d2              6022.0   4.743   8.525    9.474   12.891
slack           6022.0   0.072   0.122    4.119    4.687
```

## Independence (Spearman, same write)

```
component     a     b    n  spearman
        F 27018 27019 6022     0.708
       Rd 27018 27019 6022     0.017
        F 27018 27020 6022     0.690
       Rd 27018 27020 6022    -0.011
        F 27019 27020 6022     0.706
       Rd 27019 27020 6022    -0.033
```

If these are well above 0, PBS's independence assumption fails here and the model must resample whole per-write vectors.

## Sum check

```
{'share_C_after_d3': 0.0016605778811026237, 'ks_four_node_vs_C': 0.149973729657921, 'median_slack_ms': 0.12249999999999961, 'ks_joint_vs_C': 0.2681370308867486, 'ks_independent_vs_C': 0.3262370308867486}
```

KS distance between C measured and C rebuilt from the durable reports. Small for 'joint' means C is explained by the second durable report plus a fixed turnaround.
