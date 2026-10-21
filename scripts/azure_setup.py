"""
Script de utilidad para sincronizar secretos locales con Azure Key Vault.

Uso:
    python scripts/azure_setup.py --vault-name foundry-vault1
"""
import argparse
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv
from azure.keyvault.secrets import SecretClient
from src.config.azure_auth import obtener_credencial_azure
from src.config.secrets import SECRETS_EN_VAULT

load_dotenv()


def sincronizar_secretos(vault_name: str) -> None:
    vault_url = f"https://{vault_name}.vault.azure.net"
    credencial = obtener_credencial_azure()
    client = SecretClient(vault_url=vault_url, credential=credencial)

    print(f"Sincronizando secretos hacia Azure Key Vault: {vault_url}")
    for env_var, secret_name in SECRETS_EN_VAULT.items():
        valor = os.getenv(env_var)
        if valor:
            print(f"  Subiendo {env_var} -> {secret_name}...")
            client.set_secret(secret_name, valor)
            print(f"  [OK] {secret_name} guardado.")
        else:
            print(f"  [OMIT] {env_var} no está presente en el archivo local .env.")

    print("\nSincronización completada con éxito.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sube secretos de .env a Azure Key Vault")
    parser.add_argument("--vault-name", default=os.getenv("AZURE_KEYVAULT_NAME", "foundry-vault1"))
    args = parser.parse_args()
    sincronizar_secretos(args.vault_name)
