#!/usr/bin/env bash
set -Eeuo pipefail

sudo apt-get update
sudo apt-get install -y --no-install-recommends postgresql-client
version=1.30.0
case "$(uname -m)" in
  x86_64) arch=amd64; expected=3f0d357ff57834e0fb46819ab1e02444a3c9df062060a0a527f4335f2deecb38 ;;
  aarch64) arch=arm64; expected=4b4e994f8de2f1772716d7cda29987497f7f73f6c4333049fbe42a1e5c7141fd ;;
  *) exit 2 ;;
esac
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
filename="databricks_cli_${version}_linux_${arch}.tar.gz"
curl --fail --silent --show-error --location --retry 2 \
  "https://github.com/databricks/cli/releases/download/v${version}/${filename}" --output "$scratch/cli.tar.gz"
echo "$expected  $scratch/cli.tar.gz" | sha256sum --check
tar -xzf "$scratch/cli.tar.gz" -C "$scratch" databricks
sudo install -m 0755 "$scratch/databricks" /usr/local/bin/databricks
make setup
