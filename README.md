# Rosetta RPC-MIP data pipeline

A small Python pipeline that loads, validates, cleans, resamples and plots
electron density data from the Rosetta RPC-MIP mutual impedance probe.
Each run records its inputs, parameters and cleaning results in a
provenance file, so every output can be traced back to its sources.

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
- **Credit:** the data were produced by the RPC-MIP team at LPC2E
  (CNRS, Orléans), within the Rosetta Plasma Consortium. Rosetta was an ESA
  mission. This repository only reads the published values.

What each column means, and every point checked against the labels and the
user guide, is in [`docs/DATA_NOTES.md`](docs/DATA_NOTES.md).

## How to run it

Requires Python 3.12 or newer, on Linux.

```bash
git clone https://github.com/NguyenDinhThanhDanh/rosetta-mip-pipeline.git
cd rosetta-mip-pipeline
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m scripts.download        # fetch the files listed in data/sources.txt
python -m scripts.run_pipeline    # read, clean, resample, plot, write provenance
pytest                            # run the tests (synthetic fixtures, no download needed)
```

Settings (file list, window size, column names, output folder) are in
[`config.yaml`](config.yaml). Each run writes a new folder
`outputs/<UTC run time>/` containing:

| File | Content |
|---|---|
| `density.png` | the plot |
| `density_resampled.csv` | mean, standard deviation and count per time window |
| `provenance.json` | input files with SHA-256 checksums, dataset ID, parameters, cleaning report, git commit, library versions, output checksums |

## Example output

![Electron density, 1 to 12 November 2014](docs/example_density.png)

Grey dots are the measurements. Orange dots are measurements flagged
because a quality index is outside its documented 0–1 range; they are kept.
The blue line is the 10-minute mean, and it breaks wherever there is no data.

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
  so they run in under a second without downloading anything.

## Code layout

```
mip/label.py        PDS3 label parser (.LBL and its .FMT structure file)
mip/reader.py       fixed-width table -> typed pandas DataFrame, checked against the label
mip/clean.py        cleaning rules and report
mip/resample.py     fixed time windows: mean, std, count
mip/plot.py         density plot
mip/provenance.py   checksums and provenance record
scripts/            download.py, run_pipeline.py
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
- **Compare with RPC-LAP:** overlay the MIP/LAP cross-calibrated densities
  (`RO-C-RPCMIP_RPCLAP-5-PRL-V1.0`) for the same period and report their ratio.
- **More mission phases:** only a few days of the prelanding phase are used;
  the escort and extension datasets use the same format.
- **Volume:** the reader converts row by row, which is clear but slow; the full
  mission would need a vectorised reader.
