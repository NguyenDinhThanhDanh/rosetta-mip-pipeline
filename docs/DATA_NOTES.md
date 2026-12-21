# Data notes: RPC-MIP electron density (level 5)

Every statement below was checked against the PDS3 label files (`.LBL`), the
column format file (`MIP_DENSITY.FMT`) and the LPC2E user guide
(*User Guide to the RPC-MIP Science Datasets in the ESA's PSA*,
RPC-MIP-UG-LPC2E, issue 1.7, 2019-08-31, cited below as **UG**).
Points that needed a decision are marked **DECIDED** in section 7, with the
decision taken and why.

## 1. Dataset

| Item | Value | Source |
|---|---|---|
| Dataset ID | `RO-C-RPCMIP-5-PRL-V1.0` | label `DATA_SET_ID` |
| Dataset name | `ROSETTA-ORBITER 67P RPCMIP 5 PRL V1.0` | label `DATA_SET_NAME` |
| Processing level | 5 (derived data) | label `PROCESSING_LEVEL_ID`, `PRODUCT_TYPE = DDR`; UG §7 table of levels |
| Mission phase | PRELANDING (PRL3 sub-phase: 2014-10-16 to 2014-11-18) | label `MISSION_PHASE_NAME`; UG appendix A.4 |
| Producer | LPC2E (CNRS) | label `PRODUCER_ID` |
| Product creation | 2019-09-16 | label `PRODUCT_CREATION_TIME` |
| Archive | NASA PDS-SBN mirror of ESA PSA | `data/sources.txt` |

## 2. Files used

| File | Rows | START_TIME (UTC) | STOP_TIME (UTC) |
|---|---|---|---|
| `RPCMIPS5DXX1411011707_00000` | 1 | 2014-11-01T17:07:48.961 | 2014-11-01T17:07:48.961 |
| `RPCMIPS5DXX1411090405_01193` | 4106 | 2014-11-09T04:05:57.309 | 2014-11-09T23:59:54.632 |
| `RPCMIPS5DXX1411100000_01141` | 2006 | 2014-11-10T00:00:05.332 | 2014-11-10T19:01:25.220 |
| `RPCMIPS5DXX1411120330_00920` | 2039 | 2014-11-12T03:30:45.259 | 2014-11-12T18:50:45.412 |

**File naming** (UG §7, Table 5): `RPCMIPS5DXXyymmddhhmn_xxxxx.TAB`, where
`yymmddhhmn` is the start of observation and `xxxxx` the duration in minutes.
L5 products are daily files (UG §7). Checked: start + duration matches
STOP_TIME for every file (e.g. 04:05 + 1193 min = 23:58).

Names in the labels are upper case; the files on the SBN mirror are lower case.
The reader must match file names case-insensitively.

## 3. File format

- PDS3, detached label. Each `.LBL` points to its table with
  `^DENSITY_TABLE = ("<FILE>.TAB", 1 <BYTES>)`.
- The column definitions are **not** in the `.LBL`: the table object says
  `^STRUCTURE = "MIP_DENSITY.FMT"`. That file lives in the dataset's
  `label/` folder (UG §7: "These objects are stored as FMT files and can be
  found in the LABEL directory"):
  `https://pdssbn.astro.umd.edu/holdings/ro-c-rpcmip-5-prl-v1.0/label/mip_density.fmt`.
  The label parser therefore has to follow `^STRUCTURE` and read this file.
- `RECORD_TYPE = FIXED_LENGTH`, `RECORD_BYTES = ROW_BYTES = 128`,
  `INTERCHANGE_FORMAT = ASCII`, `COLUMNS = 11`.
- **Fixed-width**, not delimited. Checked on all files: size is an exact
  multiple of 128 and every record ends with CR LF (bytes 127–128).
- Character columns are wrapped in double quotes. `START_BYTE`/`BYTES` in the
  FMT point *inside* the quotes, so slicing by byte position gives the value
  without quotes (but with trailing spaces, to strip).
- `FILE_RECORDS` and `ROWS` in the label equal the actual number of rows in
  every file. The reader should check this and fail if not.
- Times are written `YYYY-MM-DDThh:mm:ss.sss`, every part at full width, and
  the tables are pure ASCII. Both were checked on all files used, MIP and
  cross-calibrated. The reader refuses any other time layout and any
  non-ASCII byte.

## 4. Columns (from `MIP_DENSITY.FMT`)

Byte positions are 1-based, as in PDS.

| # | Name | Type | Bytes | Unit | Meaning (FMT `DESCRIPTION`) |
|---|---|---|---|---|---|
| 1 | `ELECTRON_DENSITY_UTC_TIME` | TIME | 1–23 | – | UTC time of the density, `YYYY-MM-DDThh:mm:ss.sss` |
| 2 | `DELTA_TIME` | ASCII_REAL F5.3 | 25–29 | s | Half the on-board acquisition duration |
| 3 | `ELECTRON_DENSITY` | ASCII_REAL F9.2 | 31–39 | cm⁻³ | Plasma electron density |
| 4 | `UNCERTAINTY_ELECTRON_DENSITY` | ASCII_REAL F9.2 | 41–49 | cm⁻³ | Estimated uncertainty of the density |
| 5 | `QUALITY_SNR` | ASCII_REAL F4.2 | 51–54 | – | Quality of the plasma-frequency signature, 0 (worst) to 1 (best) |
| 6 | `QUALITY_SPECTRUM` | ASCII_REAL F4.2 | 56–59 | – | Spectrum complexity quality, 0 (worst) to 1 (best) |
| 7 | `DETECTION_RATE` | ASCII_REAL F4.2 | 61–64 | – | Detection rate in a 320 s (10 cycles) window centred on the value, 0 to 1 |
| 8 | `SPECTRUM_UTC_TIME` | TIME | 66–88 | – | UTC **start** time of the spectrum used |
| 9 | `INSTRUMENT_MODE` | CHARACTER A14 | 91–104 | – | Instrument mode (LDL, SDL) |
| 10 | `TRANSMISSION_LEVEL` | CHARACTER A4 | 108–111 | – | Transmission level (Full, 1/2, 1/4, 1/8) |
| 11 | `TMRATE` | CHARACTER A11 | 115–125 | – | Telemetry rate (Normal rate, Burst rate) |

User-guide sections: column list in UG §8.7.1 (pp. 30–31); quality indexes
in UG §9.2 (p. 34); caveats on the density in UG §9.7 (p. 39).

**Timestamps.** UTC (label and UG §7 "time standards"), written without a
`Z`. We parse them as UTC. Column 1 is the centre of the acquisition and
column 8 the start (UG §8.7.1): column 1 = column 8 + `DELTA_TIME`.
Checked on all 8152 rows: true to the millisecond. Column 1 is the time index.

## 5. Missing values and flags

- **No `MISSING_CONSTANT`** is defined anywhere: not in the labels, not in
  the FMT. No fill value (such as -999 or 9999) appears in the data. A missing
  density simply means no row (UG §9.7: density cannot always be retrieved).
  So "replace missing constants with NaN" will be a no-op on this dataset; the
  code still supports `MISSING_CONSTANT` in case a label defines one.
- **No binary quality flag.** L5 has three continuous quality indexes
  (columns 5–7), normalised 0–1 (UG §9.2). The UG asks users to "always
  consider" them but **gives no threshold**.

## 6. What the data actually contains (profiling of the four files)

| Check | Result |
|---|---|
| Duplicate timestamps | 0 |
| Non-monotonic timestamps | 0 |
| Negative density or uncertainty | 0 |
| Density range | 19.38 to 1153.60 cm⁻³ |
| `INSTRUMENT_MODE` values | `LDL FULL`, `LDL WINDOW`, `SDL_AntiPhased` |
| `TRANSMISSION_LEVEL` values | `1/2`, `FULL` |
| `TMRATE` values | `Normal rate`, `Burst rate`, `Minimum` |
| `DELTA_TIME` values | 3.010, 2.875, 0.400, 0.375 s |
| `QUALITY_SNR`, `QUALITY_SPECTRUM` | within 0–1 |
| `DETECTION_RATE` | 0.00 to **1.76** (see below) |

## 7. Disagreements and decisions

1. **DECIDED: `DETECTION_RATE` above 1.** The FMT and UG §9.2 say 0 to 1, but
   318 rows have values up to 1.76. They are *exactly* the 318
   `Burst rate` rows (file `..1411120330_00920`, 2014-11-12 09:02:58 to
   09:12:29): all 318 are between 1.44 and 1.76, while `Normal rate` rows
   never go above 1.00. So the values above 1 come with burst mode, which
   takes a point about 8 times more often (median step 1.33 s, against
   10.65 s in Normal rate). But a simple point count does not reproduce the
   values: in a 320 s window there are about 25 densities in Normal rate
   (index at most 1) and about 170 in Burst rate (index only about 1.6).
   How the index is normalised **is not stated in the UG**, so the cause
   stays open. Options: (a) keep the rows and just report them,
   (b) flag them as "out of documented range" without removing them,
   (c) remove them.
   **Decision: (b).** Rows are kept; any quality index outside 0–1 is
   flagged and counted in the cleaning report.
2. **DECIDED: quality thresholds.** The UG gives no threshold, so we do
   **not** filter on `QUALITY_SNR`, `QUALITY_SPECTRUM` or `DETECTION_RATE`.
   The indexes are kept in the output so a user can filter later.
3. **`TMRATE = "Minimum"`** appears in 2 rows (2014-11-09, last minutes of
   the day) but the FMT lists only Normal and Burst. The UG does document a
   minimum telemetry rate (appendix A.3.1), so the value is real; the FMT
   description is just incomplete. No action proposed.
4. **`INSTRUMENT_MODE`** holds mode + sub-mode (`LDL FULL`, `LDL WINDOW`,
   `SDL_AntiPhased`), more than the "LDL, SDL" of the FMT. Consistent with the
   UG (§4.1). No action proposed.
5. **DECIDED: file `..1411011707_00000`** holds one single SDL measurement
   (duration 0 min). Valid, but almost useless for a time-series plot.
   **Decision: kept**, as a real edge case: a one-row file must load, clean
   and resample like any other. It shows as a lone point on 2014-11-01 in
   the plot.
6. **LDL upper limit.** UG §9.7: in LDL mode the instrument cannot retrieve
   densities above about 350 cm⁻³. The max LDL density here is 315 cm⁻³, so it
   is consistent, but it means high-density periods are *missing*, not low.
   UG §9.7 also warns that a blind time-windowed average can therefore be
   biased. The README should say this about the resampled mean.

## 8. Physically impossible values

The only rule that needs no physics interpretation: density ≤ 0 and
uncertainty < 0 are impossible. None in these files. No other range checks
(upper bounds, etc.) are proposed, to avoid inventing physics.

## 9. Cross-calibrated MIP/LAP density (used only for the comparison)

Checked against the labels, `MIPLAP_PLASMA_DENSITY.FMT`, the dataset catalog
(`catalog/dataset.cat`) and the *RPCMIP/RPCLAP Cross-Calibration Report*
(RPCMIP_RPCLAP_CROSSCAL_REPORT, issue 1.1, 2019-08-31, cited below as
**CCR**).

### 9.1 Dataset and coverage

| Item | Value | Source |
|---|---|---|
| Dataset ID | `RO-C-RPCMIP/RPCLAP-5-PRL-V1.0` (archive folder `ro-c-rpcmip_rpclap-5-prl-v1.0`) | label `DATA_SET_ID` |
| Processing level | 5 (derived), `PRODUCT_TYPE = DDR` | label |
| Producer | LPC2E, from RPC-MIP and RPC-LAP inputs | label `PRODUCER_ID`, `CALIBRATION_SOURCE_ID` |
| Coverage | 2014-09-20T11:11:00.171 to 2014-10-25T14:59:59.141 | `dataset.cat` `START_TIME`, `STOP_TIME` |

**The cross-calibrated dataset covers 2014-09-20 to 2014-10-25 only, so the
comparison uses the 6 days present in both datasets: 20, 22 and 23 September
and 1, 9 and 25 October 2014. The November files of section 2 are not
compared.** The MIP files for those 6 days come from the same dataset as
section 1 (`RO-C-RPCMIP-5-PRL-V1.0`) and are listed in
`data/sources_compare_mip.txt`; the cross-calibrated files are in
`data/sources_crosscal.txt`.

| Cross-calibrated file | Rows | First time (UTC) | Last time (UTC) |
|---|---|---|---|
| `RPCMIPLAPS51409201111_00220` | 18226 | 2014-09-20T11:11:00.171 | 2014-09-20T14:51:59.248 |
| `RPCMIPLAPS51409221424_00392` | 8879 | 2014-09-22T14:24:01.463 | 2014-09-22T20:57:00.599 |
| `RPCMIPLAPS51409231007_00449` | 16556 | 2014-09-23T10:07:42.774 | 2014-09-23T17:36:58.963 |
| `RPCMIPLAPS51410011406_00469` | 19955 | 2014-10-01T14:06:00.364 | 2014-10-01T21:55:56.802 |
| `RPCMIPLAPS51410091110_00647` | 29210 | 2014-10-09T11:10:00.036 | 2014-10-09T21:57:11.550 |
| `RPCMIPLAPS51410251315_00104` | 10791 | 2014-10-25T13:15:00.122 | 2014-10-25T14:59:59.141 |

File naming as for MIP (UG Table 5): `RPCMIPLAPS5yymmddhhmn_xxxxx`, start
time and duration in minutes. Unlike MIP, files are not daily: one file per
RPC-LAP macro session (CCR §7.2).

### 9.2 Format

Same layout as the MIP files (section 3): detached PDS3 label, pointer
`^PLASMA_DENSITY_TABLE = ("<FILE>.TAB", 1 <BYTES>)`, columns in
`^STRUCTURE = "MIPLAP_PLASMA_DENSITY.FMT"` (dataset `label/` folder),
`RECORD_TYPE = FIXED_LENGTH`, 97 bytes per row including CR LF, quoted
character columns. Checked on all 6 files: size = rows × 97, every row ends
with CR LF, `ROWS` matches the data.

Two label features not met in the MIP labels needed a small parser extension
(`mip/label.py`, with fixtures and tests):

- a set of values in braces spanning two lines
  (`DATA_SET_PARAMETER_NAME = {"PLASMA DENSITY", "ELECTRON DENSITY",` ...);
- a description containing an unmatched `)` inside its quoted text
  (`MIP_MODE`: "... LDL_Full, LDL_Window)").

### 9.3 Columns (from `MIPLAP_PLASMA_DENSITY.FMT`)

| # | Name | Type | Bytes | Unit | Meaning (FMT `DESCRIPTION`) |
|---|---|---|---|---|---|
| 1 | `PLASMA_DENSITY_UTC_TIME` | TIME | 1–23 | – | UTC time of the density, `YYYY-MM-DDThh:mm:ss.sss` |
| 2 | `DELTA_TIME` | ASCII_REAL F6.4 | 25–30 | s | Estimated uncertainty of the time |
| 3 | `PLASMA_DENSITY` | ASCII_REAL F9.2 | 32–40 | cm⁻³ | Plasma density |
| 4 | `UNCERTAINTY_PLASMA_DENSITY` | ASCII_REAL F9.2 | 42–50 | cm⁻³ | Estimated uncertainty of the density |
| 5 | `QUALITY` | ASCII_REAL F4.2 | 52–55 | – | Quality of the cross-calibration, 0 (worst) to 1 (best) |
| 6 | `LAP_MODE` | CHARACTER A2 | 58–59 | – | RPC-LAP input: I1, I2 (ion current), V1, V2 (floating potential) |
| 7 | `LAP_MACRO` | ASCII_INTEGER I3 | 62–64 | – | RPC-LAP macro ID |
| 8 | `MIP_MODE` | CHARACTER A14 | 67–80 | – | RPC-MIP mode: SDL_E1, SDL_E2, SDL_Phased, SDL_AntiPhased, LDL_Full, LDL_Window |
| 9 | `MIP_TMRATE` | CHARACTER A11 | 84–94 | – | RPC-MIP telemetry rate |

Differences from the MIP columns that matter for the comparison:

- **`DELTA_TIME` does not mean the same thing.** In MIP it is half the
  acquisition time; here it is half the delay between two RPC-LAP
  measurements (CCR §4.4.4). It is not used.
- **Mode names are spelled differently**: `LDL_Full` here, `LDL FULL` in MIP.
  Only the `LDL` / `SDL` prefix can be compared between the two datasets.
- **One quality index** instead of three. CCR §4.4.3 defines it from the
  number of MIP densities used in each fitting window (range 0.1 to 1).
- **Timestamps are RPC-LAP times** (CCR §7.1): about one value every 0.55 s,
  against one every 10–30 s for MIP.

### 9.4 Missing values and profiling

No `MISSING_CONSTANT` in the labels or the FMT, and no fill value in the data.

| Check | Result (all 6 files, 103,617 rows) |
|---|---|
| Duplicate / non-monotonic timestamps | 0 / 0 |
| Density | 0.31 to 513.06 cm⁻³, none ≤ 0 |
| Uncertainty | 0.03 to 152.73 cm⁻³, none < 0 |
| `QUALITY` | 0.10 to 0.75, never outside 0–1 |
| Time step | median 0.554 s; gaps of up to about 6 h inside a file (CCR §7.2: files are not evenly spaced) |
| `LAP_MODE`, `LAP_MACRO` | `I1` and `803` in every row |
| `MIP_MODE`, `MIP_TMRATE` | `LDL_Full` and `Normal rate` in every row |

Macro 803 is one of the RPC-LAP macros used with MIP in LDL mode (CCR §2.4
table); in LDL mode LAP probe 2 is the MIP transmitter, so only probe 1
(`I1`) is available. So on these 6 days the cross-calibrated density was
derived only from MIP LDL densities.

### 9.5 The two series are not independent

The cross-calibrated density is RPC-LAP data **fitted to the MIP densities**:

- MIP L5 densities "are used as reference values" in the derivation
  (CCR §2.1);
- only MIP points with `QUALITY_SNR × QUALITY_SPECTRUM ≥ 0.3` are used
  (CCR §4.1);
- the fit is done in 20-minute windows overlapping by 10 minutes, and only
  where there are at least 10 simultaneous MIP and LAP points (CCR §4.3.3).

So agreement between MIP and the cross-calibrated density is partly built
in. The comparison is a consistency check between two published products,
not an independent validation of MIP.

Two more points from CCR §7.2 that affect how results can be read:

- the cross-calibrated density can extend beyond MIP's measurable range (for
  example above about 350 cm⁻³ in LDL mode), where there is no MIP point to
  compare with;
- in that situation its `QUALITY` is lowered artificially, and "applying
  filters based on quality indexes can be misleading". This supports the
  section 7 decision not to filter on quality.

Related to section 7, point 1: CCR §4.4.3 says the cross-calibration
quality is normalised by the theoretical number of MIP densities in Normal
mode, so it "can be higher than 1" when burst-mode MIP data are used
(capped at 1 there). MIP's `DETECTION_RATE` above 1 may come from a
similar normalisation, but the user guide does not say so, and section 7
shows that a simple point count does not reproduce its values.

### 9.6 The MIP files for the same 6 days

Same dataset, format and columns as sections 1–4; read with no change to the
reader.

| MIP file | Rows | First time (UTC) | Last time (UTC) |
|---|---|---|---|
| `RPCMIPS5DXX1409201031_00527` | 2040 | 2014-09-20T10:31:21.187 | 2014-09-20T19:18:49.197 |
| `RPCMIPS5DXX1409221005_00651` | 2923 | 2014-09-22T10:05:55.943 | 2014-09-22T20:57:50.606 |
| `RPCMIPS5DXX1409231005_00802` | 1846 | 2014-09-23T10:05:55.972 | 2014-09-23T23:28:35.853 |
| `RPCMIPS5DXX1410011005_00711` | 1807 | 2014-10-01T10:05:56.201 | 2014-10-01T21:57:13.515 |
| `RPCMIPS5DXX1410091005_00711` | 2895 | 2014-10-09T10:05:56.429 | 2014-10-09T21:57:13.744 |
| `RPCMIPS5DXX1410250906_00890` | 4195 | 2014-10-25T09:06:23.536 | 2014-10-25T23:57:14.203 |

15,706 rows: no duplicate or non-monotonic timestamps, density 9.85 to
315.48 cm⁻³, all `Normal rate`, no `DETECTION_RATE` above 1. Every row is
`LDL FULL` except one `SDL_AntiPhased` row (2014-09-23T23:28:35.853), which
falls after the cross-calibrated file of that day ends (17:36:58). **So every
MIP point that overlaps the cross-calibrated data is in LDL mode**: a split by
mode will have an LDL group only on these days.
