"""O bucket do Garage para a privacidade: ler em pedaços, enviar o ZIP do disco e apagar por
prefixo. Usa o mesmo cliente S3 do resto da API."""

from __future__ import annotations

from collections.abc import Iterator

from botocore.exceptions import ClientError

from app.obras.infrastructure.armazenamento import ArmazenamentoNoGarage
from app.services import storage

PEDACO_BYTES = 1024 * 1024
_NAO_EXISTE = {"404", "NoSuchKey", "NotFound"}


class BucketDaPrivacidade(ArmazenamentoNoGarage):
    def pedacos(self, chave: str) -> Iterator[bytes] | None:
        """O objeto em pedaços de 1 MB, sem carregar tudo na memória; None se ele não existe."""
        try:
            resposta = storage.get_client().get_object(Bucket=storage.STORAGE_BUCKET, Key=chave)
        except ClientError as erro:
            if erro.response.get("Error", {}).get("Code") in _NAO_EXISTE:
                return None
            raise
        corpo = resposta["Body"]
        return iter(lambda: corpo.read(PEDACO_BYTES), b"")

    def enviar_arquivo(self, chave: str, caminho: str, content_type: str) -> None:
        """Envio em partes (multipart) direto do disco."""
        storage.get_client().upload_file(
            caminho, storage.STORAGE_BUCKET, chave, ExtraArgs={"ContentType": content_type}
        )

    def apagar_prefixo(self, prefixo: str) -> int:
        """Apaga tudo sob o prefixo, de mil em mil. Devolve quantos objetos saíram."""
        if not prefixo.endswith("/") or prefixo.count("/") < 2:
            raise ValueError(f"prefixo perigoso demais para apagar: {prefixo!r}")
        cliente = storage.get_client()
        apagados = 0
        for pagina in cliente.get_paginator("list_objects_v2").paginate(Bucket=storage.STORAGE_BUCKET, Prefix=prefixo):
            chaves = [{"Key": o["Key"]} for o in pagina.get("Contents", [])]
            if chaves:
                cliente.delete_objects(Bucket=storage.STORAGE_BUCKET, Delete={"Objects": chaves, "Quiet": True})
                apagados += len(chaves)
        return apagados
