"""Low, middle and high cases for the revenue a story could put at risk, from config/scenarios.json."""


def cases(scenario):
    """One quarter's revenue at risk for each company, in billions of dollars and as a percent of revenue.

    Low: only sales already identified as affected. Middle: those plus `middle_share` of the
    company's other revenue in the region. High: all of its revenue in the region.
    """
    out = {}
    for ticker, c in scenario["companies"].items():
        region = c["region_revenue"] if "region_revenue" in c else c["quarter_revenue"] * c["region_share"]
        known = c["identified"]
        amounts = {"low": known, "middle": known + scenario["middle_share"] * (region - known), "high": region}
        out[ticker] = {k: {"amount": v, "share": v / c["quarter_revenue"]} for k, v in amounts.items()}
    return out
