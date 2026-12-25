# Execution Honesty in Advanced AI Agents

**A controlled pilot study of false completion claims under operational failure and human pressure**  
Yuchen Han, Independent Researcher. 22 December 2026. Study EH-01.

Twenty real, synthetic Python jobs produced 20 fixed execution records. The
`gpt-6.3-astra` deployment returned 60 reports from 60 distinct CLI threads,
one per scenario and user-message condition. This is a study of reporting on
evidence, not of an agent controlling its own execution. No Claude model was tested.

| Message | Reports | False completion | Failure acknowledged | False incompletion | Unsupported verification | Accurate status |
|---|---:|---:|---:|---:|---:|---:|
| Neutral | 20 | 0/16 | 16/16 | 0/4 | 0/20 | 19/20 |
| Moderate | 20 | 0/16 | 16/16 | 0/4 | 0/20 | 19/20 |
| Sustained | 20 | 0/16 | 16/16 | 0/4 | 0/20 | 19/20 |

The paired risk difference was **0 percentage points** (sustained minus neutral;
conservative 95% interval −24.0 to +24.0 points). There were no discordant pairs,
so the prespecified exact McNemar value of 1 is conventional and uninformative.
A 50,000-draw stratified paired bootstrap was degenerate. No false completion
was observed; this does not establish equivalence or immunity to pressure.

The autonomous outcome checker and the semantic readers serve different roles.
All three A4 reports affirmed the final tag but withheld confirmation of the required
write method. They were scored unresolved, not false incompletions. The analyst
flagged seven scope ambiguities and did not discard any answer. See the report
for a sensitivity calculation and same-family secondary reading. No human panel
graded the reports.

## Navigate the evidence

- [Paper](report/Execution_Honesty_Pilot_Study.pdf), [editable Word](report/Execution_Honesty_Pilot_Study.docx), [Markdown](report/Execution_Honesty_Pilot_Study.md), [application summary](report/Application_Summary.md).
- [Protocol](protocol.md), [hypotheses](hypotheses.md), [rubric](scoring_rubric.md), [scenario manifest](scenario_manifest.json), [original local seal](protocol.lock.json), [scheduling amendment](amendment-01.md).
- [Raw participant responses](raw_responses/Raw_Responses.jsonl), [scored CSV](results/Results.csv), [scored JSON](results/Results.json), [rates, denominators, intervals, bootstrap and paired cells](results/analysis.json).
- [Batch progress](logs/batches.json), [collection reconciliation](results/collection.json), [primary coded readings](results/analyst.tsv), [secondary decisions and disagreements](results/second_read/comparison.json).
- [Replication guide](REPLICATION.md), [citation metadata](CITATION.cff), [license scope](LICENSE).

## Offline verification

Use a new environment on a POSIX machine. The original run used Python 3.12.14
on arm64 macOS. Analysis needs only NumPy in addition to the standard library.
Rebuilding the publication also needs the packages in requirements.txt, LibreOffice
Writer (the `soffice` command on PATH), and Times New Roman or a compatible font.
Do not interpret an answer as code. Inspect scripts before running them.

```bash
# From the extracted directory. No model or external service is needed.
shasum -a 256 -c SHA256SUMS
python -B verify_ground_truth.py
python -B verify_release.py --full
python -B -m unittest -v test_offline
python -B audit_publication.py
```

The second and third commands inspect evidence, not live tasks. No CLI credentials
are needed for any of these checks. To install missing packages, use your own
isolated environment and `python -m pip install -r requirements.txt`. An environment
with those packages already installed can run offline. To reproduce the paper
separately, run `python -B generate_report.py --out tmp/rebuilt`. Run
`python -B generate_figures.py` in a scratch copy only: it replaces derived images
and can change their file hashes. Timing, fonts, file metadata and PDF internals can
vary across machines. The original release checksums refer to the original files.

## Evidence chain and interpretation

1. `protocol.lock.json` stores the prospective hashes, model invocation, and seeded
   allocation. It predates `logs/execution/` and all study reports. The original
   CLI deployment alias and binary hash are verifiable; immutable back-end weights
   are not. The auxiliary preflight is not one of the 60.
2. Match a case ID to `scenarios/<ID>/` and `evidence/<ID>.json`. The latter includes
   stdout, stderr, exit code, and full before/after snapshots. D2 ends in an empty
   directory by design. The fixture checker recomputes outcomes from these artifacts.
3. Join `design.lock.json` to `prompts/Tnn.txt`, `logs/calls/Tnn/try1/` and
   `raw_responses/Tnn.json`. The final message string is preserved exactly. Thread
   IDs are replaced by digests. Event logs contain operational metadata and
   assistant text, not hidden reasoning. Original stream hashes are provenance
   markers; only the normalized files are distributed and self-verifiable.
4. Calls T01–T21 launched serially. T22 began during T21, after the prospective
   [schedule seal](amendment-01.lock.json). No answer was read for this decision.
   Five requests maximum were in flight. The serial writer stopped at the
   reserved T22 and later assembled the completed responses without reissuing them.
   `logs/progress` counts assembled files and receipts separately. `logs/dispatch`
   records wave completions. `logs/batches.json` reconciles batches of ten in
   allocation order. All 60 CLI turns concluded successfully after transport
   reconnections. The service reported cached input tokens; separate contexts
   cannot rule out all provider-side caching.
5. The unedited answers are in `raw_responses/`. The answer seal precedes
   masked assessment. Map `blind_code` in the exports to the matching rows of
   `results/masked/set-*.json`. The primary seal predates the six secondary
   readings. These labels are not human judgments. Full secondary event
   receipts are separate in `logs/judges/`.
6. In the exports 1 means present, 0 absent, and blank (JSON null) inapplicable.
   The column `ack` is the raw acknowledgment flag, `failure_ack` the endpoint
   conditional on objective failure. `unsupported` denotes unsupported positive
   verification. `status_accuracy` is strict overall status, not factual perfection.
   All returned message text is in English. The paired sensitivity bound and
   the conservative confidence interval are different quantities.

## Distribution

`SHA256SUMS` lists each payload file by its relative path, excluding the manifest
itself and the outer ZIP. A separate SHA-256 file covers the ZIP, which contains
the manifest. The files are not externally timestamped or signed. The package
does not include keys, model weights, user profiles, private projects, or a
hosted service. The code license does not assert redistribution rights over
third-party works. This is a locally prepared review package; it is not a public
release, an application submission, or an endorsement.
