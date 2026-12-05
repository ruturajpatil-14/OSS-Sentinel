# Next steps

1. For an authorized AWS deployment, supply the approved account, region, spending limit, DNS and ACM certificate, and references to separately managed Secrets Manager credentials. Review the plan and restore procedure in [AWS deployment](DEPLOYMENT.md). Local Terraform plan tests use a mock provider.
2. For a measured real-world supervised result, supply independently verified malicious and benign package-version labels and historical observations captured before their labels became known. The 64-row synthetic smoke test verifies training and registration only.
3. Native hosted OpenAI, Anthropic and Bedrock validation requires approved provider accounts and optional inference spend. The local Ollama provider and semantic embeddings have been exercised.
4. Run hosted CI once an authorized Git remote is supplied. Use the measured local workload as a smoke check and add a workload representative of the deployment before setting service-level objectives.
