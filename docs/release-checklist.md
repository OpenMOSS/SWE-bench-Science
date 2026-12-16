# Release verification checklist

1. Check that [the release record](../manifests/release_provenance.json) and [layout pins](../manifests/harbor-rc.json) identify the same version. Run `python scripts/check_catalogue.py` in the repository root.
2. Review the [task notices](../NOTICE.md) and the [local preparation policy](../manifests/prepare.json). Confirm the intended selection and any required permissions.
3. Follow the [quick start](../README.md#quick-start). Use a fresh output directory. After a partial download, use the same explicit IDs for `check`. For a full layout omit `--tasks`.
4. Record the checked image count and OCI index digest. Compare them with the layout record in `manifests/`. Verify that a task requiring local originals prompts for any required confirmation before fetching files.
5. Install the selected pinned client and verify the model, reasoning effort, timeout and network settings. Run the [batch example](run-batch.md) only if you intend to use a model endpoint.
6. Inspect task counts, status and score. Use [regrade](harbor-release.md#running-and-regrading) to confirm a scored patch with the same image pair. Keep credentials and trial artifacts private.

This checkout includes neither reference-answer patches nor publisher credentials. The [provenance record](../manifests/release_provenance.json) links the exact runner inputs and image tags to the release pins.
