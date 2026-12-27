# Orbit Split — group settlement on Stellar Claimable Balances

**Group settlement on Stellar Claimable Balances — claim with one signature; after the deadline, the sender can reclaim unclaimed shares.**

Orbit Split turns a group tab — a trip, a dinner, a group order — into Stellar **Claimable Balances**. Each person's share is locked with a **deadline predicate** and claimed with one signature; after the deadline, **the sender can reclaim any share nobody claimed** in one transaction. No custodian. No smart contract.

> Entry for [**Stellar Hacks: Full Orbit**](https://dorahacks.io/hackathon/stellar-hacks-full-orbit/detail) (Stellar Development Foundation on DoraHacks, Dec 14–29, 2026 · submission deadline **2026-12-29 20:00 UTC / 2026-12-30 05:00 KST**).
>
> **Live demo page:** [`docs/index.html`](docs/index.html) — one static HTML file (GitHub Pages ready). It reads the proof transactions live from Stellar testnet Horizon and includes a settlement simulator. Screenshot: [`docs/preview.png`](docs/preview.png).

---

## What it is (and who it is for)

The person who collects money for a group — the friend who books the Airbnb, the club treasurer, the one who places the group order — becomes an unpaid debt collector: post the total, list who owes what, chase the people who "forgot", and hope the rest eventually settles.

Orbit Split replaces that with **native Stellar Claimable Balances**:

1. The payer puts each person's share into a Claimable Balance with two claimants: the recipient and the fallback (the sender).
2. The recipient claims with one Stellar signature before the deadline.
3. Once the deadline passes, the sender can reclaim whatever nobody picked up — one claim transaction, accepted by the protocol's own time predicate (verified in the 2026-12-27 run).

It is for roommates, travel groups, club treasurers, group-order organisers — anyone in Korea or elsewhere who splits small bills and wants a **conditional payment with a built-in expiry**, not another ledger they have to police.

---

## Why Stellar

| Stellar property | What it gives Orbit Split |
|---|---|
| **Claimable Balances (CAP-23)** | A native "conditional payment" ledger entry — no Soroban contract to write, deploy, audit or pay storage rent for. |
| **Claim predicates (`before_absolute_time`, `not`)** | Time-limited claims and a sender-only reclaim path enforced by the Stellar protocol itself. Nothing to trigger: once the ledger clock passes the deadline, the recipient's predicate is false and the sender's is true. |
| **Sponsored reserves (CAP-33)** | The sender can pay a new recipient account's base reserves (2 × 0.5 XLM), so the recipient can claim with zero XLM and no account — the onboarding design for the share link (design stage, not yet built; see status below). |
| **Low fees** | Base fee is 100 stroops = **0.00001 XLM per operation**. A 4-person split costs 0.00004 XLM to create, 0.00001 XLM for each claim and 0.00001 XLM for each reclaim. |
| **Testnet + Friendbot** | Everything in this repo can be run for free with no keys, no mainnet funds and no accounts to register. |

---

## Verified on Stellar testnet

All transactions below are real testnet transactions, verifiable at `https://stellar.expert/explorer/testnet/tx/<hash>` or against Horizon at `https://horizon-testnet.stellar.org`.

### 1. Deadline predicate run — 2026-12-27 (KST) · `proof-reclaim-2026-12-27.json`

One transaction created two Claimable Balances (2 XLM and 5 XLM). Both had the same two claimants with the **same deadline predicate**:

```
balance deadline = 2026-12-27T02:04:10Z  (Unix 1798337050, 11:04:10 KST)

recipient → before_absolute_time(1798337050)       // can claim only before the deadline
sender    → not(before_absolute_time(1798337050))  // can reclaim only after the deadline
```

| Step | Testnet transaction hash | Ledger | Ledger close (UTC) | Result |
|---|---|---|---|---|
| Create 2 XLM + 5 XLM Claimable Balances | [`3c3c2687483016980dd83b7c1a90162d42852d659c11b45765a6833d0850b10b`](https://stellar.expert/explorer/testnet/tx/3c3c2687483016980dd83b7c1a90162d42852d659c11b45765a6833d0850b10b) | 6,462,670 | 2026-12-27 02:03:30 | ✅ success · 2 ops · fee 200 stroops |
| Recipient claims 2 XLM **before** deadline | [`171001225b8add0353d0885dbe68b3e777242b6a7d01dff719f958768d331116`](https://stellar.expert/explorer/testnet/tx/171001225b8add0353d0885dbe68b3e777242b6a7d01dff719f958768d331116) | 6,462,671 | 2026-12-27 02:03:35 | ✅ success · 35 s before deadline |
| Recipient tries to claim 5 XLM **after** deadline | — (rejected, never included in a ledger) | — | submitted 02:04:22 | ❌ `tx_failed` / **`op_cannot_claim`** · balance untouched |
| Sender reclaims the 5 XLM share **after** deadline | [`f4d645c627527e2eab1525d618ee49689a9442accab33304eede108768d22b9f`](https://stellar.expert/explorer/testnet/tx/f4d645c627527e2eab1525d618ee49689a9442accab33304eede108768d22b9f) | 6,462,682 | 2026-12-27 02:04:30 | ✅ success · sender balance `9,992.9999800` → `9,997.9999700` XLM |

Post-checks from `proof-reclaim-2026-12-27.json` (`verified: true`):

- Horizon `GET /claimable_balances/00000000d51a2f9b2798befcfb5068613fd9be5cd8032b37c38ac41680cf091def582021` → **404** after reclaim (entry deleted).
- Open Claimable Balances for the recipient after reclaim → **0**.
- The 5 XLM balance still existed after the recipient's late claim was rejected → the predicate, not a race, blocked it.

**Run details**

- Sender: `GAZPAE2H7QL6X4GC5QSCR4KUTNMBOSRU3OMNIDMSTY7BL236LFFPOUWQ`
- Recipient: `GDGJ22CEV7ARWWEXTCCHBYMIA2RDD35LHTIODI3Q3WXEA4GH34BNOCRU`
- Balance A (2 XLM, claimed before deadline): `000000004ebe392dd3733559ecf0f5fff5002d2e3e5ff119ba32e588b9c2c2169cb0976b`
- Balance B (5 XLM, reclaimed after deadline): `00000000d51a2f9b2798befcfb5068613fd9be5cd8032b37c38ac41680cf091def582021`

### 2. Core mechanic run — 2026-12-14 (KST) · `proof-2026-12-14.json`

| Step | Testnet transaction hash | Ledger | Ledger close (UTC) | Result |
|---|---|---|---|---|
| Create a 20 XLM Claimable Balance (unconditional) | [`c198bfa462eebb91f11b3872409a7d78ded548a01fcff8abc2ebd7ccbb1bfc4f`](https://stellar.expert/explorer/testnet/tx/c198bfa462eebb91f11b3872409a7d78ded548a01fcff8abc2ebd7ccbb1bfc4f) | 6,245,472 | 2026-12-14 12:23:33 | ✅ success |
| Recipient claims 20 XLM | [`a8a9ed039856293261b3b87fad25b94647aceb953544904ecefbdd6e420fe90e`](https://stellar.expert/explorer/testnet/tx/a8a9ed039856293261b3b87fad25b94647aceb953544904ecefbdd6e420fe90e) | 6,245,473 | 2026-12-14 12:23:38 | ✅ success · 0 open balances left · recipient balance 10,019.99999 XLM |

- Balance ID: `00000000a669a66ca3da47185efe818f8807f3cf515a5a920fabfc2358b6f9a65a35fefe`
- Sender: `GASE2YU5PZUTYZ5SHFRFYY7F3ZPEHFD24RZTUVBVTUKXT5GQNDCMNOBE`
- Recipient: `GBZYF5TG53VX4WCSRCGFLEHLFWDPSVT2Z7WZXMBDYXK2UFXWYJZFUW2M`

> Testnet XLM only — accounts are funded by Friendbot. No real funds or mainnet assets are involved.

---

## Web demo — `docs/index.html`

A single self-contained HTML page (inline CSS + JS, no build step, no framework, no API keys). Deploy it as-is to GitHub Pages, or serve it locally.

What the page shows:

- **Live testnet proof** — on load, the page calls `https://horizon-testnet.stellar.org` to re-read all five transactions above, the four accounts' native XLM balances and sequence numbers, and the recipients' open Claimable Balance counts. If any query fails, the page says so in a banner and falls back to a clearly labelled build-time snapshot (captured 2026-12-27 02:06:59 UTC / 11:06 KST) instead of pretending it is live.
- **Deadline predicate card + recorded timeline** — recipients' `before_absolute_time` / sender's `not(before_absolute_time)` predicate and the 2026-12-27 run timeline, marked as recorded run facts rather than live data.
- **Settlement simulator** — client-side arithmetic only (XLM / KRW / USD; 2–100 people): per-person share, rounding remainder, deadline in KST + UTC with countdown, and a fee/reserve estimate from Stellar protocol constants (base fee 100 stroops per operation, base reserve 0.5 XLM per claimant per open balance, i.e. 1 XLM per share while open). **It never builds, signs or sends a transaction and makes no Horizon call** — the page labels it “Calculation only · not sent on-chain”.
- **How it works** — the four mechanisms: lock shares in Claimable Balances → deadline-gated claim → sender reclaim after deadline → CAP-33 sponsored-reserve onboarding (design).
- **Status panel** — what is verified on testnet versus what is design/plan.

Screenshot: [`docs/preview.png`](docs/preview.png).

---

## How to run

### Requirements

- Python 3.10+ (for the proof scripts)
- A modern browser (for the web demo)
- For the proof scripts: `stellar-sdk==17.0.2` and `requests` (see `requirements.txt`)
- **No environment variables, API keys, secrets or accounts.** Everything runs on Stellar **testnet** and is free via Friendbot.

### 1. Run the Stellar testnet proofs

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Core mechanic: creates two Friendbot-funded testnet accounts, locks 20 XLM in a Claimable Balance,
# has the recipient claim it, and re-checks balances on Horizon. Prints JSON (~15 s).
python3 proof_of_mechanic.py

# Deadline predicate: one transaction creates two Claimable Balances with a deadline ~45 s away;
# the recipient claims one before the deadline, a late claim is rejected with op_cannot_claim,
# then the sender reclaims the other share after the deadline. Prints JSON and writes
# proof-reclaim-<run-date UTC>.json (~70 s).
python3 proof_of_reclaim.py
# optional custom output path:
python3 proof_of_reclaim.py proof-reclaim-myrun.json
```

Both scripts create fresh random testnet keypairs on every run; nothing is stored and no real money is used. The recorded runs are kept in `proof-2026-12-14.json` and `proof-reclaim-2026-12-27.json`.

### 2. Serve the web demo locally

```bash
# from the repository root — open http://localhost:8000
python3 -m http.server 8000 --directory docs
```

Any static file server works (GitHub Pages, Cloudflare Pages, etc.). Opening `docs/index.html` directly from disk also renders the page, but browsers may block its `fetch` to Horizon from a `file://` origin — use the one-line server above (or a live host) to see the live testnet data.

---

## Repository layout

```
proof_of_mechanic.py             core mechanic: create + claim a Claimable Balance on testnet
proof_of_reclaim.py              deadline predicate: claim before deadline, reject late claim, reclaim after deadline
proof-2026-12-14.json            recorded output of proof_of_mechanic.py
proof-reclaim-2026-12-27.json    recorded output of proof_of_reclaim.py (verified: true)
docs/index.html                  single-file static web demo (live Horizon reads + simulator)
docs/preview.png                 desktop screenshot of the demo
requirements.txt                 stellar-sdk==17.0.2, requests
LICENSE                          MIT
```

---

## Honest status — what works vs. what is still a plan

Only the items marked **Working & verified** were executed on Stellar testnet. Everything else is explicitly unfinished; the hackathon gives no credit for claims judges cannot confirm, so nothing below is padded.

| Area | Status |
|---|---|
| Create + claim a Claimable Balance on Stellar testnet | ✅ **Working & verified** (`proof_of_mechanic.py`, 2026-12-14) |
| Deadline predicate: claim before deadline, reject late claim (`op_cannot_claim`), sender reclaim after deadline | ✅ **Working & verified** (`proof_of_reclaim.py`, 2026-12-27) |
| Live Horizon reads in the web demo (transactions, accounts, open balances) | ✅ **Working** (`docs/index.html`) |
| Settlement simulator (shares, remainder, deadline, fee/reserve estimate) | ✅ **Working** — client-side arithmetic only; no wallet, no transaction, no chain call |
| Self-serve settlement creation from the browser: build the create transaction, issue share links, wallet signing for claims | 🚧 **Not built yet** |
| CAP-33 sponsored-reserve onboarding (new recipient account funded by the sender, recipient needs zero XLM) | 🚧 **Design only — not implemented or proven on testnet** |
| Mainnet readiness (asset choice XLM/USDC, fee-bump handling, surge fees) | 🚧 **Not built yet** |
| Demo video | Not recorded (optional in the hackathon rules) |

What this repo does **not** claim: Orbit Split is not a deployed production app, has no mainnet deployment, no smart contract (none is needed for the proven part), and no browser-based transaction signer yet. The proven core is the native Stellar settlement primitive and its deadline-reclaim behavior.

---

## License

MIT — see [`LICENSE`](LICENSE).
