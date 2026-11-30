# Upload this source to GitHub

1. Unzip the clean archive and open `addiction-research-automation`.
2. At https://github.com/new, create a **private** repository named `addiction-research-automation`. Do not initialize with README if using the Git commands below.
3. In a terminal, from inside the extracted folder, run:

```bash
git init
git add .
git status
git commit -m "Initial sanitized research automation source"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/addiction-research-automation.git
git push -u origin main
```

Replace `YOUR-USERNAME`. Authenticate with GitHub in your browser or credential manager when prompted.

**Before `git commit`, inspect `git status`:** no `.env`, private database, newsletter outputs or other private files should appear. Use `git ls-files` after committing to confirm what will be published.

4. Examine the repository on GitHub before changing visibility to Public. Rotate previously exposed credentials and private calendar/feed links.
5. Set up your own local `.env` using `.env.example`. The `.env` must remain on your computer, not GitHub.

GitHub's web upload can also work, but the terminal method is more reliable for preserving subfolders and hidden files such as `.gitignore`.
