---
name: release-powerplan
description: >
  Ship a new powerplan MCP version to PyPI (powerplan-mcp) and the official MCP
  Registry (io.github.CynaCons/powerplan). Use when releasing, publishing,
  tagging, bumping the package version, updating the MCP listing, or when the
  user says "publish to PyPI", "publish to the registry", "cut a release",
  "uvx powerplan-mcp", or runs /release-powerplan.
---

# Release powerplan

Before any version bump or tag, read [docs/RELEASING.md](../../../docs/RELEASING.md).
That file owns names, URLs, workflow filenames, and failure history. Do not
copy those tables into this skill.

## Do

1. Confirm the product change is on `main` and `python -m pytest -q` is green.
2. Bump the version in every file listed under **Version files** in `docs/RELEASING.md`.
3. Merge the bump to `main`. The merge is the release: `publish.yml` sees an
   untagged version, creates the tag and GitHub Release, and publishes to PyPI
   and the MCP Registry. Do not push a tag or dispatch for a normal release.
4. Watch it: `gh run list --workflow=Publish --limit 2`, then
   `gh run watch <id> --exit-status`. Backfill an older untagged version with
   `gh workflow run Publish -f ref=<sha> -f make_latest=false`.
5. Verify PyPI and the MCP Registry URLs in `docs/RELEASING.md`.
6. Record progress with powerplan tools (`complete_task` / `close_iteration`).
   Do not hand-edit `PLAN.md`.

## Constraints

- PyPI project is `powerplan-mcp`. MCP server name and import stay `powerplan`.
- Registry name is `io.github.CynaCons/powerplan` (GitHub org casing).
- Publish channel is PyPI + MCP Registry. Not npm.
- Never retag a version that already has a wheel on PyPI.
- Never remove `mcp-name: io.github.CynaCons/powerplan` from `README.md`.
- Site (`site/`) deploys separately; a tag is not a Pages deploy.
