# jobs/

Working directory for the job finder. Full documentation lives in
`.claude/skills/find-jobs/`.

| Path | What it is |
|---|---|
| `config.yml` | Queries, geographies, employer watchlist, board definitions, thresholds. **Edit this, not the code.** |
| `seen.jsonl` | Every posting ever reported, by id and fingerprint. Committed deliberately — the scheduled digest runs in a fresh container each day, so without this in git every run would report the whole market as new. |
| `digests/<date>.md` | One digest per run: shortlist, near misses with blockers named, source warnings. |
| `postings/<date>/*.json` | Full normalised record of each shortlisted posting. Committed so a posting stays tailorable after it is pulled from the board. |
| `.reed_key` | Reed API key, if supplied. **Gitignored — never commit a credential.** |

## Usage

```bash
python3 scripts/find_jobs.py
```

```bash
python3 scripts/find_jobs.py --dry-run
```

```bash
python3 scripts/find_jobs.py --stub '<record id>'
```

The last of these writes `applications/<company>-<role>/jd.md`, ready for
`/tailor-cv applications/<company>-<role>/`.

## Enabling Reed

Reed's jobseeker API is officially licensed and keys are free from
<https://www.reed.co.uk/developers>. The adapter stays dormant and reports itself once per
run until a key exists:

```bash
echo 'YOUR_KEY_HERE' > jobs/.reed_key
```

Or set `REED_API_KEY` in the environment. Either way the key is never committed.
