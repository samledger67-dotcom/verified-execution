#!/usr/bin/env python3
"""
Verified Execution Demo — PrecisionLedger
==========================================
Demonstrates the full deterministic execution → attestation cycle:

  1. Agent receives a financial task (P&L variance analysis)
  2. Agent runs a deterministic pipeline (Decimal-based, reproducible)
  3. Agent generates SHA-256 hash of inputs + outputs
  4. Agent produces an attestation record suitable for on-chain recording

This script is self-contained with synthetic data. It does NOT call
any blockchain or external service — it produces the attestation JSON
that would be submitted to the on-chain contract.

Usage:
    python3 scripts/demo/verified-execution-demo.py
    python3 scripts/demo/verified-execution-demo.py --verify <attestation.json>
"""

import argparse
import hashlib
import json
import sys
import time
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

# ---------------------------------------------------------------------------
# Constants (mirrors production pipeline conventions)
# ---------------------------------------------------------------------------
ZERO = Decimal("0")
CENTS = Decimal("0.01")
HUNDRED = Decimal("100")
AGENT_ID = 31548  # ERC-8004 agent token on Base
WORKFLOW_ID = "pl-variance-analysis"
WORKFLOW_VERSION = "1.0.0"


def cents(val: Decimal) -> Decimal:
    """Quantize to 2 decimal places, matching production rounding."""
    return val.quantize(CENTS, rounding=ROUND_HALF_UP)


def fmt_money(val: Decimal) -> str:
    """Format Decimal as $X,XXX.XX."""
    if val < ZERO:
        return f"-${abs(val):,.2f}"
    return f"${val:,.2f}"


def fmt_pct(val: Decimal) -> str:
    """Format Decimal as signed percentage."""
    sign = "+" if val > ZERO else ""
    return f"{sign}{val:.1f}%"


# ---------------------------------------------------------------------------
# Synthetic financial data — fake company "Meridian Dynamics LLC"
# ---------------------------------------------------------------------------
CURRENT_PERIOD = {
    "company": "Meridian Dynamics LLC",
    "period": "2026-01",
    "type": "profit_and_loss",
    "revenue": {
        "Consulting Services": Decimal("145200.00"),
        "Software Licenses": Decimal("38750.00"),
        "Training & Workshops": Decimal("12400.00"),
    },
    "expenses": {
        "Salaries & Wages": Decimal("98500.00"),
        "Software & Tools": Decimal("8200.00"),
        "Office & Facilities": Decimal("6750.00"),
        "Marketing": Decimal("4300.00"),
        "Professional Services": Decimal("3100.00"),
        "Travel & Entertainment": Decimal("2850.00"),
        "Insurance": Decimal("1900.00"),
        "Depreciation": Decimal("1500.00"),
    },
}

PRIOR_PERIOD = {
    "company": "Meridian Dynamics LLC",
    "period": "2025-12",
    "type": "profit_and_loss",
    "revenue": {
        "Consulting Services": Decimal("132800.00"),
        "Software Licenses": Decimal("36500.00"),
        "Training & Workshops": Decimal("15200.00"),
    },
    "expenses": {
        "Salaries & Wages": Decimal("96000.00"),
        "Software & Tools": Decimal("7800.00"),
        "Office & Facilities": Decimal("6750.00"),
        "Marketing": Decimal("5100.00"),
        "Professional Services": Decimal("2800.00"),
        "Travel & Entertainment": Decimal("1950.00"),
        "Insurance": Decimal("1900.00"),
        "Depreciation": Decimal("1500.00"),
    },
}


# ---------------------------------------------------------------------------
# Workflow configuration (hashed as part of attestation)
# ---------------------------------------------------------------------------
WORKFLOW_CONFIG = {
    "id": WORKFLOW_ID,
    "version": WORKFLOW_VERSION,
    "model": "deterministic-only",
    "materiality_thresholds": {
        "revenue_pct": "5.0",
        "expense_pct": "10.0",
        "absolute_usd": "2500",
    },
}


# ---------------------------------------------------------------------------
# Deterministic pipeline: P&L variance analysis
# ---------------------------------------------------------------------------
def run_variance_analysis(current: dict, prior: dict) -> dict:
    """
    Deterministic P&L variance analysis. All math uses Decimal.
    Returns structured output with line-item variances and flags.
    """
    results = {
        "company": current["company"],
        "current_period": current["period"],
        "prior_period": prior["period"],
        "revenue_lines": [],
        "expense_lines": [],
        "flags": [],
    }

    # --- Revenue analysis ---
    total_rev_current = ZERO
    total_rev_prior = ZERO

    all_rev_keys = sorted(
        set(current["revenue"].keys()) | set(prior["revenue"].keys())
    )
    for line in all_rev_keys:
        cur = current["revenue"].get(line, ZERO)
        pri = prior["revenue"].get(line, ZERO)
        total_rev_current += cur
        total_rev_prior += pri

        variance = cents(cur - pri)
        pct_change = (
            cents((variance / pri) * HUNDRED) if pri != ZERO else ZERO
        )

        entry = {
            "line_item": line,
            "current": str(cents(cur)),
            "prior": str(cents(pri)),
            "variance": str(variance),
            "pct_change": str(pct_change),
        }
        results["revenue_lines"].append(entry)

        # Materiality check: >5% revenue variance OR >$2,500 absolute
        if abs(pct_change) > Decimal("5.0") or abs(variance) > Decimal("2500"):
            flag = (
                f"Revenue — {line}: {fmt_money(variance)} "
                f"({fmt_pct(pct_change)}) vs prior"
            )
            results["flags"].append(flag)

    # --- Expense analysis ---
    total_exp_current = ZERO
    total_exp_prior = ZERO

    all_exp_keys = sorted(
        set(current["expenses"].keys()) | set(prior["expenses"].keys())
    )
    for line in all_exp_keys:
        cur = current["expenses"].get(line, ZERO)
        pri = prior["expenses"].get(line, ZERO)
        total_exp_current += cur
        total_exp_prior += pri

        variance = cents(cur - pri)
        pct_change = (
            cents((variance / pri) * HUNDRED) if pri != ZERO else ZERO
        )

        entry = {
            "line_item": line,
            "current": str(cents(cur)),
            "prior": str(cents(pri)),
            "variance": str(variance),
            "pct_change": str(pct_change),
        }
        results["expense_lines"].append(entry)

        # Materiality check: >10% expense variance OR >$2,500 absolute
        if abs(pct_change) > Decimal("10.0") or abs(variance) > Decimal("2500"):
            flag = (
                f"Expense — {line}: {fmt_money(variance)} "
                f"({fmt_pct(pct_change)}) vs prior"
            )
            results["flags"].append(flag)

    # --- Totals ---
    total_rev_current = cents(total_rev_current)
    total_rev_prior = cents(total_rev_prior)
    total_exp_current = cents(total_exp_current)
    total_exp_prior = cents(total_exp_prior)

    net_income_current = cents(total_rev_current - total_exp_current)
    net_income_prior = cents(total_rev_prior - total_exp_prior)
    net_variance = cents(net_income_current - net_income_prior)
    net_pct = (
        cents((net_variance / net_income_prior) * HUNDRED)
        if net_income_prior != ZERO
        else ZERO
    )

    results["totals"] = {
        "total_revenue_current": str(total_rev_current),
        "total_revenue_prior": str(total_rev_prior),
        "total_expenses_current": str(total_exp_current),
        "total_expenses_prior": str(total_exp_prior),
        "net_income_current": str(net_income_current),
        "net_income_prior": str(net_income_prior),
        "net_income_variance": str(net_variance),
        "net_income_pct_change": str(net_pct),
    }

    return results


# ---------------------------------------------------------------------------
# Attestation generation
# ---------------------------------------------------------------------------
def canonicalize(data: Any) -> str:
    """Canonical JSON: sorted keys, no whitespace, Decimals as strings."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def sha256_hex(data: str) -> str:
    """SHA-256 hex digest of a string."""
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def create_attestation(
    workflow_config: dict, input_data: dict, output_data: dict
) -> dict:
    """
    Generate an execution attestation matching the on-chain struct:

        struct Attestation {
            bytes32 workflowId;
            bytes32 inputHash;
            bytes32 deterministicOutputHash;
            bytes32 fullOutputHash;
            uint256 agentId;
            uint64  timestamp;
            bytes32 clientRef;
        }
    """
    timestamp = int(time.time())

    # Salt prevents rainbow-table attacks on financial data
    salt = sha256_hex(f"{timestamp}{workflow_config['id']}{WORKFLOW_VERSION}")

    canonical_input = canonicalize(input_data)
    canonical_output = canonicalize(output_data)
    canonical_config = canonicalize(workflow_config)

    input_hash = sha256_hex(f"{salt}{canonical_input}")
    output_hash = sha256_hex(f"{salt}{canonical_output}")
    workflow_hash = sha256_hex(canonical_config)

    # Pseudonymous client ref (NOT real name/EIN)
    client_ref = sha256_hex(f"{salt}{input_data.get('company', 'unknown')}")

    return {
        "attestation": {
            "workflow_id": workflow_config["id"],
            "workflow_version": workflow_config["version"],
            "workflow_hash": f"0x{workflow_hash}",
            "input_hash": f"0x{input_hash}",
            "deterministic_output_hash": f"0x{output_hash}",
            "agent_id": AGENT_ID,
            "agent_token_standard": "ERC-8004",
            "chain": "base",
            "timestamp": timestamp,
            "client_ref": f"0x{client_ref}",
        },
        "verification": {
            "salt": salt,
            "canonical_input_sha256": sha256_hex(canonical_input),
            "canonical_output_sha256": sha256_hex(canonical_output),
            "instructions": (
                "To verify: re-run the pipeline with the same inputs, "
                "compute SHA-256 of canonical output, and compare to "
                "deterministic_output_hash (after salting)."
            ),
        },
        "metadata": {
            "demo": True,
            "model": workflow_config.get("model", "deterministic-only"),
            "pipeline": "pl-variance-analysis",
        },
    }


# ---------------------------------------------------------------------------
# Verification mode
# ---------------------------------------------------------------------------
def verify_attestation(attestation_path: str) -> bool:
    """
    Verify a previously generated attestation by re-running the pipeline
    and comparing output hashes.
    """
    with open(attestation_path, "r") as f:
        record = json.load(f)

    att = record["attestation"]
    ver = record["verification"]
    salt = ver["salt"]

    print(f"Verifying attestation for workflow: {att['workflow_id']}")
    print(f"  Agent ID: {att['agent_id']} (ERC-8004)")
    print(f"  Timestamp: {att['timestamp']}")
    print()

    # Re-run the deterministic pipeline with the same inputs
    input_data = {"current": CURRENT_PERIOD, "prior": PRIOR_PERIOD}
    output_data = run_variance_analysis(CURRENT_PERIOD, PRIOR_PERIOD)

    # Recompute hashes
    canonical_output = canonicalize(output_data)
    recomputed_output_hash = f"0x{sha256_hex(f'{salt}{canonical_output}')}"

    recorded_hash = att["deterministic_output_hash"]

    print(f"  Recorded output hash:    {recorded_hash}")
    print(f"  Recomputed output hash:  {recomputed_output_hash}")
    print()

    if recomputed_output_hash == recorded_hash:
        print("  VERIFIED — Deterministic output matches on-chain attestation.")
        return True
    else:
        print("  FAILED — Output hash mismatch. Pipeline may have been modified.")
        return False


# ---------------------------------------------------------------------------
# Display helpers
# ---------------------------------------------------------------------------
def print_analysis(results: dict) -> None:
    """Print the variance analysis in a readable format."""
    print("=" * 72)
    print(f"  P&L Variance Analysis — {results['company']}")
    print(f"  Current: {results['current_period']}  |  Prior: {results['prior_period']}")
    print("=" * 72)

    print()
    print("  REVENUE")
    print("  " + "-" * 68)
    print(f"  {'Line Item':<28} {'Current':>12} {'Prior':>12} {'Var':>10} {'%':>8}")
    print("  " + "-" * 68)
    for r in results["revenue_lines"]:
        cur = Decimal(r["current"])
        pri = Decimal(r["prior"])
        var = Decimal(r["variance"])
        pct = Decimal(r["pct_change"])
        print(
            f"  {r['line_item']:<28} "
            f"{fmt_money(cur):>12} "
            f"{fmt_money(pri):>12} "
            f"{fmt_money(var):>10} "
            f"{fmt_pct(pct):>8}"
        )

    print()
    print("  EXPENSES")
    print("  " + "-" * 68)
    print(f"  {'Line Item':<28} {'Current':>12} {'Prior':>12} {'Var':>10} {'%':>8}")
    print("  " + "-" * 68)
    for e in results["expense_lines"]:
        cur = Decimal(e["current"])
        pri = Decimal(e["prior"])
        var = Decimal(e["variance"])
        pct = Decimal(e["pct_change"])
        print(
            f"  {e['line_item']:<28} "
            f"{fmt_money(cur):>12} "
            f"{fmt_money(pri):>12} "
            f"{fmt_money(var):>10} "
            f"{fmt_pct(pct):>8}"
        )

    t = results["totals"]
    print()
    print("  " + "=" * 68)
    print(
        f"  {'Total Revenue':<28} "
        f"{fmt_money(Decimal(t['total_revenue_current'])):>12} "
        f"{fmt_money(Decimal(t['total_revenue_prior'])):>12}"
    )
    print(
        f"  {'Total Expenses':<28} "
        f"{fmt_money(Decimal(t['total_expenses_current'])):>12} "
        f"{fmt_money(Decimal(t['total_expenses_prior'])):>12}"
    )
    print("  " + "-" * 68)
    ni_cur = Decimal(t["net_income_current"])
    ni_pri = Decimal(t["net_income_prior"])
    ni_var = Decimal(t["net_income_variance"])
    ni_pct = Decimal(t["net_income_pct_change"])
    print(
        f"  {'NET INCOME':<28} "
        f"{fmt_money(ni_cur):>12} "
        f"{fmt_money(ni_pri):>12} "
        f"{fmt_money(ni_var):>10} "
        f"{fmt_pct(ni_pct):>8}"
    )

    if results["flags"]:
        print()
        print("  MATERIALITY FLAGS")
        print("  " + "-" * 68)
        for flag in results["flags"]:
            print(f"  [!] {flag}")

    print()


def print_attestation(attestation: dict) -> None:
    """Print attestation record."""
    att = attestation["attestation"]
    ver = attestation["verification"]

    print("=" * 72)
    print("  EXECUTION ATTESTATION")
    print("=" * 72)
    print(f"  Workflow:       {att['workflow_id']} v{att['workflow_version']}")
    print(f"  Workflow Hash:  {att['workflow_hash'][:18]}...")
    print(f"  Agent ID:       #{att['agent_id']} ({att['agent_token_standard']})")
    print(f"  Chain:          {att['chain']}")
    print(f"  Timestamp:      {att['timestamp']}")
    print(f"  Client Ref:     {att['client_ref'][:18]}...")
    print()
    print(f"  Input Hash:     {att['input_hash'][:18]}...")
    print(f"  Output Hash:    {att['deterministic_output_hash'][:18]}...")
    print()
    print(f"  Salt:           {ver['salt'][:18]}...")
    print()
    print("  This attestation can be recorded on Base via the")
    print("  AgentExecutionAttestation contract and verified by any party")
    print("  who re-runs the deterministic pipeline with the same inputs.")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="PrecisionLedger Verified Execution Demo"
    )
    parser.add_argument(
        "--verify",
        metavar="FILE",
        help="Verify an existing attestation JSON file",
    )
    parser.add_argument(
        "--json-only",
        action="store_true",
        help="Output only the attestation JSON (for piping)",
    )
    args = parser.parse_args()

    if args.verify:
        ok = verify_attestation(args.verify)
        sys.exit(0 if ok else 1)

    # --- Step 1: Receive financial task ---
    input_data = {"current": CURRENT_PERIOD, "prior": PRIOR_PERIOD}

    # --- Step 2: Run deterministic pipeline ---
    output_data = run_variance_analysis(CURRENT_PERIOD, PRIOR_PERIOD)

    # --- Step 3: Generate attestation ---
    attestation = create_attestation(WORKFLOW_CONFIG, input_data, output_data)

    if args.json_only:
        print(json.dumps(attestation, indent=2, default=str))
        return

    # --- Display ---
    print()
    print_analysis(output_data)
    print_attestation(attestation)

    # --- Step 4: Write attestation JSON ---
    out_path = "scripts/demo/attestation-output.json"
    with open(out_path, "w") as f:
        json.dump(attestation, f, indent=2, default=str)
    print(f"  Attestation written to: {out_path}")
    print(f"  Re-verify with: python3 scripts/demo/verified-execution-demo.py --verify {out_path}")
    print()


if __name__ == "__main__":
    main()
