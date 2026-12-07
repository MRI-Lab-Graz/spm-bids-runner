# Transformer parity fixtures

`expected.json` is what bidspm's own `bids.transformers` (bids-matlab in the pipeline image) makes of
`events.tsv` for every case in `cases.json`; a case bidspm fails on is recorded as `{"error": message}`.
`tests/test_transform_preview.py` checks `lib/transform_preview.py` against it.

Add a case to `cases.json`, then re-record from the repository root:

```bash
docker run --rm --platform linux/amd64 -v "$PWD/tests/fixtures/transform_parity":/p --entrypoint octave \
  ghcr.io/mri-lab-graz/spm-bids-runner:latest --no-gui --quiet /p/generate.m
```
