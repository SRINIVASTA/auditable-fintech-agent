try:
    from mcp.server.fastmcp import FastMCP
    mcp = FastMCP("DeterministicFinanceEngine")
except ModuleNotFoundError:
    class _FallbackMCP:
        def tool(self):
            return lambda fn: fn

        def run(self):
            pass

    mcp = _FallbackMCP()


@mcp.tool()
def verify_balance_sheet_equation(
    total_assets: float,
    total_liabilities: float,
    shareholders_equity: float,
    tolerance: float = 0.01
) -> dict:
    """Deterministically verifies Assets == Liabilities + Equity."""
    expected_assets = round(total_liabilities + shareholders_equity, 2)
    variance = round(total_assets - expected_assets, 2)
    is_balanced = abs(variance) <= tolerance

    return {
        "rule_id": "RULE-01",
        "is_balanced": is_balanced,
        "reported_assets": total_assets,
        "computed_liabilities_plus_equity": expected_assets,
        "variance": variance,
        "status": "PASS" if is_balanced else "FAIL_CRITICAL_MISMATCH"
    }


@mcp.tool()
def calculate_liquidity_ratio(
    current_assets: float,
    current_liabilities: float,
    min_threshold: float = 1.20
) -> dict:
    """Deterministically computes Current Ratio and checks policy threshold."""
    if current_liabilities <= 0:
        return {
            "rule_id": "RULE-02",
            "current_ratio": None,
            "status": "FAIL_INVALID_DENOMINATOR"
        }
    ratio = round(current_assets / current_liabilities, 2)
    passed = ratio >= min_threshold
    return {
        "rule_id": "RULE-02",
        "current_ratio": ratio,
        "min_threshold": min_threshold,
        "status": "PASS" if passed else "WARN_LOW_LIQUIDITY"
    }


@mcp.tool()
def verify_bill_math(
    line_items_sum: float,
    tax_amount: float,
    discount_amount: float,
    reported_grand_total: float,
    tolerance: float = 1.00
) -> dict:
    """
    Deterministically verifies bill math across universal retail & B2B tax structures:
    1. Tax-Exclusive (Items + Tax - Discount == Total)
    2. Tax-Inclusive (Items == Total; bottom tax/savings are informational)
    3. Tax-Inclusive with Net Discount (Items - Discount == Total)
    """
    hypotheses = {
        "TAX_EXCLUSIVE (Items + Tax - Discount)": round(line_items_sum + tax_amount - discount_amount, 2),
        "TAX_INCLUSIVE_RETAIL (Items == Total)": round(line_items_sum, 2),
        "TAX_INCLUSIVE_WITH_DISCOUNT (Items - Discount)": round(line_items_sum - discount_amount, 2),
    }

    for structure_name, expected_val in hypotheses.items():
        variance = round(reported_grand_total - expected_val, 2)
        if abs(variance) <= tolerance:
            return {
                "rule_id": "BILL-RULE-01",
                "is_balanced": True,
                "detected_tax_structure": structure_name,
                "line_items_sum": line_items_sum,
                "tax_amount": tax_amount,
                "discount_amount": discount_amount,
                "expected_grand_total": expected_val,
                "reported_grand_total": reported_grand_total,
                "variance": variance,
                "status": f"PASS [{structure_name}]"
            }

    # If none of the valid accounting structures reconcile, calculate closest variance & escalate
    closest_structure = min(hypotheses, key=lambda k: abs(reported_grand_total - hypotheses[k]))
    closest_expected = hypotheses[closest_structure]
    variance = round(reported_grand_total - closest_expected, 2)

    return {
        "rule_id": "BILL-RULE-01",
        "is_balanced": False,
        "detected_tax_structure": "UNRECONCILED_FORMAT",
        "line_items_sum": line_items_sum,
        "tax_amount": tax_amount,
        "discount_amount": discount_amount,
        "expected_grand_total": closest_expected,
        "reported_grand_total": reported_grand_total,
        "variance": variance,
        "status": "FAIL_BILL_TOTAL_MISMATCH"
    }

if __name__ == "__main__":
    mcp.run()
