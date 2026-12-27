"""Orbit Split — 최소 동작 증명 (Stellar testnet, 무비용)

이 스크립트는 해커톤 제출물의 핵심 메커니즘(클레임어블 밸런스로 '링크 하나로 정산')을
실제 테스트넷 트랜잭션으로 검증한다.

  1) friendbot 으로 발신자 계정 충전 (테스트넷 전용, 비용 0)
  2) 발신자가 수취인 공개키 앞으로 클레임어블 밸런스 20 XLM 생성
     - 조건: unconditional (제품에서는 deadline predicate + one-time link 로 확장)
  3) 수취인이 클레임 (서명 1회)
  4) Horizon 에서 잔액·클레임 상태 재조회로 검증

실행: python3 proof_of_mechanic.py
"""
import json
import time

import requests
from stellar_sdk import (
    Asset,
    Claimant,
    Keypair,
    Network,
    Server,
    TransactionBuilder,
)

HORIZON = "https://horizon-testnet.stellar.org"
FRIENDBOT = "https://friendbot.stellar.org"


def fund(pub: str) -> dict:
    r = requests.get(FRIENDBOT, params={"addr": pub}, timeout=30)
    r.raise_for_status()
    return r.json()


def main() -> dict:
    sender = Keypair.random()
    recipient = Keypair.random()
    out = {"sender": sender.public_key, "recipient": recipient.public_key}

    fund(sender.public_key)
    fund(recipient.public_key)
    time.sleep(3)

    server = Server(horizon_url=HORIZON)
    sender_account = server.load_account(sender.public_key)

    amount = "20"
    tx = (
        TransactionBuilder(
            source_account=sender_account,
            network_passphrase=Network.TESTNET_NETWORK_PASSPHRASE,
            base_fee=100,
        )
        .append_create_claimable_balance_op(
            asset=Asset.native(),
            amount=amount,
            claimants=[Claimant(recipient.public_key, predicate=None)],
        )
        .set_timeout(180)
        .build()
    )
    tx.sign(sender)
    resp = server.submit_transaction(tx)
    out["create_tx_hash"] = resp["hash"]
    # Horizon 은 create_claimable_balance 결과를 최상위에 주지 않으므로 claimant 로 재조회한다.
    time.sleep(2)
    created = requests.get(
        f"{HORIZON}/claimable_balances", params={"claimant": recipient.public_key}, timeout=30
    ).json()
    records = created.get("_embedded", {}).get("records", [])
    if not records:
        raise RuntimeError("claimable balance not found after create")
    balance_id = records[0]["id"]
    out["balance_id"] = balance_id
    out["amount"] = amount

    recipient_account = server.load_account(recipient.public_key)
    claim_tx = (
        TransactionBuilder(
            source_account=recipient_account,
            network_passphrase=Network.TESTNET_NETWORK_PASSPHRASE,
            base_fee=100,
        )
        .append_claim_claimable_balance_op(balance_id=balance_id)
        .set_timeout(180)
        .build()
    )
    claim_tx.sign(recipient)
    claim_resp = server.submit_transaction(claim_tx)
    out["claim_tx_hash"] = claim_resp["hash"]

    time.sleep(2)
    recipient_after = server.accounts().account_id(recipient.public_key).call()
    native = next(b for b in recipient_after["balances"] if b["asset_type"] == "native")
    out["recipient_native_balance"] = native["balance"]

    remaining = requests.get(
        f"{HORIZON}/claimable_balances",
        params={"claimant": recipient.public_key},
        timeout=30,
    ).json()
    out["open_claimable_balances_after_claim"] = len(remaining.get("_embedded", {}).get("records", []))
    out["verified"] = (
        out["open_claimable_balances_after_claim"] == 0
        and float(out["recipient_native_balance"]) > 10000
    )
    return out


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, ensure_ascii=False))
