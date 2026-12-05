# Gross cost estimate

Planning snapshot dated 5 December 2026 for us-east-1. The first approved live session is estimated at **$0.19 expected** and **$3.81 under the conservative scenario**, before promotional credits. These figures are modelled estimates with explicit assumptions. The project target is $13 and authorization ends at $20. New discretionary operations are blocked before the $15 internal stop threshold.

| Input | Expected | Conservative scenario |
| --- | ---: | ---: |
| One provisioned Kinesis shard | 2 hours | 24 hours if normal cleanup fails |
| Kinesis PUT units | 2,000 | 10,000 |
| Lambda compute | 500 GB-seconds | 25,000 GB-seconds |
| S3 storage | 0.05 GB-month | 1 GB-month |
| S3 writes and reads | 450 and 1,500 | 7,000 and 15,000 |
| CloudWatch ingested logs | 0.005 GB | 0.25 GB |
| Internet transfer allowance | 0.05 GB | 1 GB |
| EventBridge, SNS, budget, tax and other allowance | $0.14 | $2.75 |

Recalculate with `make cloud-cost`. The model uses public gross list rates and excludes credits and free-tier offsets. It includes an allowance for transfer and residual resources. EC2, EBS, snapshots and public IPv4 have zero quantity in this plan. For a future compute plan, price these items independently before requesting approval.

Compare with the AWS console for the selected account and current estimated prices. Check the credit balance, expiry, exclusions, region and support/tax line items. Activate the project cost tag and reconcile any untagged charges. AWS billing delays and failed cleanup can exceed the scenario, so check the technical deadline and independently inspect remaining resources after the run.

Prices and limits are documented by AWS. [Kinesis](https://aws.amazon.com/kinesis/data-streams/pricing/) · [Lambda](https://aws.amazon.com/lambda/pricing/) · [S3](https://aws.amazon.com/s3/pricing/) · [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/) · [EventBridge](https://aws.amazon.com/eventbridge/pricing/) · [SNS](https://aws.amazon.com/sns/pricing/) · [Budgets](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/)

## Actual usage ledger

| Stage | AWS gross actual | Managed service actual | Evidence |
| --- | --- | --- | --- |
| Cloud preparation | Unverified account balance | Unverified account usage | No cloud resources were created during this work. |

For each approved run record the AWS account alias, session ID, plan SHA-256, planned and applied timestamps, expiration, stream hours, S3 bytes, ending inventory, tagged gross charges, untagged attributable charges and final reconciliation date. Keep account-wide data in a private operations record.
