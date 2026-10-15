# Snowball runtime log uploader

Version: 10.15.03

This helper periodically uploads **redacted, complete lines** from local `logs/server_YYYYMMDD.log` files to the private `wirex/snowball` repository on the separate `runtime-logs` branch. Runtime data is not committed to `main`.

## Behavior

- Polls every 15 minutes by default and runs an upload pass immediately at startup.
- Reads only `server_YYYYMMDD.log` files under the configured log directory.
- Uploads new lines in chunks of at most 256 KiB, up to four chunks per pass.
- Waits for complete newline-terminated records and resumes from a local offset state file.
- Redacts common API keys/tokens/passwords, labeled KIS account fields, emails, phone numbers, and common GitHub/Google/Slack-style secret formats.
- Uses content-hashed chunk names so retries do not overwrite different content.
- Stores the token only in the process environment. Never put it in source code, a plist, or the repository.
- Uses GitHub Contents API; each uploaded chunk becomes a commit on `runtime-logs`. Keep the repository private.

**Security note:** automated redaction is best-effort, not a guarantee. Review a sample upload before leaving this running. Add patterns to `REDACTION_PATTERNS` if your logs contain other sensitive fields. Revoke the token immediately if it is exposed.

## One-time GitHub setup

1. Create a **fine-grained personal access token** limited to `wirex/snowball` with **Contents: Read and write** permission. Do not grant broader repository permissions.
2. Create a local environment file outside the repository:

   ```bash
   mkdir -p ~/.config/snowball
   chmod 700 ~/.config/snowball
   cat > ~/.config/snowball/log-uploader.env <<'EOF'
   export SNOWBALL_GITHUB_TOKEN='PASTE_TOKEN_HERE'
   export SNOWBALL_GITHUB_REPO='wirex/snowball'
   export SNOWBALL_GITHUB_BRANCH='runtime-logs'
   export SNOWBALL_LOG_UPLOAD_INTERVAL='900'
   EOF
   chmod 600 ~/.config/snowball/log-uploader.env
   ```

3. Ensure the private `runtime-logs` branch exists. The uploader does not create branches automatically.

## Manual test (recommended before automation)

From the Snowball working directory:

```bash
cd ~/src/trading
set -a
source ~/.config/snowball/log-uploader.env
set +a
python3 log_uploader.py --log-dir ./logs --once
```

Check `runtime-logs/logs/YYYY/MM/DD/` on GitHub. Confirm secrets, account identifiers, email addresses, and phone numbers are redacted before enabling background execution.

## Run continuously

The process itself polls every 15 minutes. After the files are present locally, install the provided template and load it with launchd:

```bash
mkdir -p ~/Library/LaunchAgents
cp deploy/com.wirex.snowball-log-uploader.plist ~/Library/LaunchAgents/
launchctl load -w ~/Library/LaunchAgents/com.wirex.snowball-log-uploader.plist
launchctl start com.wirex.snowball-log-uploader
```

The template currently points to `/Users/wirex/src/trading`; adjust the paths if your checkout differs. The launcher reads the token from the protected environment file. Keep log uploading independent from the trading server so a GitHub/API outage cannot interrupt trading. Run `python3 -m unittest tests/test_log_uploader_redaction.py` before enabling the background process.

## Limits / operational notes

- New immutable chunk files are uploaded instead of replacing a growing daily file; this limits per-commit growth.
- At most four 256 KiB chunks are uploaded per pass. Backlogs drain over later passes.
- A log line larger than 256 KiB stops that pass rather than truncating the line.
- `.snowball_log_upload_state.json` is local runtime state and must not be committed.
- The first run starts at offset zero, so existing logs are uploaded in bounded chunks as well as newly appended lines.
