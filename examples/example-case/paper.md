> **Synthetic demonstration input.** This note is written for the adapter's
> self-test and usage example. It is not a real publication, and its numbers are
> invented for the example. The skill treats every sentence below as the only
> permitted source of truth for the example run.

# A Lightweight Sensor-Fusion Workflow for Soil-Moisture Surveys

Authors: Example Author A, Example Author B — Example Institute (demo data)

## Abstract

We describe a lightweight sensor-fusion workflow that combines low-cost
capacitive probes with a single drone flight to survey soil moisture over small
agricultural plots. Across four plots and 240 probe readings, the workflow
reduced field time per hectare by 38% compared with a hand-held survey while
keeping root-mean-square error below 0.031 m3/m3. The workflow needs only two
calibration samples per plot and runs on a laptop. We discuss where the approach
is likely to fail, in particular on crusted or waterlogged surfaces, and we
release the processing script together with the derived tables.

## 1 Introduction

Soil-moisture surveys are a routine part of irrigation planning, yet they remain
labour intensive. A typical hand-held survey covers a hectare in roughly 90
minutes and produces a single depth profile per sampling point. Recent work has
shown that drone imagery can interpolate between points, but calibration remains
the bottleneck: without local calibration the retrieved values drift with soil
texture and surface roughness.

This note asks a narrow question: can a two-sample calibration, combined with one
drone flight, be accurate enough for irrigation scheduling on small plots? We
report a field comparison on four plots, with the hand-held survey treated as the
reference, and we publish the processing script so that the comparison can be
re-run.

## 2 Methods

We installed four plots of 0.25 hectare each on a single farm. Each plot received
240 probe readings on a 5 m grid at two depths (5 cm and 20 cm), collected with a
commercial capacitance probe. Directly after each survey we flew a fixed-wing
drone at 60 m above ground with a multispectral camera, and we recorded the
surface temperature with a handheld infrared thermometer at every twentieth grid
point.

Calibration used two samples per plot, taken at the plot corners and measured
gravimetrically. The processing script fits a per-plot linear model that maps the
normalised difference vegetation index and the surface temperature to volumetric
water content. We deliberately kept the model linear so that the two calibration
samples remain identifiable; no additional tuning was applied.

## 3 Results

The fused estimate tracked the probe reference across all four plots. Root mean
square error was 0.028 m3/m3 at 5 cm depth and 0.031 m3/m3 at 20 cm depth, and
the bias stayed below 0.004 m3/m3 in every plot. Field time fell from 92 minutes
per hectare to 57 minutes per hectare, a reduction of 38%, because the drone
flight replaced two thirds of the walking transects.

Figure 1. Scatter plot of fused volumetric water content against the probe
reference for all four plots; the dashed line marks the 1:1 agreement and the
shaded band marks the 0.03 m3/m3 tolerance.

Figure 2. Field time per hectare for the hand-held survey and the fused workflow,
split by plot; error bars show the spread over three repetitions.

Table 1. Per-plot agreement between the fused estimate and the probe reference.
RMSE is reported in m3/m3 and bias in m3/m3.

| plot | readings | RMSE | bias |
|-|-|-|-|
| A | 60 | 0.027 | 0.002 |
| B | 60 | 0.030 | -0.003 |
| C | 60 | 0.031 | 0.004 |
| D | 60 | 0.028 | 0.001 |

## 4 Discussion

The workflow met the accuracy target we set for irrigation scheduling, and it did
so without per-plot retuning. Two factors appear to matter. First, the
temperature channel carries most of the information about surface crusting, which
is the failure mode of purely optical retrievals. Second, keeping the calibration
to two samples forced a simple model, and the simple model generalised better
than a richer fit that we tried during pilot work.

The result should not be read as a general claim about drone-based moisture
retrieval. All four plots sit within one field, the campaign lasted three weeks,
and the reference probe itself carries an uncertainty of about 0.02 m3/m3, which
is the same order as the reported differences between plots.

## 5 Limitations

The comparison is limited to a single farm and a single season. Crusted surfaces
after heavy rain were under-represented: only two survey days followed rainfall
above 10 mm, so the retrieval may degrade there. The linear model also assumes
that the vegetation index and temperature enter additively; on plots with partial
canopy cover this assumption is questionable. Finally, the drone flight requires
a wind speed below 8 m/s, which excluded four candidate days.

## 6 Conclusion

A two-sample calibration with one drone flight reduced field time by 38% while
holding root-mean-square error near 0.03 m3/m3 on four small plots. The approach
is cheap, reproducible and script-driven, and its main open question is behaviour
on crusted and waterlogged surfaces, which the next campaign will target with a
denser rainfall sampling design.
