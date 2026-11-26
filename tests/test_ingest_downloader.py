"""Testes do download incremental — sessão HTTP fake, dados sintéticos, sem rede."""

import hashlib
import sqlite3
from pathlib import Path

import pytest
import requests

from riotransparencia.core.config import Settings
from riotransparencia.ingest import downloader, registry
from riotransparencia.ingest.catalog import CatalogEntry

URL_202301 = "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202301.csv"
ENTRY_202301 = CatalogEntry(url=URL_202301, competencia="202301", display_name="Salarios_Jan_23.csv")

CORPO_V1 = b"NOME_TESTE;MATRICULA\nPESSOA EXEMPLO UM;100001\nPESSOA EXEMPLO DOIS;100002\n"
CORPO_V2 = b"NOME_TESTE;MATRICULA\nPESSOA EXEMPLO UM;100001\nPESSOA EXEMPLO TRES;100003\n"


class FakeResponse:
    def __init__(self, status_code=200, headers=None, content=b"", chunks=None):
        self.status_code = status_code
        self.headers = dict(headers or {})
        self.content = content
        self._chunks = chunks if chunks is not None else ([content] if content else [])
        self.closed = False

    def iter_content(self, chunk_size=1024):
        yield from self._chunks

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def ok_response(content: bytes, etag=None, last_modified=None, status_code=200) -> FakeResponse:
    headers = {"Content-Length": str(len(content))}
    if etag:
        headers["ETag"] = etag
    if last_modified:
        headers["Last-Modified"] = last_modified
    return FakeResponse(status_code, headers=headers, content=content)


class FakeSession:
    """Sessão scriptada: respostas/erros enfileirados por método."""

    def __init__(self, head_script=None, get_script=None):
        self.head_script = list(head_script or [])
        self.get_script = list(get_script or [])
        self.head_calls: list[dict] = []
        self.get_calls: list[dict] = []

    def _pop(self, script, calls, url, kwargs):
        calls.append({"url": url, **kwargs})
        if not script:
            raise AssertionError(f"chamada inesperada para {url}")
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            return item(url, kwargs)
        return item

    def head(self, url, **kwargs):
        return self._pop(self.head_script, self.head_calls, url, kwargs)

    def get(self, url, **kwargs):
        return self._pop(self.get_script, self.get_calls, url, kwargs)


class FalhaNoMeioResponse(FakeResponse):
    """200 que envia um chunk e depois simula reset de conexão no stream."""

    def __init__(self, primeiro_chunk: bytes, erro: Exception, **kwargs):
        super().__init__(**kwargs)
        self._primeiro_chunk = primeiro_chunk
        self._erro = erro

    def iter_content(self, chunk_size=1024):
        yield self._primeiro_chunk
        raise self._erro


@pytest.fixture()
def ambiente(tmp_path):
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    conn = sqlite3.connect(tmp_path / "reg.sqlite3")
    conn.row_factory = sqlite3.Row
    registry.ensure_schema(conn)
    yield settings, conn
    conn.close()


def _run(settings, conn, session, entry=ENTRY_202301, **kwargs):
    sleeps: list[float] = []
    kwargs.setdefault("backoff_base", 0.0)
    result = downloader.download_one(
        conn, entry, settings, session, sleep=sleeps.append, **kwargs
    )
    return result, sleeps


def test_sha256_file(ambiente, tmp_path):
    alvo = tmp_path / "arquivo.bin"
    alvo.write_bytes(CORPO_V1)
    assert downloader.sha256_file(alvo) == hashlib.sha256(CORPO_V1).hexdigest()


def test_raw_path_layout(ambiente):
    settings, _ = ambiente
    path = downloader.raw_path_for(settings, "202301")
    assert path == settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv"


def test_download_novo_arquivo(ambiente):
    settings, conn = ambiente
    session = FakeSession(
        head_script=[ok_response(b"", etag='"e1"', last_modified="Mon, 01 Jan 2023 00:00:00 GMT")],
        get_script=[ok_response(CORPO_V1, etag='"e1"')],
    )
    result, _ = _run(settings, conn, session)

    assert result.status == "downloaded"
    assert result.sha256 == hashlib.sha256(CORPO_V1).hexdigest()
    assert result.size_bytes == len(CORPO_V1)
    alvo = settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv"
    assert alvo.read_bytes() == CORPO_V1

    row = registry.get_file_by_url(conn, URL_202301)
    assert row["status"] == "downloaded"
    assert row["sha256"] == result.sha256
    assert row["etag"] == '"e1"'
    assert row["path"] == "raw/2023/01/ArquivoTC202301.csv"

    history = conn.execute("SELECT * FROM download_history").fetchall()
    assert len(history) == 1
    assert history[0]["bytes_downloaded"] == len(CORPO_V1)
    assert history[0]["http_status"] == 200
    assert not (alvo.parent / (alvo.name + ".part")).exists()


def test_idempotencia_etag_igual_nao_baixa(ambiente):
    settings, conn = ambiente
    session1 = FakeSession(
        head_script=[ok_response(b"", etag='"e1"')],
        get_script=[ok_response(CORPO_V1, etag='"e1"')],
    )
    _run(settings, conn, session1)

    # segunda execução: HEAD devolve o mesmo ETag → nenhum GET
    session2 = FakeSession(head_script=[ok_response(b"", etag='"e1"')], get_script=[])
    result, _ = _run(settings, conn, session2)
    assert result.status == "unchanged"
    assert session2.get_calls == []
    assert result.sha256 == hashlib.sha256(CORPO_V1).hexdigest()

    # registro não duplicou
    assert len(registry.list_files(conn)) == 1
    history = conn.execute("SELECT * FROM download_history ORDER BY id").fetchall()
    assert len(history) == 2
    assert history[1]["bytes_downloaded"] == 0


def test_get_condicional_304(ambiente):
    settings, conn = ambiente
    session1 = FakeSession(
        head_script=[ok_response(b"", etag='"e1"')],
        get_script=[ok_response(CORPO_V1, etag='"e1"')],
    )
    _run(settings, conn, session1)

    # HEAD sem ETag (servidor instável) → GET condicional devolve 304
    session2 = FakeSession(
        head_script=[FakeResponse(200, headers={"Content-Length": str(len(CORPO_V1))})],
        get_script=[FakeResponse(304, headers={})],
    )
    result, _ = _run(settings, conn, session2)
    assert result.status == "unchanged"
    assert session2.get_calls[0]["headers"].get("If-None-Match") == '"e1"'


def test_arquivo_alterado_versiona_anterior(ambiente):
    settings, conn = ambiente
    session1 = FakeSession(
        head_script=[ok_response(b"", etag='"e1"')],
        get_script=[ok_response(CORPO_V1, etag='"e1"')],
    )
    _run(settings, conn, session1)

    session2 = FakeSession(
        head_script=[ok_response(b"", etag='"e2"')],
        get_script=[ok_response(CORPO_V2, etag='"e2"')],
    )
    result, _ = _run(settings, conn, session2)

    assert result.status == "updated"
    alvo = settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv"
    assert alvo.read_bytes() == CORPO_V2

    versoes = list((alvo.parent / "versions").glob("ArquivoTC202301.*.csv"))
    assert len(versoes) == 1
    assert versoes[0].read_bytes() == CORPO_V1  # versão anterior preservada
    assert hashlib.sha256(CORPO_V1).hexdigest().startswith(versoes[0].stem.split(".")[1])

    row = registry.get_file_by_url(conn, URL_202301)
    assert row["sha256"] == hashlib.sha256(CORPO_V2).hexdigest()
    assert row["status"] == "updated"


def test_hash_igual_pos_get_marca_inalterado(ambiente):
    settings, conn = ambiente
    session1 = FakeSession(
        head_script=[ok_response(b"", etag='"e1"')],
        get_script=[ok_response(CORPO_V1, etag='"e1"')],
    )
    _run(settings, conn, session1)

    # ETag mudou mas o conteúdo é o mesmo → unchanged, sem versionar
    session2 = FakeSession(
        head_script=[ok_response(b"", etag='"e9"')],
        get_script=[ok_response(CORPO_V1, etag='"e9"')],
    )
    result, _ = _run(settings, conn, session2)
    assert result.status == "unchanged"
    assert not (settings.raw_dir / "2023" / "01" / "versions").exists()


def test_arquivo_grande_demais_e_pulado(ambiente):
    settings, conn = ambiente
    corpo_grande = b"x" * 5000
    session = FakeSession(
        head_script=[ok_response(corpo_grande, etag='"e1"')],  # Content-Length 5000
        get_script=[],
    )
    result, _ = _run(settings, conn, session, max_size_bytes=1000)
    assert result.status == "skipped_too_large"
    assert "excede" in (result.error or "")
    assert not (settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv").exists()
    history = conn.execute("SELECT * FROM download_history").fetchall()
    assert history[0]["error"] and "excede" in history[0]["error"]


def test_estouro_de_tamanho_durante_stream(ambiente):
    settings, conn = ambiente
    # servidor sem Content-Length confiável; chunks excedem o limite no meio
    session = FakeSession(
        head_script=[FakeResponse(200, headers={})],
        get_script=[FakeResponse(200, headers={}, chunks=[b"a" * 600, b"b" * 600])],
    )
    result, _ = _run(settings, conn, session, max_size_bytes=1000)
    assert result.status == "skipped_too_large"
    assert list((settings.raw_dir / "2023" / "01").glob("*.part")) == []


def test_erro_transitorio_vira_retry_com_backoff(ambiente):
    settings, conn = ambiente
    session = FakeSession(
        head_script=[ok_response(b"", etag='"e1"')],
        get_script=[
            requests.exceptions.ConnectionError("boom"),
            ok_response(CORPO_V1, etag='"e1"'),
        ],
    )
    result, sleeps = _run(settings, conn, session, attempts=3, backoff_base=0.01)
    assert result.status == "downloaded"
    assert result.attempts == 2
    assert sleeps and all(s > 0 for s in sleeps)


def test_reset_no_meio_do_stream_retoma_via_range(ambiente):
    settings, conn = ambiente
    parte1, parte2 = CORPO_V1[:40], CORPO_V1[40:]
    session = FakeSession(
        head_script=[ok_response(b"", etag='"e1"')],
        get_script=[
            FalhaNoMeioResponse(
                parte1,
                requests.exceptions.ChunkedEncodingError("connection broken"),
                status_code=200,
                headers={"Content-Length": str(len(CORPO_V1)), "ETag": '"e1"'},
            ),
            FakeResponse(
                206,
                headers={"Content-Length": str(len(parte2)), "ETag": '"e1"'},
                content=parte2,
            ),
        ],
    )
    result, _ = _run(settings, conn, session, attempts=4, backoff_base=0.01)

    assert result.status == "downloaded"
    assert result.attempts == 2
    assert result.sha256 == hashlib.sha256(CORPO_V1).hexdigest()
    assert result.size_bytes == len(CORPO_V1)

    alvo = settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv"
    assert alvo.read_bytes() == CORPO_V1  # retomada integrou as duas partes
    assert list(alvo.parent.glob("*.part")) == []

    segunda = session.get_calls[1]["headers"]
    assert segunda["Range"] == f"bytes={len(parte1)}-"
    assert segunda["If-Range"] == '"e1"'


def test_content_length_divergente_falha(ambiente):
    settings, conn = ambiente
    resposta = ok_response(CORPO_V1, etag='"e1"')
    resposta.headers["Content-Length"] = str(len(CORPO_V1) + 999)
    session = FakeSession(head_script=[FakeResponse(405)], get_script=[resposta])
    result, _ = _run(settings, conn, session)
    assert result.status == "failed"
    assert "Content-Length" in (result.error or "")
    assert not (settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv").exists()
    row = registry.get_file_by_url(conn, URL_202301)
    assert row["status"] == "failed"


def test_http_404_falha_sem_retry(ambiente):
    settings, conn = ambiente
    session = FakeSession(
        head_script=[FakeResponse(404)],
        get_script=[FakeResponse(404)],
    )
    result, sleeps = _run(settings, conn, session)
    assert result.status == "failed"
    assert result.http_status == 404
    assert sleeps == []  # 4xx não é recuperável


def test_dominio_nao_permitido_lanca_erro():
    settings = Settings(data_dir=Path("."))
    entrada = CatalogEntry(url="https://evil.example.com/ArquivoTC202301.csv", competencia="202301", display_name="x")
    with pytest.raises(ValueError, match="não permitido"):
        downloader.download_one(None, entrada, settings, FakeSession())


def test_competencia_invalida_lanca_erro(ambiente):
    settings, conn = ambiente
    entrada = CatalogEntry(url=URL_202301, competencia="2023-1", display_name="x")
    with pytest.raises(ValueError, match="Competência inválida"):
        downloader.download_one(conn, entrada, settings, FakeSession())


def test_update_competencias_filtra_e_reporta_ausentes(ambiente):
    settings, conn = ambiente
    session = FakeSession(
        head_script=[ok_response(b"", etag='"e1"')],
        get_script=[ok_response(CORPO_V1, etag='"e1"')],
    )
    results = downloader.update_competencias(
        conn, [ENTRY_202301], settings, session,
        competencias=["202301", "199901"], sleep=lambda s: None,
    )
    assert [r.competencia for r in results] == ["202301", "199901"]
    assert results[0].status == "downloaded"
    assert results[1].status == "failed"
    assert "ausente" in results[1].error
