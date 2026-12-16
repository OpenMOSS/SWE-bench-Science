# Running a batch

Start with the [quick start](../README.md#quick-start) and [client configuration](harbor-release.md#configure-the-clients). Each command below uses the public Docker Hub repository or a matching local bundle. The run command sends requests to the configured provider.

```bash
python scripts/fetch_bundle.py --tasks 001,070,119
export BUNDLE="$PWD/.science-bundles/default-73"
python scripts/science_release.py check --bundle "$BUNDLE" --tasks 001,070,119
python scripts/science_release.py run --bundle "$BUNDLE" --tasks 001,070,119 \
  --agent codex --env-file "$HOME/.config/swe-science/codex.env" \
  --workers 2 --out .science-trials/codex-round-1
```

For Claude Code, install its pinned client, pass `--agent claude`, use the matching Anthropic Messages profile and choose another output directory. Codex uses the Responses protocol. Keep model credentials outside the repository.

Each selected task gets one trial. Start with one worker when checking a host. Store each repeated round in its own directory. The result is in `summary.json`. Each trial contains the submitted patch and verifier report. For local-input tasks use `review-97` with the extension, first running [prepare](harbor-release.md#prepare-an-additional-task) with the required flags. Omit `--tasks` only when the complete intended selection has been downloaded.

For an individual scored trial, [audit or regrade it](harbor-release.md#running-and-regrading). To share results with maintainers, follow the [submission procedure](harbor-release.md#submissions-and-comparison). Never commit raw run directories or provider profiles.
