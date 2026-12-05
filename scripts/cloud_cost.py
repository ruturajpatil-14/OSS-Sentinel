"""Calculate gross us-east-1 planning estimates for a bounded baseline."""

import json
from decimal import Decimal

# USD planning rates. Sources and the scenarios are in docs/deployment/cost-estimate.md.
RATES = {
    "kinesis_shard_hours": "0.015",
    "kinesis_put_units": "0.000000014",
    "lambda_requests": "0.0000002",
    "lambda_gb_seconds": "0.0000166667",
    "s3_gb_months": "0.023",
    "s3_writes": "0.000005",
    "s3_reads": "0.0000004",
    "logs_ingested_gb": "0.50",
    "logs_gb_months": "0.03",
    "internet_transfer_gb": "0.09",
    "eventbridge_and_sns_allowance": "1",
    "budget_and_tax_allowance": "1",
    "other_allowance": "1",
}
EXPECTED = (
    "2",
    "2000",
    "100",
    "500",
    "0.05",
    "450",
    "1500",
    "0.005",
    "0.005",
    "0.05",
    "0.02",
    "0.02",
    "0.10",
)
CONSERVATIVE = (
    "24",
    "10000",
    "3000",
    "25000",
    "1",
    "7000",
    "15000",
    "0.25",
    "0.25",
    "1",
    "0.50",
    "0.25",
    "2",
)


def estimate(quantities: tuple[str, ...]) -> dict:
    costs = {
        key: Decimal(rate) * Decimal(count)
        for (key, rate), count in zip(RATES.items(), quantities, strict=True)
    }
    return {
        "line_items_usd": {key: str(cost.quantize(Decimal("0.0001"))) for key, cost in costs.items()},
        "total_usd": str(sum(costs.values()).quantize(Decimal("0.01"))),
    }


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "currency": "USD",
                "region": "us-east-1",
                "before_credits": True,
                "expected": estimate(EXPECTED),
                "conservative": estimate(CONSERVATIVE),
            },
            indent=2,
        )
    )
