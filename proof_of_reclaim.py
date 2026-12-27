"""Orbit Split — 마감 predicate 실증 (Stellar testnet, 무비용)

이 스크립트는 "마감 시각이 지나면 아무도 가져가지 않은 몫이 보낸 사람에게 돌아온다"는
Orbit Split 의 마감 규칙을 실제 테스트넷 트랜잭션으로 검증한다.

한 트랜잭션에서 두 개의 클레임어블 밸런스를 만든다. 두 밸런스 모두 같은 마감 predicate 를 쓴다.

  - 수취인(recipient): before_absolute_time(deadline)  → 마감 전에만 청구 가능
  - 발신자(sender)   : not(before_absolute_time(deadline)) → 마감 후에만 회수(reclaim) 가능

  1) friendbot 으로 발신자·수취인 계정 충전 (테스트넷 전용, 비용 0)
  2) 발신자가 클레임어블 밸런스 2개 생성 (create tx)
       - A (2 XLM): 마감 전에 수취인이 청구 → 성공해야 함
       - B (5 XLM): 아무도 청구하지 않은 채로 마감 경과
  3) A 를 마감 전에 수취인이 청구 (claim_before_deadline tx) → 성공
  4) 마감 경과 후:
       - B 에 대해 수취인이 청구 시도 → 거부되어야 함 (op_cannot_claim 등)
       - B 를 발신자가 회수 (reclaim tx) → 성공
  5) Horizon 재조회로 잔액·밸런스 존재 여부 검증

실행: python3 proof_of_reclaim.py            (결과: proof-reclaim-<실행일 UTC YYYY-MM-DD>.json)
      python3 proof_of_reclaim.py out.json   (결과 파일 경로 직접 지정)
표준출력에도 같은 JSON 을 출력한다.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from stellar_sdk import (
    Asset,
    Claimant,
    ClaimPredicate,
    Keypair,
    Network,
    Server,
    TransactionBuilder,
)
from stellar_sdk.exceptions import BadRequestError

HORIZON = "https://horizon-testnet.stellar.org"
FRIENDBOT = "https://friendbot.stellar.org"
KST = timezone(timedelta(hours=9))

AMOUNT_BEFORE_DEADLINE = "2"   # A: 마감 전 수취인 청구용
AMOUNT_RECLAIM = "5"           # B: 마감 후 발신자 회수용
DEADLINE_SECONDS = 45          # 생성 시점 기준 마감까지 여유 (테스트넷 원장 마감 ~5초)


def fund(pub: str, attempts: int = 5) -> None:
    last = None
    for i in range(attempts):
        try:
            r = requests.get(FRIENDBOT, params={"addr": pub}, timeout=30)
            if r.status_code == 200:
                return
            last = f"{r.status_code} {r.text[:200]}"
        except requests.RequestException as exc:  # 네트워크 일시 오류 재시도
            last = repr(exc)
        time.sleep(2 + i * 2)
    raise RuntimeError(f"friendbot funding failed for {pub}: {last}")


def latest_ledger_closed_at() -> int:
    r = requests.get(
        f"{HORIZON}/ledgers", params={"order": "desc", "limit": 1}, timeout=30
    )
    r.raise_for_status()
    return int(datetime.fromisoformat(
        r.json()["_embedded"]["records"][0]["closed_at"].replace("Z", "+00:00")
    ).timestamp())


def wait_until_ledger_time_after(target_ts: int, margin: int = 8) -> int:
    """Horizon 최신 원장 close time 이 target_ts + margin 보다 커질 때까지 대기."""
    for _ in range(60):
        closed = latest_ledger_closed_at()
        if closed >= target_ts + margin:
            return closed
        time.sleep(2)
    raise TimeoutError("ledger did not close past deadline in time")


def iso(ts: int) -> str:
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    return dt.isoformat().replace("+00:00", "Z")


def iso_kst(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=KST).isoformat()


def native_balance(server: Server, pub: str) -> str:
    acct = server.accounts().account_id(pub).call()
    return next(b for b in acct["balances"] if b["asset_type"] == "native")["balance"]


def main() -> dict:
    now = datetime.now(timezone.utc)
    sender = Keypair.random()
    recipient = Keypair.random()

    out: dict = {
        "network": "testnet",
        "horizon": HORIZON,
        "executed_at_utc": now.isoformat().replace("+00:00", "Z"),
        "executed_at_kst": now.astimezone(KST).isoformat(),
        "sender": sender.public_key,
        "recipient": recipient.public_key,
    }

    # 1) 계정 충전
    fund(sender.public_key)
    fund(recipient.public_key)
    time.sleep(3)

    server = Server(horizon_url=HORIZON)

    # 마감 시각: 최신 원장 close time + DEADLINE_SECONDS
    base_closed = latest_ledger_closed_at()
    deadline_ts = base_closed + DEADLINE_SECONDS
    out["deadline_predicate"] = {
        "before_absolute_time_unix": deadline_ts,
        "before_absolute_time_utc": iso(deadline_ts),
        "before_absolute_time_kst": iso_kst(deadline_ts),
        "recipient_predicate": f"before_absolute_time({deadline_ts})",
        "sender_predicate": f"not(before_absolute_time({deadline_ts}))",
    }

    # 2) 두 밸런스를 한 트랜잭션으로 생성
    sender_account = server.load_account(sender.public_key)
    def claimants():
        return [
            Claimant(
                recipient.public_key,
                ClaimPredicate.predicate_before_absolute_time(deadline_ts),
            ),
            Claimant(
                sender.public_key,
                ClaimPredicate.predicate_not(
                    ClaimPredicate.predicate_before_absolute_time(deadline_ts)
                ),
            ),
        ]

    tx = (
        TransactionBuilder(
            source_account=sender_account,
            network_passphrase=Network.TESTNET_NETWORK_PASSPHRASE,
            base_fee=100,
        )
        .append_create_claimable_balance_op(
            asset=Asset.native(), amount=AMOUNT_BEFORE_DEADLINE, claimants=claimants()
        )
        .append_create_claimable_balance_op(
            asset=Asset.native(), amount=AMOUNT_RECLAIM, claimants=claimants()
        )
        .set_timeout(300)
        .build()
    )
    tx.sign(sender)
    create_resp = server.submit_transaction(tx)
    out["create_tx_hash"] = create_resp["hash"]
    created_at = datetime.now(timezone.utc)
    out["create_submitted_at_utc"] = created_at.isoformat().replace("+00:00", "Z")

    # 생성된 밸런스 2개 조회 (수취인 claimant 기준, 금액으로 구분)
    time.sleep(3)
    balances = requests.get(
        f"{HORIZON}/claimable_balances",
        params={"claimant": recipient.public_key},
        timeout=30,
    ).json().get("_embedded", {}).get("records", [])
    by_amount = {b["amount"]: b for b in balances}
    bal_a = by_amount.get(f"{float(AMOUNT_BEFORE_DEADLINE):.7f}") or by_amount.get(AMOUNT_BEFORE_DEADLINE)
    bal_b = by_amount.get(f"{float(AMOUNT_RECLAIM):.7f}") or by_amount.get(AMOUNT_RECLAIM)
    if not bal_a or not bal_b:
        raise RuntimeError(f"claimable balances not found after create: {balances}")
    out["balances"] = {
        "claim_before_deadline": {"balance_id": bal_a["id"], "amount": bal_a["amount"], "claimants": bal_a["claimants"]},
        "reclaim_after_deadline": {"balance_id": bal_b["id"], "amount": bal_b["amount"], "claimants": bal_b["claimants"]},
    }

    # 3) 마감 전: 수취인이 A 를 청구 (성공해야 함)
    recipient_account = server.load_account(recipient.public_key)
    claim_tx = (
        TransactionBuilder(
            source_account=recipient_account,
            network_passphrase=Network.TESTNET_NETWORK_PASSPHRASE,
            base_fee=100,
        )
        .append_claim_claimable_balance_op(balance_id=bal_a["id"])
        .set_timeout(180)
        .build()
    )
    claim_tx.sign(recipient)
    claim_resp = server.submit_transaction(claim_tx)
    claimed_at = datetime.now(timezone.utc)
    out["claim_before_deadline"] = {
        "balance_id": bal_a["id"],
        "claim_tx_hash": claim_resp["hash"],
        "submitted_at_utc": claimed_at.isoformat().replace("+00:00", "Z"),
        "submitted_before_deadline": claimed_at.timestamp() < deadline_ts,
        "successful": True,
    }

    # 4) 마감 경과 대기
    closed_after = wait_until_ledger_time_after(deadline_ts, margin=8)
    out["ledger_closed_after_deadline"] = {"closed_at_unix": closed_after, "closed_at_utc": iso(closed_after)}

    # 4a) 마감 후 수취인이 B 청구 시도 → 실패해야 함
    time.sleep(1)
    recipient_account = server.load_account(recipient.public_key)
    late_tx = (
        TransactionBuilder(
            source_account=recipient_account,
            network_passphrase=Network.TESTNET_NETWORK_PASSPHRASE,
            base_fee=100,
        )
        .append_claim_claimable_balance_op(balance_id=bal_b["id"])
        .set_timeout(180)
        .build()
    )
    late_tx.sign(recipient)
    late_claim: dict = {"submitted_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
    try:
        late_resp = server.submit_transaction(late_tx)
        # 성공했다면 predicate 가 의도대로 동작하지 않은 것 → 실증 실패로 기록
        late_claim.update({"rejected": False, "unexpected_tx_hash": late_resp["hash"]})
    except BadRequestError as exc:
        extras = getattr(exc, "extras", None) or {}
        late_claim.update({
            "rejected": True,
            "error": getattr(exc, "detail", None) or getattr(exc, "title", None) or str(exc)[:300],
            "result_codes": extras.get("result_codes") if isinstance(extras, dict) else None,
        })
    except Exception as exc:  # noqa: BLE001
        late_claim.update({"rejected": False, "unexpected_error": repr(exc)[:500]})
    out["after_deadline_recipient_attempt"] = late_claim

    # B 가 여전히 존재하는지 확인
    still = requests.get(f"{HORIZON}/claimable_balances/{bal_b['id']}", timeout=30)
    out["balance_b_still_exists_after_rejected_claim"] = still.status_code == 200

    # 4b) 마감 후: 발신자가 B 회수 (성공해야 함)
    sender_balance_before = native_balance(server, sender.public_key)
    sender_account = server.load_account(sender.public_key)
    reclaim_tx = (
        TransactionBuilder(
            source_account=sender_account,
            network_passphrase=Network.TESTNET_NETWORK_PASSPHRASE,
            base_fee=100,
        )
        .append_claim_claimable_balance_op(balance_id=bal_b["id"])
        .set_timeout(180)
        .build()
    )
    reclaim_tx.sign(sender)
    reclaim_resp = server.submit_transaction(reclaim_tx)
    reclaimed_at = datetime.now(timezone.utc)
    out["reclaim_after_deadline"] = {
        "balance_id": bal_b["id"],
        "reclaim_tx_hash": reclaim_resp["hash"],
        "submitted_at_utc": reclaimed_at.isoformat().replace("+00:00", "Z"),
        "submitted_after_deadline": reclaimed_at.timestamp() > deadline_ts,
        "sender_native_balance_before": sender_balance_before,
    }

    # 5) 재조회 검증
    time.sleep(3)
    gone = requests.get(f"{HORIZON}/claimable_balances/{bal_b['id']}", timeout=30)
    out["reclaim_after_deadline"]["balance_after_reclaim_http_status"] = gone.status_code
    sender_balance_after = native_balance(server, sender.public_key)
    out["reclaim_after_deadline"]["sender_native_balance_after"] = sender_balance_after

    open_for_recipient = requests.get(
        f"{HORIZON}/claimable_balances",
        params={"claimant": recipient.public_key},
        timeout=30,
    ).json().get("_embedded", {}).get("records", [])
    out["open_claimable_balances_for_recipient_after_reclaim"] = len(open_for_recipient)

    # 트랜잭션 재조회 (ledger close time 포함)
    tx_checks = {}
    for label, h in [
        ("create", out["create_tx_hash"]),
        ("claim_before_deadline", out["claim_before_deadline"]["claim_tx_hash"]),
        ("reclaim", out["reclaim_after_deadline"]["reclaim_tx_hash"]),
    ]:
        r = requests.get(f"{HORIZON}/transactions/{h}", timeout=30)
        rec = r.json() if r.status_code == 200 else {}
        tx_checks[label] = {
            "http_status": r.status_code,
            "successful": rec.get("successful"),
            "ledger": rec.get("ledger"),
            "closed_at": rec.get("created_at"),
            "fee_charged": rec.get("fee_charged"),
            "operation_count": rec.get("operation_count"),
        }
    out["horizon_tx_recheck"] = tx_checks

    # 검증 조건
    reclaim_closed = tx_checks["reclaim"]["closed_at"]
    reclaim_closed_ts = (
        int(datetime.fromisoformat(reclaim_closed.replace("Z", "+00:00")).timestamp())
        if reclaim_closed else 0
    )
    out["verified"] = bool(
        tx_checks["create"]["successful"] is True
        and tx_checks["claim_before_deadline"]["successful"] is True
        and tx_checks["reclaim"]["successful"] is True
        and out["claim_before_deadline"]["submitted_before_deadline"]
        and out["after_deadline_recipient_attempt"].get("rejected") is True
        and out["balance_b_still_exists_after_rejected_claim"] is True
        and out["reclaim_after_deadline"]["submitted_after_deadline"]
        and reclaim_closed_ts > deadline_ts
        and gone.status_code == 404
        and len(open_for_recipient) == 0
        and float(sender_balance_after) > float(sender_balance_before)
    )
    return out


if __name__ == "__main__":
    result = main()
    if len(sys.argv) > 1:
        dest = Path(sys.argv[1])
    else:
        run_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        dest = Path(__file__).with_name(f"proof-reclaim-{run_date}.json")
    dest.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    sys.exit(0 if result.get("verified") else 1)
