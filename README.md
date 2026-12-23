# app-support-site

[![CI](https://github.com/AndiF1208/app-support-site/actions/workflows/ci.yml/badge.svg)](https://github.com/AndiF1208/app-support-site/actions/workflows/ci.yml)

app-support-site is a Python 3 script that gives your app an App Store support URL and a privacy policy URL on GitHub Pages. It is for developers who need these URLs for App Store Connect and Google Play but have no website: one command creates a support page and a privacy policy and publishes both for free.

```bash
git clone https://github.com/AndiF1208/app-support-site.git
cd app-support-site
```

## Features

- Generates a support page and a privacy policy from customizable Markdown templates.
- Creates a public GitHub repository and enables GitHub Pages automatically.
- Includes a support FAQ covering subscription cancellation, purchase restoration and data storage.
- Publishes both pages in one commit and creates no commit if nothing changed.
- Supports local previews without a GitHub token or API calls.
- Stops with a clear error if a GitHub API request or the network connection fails.
- Runs on macOS, Linux and Windows using only the Python standard library (Python 3.7 or later).

## Requirements

- Python 3.7 or later
- A GitHub token for publishing

The script reads the `GITHUB_TOKEN` environment variable. If it is unset, the script uses `gh auth token --hostname github.com` from the GitHub CLI.

The token must have permission to create public repositories and manage GitHub Pages.

| Token type | Required permissions |
| --- | --- |
| Classic personal access token | `repo` scope |
| Fine-grained personal access token | Resource owner: your user account. Repository access: All repositories (the target repository does not exist yet), or only the existing `<slug>-support` repository when updating. Permissions: Administration, Contents and Pages with write access |

Local previews using `--out` do not require a GitHub token.

## Install

The script consists of a single Python file, `support_site.py`, and uses the Python standard library. No `pip install` is required.

The `git clone` command at the top downloads the script and its bundled templates.

## Quick start

Run the script from the cloned `app-support-site` folder. Replace `<your-support-email>` with your email address and adjust the app name, slug and publisher.

```bash
python3 support_site.py myapp "My App" --email "<your-support-email>" --publisher "Example Apps"
```

This creates a public repository named `<your-user>/myapp-support` containing two files.

| File | Purpose |
| --- | --- |
| `README.md` | App support page |
| `privacy.md` | App privacy policy |

GitHub Pages publishes both pages from the root of the default branch.

| URL | Address |
| --- | --- |
| Support URL | `https://<your-user>.github.io/myapp-support/` |
| Privacy Policy URL | `https://<your-user>.github.io/myapp-support/privacy.html` |

Replace `<your-user>` with your GitHub username. GitHub deploys asynchronously; a new site can take up to 10 minutes to appear.

## Options

| Argument | Required | Description |
| --- | --- | --- |
| `slug` | Yes | Repository name prefix: 1-92 letters, digits, `.`, `_` or `-`. The repository becomes `<slug>-support`. |
| `app_name` | Yes | Display name of the app. |
| `--email` | Yes | Contact email for support and privacy questions. |
| `--publisher` | Yes | Copyright holder displayed in the footer. |
| `--templates DIR` | No | Directory containing `README.md` and `privacy.md`. Defaults to the bundled `templates/` directory. |
| `--update` | No | Allows the script to replace `README.md` and `privacy.md` in an existing `<slug>-support` repository. |
| `--out DIR` | No | Renders both pages locally without making GitHub API calls. Stops if `README.md` or `privacy.md` already exists in that folder. |

## How it works

1. Reads the support page and privacy policy templates.
2. Replaces the template placeholders with your app details and the current date.
3. Creates a public GitHub repository named `<slug>-support`. If it already exists, the script stops unless you add `--update`.
4. Writes `README.md` and `privacy.md` in one commit, so a failure publishes neither.
5. Enables GitHub Pages from the root of the default branch or reuses the existing Pages site.

To update the pages, run the same command again with `--update`. It replaces `README.md` and `privacy.md` in the repository, including edits made on GitHub. If both are unchanged, the script creates no commit. If a first run stops after creating the repository, also use `--update` to run it again.

A successful publish prints the commit ID it made; a run without a change prints no ID. To undo that update, replace `COMMIT_ID` below with the printed ID and run this one command in an up-to-date clone of your `<slug>-support` repository, on the published branch. It works in bash, zsh and Windows PowerShell 5.1; push runs only if revert succeeds.

```text
python3 -I -c "import subprocess; subprocess.run(['git', 'revert', '--no-edit', 'COMMIT_ID'], check=True); subprocess.run(['git', 'push'], check=True)"
```

If a GitHub API request fails, the script stops and reports the HTTP status. A network failure or timeout ends with a one-line message and exit code 1. The script also stops before writing anything if the existing repository is private or its GitHub Pages site is served from another branch, folder or a workflow, or if `README.md` or `privacy.md` is a folder (even with `--update`), or if the repository root contains `index.html`, `index.htm`, `index.md`, `index.markdown`, `privacy.html`, `privacy.markdown`, `.nojekyll` or `_config.yml` (they could stop `README.md` from becoming the support page or `privacy.md` from becoming `privacy.html`).

## Customizing the templates

Edit the bundled templates or supply your own directory using `--templates DIR`.

- `templates/README.md` contains the contact email, instructions for cancelling subscriptions through an App Store or Google Play account, information about restoring purchases and data storage, a privacy policy link and a copyright footer.
- `templates/privacy.md` contains the privacy policy.

Both files use Python's `string.Template` syntax.

| Placeholder | Value |
| --- | --- |
| `$app_name` | App display name |
| `$email` | Support and privacy contact email |
| `$publisher` | Copyright holder |
| `$year` | Current year |
| `$today` | Date of the run in ISO format (`YYYY-MM-DD`) |

Use `$$` to insert a literal dollar sign. A missing placeholder value stops the script.

To publish using your own templates, run the following command. Add `--update` if the repository already exists.

```bash
python3 support_site.py myapp "My App" --email "<your-support-email>" --publisher "Example Apps" --templates ./my-templates
```

## Preview without publishing

Use `--out` to generate both Markdown files locally.

```bash
python3 support_site.py myapp "My App" --email "<your-support-email>" --publisher "Example Apps" --out ./preview
```

Review `preview/README.md` and `preview/privacy.md` before publishing. This mode makes no GitHub API calls and requires no token. It never overwrites files: if `README.md` or `privacy.md` already exists in the folder, including a dangling symbolic link, the script stops before writing anything. Exclusive creation also prevents overwriting a file or following a link created after that check. Remove the file or choose another folder to preview again.

## Is this privacy policy right for my app?

The bundled privacy policy is intended for apps that meet all of the following conditions.

- The app collects no data.
- The app has no server.
- The app uses no analytics.
- The app displays no ads.
- The app does not track users.
- Purchases are processed through Apple or Google.

The policy is only accurate if your app actually works this way. If any of these statements are inaccurate, edit `templates/privacy.md` to reflect your app's actual behavior before publishing.

The bundled privacy policy is not legal advice.

## FAQ

### How do I get a support URL without a website?

Run the quick start command and wait for GitHub Pages to deploy. Then enter `https://<your-user>.github.io/<slug>-support/` as your Support URL in App Store Connect.

### What must be on the support URL page?

Apple requires the Support URL to lead to [actual contact information](https://developer.apple.com/help/app-store-connect/reference/platform-version-information) and to include [an easy way to contact you](https://developer.apple.com/app-store/review/guidelines/) (guideline 1.5). The generated support page shows your contact email.

### Do I need a privacy policy if my app collects no data?

Yes. Apple requires a [privacy policy URL for all apps](https://developer.apple.com/help/app-store-connect/reference/app-privacy), and Google Play requires a [privacy policy](https://support.google.com/googleplay/android-developer/answer/10144311?hl=en) even if your app accesses no personal and sensitive user data. Both stores also want the policy reachable inside the app, so link to it there as well.

### Can I host the pages on GitHub Pages?

Yes. The script publishes both pages from a public GitHub repository. Google Play requires an active, publicly accessible, non-geofenced URL that is not a PDF; the script publishes the policy as a public web page, `privacy.html`.

### Do I need a custom domain?

No. The pages work at their `github.io` address. The script does not set up a custom domain, but you can add one later in the repository's GitHub Pages settings.

### Can support and privacy policy share one URL?

The script gives each page its own URL, and the support page links to the privacy policy.

## Testing

Run the test suite from the repository root.

```bash
python3 -m unittest discover -s tests
```

The tests run offline using a simulated GitHub API.

## License

[MIT](LICENSE)
