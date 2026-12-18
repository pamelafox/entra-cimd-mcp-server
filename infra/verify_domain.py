"""
Admin script: add a custom domain to the Entra tenant and verify it, so it can be used in https:// Application ID URIs.

Run it once to add the domain and print the TXT record to create at your DNS provider.
Run it again after the record is published to verify the domain.

Requires the Global Administrator or Domain Name Administrator role.

Usage:
    uv run python infra/verify_domain.py contoso.com
"""

import argparse

from dotenv_azd import load_azd_env
from graph import GRAPH_V1, check, graph_client


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("domain", help="Parent domain to verify, such as contoso.com (not mcp.contoso.com)")
    args = parser.parse_args()
    domain = args.domain.lower()

    load_azd_env(override=True)
    client = graph_client()

    response = client.get(f"{GRAPH_V1}/domains/{domain}")
    if response.status_code == 404:
        check(client.post(f"{GRAPH_V1}/domains", json={"id": domain}))
        print(f"Added {domain} to the tenant.")
    elif check(response).get("isVerified"):
        print(f"{domain} is already verified.")
        return

    verify = client.post(f"{GRAPH_V1}/domains/{domain}/verify")
    if verify.is_success and check(verify).get("isVerified"):
        print(f"Verified {domain}.")
        return

    records = check(client.get(f"{GRAPH_V1}/domains/{domain}/verificationDnsRecords")).get("value", [])
    txt = next(r for r in records if r["recordType"] == "Txt")
    print(
        f"\n{domain} isn't verified yet. Create this DNS record at your DNS provider:\n\n"
        f"  Type:  TXT\n"
        f"  Name:  @ (the root of {domain})\n"
        f"  Value: {txt['text']}\n"
        f"  TTL:   {txt['ttl']}\n\n"
        "After the record is published, run this script again to verify the domain."
    )


if __name__ == "__main__":
    main()
