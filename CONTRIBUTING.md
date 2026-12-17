# Contributing

Thanks! The most useful contributions to this project are **CozyLife/LN882H
firmware dumps** and test results for pin mappings.

## Submitting a firmware dump

1. Open a new issue with the **Firmware dump analysis** template.
2. Attach a `.bin`, `.json`, `.dump`, `.fw`, `.img`, or `.zip` file.
3. GitHub Actions will analyze it and reply with an automatic report.

Never paste cloud keys, tokens, WiFi passwords, or other credentials into an
issue. Raw dumps may contain sensitive data - if in doubt, do not upload them
to a public repository.

## Running the tests

```bash
python3 -m unittest discover -s tests -v
```

There are no external dependencies; Python 3.10+ is enough.

## Pull requests

- Explain the case being fixed and how it was verified.
- Add tests for parser/mapping changes.
- Keep the report output compatible (or document the schema change).
- Do not add firmware binaries to the repository. Put small synthetic samples
  in `tests/`.

## Commit messages

Any descriptive format is fine, for example:

```
parser: handle bare-key CozyLife blob
ci: limit issue attachment size
docs: add LN882H pinout table
```
