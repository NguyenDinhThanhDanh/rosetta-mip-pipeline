# Rosetta RPC-MIP data pipeline

A small Python pipeline that loads, validates, cleans, resamples and plots
electron density data from the Rosetta RPC-MIP mutual impedance probe.
Each run records its inputs, parameters and cleaning results in a
provenance file, so every output can be traced back to its sources.
A second run compares MIP with the cross-calibrated MIP/LAP density on the
days both datasets cover. An optional C++ reader does the reading about 40
times faster, and tests check that it gives exactly the same results.

## Why I built it

I'm a software developer coming from C/C++ and Java, mostly on production systems where data has to be right: pharmaceutical manufacturing and lottery winnings. I built this to learn Python's data stack (pandas, NumPy, matplotlib) on real scientific data rather than tutorials, and to see how habits from regulated environments (validation, traceability, tests) carry over to instrument data.

Rosetta's RPC-MIP electron density was a good fit: public, well documented, and messy enough to be interesting, with gaps, a one-row file, and a quality index that goes outside its documented range.

## Data source

- **Dataset:** `RO-C-RPCMIP-5-PRL-V1.0`, RPC-MIP derived electron density
  (level 5), prelanding phase. The files used are 1, 9, 10 and 12 November
  2014, listed in [`data/sources.txt`](data/sources.txt).
- **Archive:** ESA [Planetary Science Archive](https://psa.esa.int), mirrored by
  the NASA PDS Small Bodies Node:
  <https://pdssbn.astro.umd.edu/holdings/ro-c-rpcmip-5-prl-v1.0/>
- **Documentation:** *User Guide to the RPC-MIP Science Datasets in the ESA's
  PSA*, RPC-MIP-UG-LPC2E, issue 1.7, 2019
  ([PDF](https://pdssbn.astro.umd.edu/holdings/ro-c-rpcmip-5-prl-v1.0/document/rpc-mip-ug-lpc2e.pdf)).
- **Comparison dataset:** `RO-C-RPCMIP/RPCLAP-5-PRL-V1.0`, MIP/LAP
  cross-calibrated plasma density (level 5), 2014-09-20 to 2014-10-25, listed
  in [`data/sources_crosscal.txt`](data/sources_crosscal.txt), with the MIP
  files for the same 6 days in
  [`data/sources_compare_mip.txt`](data/sources_compare_mip.txt):
  <https://pdssbn.astro.umd.edu/holdings/ro-c-rpcmip_rpclap-5-prl-v1.0/>.
  Documented in the *RPCMIP/RPCLAP Cross-Calibration Report*, issue 1.1, 2019
  ([PDF](https://pdssbn.astro.umd.edu/holdings/ro-c-rpcmip_rpclap-5-prl-v1.0/document/rpc_miplap_crosscal_report.pdf)).
- **Credit:** the MIP data were produced by the RPC-MIP team at LPC2E
  (CNRS, Orléans), within the Rosetta Plasma Consortium; the cross-calibrated
  data jointly by the RPC-MIP team and the RPC-LAP team (IRFU, Uppsala).
  Rosetta was an ESA mission. This repository only reads the published values.

What each column means, and every point checked against the labels and the
user guide, is in [`docs/DATA_NOTES.md`](docs/DATA_NOTES.md).

## How to run it

Requires Python 3.12 or newer, on Linux. The optional C++ reader also needs a
C++17 compiler (GCC 11 or newer; tested with GCC 13).

```bash
git clone https://github.com/NguyenDinhThanhDanh/rosetta-mip-pipeline.git
cd rosetta-mip-pipeline
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .                  # optional: build the C++ reader

python -m scripts.download        # fetch the files listed in all data/sources*.txt
python -m scripts.run_pipeline    # read, clean, resample, plot, write provenance
python -m scripts.run_compare     # MIP vs cross-calibrated MIP/LAP (see Comparison)
pytest                            # run the tests (synthetic fixtures, no download needed)
python -m scripts.benchmark_reader  # optional: time the readers (about 5 minutes)
```

Settings (file lists, window size, column names, output folder) are in
[`config.yaml`](config.yaml). Each run writes a new folder
`outputs/<UTC run time>/`. The main run writes:

| File | Content |
|---|---|
| `density.png` | the plot |
| `density_resampled.csv` | mean, standard deviation and count per time window |
| `provenance.json` | per dataset: input files with SHA-256 checksums, dataset ID, cleaning report; plus parameters, git commit, library versions, output checksums |

The comparison run's outputs are listed in [Comparison](#comparison-with-the-miplap-cross-calibrated-density).

## Example output

![Electron density, 1 to 12 November 2014](docs/example_density.png)

Grey dots are the measurements. Orange dots are measurements flagged
because a quality index is outside its documented 0–1 range; they are kept.
The blue line is the 10-minute mean, and it breaks wherever there is no data.

## Comparison with the MIP/LAP cross-calibrated density

`python -m scripts.run_compare` compares MIP's electron density with the
cross-calibrated MIP/LAP plasma density, using published values only. The
cross-calibrated dataset covers 2014-09-20 to 2014-10-25, so the comparison
uses the 6 days present in both datasets (20, 22, 23 September and 1, 9, 25
October 2014); the November files above are not compared.

Both datasets go through the same reader and cleaning rules, then
([`mip/compare.py`](mip/compare.py)):

- **Windows:** both series are resampled into the same 10-minute windows; a
  window is compared only if each side has at least 3 points. Windows left out
  are counted.
- **Points:** each MIP point is matched to the nearest cross-calibrated point
  within 30 s. Unmatched points are kept and counted.
- **Metrics:** ratio MIP / cross-calibrated, difference, and log10 of the
  ratio; median ratio with its interquartile range, and Pearson and Spearman
  correlation of the log10 values, overall, per day and per MIP mode
  (LDL / SDL).

Outputs: `comparison.csv` (one row per window), `comparison_stats.json`
(counts and summaries), three plots (both series over time, ratio over time,
scatter), and `provenance.json` with both datasets' checksums and cleaning
reports. Window size, minimum count and matching tolerance are in
`config.yaml`.

![MIP vs cross-calibrated MIP/LAP density, 6 days in September-October 2014](docs/example_comparison_scatter.png)

| | 10-minute windows | Matched points |
|---|---|---|
| Compared | 112 (none left out) | 5,288 of 15,706 MIP points (the others have no cross-calibrated point within 30 s) |
| Median ratio MIP / cross-cal | 1.000 | 0.992 |
| Interquartile range of the ratio | 0.967 – 1.017 | 0.876 – 1.122 |
| Correlation of log10 values (Pearson / Spearman) | 0.973 / 0.966 | 0.778 / 0.809 |

Per day, the window median ratio is between 0.936 (22 September) and 1.013
(25 October).

**Limitations of this comparison:**

- **The two series are not independent.** The cross-calibrated density is
  RPC-LAP data fitted to the MIP densities in 20-minute windows (report §2.1,
  §4.1, §4.3.3), so part of the agreement is built in. This is a consistency
  check between two published products, not a validation of MIP.
- **One mode only.** On these days every MIP point that overlaps the
  cross-calibrated data was taken in LDL mode, so the split by mode has an LDL
  group only.
- **Where MIP cannot measure, there is nothing to compare.** The
  cross-calibrated density can extend beyond MIP's measurable range (report
  §7.2); those values have no MIP counterpart and do not enter the statistics.
- **The thresholds are choices**, not results: 10-minute windows, at least 3
  points, 30 s tolerance. They are recorded in each run's provenance file.
- The numbers are reported, not interpreted physically.

## Optional C++ reader

The table reader exists twice: in Python ([`mip/reader.py`](mip/reader.py),
the reference) and in C++17 ([`src/fastreader.cpp`](src/fastreader.cpp), a
pybind11 module). Both make the same checks in the same order and return the
same DataFrame, or the same error message. Set `reader_backend: cpp` in
`config.yaml` (the default is `python`), or call
`read_table(..., backend="cpp")`. If the module is not built, the Python
reader runs instead, with a warning. Each run's `provenance.json` records
which reader was used.

**How it works**

- Python reads the file and passes its bytes to C++ without copying them
  (a `memoryview`). The C++ does no file I/O, so it could read a
  memory-mapped file without any change.
- Numbers are parsed with `std::from_chars` straight into the NumPy arrays
  returned to Python. The GIL is released while parsing.
- Times are parsed in C++ too, not with `pandas.to_datetime`: with this
  format pandas also accepts `now`, `today` and second 60, so the C++ reader
  would have been less strict than the Python one.
- Text columns hold only a few distinct values (modes, rates), so one Python
  string is made per distinct value and shared by its rows. Before this
  change, creating these strings was the largest cost.

**How "the same" is checked** ([`tests/test_fastreader.py`](tests/test_fastreader.py))

- Every reader test runs on both backends.
- DataFrames are compared with no float tolerance, error messages character
  for character, on: the fixture; broken files (wrong size, missing CR,
  non-ASCII byte, bad number, bad time); 47 tricky fields (`+5`, `nan(1)`,
  `1e400`, leap days, unusual whitespace...); and 3,000 random tables.
- The tests themselves were checked by planting 5 bugs in the C++: each one
  made tests fail.
- CI also runs the reader tests on a debug build with AddressSanitizer and
  UndefinedBehaviorSanitizer. Both were checked to report a planted bug (an
  out-of-bounds read, a signed overflow).

Matching the two backends made the Python reader stricter in four places, none
of which occurs in the real data. Each of these now raises `ReaderError`:

- a non-ASCII byte;
- an integer outside the int64 range;
- an underscore in a number (`float("1_000")` is valid Python);
- a time with a short part (`strptime` accepts `2014-1-9t4:5:7.3`).

**Benchmark** (`python -m scripts.benchmark_reader`): a synthetic table in the
MIP format (1,000,000 rows, 128 MB), read from file to DataFrame; median of 5
interleaved runs.

| Reader | Median | Speed-up | Same DataFrame |
|---|---:|---:|---|
| Python reader | 40.8 s | 1× | yes |
| `pandas.read_fwf` (no checks) | 13.3 s | 3.1× | yes |
| C++ reader | 1.02 s | 40× | yes |
| C++ parse only, no DataFrame | 0.82 s | 50× | – |

Intel Core i5-6200U laptop (2 cores, 4 threads), Ubuntu 24.04, Python 3.12.3,
pandas 3.1.1, GCC 13.3 with `-O2`. The laptop was in normal desktop use during
the runs. Interleaving gives each reader the same conditions, but absolute
times vary: a quieter run gave 31.7 s for the Python reader.

`read_fwf` is 3 times faster than the Python loop and returns the same values,
but it checks nothing: no file size, CR LF, ASCII or time format check. The
C++ reader is about 13 times faster than `read_fwf` and keeps every check. For
the data used here (16 files, 127,475 rows) the Python reader takes about 3 s,
so the C++ reader is not needed at this size. It becomes useful for the full
mission archive.

## Design choices

- **Own PDS3 label parser** ([`mip/label.py`](mip/label.py)): small and
  explicit, so it is clear exactly what is read from each label.
- **Fail loudly:** a data file whose size, line endings or values do not match
  its label stops the run with the file, row and column in the error message.
- **No silent fixes:** every cleaning rule counts what it removed or flagged,
  and the counts must add up (rows in − removed = rows out).
- **Gaps stay gaps:** empty time windows are reported with count 0 and are
  never interpolated.
- **No invented thresholds:** the user guide gives no quality threshold, so
  quality indexes are kept and flagged when out of range, not filtered.
- **Provenance file for every run**, so any plot can be traced to exact inputs,
  code version and parameters.
- **Synthetic test fixtures:** tests use a tiny hand-written label and table,
  so they run in seconds without downloading anything.
- **Optional C++ reader, proven identical:** same checks and error messages as
  the Python reader, compared by tests on both backends.

## Code layout

```
mip/label.py        PDS3 label parser (.LBL and its .FMT structure file)
mip/reader.py       fixed-width table -> typed pandas DataFrame, checked against the label
mip/clean.py        cleaning rules and report
mip/resample.py     fixed time windows: mean, std, count
mip/dataset.py      load one dataset from its sources list: read, check, stack, clean
mip/compare.py      MIP vs cross-calibrated: window and point alignment, ratio metrics
mip/plot.py         density plot and comparison plots
mip/provenance.py   checksums and provenance record
src/fastreader.cpp  C++ version of the reader (module mip._fastreader)
CMakeLists.txt      build of the C++ reader, run by pip through pyproject.toml
scripts/            download.py, run_pipeline.py, run_compare.py, benchmark_reader.py
tests/              pytest suite and fixtures/
```

## How this was built

I built this with an AI coding assistant (Claude Code, by Anthropic), one
step at a time (data notes, download, label parser, reader, cleaning,
resampling, plot, provenance, tests, CI, README), reviewing each step
before moving to the next.

- **My part:** choosing the dataset and the files, the data decisions
  recorded in [`docs/DATA_NOTES.md`](docs/DATA_NOTES.md) (flag out-of-range
  quality indexes rather than remove them, no quality threshold, 10-minute
  window, keep the one-row file), reviewing every step, and the "Why I built
  it" section.
- **The assistant's part:** drafting the code, tests, CI configuration and
  documentation, and checking the data notes against the labels and the user
  guide.
- **Rule throughout:** nothing about the data (column names, units, missing
  values, flag meanings) was guessed. Anything the labels and the user guide
  did not settle was brought to me as a decision.

## Limitations and next steps

- **Measured values only.** In LDL mode MIP cannot measure densities above
  about 350 cm⁻³ (user guide §9.7), so window means describe what was
  measured, not the full plasma. The pipeline does not correct for this.
- **An independent comparison:** the MIP/LAP comparison above is not
  independent (the cross-calibrated density is fitted to MIP). An independent
  check would need a density product that does not use MIP as input.
- **More comparison days:** only the 6 prelanding days covered by the
  cross-calibrated dataset are compared; later mission phases would need the
  matching cross-calibrated and MIP datasets.
- **More mission phases:** only a few days of the prelanding phase are used;
  the escort and extension datasets use the same format.
- **Volume:** the Python reader takes about 40 s per million rows on the
  machine above, the optional C++ reader about 1 s. Possible next steps there:
  memory-mapped input (the C++ already accepts any buffer), and prebuilt
  wheels (cibuildwheel) so that no compiler is needed.
