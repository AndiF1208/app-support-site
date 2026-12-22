# app-support-site

[![CI](https://github.com/AndiF1208/app-support-site/actions/workflows/ci.yml/badge.svg)](https://github.com/AndiF1208/app-support-site/actions/workflows/ci.yml)

app-support-site is a Python 3 script that generates and publishes an app support page and a privacy policy on GitHub Pages for App Store Connect and Google Play.

## Why

App Store Connect requires a Support URL and a Privacy Policy URL for every app. Google Play also requires a privacy policy URL. With app-support-site, you can create and host both pages for free on GitHub Pages with one command.

## Features

- Generates a support page and a privacy policy from customizable Markdown templates.
- Creates a public GitHub repository and enables GitHub Pages automatically.
- Includes a support FAQ covering subscription cancellation, purchase restoration and data storage.
- Updates only files whose content has changed, without creating empty commits.
- Supports local previews without a GitHub token or API calls.
- Stops with a clear error if a GitHub API request fails.
- Runs on macOS, Linux and Windows using only the Python standard library (Python 3.7 or later).

## Requirements

- Python 3.7 or later
- A GitHub token for publishing

The script reads the `GITHUB_TOKEN` environment variable. If it is unset, the script uses `gh auth token` from the GitHub CLI.

The token must have permission to create public repositories and manage GitHub Pages.

| Token type | Required permissions |
| --- | --- |
| Classic personal access token | `repo` scope |
| Fine-grained personal access token | Resource owner: your user account. Repository access: All repositories (the target repository does not exist yet), or only the existing `<slug>-support` repository when updating. Permissions: Administration, Contents and Pages with write access |

Local previews using `--out` do not require a GitHub token.

## Install

The script consists of a single Python file, `support_site.py`, and uses the Python standard library. No `pip install` is required.

Clone the repository to get the script and its bundled templates.

## Quick start

Replace `<your-support-email>` with your email address and adjust the app name, slug and publisher.

```bash
git clone https://github.com/AndiF1208/app-support-site.git
cd app-support-site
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
| `--out DIR` | No | Renders both pages locally without making GitHub API calls. |

## How it works

1. Reads the support page and privacy policy templates.
2. Replaces the template placeholders with your app details and the current date.
3. Creates a public GitHub repository named `<slug>-support` or reuses the existing repository.
4. Writes `README.md` and `privacy.md`, updating only files whose content has changed.
5. Enables GitHub Pages from the root of the default branch or reuses the existing Pages site.

You can run the same command again to update the pages. Unchanged files are left untouched, and the script creates no empty commits.

If a GitHub API request fails, the script stops and reports the HTTP status. It also stops before writing anything if the existing repository is private or its GitHub Pages site is served from another branch, folder or a workflow, or if the repository root contains `index.html`, `index.htm`, `index.md`, `index.markdown`, `privacy.html`, `privacy.markdown` or `.nojekyll` (they would stop `README.md` from becoming the support page or `privacy.md` from becoming `privacy.html`).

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

To publish using your own templates, run the following command.

```bash
python3 support_site.py myapp "My App" --email "<your-support-email>" --publisher "Example Apps" --templates ./my-templates
```

## Preview without publishing

Use `--out` to generate both Markdown files locally.

```bash
python3 support_site.py myapp "My App" --email "<your-support-email>" --publisher "Example Apps" --out ./preview
```

Review `preview/README.md` and `preview/privacy.md` before publishing. This mode makes no GitHub API calls and requires no token.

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

### How do I get a support URL for App Store Connect?

Run the quick start command and wait for GitHub Pages to deploy. Use `https://<your-user>.github.io/<slug>-support/` as your Support URL in App Store Connect.

### Can I host an app privacy policy on GitHub Pages for free?

Yes. The script publishes your privacy policy in a public GitHub repository at `https://<your-user>.github.io/<slug>-support/privacy.html`.

### Does it work for Google Play?

Yes. You can use the published privacy policy URL in Google Play. Review the policy to make sure it accurately describes your app.

### Can I run it again to update the pages?

Yes. Running the script again with the same slug reuses the existing repository and GitHub Pages site. Only changed files are updated.

### Can I use my own wording?

Yes. Edit the bundled Markdown templates or provide your own templates using `--templates DIR`.

### Does it need any Python packages?

No. The script uses only the Python standard library (Python 3.7 or later).

### Can I preview the pages without a GitHub account?

Yes. Use `--out DIR` to generate both Markdown files locally without a GitHub token or API calls.

### Can I use a custom domain?

Yes. The script does not create a custom domain, but you can add one later in the repository's GitHub Pages settings.

## Testing

Run the test suite from the repository root.

```bash
python3 -m unittest discover -s tests
```

The tests run offline using a simulated GitHub API.

## License

[MIT](LICENSE)
