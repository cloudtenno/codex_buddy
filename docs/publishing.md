# Upload to GitHub

The ZIP contains one `codex-buddy/` directory. Check the downloaded or transferred file from the directory containing the ZIP and its companion checksum.

```bash
sha256sum -c codex-buddy-0.8.0-r4.zip.sha256
unzip -t codex-buddy-0.8.0-r4.zip
```

## Publish a browsable repository

1. Create a GitHub repository and clone it using Git or GitHub Desktop.
2. Extract the ZIP elsewhere. Copy the **contents** of `codex-buddy/`, including `.gitignore`, into the clone. The project README should sit at the repository root. For a new repository, leave GitHub's optional starter README unchecked.
3. Review the changed-file list, commit it, and push. Open the repository home page and follow the enclosure link to check the published layout.

The assembly STEP file is about 76 MiB. Use Git or GitHub Desktop to publish the extracted tree. The browser's ordinary file uploader accepts up to 25 MiB per file, while Git accepts files up to 100 MiB. [GitHub file uploads](https://docs.github.com/en/repositories/working-with-files/managing-files/adding-a-file-to-a-repository)

## Offer the ZIP as a download

In a repository with at least one commit, open **Releases → Draft a new release**. Select or create a tag for this version, for example `v0.8.0-r4`. Add a title, attach `codex-buddy-0.8.0-r4.zip` and its `.sha256` companion, and publish when ready. Readers can download the complete source and enclosure as one file. [GitHub Releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)
