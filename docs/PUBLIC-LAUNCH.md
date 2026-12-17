# Public launch checklist

1. Confirm the public repository name. Update repository URLs if the name differs, then commit and review the source snapshot. From the private source repository, run its export script on that commit and review the one-commit export.
2. Create an empty public GitHub repository and push the export’s `main` using the commands printed by the script. The export omits the private self-hosted CI workflow.
3. Enable **Private vulnerability reporting** in the new repository’s security settings and confirm the **Report a vulnerability** button is available.
4. Run **Windows installer** manually from public `main` to check the hosted build and its artifacts. Review the exact bundled dependencies, models, notices and source obligations before distributing the installer. Complete the applicable [release gates](ROADMAP.md#release-gates).
5. From the public checkout only, create `v1.3.0` on the reviewed commit and push the tag. The workflow builds the installer and opens a draft release.
6. Review the draft’s installer and `SHA256SUMS.txt`. Verify hashes and the exact tagged build on a clean Windows PC, including install, update and uninstall. Document remaining limitations and publish the draft only after approval.
