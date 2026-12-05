from ingestion.sources import Sources

NPM_REGISTRY_URL = "https://registry.npmjs.org"


def get_package(package_name: str) -> dict:
    with Sources() as sources:
        result = sources.npm(package_name)
    if not isinstance(result, dict):
        raise ValueError("Invalid npm package document")
    return result
