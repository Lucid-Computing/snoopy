# ui/: the agreement UI

The UI shows the product name, Snoopy; code, environment variables and image names keep `aiab`.

Where the lab and the auditor edit, dry-run, sign and track the plan, and watch the build and attestation. Design: section 4 of [docs/AIAB_DESIGN_SPEC.md](../docs/AIAB_DESIGN_SPEC.md). Nothing here is part of the enclave image.

## Run it locally

```sh
cd ui
uv sync                                   # creates ui/.venv; installs ../static editable
make account NAME=alice PARTY=lab         # local login; prompts for a password; writes ui/accounts.json (git-ignored)
make account NAME=bob PARTY=auditor
make dev-keys                             # dev keys for lab/auditor/logger in ~/.aiab-dev + trust.json
AIAB_TRUST_FILE=$HOME/.aiab-dev/trust.json make dev
# fish shell:  env AIAB_TRUST_FILE=$HOME/.aiab-dev/trust.json make dev
```

Open http://127.0.0.1:8090 and log in. To log in through WorkOS as well as local accounts, see [Login](#login). The UI reads and edits agreement folders in the checkout directly. Without `AIAB_TRUST_FILE` the UI pins the keys in `static/aiab/baked/trust.json`, which is right for reading the committed plan but means you cannot sign (those private keys are not yours). Optional: `AIAB_BOX_URL=https://…` shows what the box is running (`/aiab/manifest`).

For a demo without a lab member at hand, set `AIAB_LAB_KEY` to a lab signing key (base64 raw Ed25519, the content of `lab.key` from `make dev-keys`). While the server holds the lab root (`AIAB_LAB_ROOT_KEY`, below) it certifies this key itself; otherwise set `AIAB_LAB_CERTIFICATE` to the certificate the lab root made for it (the line in `lab.cert`). `make dev` sets the key and the root from `~/.aiab-dev` when the files exist. The lab card on the Sign screen then shows **Sign for the lab** to everyone who is not a lab member (and to lab members when the server holds no lab root), with "Authorized by:" and the name in `AIAB_LAB_SIGNER_AUTHORIZED_BY` when it is set. Pressing it (`POST /a/{id}/sign/lab`, with the digest the page showed) signs that version as the lab with the server's key, records the signature in the change log as made by the server and names who pressed it and who authorized it, and the Sign screen shows it as signed by the server. The route refuses when the plan changed since the page loaded or the box would reject it. Nothing signs by itself: creating, saving, applying from chat and re-opening for editing leave the lab unsigned. The signature freezes the plan like any other. The certificate must have been made by the lab root production trusts, for that key, otherwise the lab card offers no server Sign, the route refuses and the Sign screen says why. Whoever controls the server, and anyone logged in, can sign as the lab: for the prototype the lab key is treated as not secret.

To make each member's signing one click, without one shared key, set `AIAB_LAB_ROOT_KEY` and `AIAB_AUDITOR_ROOT_KEY` to the parties' root private keys (`lab-root.key` and `auditor-root.key` from `make dev-keys`; `make dev` sets them too). What follows is said for the auditor and holds for lab members the same way. Sign on the plan page, the agreements list and the Sign screen then carry `data-certify`: on an auditor's first Sign in a browser, `sign.js` makes a non-extractable Ed25519 key, posts its public half as JSON to `/sign/certificate`, checks that the certificate returned names that key and verifies against the trusted root, keeps the key and certificate in IndexedDB, and signs. Each auditor and each browser thus has a key of its own. The server refuses a root, the lab's key and malformed keys, certifies only for the caller's own party, and appends every certificate it makes to `issued-certificates.jsonl` next to the accounts file (`/data` on Render), with the login's username and display name; for WorkOS logins the username is only the email's local part. It certifies nothing if the root is not the one production trusts, and the Sign screen says why. While it holds a root, the Sign screen offers no browser setup for that party. For the auditor it offers no root form either and the root route refuses. A lab member can still submit a new lab root from the collapsed Replace root key section, behind a red button; that cuts off every key the old root certified and the server's Sign, until the server's variables hold the new root. Whoever controls the server can then certify a key and sign as the auditor; [THREAT_MODEL.md](../docs/THREAT_MODEL.md), "Prototype shortcut", lists what the real version changes and what a red-team review found.

To sign by hand: on the Sign screen, Set up signing (`assets/sign.js`) makes the party's root and a signing key with WebCrypto, has the root certify the signing key at once, downloads the root as a key file encrypted under the password the party chose, and keeps only the signing key (non-extractable, in IndexedDB) and its certificate in the browser; the root is not stored. If the box does not trust that root yet, the page submits it through the root form: a pull request (`keys/<party>-…`) that `approve-keys.yml` checks and merges, then the release that builds it into the box, while every page waits. Another browser opens the key file with Use this key file, which certifies a fresh signing key and drops the root again, with no release. A browser set up before root keys offers Continue with this key when the box trusts its key: that key becomes the root and certifies a fresh signing key. Sign this version signs the digest after a confirmation and stores the signature and the certificate through the upload route. Keys are per site, so a key set up on the Render UI is not on a local one. Keys kept outside the browser still work: Other ways to sign shows the `sign_digest.py` lines that make a key, certify it and sign, and the `openssl` command for a PKCS#8 key file; the signature and the certificate are pasted together. The UI never edits the trust file; it verifies certificates against the roots in the checkout's `static/aiab/baked/trust.json`, the same file on the deploy branch that the release bakes into the box. Signatures made with a key the party's root on production did not certify are refused everywhere, including here.

Nothing is deployed for an agreement: a signed agreement is run from the Runs screen, which sends the folder to the box with the records. Agreement drafts stay on the UI server (`agreements/` is git-ignored). Key pull requests use the deploy base (`AIAB_DEPLOY_BASE`, normally `production`) and the GitHub CLI when it is logged in (`gh auth login`). Several people may edit the same agreement: a save made from a page that showed an older version is refused, so nobody overwrites a change they never saw. (`AIAB_PUSH_DRAFTS=1` still exists to push drafts to the checkout's branch, off by default.) The branch model is in [docs/BRANCHES_AND_RELEASE.md](../docs/BRANCHES_AND_RELEASE.md).

## The product

`server/product/` is a second interface on the same server, for a plan that lives in a git repository of the lab. The lab connects the repository; Snoopy builds the newest commit into `plan.json`; the auditor reviews that version, comments and asks for changes; both sign one version; either starts a run of the agreed version; both read the result. No plan is edited in the browser. The product has its own state folder and never reads or writes `agreements/`. The address `/` and the sign-in page are the product's. The older pages described below keep their addresses, such as `/agreements`, `/logs` and `/how`, and nothing in the product links to them.

### What is where

| Page | Address | What it holds |
| --- | --- | --- |
| Home | `/` | What needs you first (the latest output when nothing does), what waits for the other organisation, the plans and the latest runs as tables, the sessions of each day as a chart with the last months, and the last events by day. Before the first plan: the five steps from a repository to a result |
| Plans | `/plans` | Every plan as a row: state, version, what it reads, what leaves the box. The lab connects a repository from here (`/connect`), which ends on the plan's page. No data source is asked for: it is chosen when a run starts |
| A plan | `/plans/<plan>` | Four tabs. Plan: one version read like a repository, with the data in, the steps, the values out and the files at the left, and the selected one with its lines at the right (`?v=<n>` and `?item=<key>`; without `v`, the agreed version, else the newest). Reviews (`/versions`): every version with its state and who signed, and for the lab the commits that did not build. Runs (`/runs`). Settings (`/settings`, the lab's only): the repository, the check for new commits, and removal, which is off once a version is signed |
| A review | `/plans/<plan>/versions/<n>` | The review of one version: its digest, both signatures and the one action, above two tabs. Changes: what the version changes in plain words, then the files as diffs against an earlier version (a first version shows all it does, and every file as added). Discussion (`/discussion`): everything said about it, in order, and a form for a comment |
| A commit that did not build | `/plans/<plan>/commits/<sha>` | The reasons, with the file and the line, and the command that checks a folder before a push. The lab's only |
| New run | `/plans/<plan>/runs/new` | The data source (one of this server's: a fact when there is one, a choice when there are several, `?source=<id>`) and the month (`?period=<id>`), then one action. A run records the source it was started on |
| A run | `/plans/<plan>/runs/<n>` | One page, no tabs: the facts of the run (version, data source, period, counts, who started it, duration), the output, the five stages with state and duration, the record. While the run goes on, the same page shows the stages advancing |
| Runs | `/plan-runs` | The runs of every plan, as a table: state, run, plan, version, data source and period, values, when, who |
| Data | `/data` | Each log source by month: sessions per day as a chart, the counts, the runs that covered the month, and New run on that source and month |
| Activity | `/activity` | What people and Snoopy did, by day, newest first, filtered by kind and, with several plans, by plan |
| How it works, Settings | `/how-it-works`, `/settings` | The documentation: one section a help topic, the same text as the side panel that an information icon opens from a page (`server/product/help_text.py`; a page adds a topic to `MORE`). The organisations with their members, this browser's signing key, and for the lab a link to each plan's Settings |
| Sign in | `/login` | The form or the provider's button, beside a picture that answers the pointer. The picture is decoration: without WebGL or scripts it is a still image |

A version is named by its number and, where identity matters, the first characters of its plan digest in mono (`v2 f795ebca`): the same bytes give the same characters, and they say nothing about whether the plan is good. The mark beside a state says who has signed: its left half is solid for the lab, its right half for the auditor.

Older addresses lead to these pages: `/plans/<plan>/reviews/<k>`, `/plans/<plan>/new-run`, `/plans/<plan>/versions/<n>/code`, `/plans/<plan>/runs/<n>/how-it-ran`, `/plan-runs/<id>`, `/plan-runs/<id>/report`, `/log-sources`, `/how-this-works`. An open page asks for news every 30 seconds, every second while its run or its connection goes on, every 2 seconds for a list of runs with one in progress, and replaces only the parts that changed; not in a hidden tab, nor under an open dialog. Dark (the default), light or the system's theme: the menu at your name. Every page can be read and every form sent without JavaScript, except a signature and "Forget this key", which the browser does itself.

### Review and sign

- **Start review**, or a first comment on a line, puts the Changes tab in review mode for the auditor. A line number opens a comment on that line; dragging over the numbers, or Shift and a second number, takes a range. The comments stay pending, for their author alone, until **Finish review** sends them together with one outcome: Comment, Request changes, or Approve and sign.
- The lab's comments on lines, and anyone's comment or reply in Discussion, are posted at once. Either side can resolve a comment.
- **Request changes** stops both signatures on that version. The lab answers by pushing a new version, which carries the open comments along, or the auditor withdraws the request.
- **Approve and sign** is the auditor's signature. The lab signs with **Sign version** in the head of the review, before or after. With both, the version is agreed and runs use it. A signature cannot be withdrawn.
- A newer version can be proposed over an agreed one: the agreed one keeps running until both have signed the newer. When the lab's newest commit goes back to the agreed version, the proposal ends and nothing else changes.

### Try it

```sh
cd ui
uv sync
make dev-keys                                                  # test keys in ~/.aiab-dev
uv run python -m server.auth add ines lab --name "Ines Moreau"        # prompts for a password
uv run python -m server.auth add samir auditor --name "Samir Haddad"
make demo                                                      # http://127.0.0.1:8093
```

Sign in as the lab at `http://127.0.0.1:8093` and as the auditor at `http://localhost:8093`: cookies and signing keys belong to an address, so one browser can hold both. `make demo` starts without `--reload`, keeps its state in `ui/product-data/demo` and stops with Ctrl+C. `DEMO_PORT`, `DEMO_DIR` and `KEYS` change its port, its folder and its keys. Start again with an empty product: stop the server and give `DEMO_DIR` a new folder.

`make demo` states that the logs in `ui/logs` (`prod/` and `plant/`) are synthetic (`AIAB_LOGS_SYNTHETIC=1`), and the sign-in page, Data, How it works and the lists of simulated runs repeat it. Use it only where that is true. Without logs there, a plan can be connected, reviewed and signed, and no run can start.

### Connect a repository

The repository holds `plan.yaml` at its root or in a folder, and the files it names. `plan.yaml` is the audit plan of [`plan_ir.py`](../static/aiab/baked/plan_ir.py) written in YAML; a step's Python can be a file of its own, `code: {$file: steps/summary.py}`. [`tests/product/fixtures/example`](tests/product/fixtures/example) holds three versions of one plan. `demo/results.json` is optional: the values a simulated run shows, written by the plan's author. It is not part of the plan and nobody signs it. A value can be a count of the run instead of a number: `"$sessions_read"` and `"$records_read"` (those the plan reads), `"$sessions"` and `"$records"` (all those of the period). Without the file the server makes the values up. In both cases they can contradict the counts beside them: the run's page and the downloaded report say that they were not measured, and who wrote them. Snoopy reads the Python and never runs it.

Check a folder before you push it:

```sh
cd ui && uv run --locked python -m server.product.check <folder>
```

It says what the server would say, with the file and the line. Exit code 0: the box would accept the plan. 1: it printed the reasons. 2: nothing could be checked. `--trust <file>` checks against the models of another trust file.

- A public repository: its `https://` address. Snoopy fetches one branch and never writes to the repository.
- A local one: `file:///path/to/plan.git`, when the server starts with the folder above it, for example `make demo AIAB_GIT_FILE_ROOTS=$HOME/plans`. It must be a bare repository (`git clone --bare <checkout> plan.git`) that keeps its files inside that folder: one that borrows objects from elsewhere (`alternates`, `commondir`, a link that leaves the folder) is refused.
- A private one: start the server with `AIAB_GIT_TOKEN`. Every member of the lab can then make the server read any repository that the token can read, so use a read-only token limited to the plan repositories. It is sent only to `AIAB_GIT_TOKEN_HOST`, never stored, never shown.

The server looks for new commits every 60 seconds and builds the newest one it finds. A webhook only makes it look sooner: `POST /hooks/push/<plan id>`, with the secret as a GitHub signature (`X-Hub-Signature-256`) or a GitLab token.

The data source is not a setting of the plan. Whoever starts a run chooses it on New run, among the sources this server holds. The one chosen at first is that of the plan's last run, else the one set on the plan by an earlier release, else the one whose id is the plan's own name for its data, else the first. The choice is not part of the signed plan, and each run's page names both the source and the plan's name for it.

A new version is compared with the agreed one, else the last one your organisation signed or reviewed, else the one it replaces. The Changes tab says which. The picker "Compared with", or `?base=<version>` in the address, chooses another.

### Variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `AIAB_PRODUCT_DIR` | `ui/product-data`; in the container `/data/product` | The state: plans, versions, reviews, signatures, runs, activity. Git ignores it. One server at a time: a second one on the same folder answers 503 on these pages |
| `AIAB_RUN_MODE` | `demo` | `demo`: runs are simulated. `box`: a run is sent to a box. A failed box run never becomes a simulated one |
| `AIAB_DEMO_STAGE_SECONDS` | `0` | How long a simulated run stays at each of its five stages, in seconds, decimals allowed, 60 at most. `0`: the run ends at once. The wait is only for the reader: the page says which stages are not done, and the result is the same. `make demo` sets 6. A box run ignores it |
| `AIAB_LAB_NAME`, `AIAB_AUDITOR_NAME` | with test keys, two invented names; else `The lab` and `The auditor` | The names on every page. Required with `box` |
| `AIAB_LOGS_SYNTHETIC` | unset | `1`: whoever runs the server states that all its logs are synthetic. Refused when the server downloads logs |
| `AIAB_GIT_POLL_SECONDS` | `60` | `0`: look only when somebody asks or a webhook calls. A number from 1 to 14 counts as 15 |
| `AIAB_GIT_FILE_ROOTS` | empty | Folders, separated by `:`, whose bare repositories a `file://` address may name |
| `AIAB_GIT_TOKEN`, `AIAB_GIT_TOKEN_HOST`, `AIAB_GIT_TOKEN_USER` | unset, `github.com`, `x-access-token` | A read-only token, the one host that gets it (with its port when it is not 443: `git.example.org:8443`), and the user name sent with it (GitLab: `oauth2`) |
| `AIAB_GIT_HOSTS` | empty | When set, the only hosts an address may name |
| `AIAB_GIT_PRIVATE_HOSTS` | empty | Hosts that may resolve to a private address |
| `AIAB_WEBHOOK_SECRET` | unset | At least 16 characters. Unset: the webhook answers 404 |

A state folder of the first round (`snoopy-state/v1`) is moved to the new format when the server starts: it prints one line, and the files it replaced stay in `backup-v1/` inside the folder. An older server refuses the moved folder. To go back, use a copy made before.

### What it does not do

- **A simulated run contacts no box.** The check of the two signatures and the counts of sessions and records are real. The result values come from `demo/results.json`, or this server makes them up. The pages and the downloaded file say so.
- **The minimum of a report covers whole-number values only.** The box reports a small count as 0 in a value of type `integer`, and leaves the same count exact in a value of type `number`. The report step in the Plan tab names the values it does not cover; the page of a run does not.
- **Runs on a box were never tried.** `AIAB_RUN_MODE=box` is written and tested with a stand-in for the box's command line only.
- **The server holds both root keys** (`AIAB_LAB_ROOT_KEY`, `AIAB_AUDITOR_ROOT_KEY`), so whoever controls it can certify a key and sign as either organisation: [THREAT_MODEL.md](../docs/THREAT_MODEL.md), "Prototype shortcut". It also draws the page a person signs from: a hostile server could show one plan and have another signed. A person can download `plan.json` and compute its digest elsewhere, with the command on "How it works", "Check a digest yourself".
- Comments, dates and names are not signed. Who can write in the state folder is trusted for them. Signatures and plan digests are verified each time they are read.
- The auditor does not see a commit that did not build, nor the address of the repository. The lab sees both.
- No e-mail is sent, no run can be stopped, and there is one plan in a folder and one branch for a plan.

### Work on it

```sh
cd ui
uv run --locked python -m pytest -q tests/product                                # needs git, node; no network
PYTHONPATH=. uv run --locked python tests/product/gallery.py --port 8099          # every state of every page, on samples
PYTHONPATH=. uv run --locked python tests/product/product_server.py --port 8103   # the product alone, with a repository to push to
```

`product_server.py --state` starts it at one point of the journey (`--help` lists them); `?as=lab` or `?as=auditor` on an address signs you in. In `server/product/`: `views/` is the contract between the server and the templates, `pages/` fills it from the stored records, `routes/` answers the addresses, `words.py` and `words_*.py` hold the sentences. `templates/_ui.html` holds the components every page is made of, and `tests/product/samples/` one example of each state. `test_product_journey.py` plays the whole journey as two people; `test_product_movement.py` checks what kind of link leads where.

In `assets/product/`: `tokens.css` holds the colours of both themes (the accent is Lucid's cobalt), the type and the spacing; `base.css` the frame, `parts.css` the components, `code.css` code and diffs, `pages/` what one page or area adds. `flow.js` sends forms in place and refreshes the live parts; `ui.js` runs menus, dialogs and the help panel. `juice.css`, `juice.js` and `pages/juice-*` are the motion: they change no fact on a page, and under `prefers-reduced-motion` nothing moves. The content policy (`render.py`) allows no inline script or style. Three signs mean the same everywhere: a solid amber square leaves the box, a dashed line or a hollow square was not run on a box (simulated, a test key), a cobalt edge or block is yours to act on. The fonts are Uncut Sans and Commit Mono, the icons Tabler's; their licences are beside them.

## Login

Who may use the UI, and which party they are, is decided outside the agreement: one account per person, each bound to `lab` or `auditor`. Only a user's own party's signature and key submissions are accepted from them.

With `OIDC_ISSUER`, `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET` set (in `ui/.env` locally, in the service environment on Render), people sign in through WorkOS AuthKit, or any OpenID Connect provider: *Sign in with WorkOS* sends the browser to the provider (authorization code with PKCE); the provider sends it back to `/login/callback` with a code; the server exchanges the code, checks the ID token's signature against the provider's published keys, its issuer, audience, expiry and nonce, and sets the same signed `aiab_ui` cookie as before (12 hours). Two checks decide who gets in:

- **The provider** says who the person is: their email, checked by WorkOS. An optional provider group (`OIDC_GROUP`, off by default) can also be required in the ID token's groups claim; Okta can put one there (with `OIDC_SCOPES="openid profile email groups"`), WorkOS cannot.
- **The admin list.** [`admins.json`](admins.json) (`UI_ADMINS_FILE` overrides the path) lists the emails that are the lab. Everyone else the provider signs in is the auditor. The file is committed with the code, so the split is decided in the repository: `make admin EMAIL=…` (or `REMOVE=1`), commit, deploy.

- **The email lists**, when set, replace the admin list. `UI_LAB_EMAILS` and `UI_AUDITOR_EMAILS` are comma lists of addresses, set in the service's environment. With either one set, the provider signs in an email on one of the two lists as that list's party, only when the ID token says `email_verified` is true, and `admins.json` is not read. With `UI_AUDITOR_EMAILS` unset, every other verified email gets in as the auditor, except one whose part before the `@` is a listed person's. With it set, any other email is refused on the sign-in page. A variable set to nothing counts as set, so both empty refuses everyone. An entry that is not an address, or an address on both lists, stops the server at start. Unset, sign-in is as described above; the start log says which of the two holds. Addresses are compared whole and without case; a domain cannot be listed. The lists cover the provider only: a local account still gets in with its password.

The change log records the part of the email before the `@`. Taking a person off the admin list or an email list takes effect when their cookie expires. Log out ends the UI session; WorkOS keeps its own, so the next sign-in picks the same person unless you use a private window (Okta, which has an end-session endpoint, gets a full sign-out).

The WorkOS side is one Connect application (OAuth, first-party, confidential, redirect URI `<ui>/login/callback`) with a credential; the issuer is the environment's AuthKit domain. The one for the AIAB › Staging environment exists already; its IDs and the exact clicks are in [docs/OIDC_AUTH_MIGRATION.md](../docs/OIDC_AUTH_MIGRATION.md), which is also the plan for moving a deployment from local accounts.

Local accounts in `UI_ACCOUNTS_FILE` (hashed passwords, `make account`) work next to WorkOS: the sign-in page shows the WorkOS button, and its link "Sign in with a password" leads to the password form (`/login/local`). They are for demo users the operator makes on this side, and a way in when WorkOS is down. Without the three settings they are the only login, which is the laptop default.

## Logs: what the logging proxy recorded

The Logs screen shows every call that went through a logging proxy, grouped into sessions, by its metadata only: who, when, model, status, size and message count. The text of a call is never shown or served by this server (the `/logs/earlier` and `/logs/raw` routes answer 404 for proxied calls): it is for the box, which receives it sealed. The list groups them by month, newest start first, with one mark per request, red for one that failed, and sorts by start, by number of requests or by what a run would send. The search looks in what a row shows, the model and the start of an id. A session's page draws its requests in time and shows the facts of the one you choose (`server/logview.py`). There are two proxies, chosen with the selector at the top of the page (`?logs=prod` or `?logs=dev`; Dev Agent Logs is the default), and both can be configured at once. **Prod Agent Logs** needs the reader key in `AIAB_LOG_KEY` (sent as `x-log-key`; `AIAB_LOG_URL` sets or overrides the proxy URL). **Dev Agent Logs** needs the test proxy's shared key in `AIAB_PROXY_KEY` (sent as `x-proxy-key`; `AIAB_PROXY_URL` overrides the address). Either goes locally in `ui/.env`, git-ignored, and in production as an environment variable; a source without a key is shown on the selector but cannot be chosen. Segments are downloaded into a subfolder per source of `AIAB_LOGS_DIR` (`prod/` and `dev/`; default `ui/logs/`, git-ignored; on Render `/data/logs` on the disk, so they survive redeploys), checked against the sha256 the proxy lists, and never deleted. Test segments that an earlier version left at the root of `AIAB_LOGS_DIR` are moved into `dev/` at the first start. A background thread per source fetches new segments every 5 minutes from the moment the server starts (production re-sends its whole live part each time); "Refresh logs" fetches the shown source at once. The session list shows 50 sessions per page. While a source's first fetch runs, the page refreshes itself until there is something to list. **Slack Logs** is a third source of another kind: a static copy of a channel export, one JSON lines file per channel (nothing is fetched or updated by this server; "Refresh logs" is off). It is committed to the repository encrypted, as `ui/data/slack-export.enc` (`AIAB_SLACK_BUNDLE` overrides the path; the `*.jsonl` files tarred, zstd-compressed and sealed with AES-256-GCM; `server/slackexport.py`), because the repository is public and the export is internal. A server that holds the key in `AIAB_SLACK_EXPORT_KEY` opens the bundle into `AIAB_LOGS_DIR/slack` at every start; on a laptop `AIAB_SLACK_EXPORT` can name the export folder instead and it is read in place. A new scrape is a new bundle: `cd ui && AIAB_SLACK_EXPORT_KEY=... uv run python -m server.slackexport pack <folder>` rewrites the file, which is then committed (each one is about 1 MB with no delta to the last, and stays in the history; `newkey` prints a fresh key for a first bundle). Each message is one record with its author and time; a session is a thread, or a channel and day for messages outside threads, and the page shows a thread whole. **GitHub Logs** is a fourth source, built the same way: an organisation's public repositories (forks left out; private repositories are never read), with issues, pull requests, their comments and reviews, and the commits on each default branch (message and changed files, not diffs). `cd ui && uv run python -m server.githubexport fetch <folder>` fetches them through the signed-in `gh` command line, one JSON lines file per repository, and `pack <folder>` seals them into `ui/data/github-export.enc` (committed, like the Slack bundle; `AIAB_GITHUB_BUNDLE` overrides the path) under `AIAB_GITHUB_EXPORT_KEY`; the server opens that bundle into `AIAB_LOGS_DIR/github` at every start, or reads the folder `AIAB_GITHUB_EXPORT` names in place. A session is an issue or pull request thread, or a repository's commits on one day. The sources are listed in `log_sources_from_env` in `server/config.py`; another variety is one more entry there. `AIAB_LOG_SOURCES` names the ones the pages offer, a comma list of ids (`prod`, `dev`, `slack`, `github`, `plant`); its default is `prod,plant`, so Dev Agent Logs, Slack Logs and GitHub Logs are off until named.

## Runs: a signed agreement against the live box

The Runs screen picks an agreement signed by both parties, copies its folder (signatures included) into the run, and performs six steps on that copy, each as one call of `python -m auditor.baked` from the static part: verify the plan's signatures, attest the box and pin its identity, seal the chosen records to the box's encryption key and sign them with the demo logger key (the plain records are then deleted from the run folder; a box that publishes no encryption key gets them unsealed), submit them together with the signed plan, wait for the signed report, verify the report offline against the copy. The input is recorded sessions from one log source of the Logs page (the same selector; a run never mixes sources, and the run's label names the one used), which `server/proxylogs.py` turns into box records (`stream` is `proxy`, `agent_id` is the proxy's user name); the page warns when the plan's `input_scope`, if it has one, would make the box refuse them. The list shows past runs by month, 20 to a page, with the outcome first; a run whose plan did not verify says "signatures not verified" under the digest. A run's page (`server/run_page.py`) says the outcome, then the report field by field with what each field means, then three checks (the plan's signatures, the box, the report), which sessions were sent, the time each of the six steps took and, folded, what each command returned. While a run goes the page updates itself, and the browser tab is renamed when it ends. It needs `lab.token` and `logger.key` in `AIAB_DEMO_KEYS` (default `~/.local/share/aiab-audit-demo/`), held by the box operator, and the release pins in the checkout must be the release the box runs, otherwise step 2 refuses. Runs are folders under `AIAB_RUNS_DIR` (default `ui/runs/`, git-ignored) holding the frozen `plan/`, the CLI's output files and `state.json`.

## How to read this (in order)

The UI calls the static part's own functions, so it cannot disagree with the box:

| File | What it is |
| --- | --- |
| [`../static/aiab/baked/plan_ir.py`](../static/aiab/baked/plan_ir.py) | The plan format: the graph's schema, the checks the box applies, the derived report schema and limits. |
| [`../static/aiab/baked/bundle.py`](../static/aiab/baked/bundle.py) | `bundle_files`, `file_digest` (the plan digest), `load_bundle` (the boot-time checks), `restrictions`. |
| [`../static/aiab/baked/graph.py`](../static/aiab/baked/graph.py), [`worker.py`](../static/aiab/baked/worker.py) | The engine that runs the graph, and the sandboxed process it runs in. |
| [`../static/auditor/baked.py`](../static/auditor/baked.py) | `digest`, `sign`, `verify`, `commit-evaluation` and the run/report client. |
| `../agreements/<name>/` | An agreement: `plan.json` (the graph), tests, signatures, `history.jsonl`. Git-ignored. |
| [`server/config.py`](server/config.py) | Environment variables → settings. |
| [`playground/`](playground/) | The plan builder: the graph-and-JSON editor embedded in the plan page, built once into `playground/dist`. |
| [`server/auth.py`](server/auth.py) | Login: OpenID Connect against WorkOS or any provider (authorization code with PKCE, ID token checked, `admins.json` says who is the lab, everyone else is the auditor: `python -m server.auth party`) turned into the UI's signed session cookie; and, next to it or alone, local accounts with hashed passwords (`python -m server.auth add`). |
| [`server/plan_view.py`](server/plan_view.py) | Turns the plan folder into what the screens show; saves the plan through the box's loader, stores signatures, archives old-format agreements. |
| [`server/box.py`](server/box.py) | Reads the box's manifest and health. Never writes. |
| [`server/publish.py`](server/publish.py) | The git side: a key change as a branch and pull request with `gh`, draft backups, the checkout following its branch. |
| [`server/runs.py`](server/runs.py) | The Runs screen's steps: each one a call of the static part's `auditor.baked` CLI, results on disk. |
| [`server/run_page.py`](server/run_page.py) | What a run's page shows, worked out from what the run recorded. It decides no outcome, and what was not recorded is said to be not known. |
| [`server/proxylogs.py`](server/proxylogs.py) | The Logs screen: fetches the logging proxy's segments (every 5 minutes in the background), groups requests into sessions, converts them to box records. |
| [`server/logview.py`](server/logview.py) | What the Logs pages say and draw about sessions: names, summaries, one mark per request. Metadata only. |
| [`server/released.py`](server/released.py) | What leaves the box, from a plan: each report field with its type, its meaning and an example, for the plan, Sign and run pages. |
| [`server/feedback.py`](server/feedback.py) | The Feedback form's entries and the post-it notes: one append-only JSONL file each in `AIAB_FEEDBACK_DIR`, and an optional email to a Slack channel (`AIAB_FEEDBACK_EMAIL_TO`, `AIAB_SMTP_*`). |
| [`server/app.py`](server/app.py) | The routes, one per screen or form. |
| [`server/templates/`](server/templates/) | One HTML file per screen. A name that starts with `_` is a part other pages include: `_agreement_head.html` the title and tabs of an agreement's pages, `_released.html` what leaves the box, `_copy_behind.html` the message when the checkout is behind GitHub, `_icons.html` the icons, the signature line and the question Edit asks. The scripts are small files in `assets/`: the confirm dialog, menus and copy buttons (`parts.js`), dropdowns (`select.js`), pages that refresh themselves (`live.js`), the chat panel, browser signing (`sign.js`) and post-it notes (`notes.js`); the builder is its own bundle in an iframe. |
| [`server/template/`](server/template/) | The minimal valid agreement that "New agreement" starts from. |
| [`server/devkeys.py`](server/devkeys.py) | Development keys in the box's format: a root and a certified signing key per party, and a trust file pinning the roots. |
| [`assets/sign.js`](assets/sign.js) | Browser signing: makes, backs up, imports and stores the party's key in the browser and signs the digest there; the signed bytes are the protocol's, checked against the Python verifier by `tests/test_browser_signing.py` under Node. |
| [`assets/sign_digest.py`](assets/sign_digest.py) | Standalone: sign a digest with a private key, or recompute a digest from `plan.zip`. |
| [`tools/proxy_to_records.py`](tools/proxy_to_records.py) | Convert a test-proxy log segment into box records (plan transcripts). |
| [`server/agreement_rows.py`](server/agreement_rows.py) | What the Agreements list and an agreement's History say. The list is grouped for its reader: needs your signature, waiting for the other party, signed by both, not ready to sign; a group shows 20 rows, then "Show all". The History lists what happened by month; a plan change opens to its diff, a run links to its page, and a signature made with the server's key says so. |
| [`server/display.py`](server/display.py) | How every page writes a date (`28 Dec 2026, 09:12`, UTC), a number, a size, a duration, a digest and a failure message: one form each, as template filters. |
| [`assets/`](assets/) | The look of the older pages: paper ground, one white sheet per page, ink, cobalt for "your turn" and "where you are". `tokens.css` holds the tokens, the plain elements, buttons and fields; `aiab.css` the shared parts (header, title block, lists, tables, signature lines, dialogs, notes) and the pages with no file of their own (How it works, Feedback); `area-agreements.css`, `area-plan-sign.css`, `area-logs.css` and `area-runs.css` what only those pages use. A rule two groups need goes in `aiab.css`, once. `swiss.css` and the `legacy` block of `aiab.css` are the old rules, which lose to all of these: add nothing there. Feedback is a word in the header, and a confirm dialog names its act. `parts.js` runs the dialog, menus and copy buttons. `brand/` holds the Lucid lockup and favicons and `fonts/` Geist and Geist Mono (SIL Open Font License, `fonts/OFL.txt`), all copied unedited from lucidcomputing.ai. `product/` is the product's own set ([Work on it](#work-on-it)): the two share only `sign.js`. |
| [`server/product/`](server/product/) | The product: its routes, pages, templates and state ([The product](#the-product)). |

## The plan builder

`playground/` is the plan builder: a React app that edits the plan as a graph of blocks (its
menu: Log Source, Query, Auditor LLM, AND, OR, Report) or as `plan.json` text, with every
step showing what it reads and what it produces. The plan page embeds it in an iframe at
`/audit-plan-playground/?agreement=<id>`; it loads the agreement's `plan.json` from
`GET /a/<id>/plan.json` and saves with `PUT`, which runs the box's loader
(`aiab.baked.bundle.load_bundle`) and refuses, with the loader's reasons per node, anything
the box would refuse. Saving needs the edit lease and the version the page saw, like every
other save. Without the `agreement` parameter the same page is the standalone playground
(samples, localStorage, no server), also served behind the login.

A plan that is only read shows its values as text, with no disabled fields, and the frame
takes the height of its diagram. While editing, each change is saved by itself and the plan
page keeps the digest, Sign and the checks before signing true to the saved version. The plan
file is a tab in place of the diagram, in both.

The builder is built once into `playground/dist` (`pnpm install && pnpm build` in
`playground/`; the Docker image does this in a node stage). Its rules mirror the box's
(`static/aiab/baked/plan_ir.py`): a plan the builder shows as valid is a plan the box loads.
See [playground/README.md](playground/README.md).

Agreements written for the previous plan format (`plan.py` and a `plan.json` of schema
`aiab-baked-plan/v1`) are moved to `agreements/_archive/` when the server starts or the
Agreements page loads. They are listed there read-only with a Delete button; the box no
longer runs that format.

## What this first version does and does not do

Does: login per party; the Runs screen that drives the auditor CLI against the live box; the how-it-works screen; agreements as folders, create, delete; the plan builder (a graph of blocks) saving through the box's loader; a change log with lab/auditor attribution; the box's own loader check on every load; the plan digest, a standalone signing tool and signature paste verified against the trust file; lock on a valid signature; Run, which sends the signed agreement with the records; reading the box manifest and health; feedback from any page but the product's, as the Feedback form (text and an optional name) or a post-it note left on the page, which the lab reads at `/feedback` (`docs/FEEDBACK_FORM_PLAN.md`).

Does not yet: the dry run (deferred; the static part's `python -m aiab.dryrun` works from the terminal), merging (people and CI do that), GitHub login, comments (the product has them), the attestation verifier, run submission. The state lives in the agreement folders and the box; the server keeps only login sessions and the feedback files, no database.

## Plan chat

Set `ANTHROPIC_API_KEY` in the backend environment (on Render, in the service's
Environment settings; locally, in git-ignored `ui/.env`). Plan chat uses
`claude-opus-5-5`. The key stays on the backend; messages and the current plan
bundle are sent to Anthropic, including the plan schema and runtime restrictions.
This authoring model does not change the audit model pinned inside the plan.

Choose **Create with AI** when making an agreement, or use the chat panel on an
unsigned plan. AI creation is disabled when the server has no key. Send a request,
review the summary and expandable file diffs, then **Apply to draft**, **Revise**,
or **Discard proposal**. You can keep chatting to refine an unapplied proposal,
including one that failed structural validation. Each request carries at most one
candidate (34 files, 64 KiB per file, 256 KiB total), with the authoritative draft
digest. Generated files are never executed during chat. The box's bundle loader
checks structure before a proposal can be applied, and checks it again on save.
These checks do not run behavioral tests or establish classifier correctness.
A proposal cannot apply after the draft
has changed or acquired a valid signature. Applying records the actor in Changes,
clears evaluation results for the old version, and uses the existing draft push
workflow. Apply backs up all touched files, evaluation and history before writing,
and rolls them back on a save failure, including partial history writes. Signing
and running remain separate actions.

Conversation history and the pending proposal exist only in the open page's
memory. Applying refreshes the saved plan without clearing chat; applied and
discarded actions become explicit conversation context. Navigation and **New
chat** warn before clearing conversation, typed messages or pending proposals.
Ctrl/Cmd+Enter sends; Enter inserts a newline. Failed requests keep the message
available for retry without adding duplicate turns. **Stop waiting** cancels the
browser's wait; the server/provider may still finish and bill the request.
An expired session exposes a sign-in link in a new tab and backs up only the typed
message in sessionStorage for recovery after sign-in. Provider errors are shown
without raw response bodies or credentials.

Run feature checks with `PYTHONPATH=. uv run pytest -q tests` from `ui/`.

The browser regression fixture uses temporary draft files and a mocked Anthropic
transport; it does not call Anthropic or modify production. From the repository
root, run `PYTHONPATH=ui uv run --project ui python ui/tests/browser/plan_chat_server.py`.
The Sign screen has its own fixture and script: `ui/tests/browser/sign_server.py` and
`node ui/tests/browser/sign.cjs`, which set up signing in a browser, write its root into the
fixture's trust file, sign, remove the signature and forget the key.
`node ui/tests/browser/quick_sign.cjs` drives the one-step Sign of the plan page and the
agreements list against the same server; restart the server between the two.
In another terminal, run `node ui/tests/browser/plan_chat.cjs` with Playwright on
Node's module path (or set `PLAYWRIGHT_MODULE` to its installed module directory).
The scripts use the headless shell Playwright has cached; override with `CHROME_PATH`.
No page includes the chat today, so its fixture server puts it on its own plan page.
The script covers desktop and mobile interaction, proposal repair and revision,
retry, cancellation, navigation protection, sign-in recovery, and Apply.

## Deploying on Render

The UI is one Docker container with a persistent disk. [`../render.yaml`](../render.yaml) defines it; [`Dockerfile`](Dockerfile) builds it (from the repository root, filtered by `Dockerfile.dockerignore`); [`docker-entrypoint.sh`](docker-entrypoint.sh) runs on every start.

1. Push the branch named in `render.yaml` (`branch:`) to GitHub.
2. On render.com, sign in with GitHub, choose **New → Blueprint**, pick this repository. Render reads `render.yaml` and asks for the values marked `sync: false`:
   - `GITHUB_TOKEN`: a GitHub token that can push branches and open pull requests on this repository (fine-grained token with Contents and Pull requests read/write, or a bot account's token). Key submissions push with it.
   - `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`: the AuthKit domain and the Connect application's client ID and secret; see [Login](#login) and the migration doc for the AIAB › Staging values. Emails in `ui/admins.json` (committed) are the lab; any other WorkOS user is the auditor.
   - `UI_BOOTSTRAP_ACCOUNTS`: optional; local password accounts, `lab@lab.com:lab:<password>,...` (6 characters or more). Checked on every start: names not yet in the accounts file are added, existing ones are left alone. They work next to WorkOS; `make account` in the service's shell adds more.
   - `AIAB_LAB_KEY`: optional, prototype; a lab signing key for the Sign panel on the lab card. `AIAB_LAB_CERTIFICATE`: its certificate, needed only when the server does not hold the lab root.
   - `AIAB_LAB_ROOT_KEY` and `AIAB_AUDITOR_ROOT_KEY`: optional, prototype; the parties' root private keys, so the server certifies each member's browser key on their first Sign.
   - `AIAB_LAB_SIGNER_AUTHORIZED_BY`: optional; the name the lab card shows as "Authorized by" beside the server's Sign.
   - `LAB_TOKEN`, `LOGGER_KEY`: optional, only for the Runs screen; from the box operator.
   - `AIAB_LOG_KEY`: optional, only for the Logs screen; production's log reader key.
   - `AIAB_PROXY_KEY`: optional, only for the Logs screen; the test proxy's shared key. Both keys can be set: the Logs screen then offers both sources.
   - `AIAB_LOG_SERVER_URL` and `AIAB_LOG_SERVER_KEY`: optional; read Prod Agent Logs through the proxy's log server (`logger/`) instead of downloading them. `AIAB_PROXY_SERVER_URL` and `AIAB_PROXY_SERVER_KEY` do the same for Dev Agent Logs. With both of a pair set, this server lists that source's sessions by metadata, gets a run's records already sealed to the box, and downloads no readable log of it; that proxy's own key is then unused. The key is the one the log server holds for this environment's box.
   - `AIAB_SLACK_EXPORT_KEY`: optional, only for the Logs screen; the key that opens the committed Slack export bundle (`ui/data/slack-export.enc`; `AIAB_SLACK_BUNDLE` overrides the path). Slack Logs is then read from the bundle, opened at every start.
   - `AIAB_SLACK_EXPORT`: optional; a folder of the Slack export read in place instead of the bundle (a laptop setting).
   - `AIAB_PLANT_HUB_URL` and `AIAB_PLANT_HUB_KEY`: optional, only for the Logs screen; the address of the RSI plant's hub (its read API) and a reader's token for it. The hub's list of runs is then kept in `AIAB_LOGS_DIR/plant`, by metadata only, and asked for again every five minutes; no file of a run is kept. A run's records are fetched from the hub only when an agreement runs on it, and written a record at a time ([`server/planthub.py`](server/planthub.py)). `AIAB_PLANT_EXPORT` names a folder of plant exports to read in place instead, when no hub is set.
   - `AIAB_MAX_SEND_MB`: optional, default `50`; the most a run may send, in MB of records. The plan builder's session picker shows each session's size and the total against it and takes no tick past it, a save over it is refused, and so is a run's start (sizes change after signing). A run sends the sessions the agreement's Log Source names: none named, none sent. The export and submit steps hold every record of a run in memory at once, about 4 MB for each MB sent; `0` lifts the limit.
   - `AIAB_GITHUB_EXPORT_KEY`: optional, only for the Logs screen; the key that opens the committed GitHub export bundle (`ui/data/github-export.enc`; `AIAB_GITHUB_BUNDLE` overrides the path). `AIAB_GITHUB_EXPORT` names a folder to read in place instead.
3. Apply. Render builds the image and starts it; the first start clones the repository onto the disk at `/data/repo` (and adds the local accounts from `UI_BOOTSTRAP_ACCOUNTS`, if set).
4. Open the service URL, log in, and submit each party's public key on a Sign screen, as locally.

What lives where: the image holds the UI code and the static part it imports; the disk holds the checkout the UI edits (`/data/repo`), the accounts, the trust file, the runs and the product's state (`/data/product`). Redeploys replace the image and keep the disk. `AIAB_CHECKOUT_BRANCH` is the branch whose release pins and trust file the UI works with. Agreement drafts live on that disk and never reach GitHub.

### A second service from production's image

The same image can serve a second group of people, for example another organisation, as a separate Render service. The code is shared; the settings, the disk and the people are the service's own.

1. Create an image-backed web service from `ghcr.io/lucid-computing/aiab-ui:production` with its own disk at `/data`.
2. Set, for this service only:
   - `UI_SESSION_SECRET`: a new random value. A cookie from a service with the same secret is accepted here.
   - `UI_LAB_EMAILS` and `UI_AUDITOR_EMAILS`: the people who may sign in, and their party ([Login](#login)). Without them anyone the provider signs in is the auditor here. With only `UI_LAB_EMAILS`, those are the lab and every other email the provider verifies is the auditor, so the provider's own invitations decide who else gets in. Two addresses with the same part before the `@` are refused at start: that part is the username, and it decides whose sessions an auditor sees.
   - `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, and this service's `<url>/login/callback` among the application's redirect URIs. A service without lists admits anyone its provider signs in, as the auditor. So before this service opens, the first one needs its own email lists, with `UI_AUDITOR_EMAILS` set (unset, every verified email is still the auditor there), or a provider that does not let this group's people sign up; a separate provider environment for this service does not by itself keep them out of the first.
   - `AIAB_REPO`, `AIAB_CHECKOUT_BRANCH=production`, `AIAB_AUTO_PULL=1`: the release pins and trust file of the box it runs on.
   - `AIAB_LAB_ROOT_KEY` and `AIAB_AUDITOR_ROOT_KEY`: the roots the box trusts, the same values as on the first service, so that each member's browser key is certified on their first Sign. Without them nobody here can sign: the other ways are a root key file from the first service's people, or submitting a new root, which step 3 rules out. With them this service can certify a key for either party (prototype; [THREAT_MODEL.md](../docs/THREAT_MODEL.md), "Prototype shortcut").
   - `AIAB_LOG_SOURCES=prod` with `AIAB_LOG_SERVER_URL` and `AIAB_LOG_SERVER_KEY` of this group's own log server; `LAB_TOKEN` and `LOGGER_KEY` for the Runs screen, as on the first service.
3. Start from an empty environment, not a copy of the first service's, and leave unset whatever belongs to the first service's people: its log keys and log server (`AIAB_LOG_URL`, `AIAB_LOG_KEY`, `AIAB_PROXY_KEY`, `AIAB_PROXY_SERVER_*`), `AIAB_PLANT_HUB_*`, `AIAB_SLACK_EXPORT_KEY`, `AIAB_GITHUB_EXPORT_KEY`, `AIAB_LOG_OWNERS`, `ANTHROPIC_API_KEY` (plan chat sends the plan to Anthropic), `AIAB_FEEDBACK_EMAIL_TO` and `AIAB_SMTP_*`, `AIAB_PUSH_DRAFTS`, and `UI_BOOTSTRAP_ACCOUNTS` (each local account is a way in that the email lists do not cover). Leave `AIAB_LAB_KEY`, `AIAB_LAB_CERTIFICATE` and `AIAB_LAB_SIGNER_AUTHORIZED_BY` unset as well: with them every member here who is not the lab is offered Sign on the lab card, and the box accepts that signature for both groups. Give `GITHUB_TOKEN` no value, or a token that can only read: with one that can push, a lab member here can submit a new lab root, and the release that follows replaces the root for both groups. These settings and the disk are the separation; no code tells the two groups' data apart.
4. Put the service's deploy hook in the repository secret `RENDER_DEPLOY_HOOK_URL_PRODUCTION_2`. Every production build of the image is then deployed to both services (`.github/workflows/build-ui-image.yml`); without the secret the second one is skipped.

Both services send runs to the same box, which holds one lab root and one auditor root and cannot tell the two groups apart: a key certified on either service signs as its party for either group's agreements. Setting `UI_LAB_EMAILS` or `UI_AUDITOR_EMAILS` on the first service takes the same care as here: list everyone who must keep access before the deploy. Only `UI_AUDITOR_EMAILS` keeps other people out.

To try the container locally against a throwaway bare repository instead of GitHub:

```sh
docker build --platform linux/amd64 -f ui/Dockerfile -t aiab-ui .   # Render runs amd64 only; a default build on an Apple Silicon Mac is arm64 and will not start there
docker run --rm -p 8090:8090 -v /path/to/origin.git:/origin.git -v aiab-data:/data \
  -e AIAB_REPO=Lucid-Computing/snoopy -e AIAB_REPO_URL=file:///origin.git \
  -e AIAB_CHECKOUT_BRANCH=ui-design -e UI_BOOTSTRAP_ACCOUNTS=teddy:lab:lab-pass-123 aiab-ui
```

Environment, for any host: `AIAB_AGREEMENTS_DIR` (default `../agreements`), `AIAB_GIT_DIR` (the repository key submissions push from, default the checkout), `AIAB_DEPLOY_BASE` (base branch for key PRs, default `production`), `AIAB_TRUST_FILE` (default the checkout's `static/aiab/baked/trust.json`; set it to a dev trust file for local signing with dev keys), `AIAB_BOX_URL` (default the host in the release pins), `AIAB_RUNS_DIR`, `AIAB_DEMO_KEYS`, `AIAB_RELEASE_FILE`, `AIAB_PUSH_DRAFTS`, `AIAB_AUTO_PULL` (fast-forward the checkout to its remote branch every minute when clean; on by default on Render), `OIDC_ISSUER`, `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET` (WorkOS or other OpenID Connect login; `OIDC_PROVIDER_NAME`, default `WorkOS`, names it on the login page; `OIDC_GROUP`, off by default; `OIDC_SCOPES`, default `openid profile email`; `UI_ADMINS_FILE`, default `ui/admins.json`; `UI_LAB_EMAILS` and `UI_AUDITOR_EMAILS`, unset by default, the only emails the provider signs in and their party; `UI_ACCOUNTS_FILE`, default `ui/accounts.json`, holds local password accounts, which work with or without the provider), `UI_SESSION_SECRET` (random per start if unset). The container's entrypoint sets the path variables from `AIAB_DATA` (default `/data`). No private signing key is ever configured on the server.

## Integration contract with the box

The UI owns drafting, review, preview, offline signature collection and run/report
presentation. It remains outside the enclave image. The active target is section 4
of [v0.5](../docs/AIAB_DESIGN_SPEC.md); see [operations](../docs/BAKED_PLAN_OPERATIONS.md)
for the actual schemas and commands.

The plan builder changes an agreement's `plan.json`. Both
parties sign the exact folder digest offline using `python -m auditor.baked`;
private keys never go to the UI, CI or box. Nothing is merged or built for a plan:
each run sends the file and both signatures to the box, which verifies them against
the keys in its image. Do not call `POST /aiab/plans`: it is not served.

Read `GET /aiab/manifest` for restrictions, the image commitment and the model binding;
verify these through the attested client against the approved release. Submission is
`POST /aiab/runs` with complete records, scope, authenticated source evidence and the
signed plan. Poll `GET /aiab/runs/{run_id}/report` and verify the v3 signed
envelope. A display of a server-supplied hash alone is not attestation verification.

### Release pins and editable drafts

Runs verify the box against the release pins in the checkout at `/data/repo`, which
follows its branch (`AIAB_AUTO_PULL`) and is pulled once more when the pins and the box
disagree. Agreement drafts are git-ignored there, so a pull never touches them. When
`AIAB_BOX_URL` is unset, the status view uses the host in `AIAB_RELEASE_FILE`. The status
view is informational; the run still verifies attestation through the Tinfoil SDK against
pinned measurements.

### Existing live Render service

`https://aiab-ui-latest.onrender.com` is a Render service in Lucid's workspace. It is **image-backed**,
not Git-backed: `production` reaches it only through the image workflow below, and
changing `render.yaml` does nothing to it.
The blueprint above describes a separate Git-backed setup.

The image is `ghcr.io/lucid-computing/aiab-ui` (private), built by
[`build-ui-image.yml`](../.github/workflows/build-ui-image.yml) on every push to `production`
that touches what `ui/Dockerfile` copies (or by hand: Actions, *Build agreement UI image*,
*Run workflow*). It is tagged with the commit and `latest`, and the workflow then calls
the service's deploy hook (repository secret `RENDER_DEPLOY_HOOK_URL`) with the exact
digest. Render pulls it with a registry credential stored in Render. After a
deploy, test `/runs` through offline report verification and check `/logs`. Preserve `/data` and the
existing service environment; do not replace its disk to refresh a deployment.

### Diagnosing a run

Execution and verification are separate. A signed failure report can verify successfully
but has **no audit verdict**. The run page and history derive this distinction from the
report itself, including reports saved by older UI versions. Expand the report step for
the signed evidence; use the executor run ID when investigating.

New runtime failures identify a fixed stage (`plan_query_failed`, `plan_metric_failed`,
etc.), a classifier response problem (`model_output_truncated`, `model_output_invalid`),
or a timeout. Error codes never contain prompts, model responses or exception messages.
Older `execution_failed` reports cannot retrospectively reveal their missing stage.
Update the verifier alongside the runtime to recognize the additional error codes.

The Runs page pulls the checkout before admission when the pins and the box disagree, so
a completed release does not require a UI restart. A run keeps its frozen copy of the
agreement throughout all six steps.

The classifier adapter uses low reasoning effort within the unchanged signed token
budget. Default reasoning can exhaust that budget before producing a score; truncation
is a failure, never an all-clear and never silently retried with a larger budget.


### Live dev environment

The dev UI is https://aiab-ui-dev.onrender.com, Render service
in the existing project's `dev` environment. It has
its own 1 GB disk at `/data`. The image is `ghcr.io/lucid-computing/aiab-ui:dev`;
`AIAB_CHECKOUT_BRANCH` and `AIAB_DEPLOY_BASE` are both `dev`.
The build workflow uses the repository secret `RENDER_DEPLOY_HOOK_URL_DEV` when
configured. Without that secret, it publishes the image but does not deploy it.

The independent audit instance is `aiab-dev.lucid-computing.containers.tinfoil.dev`
(`2f4ec6c2-ba3a-4ba4-bd46-bd1afe8a7ee1`). It reuses the former staging config repo
`Lucid-Computing/aiab-tinfoil-staging-config` and enclave image name. Its runtime
role tokens are separate from production; CI verifies releases with
`AUDIT_LAB_TOKEN_DEV`. Signing trust keys and provider accounts remain shared.
The dev UI reads the test proxy (Dev Agent Logs); setting `AIAB_LOG_KEY` on it adds Prod Agent Logs beside it.

Dev was bootstrapped from the signed staging baseline. It does not yet include
master's graph-plan migration. Promote code with a review that preserves the
target branch's trust keys and deployment pins. Do not merge
environment state back into master.
