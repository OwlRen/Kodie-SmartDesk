"""Gera um hash Argon2id sem imprimir ou registrar a senha original."""

from getpass import getpass

from argon2 import PasswordHasher, Type


PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, type=Type.ID)


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def main() -> None:
    password = getpass("Nova senha do operador (mínimo 12 caracteres): ")
    confirmation = getpass("Confirme a senha: ")
    if len(password) < 12:
        raise SystemExit("A senha precisa ter pelo menos 12 caracteres.")
    if password != confirmation:
        raise SystemExit("As senhas não coincidem.")
    print("Hash Argon2id (copie para SMARTDESK_OPERATOR_PASSWORD_HASH):")
    print(hash_password(password))


if __name__ == "__main__":
    main()
