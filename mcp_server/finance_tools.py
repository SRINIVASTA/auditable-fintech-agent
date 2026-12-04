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


if __name__ == "__main__":
    mcp.run()
