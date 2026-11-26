"""Testes do download incremental — sessão HTTP fake, dados sintéticos, sem rede."""

import hashlib
import itertools
import logging
import sqlite3
import threading
import time
from pathlib import Path

import pytest
import requests

from riotransparencia.core.config import Settings
from riotransparencia.ingest import downloader, registry
from riotransparencia.ingest.catalog import CatalogEntry

URL_202301 = "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202301.csv"
ENTRY_202301 = CatalogEntry(url=URL_202301, competencia="202301", display_name="Salarios_Jan_23.csv")
URL_202302 = "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202302.csv"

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


# ---------------------------------------------------------------------------
# Download concorrente em faixas Range (sessão falsa; nenhuma rede)
# ---------------------------------------------------------------------------

#: Corpo sintético determinístico (> 1 MiB por faixa para permitir 4 faixas).
#: Texto com 3 campos (sem NUL/HTML) para passar pela validação de payload.
_LINHA_GRANDE = b"PESSOA EXEMPLO;100001;UA1\n"
CORPO_GRANDE = _LINHA_GRANDE * (8 * 1024 * 1024 // len(_LINHA_GRANDE))
URL_GRANDE = URL_202301
LM = "Mon, 01 Jan 2023 00:00:00 GMT"


def _parse_range(spec: str) -> tuple[int, int]:
    start, end = spec.split("=", 1)[1].split("-", 1)
    return int(start), int(end)


class RangedSession:
    """Sessão fake que responde ``Range`` fatiando um corpo fixo.

    Suporta os cenários que interessam à integridade: falha transitória em uma
    faixa específica, servidor que ignora ``Range`` (200), bytes a mais em uma
    faixa, ETag divergente e ausência de ``Content-Length`` no HEAD.
    """

    def __init__(
        self,
        body: bytes,
        *,
        etag: str = '"e1"',
        ignore_range: bool = False,
        fail_once: set[tuple[int, int]] | None = None,
        flood_range: tuple[int, int] | None = None,
        etag_by_start: dict[int, str] | None = None,
        head_content_length: bool = True,
        head_status: int = 200,
        delay_by_start: dict[int, float] | None = None,
    ):
        self.body = body
        self.etag = etag
        self.ignore_range = ignore_range
        self.fail_once = set(fail_once or ())
        self.flood_range = flood_range
        self.etag_by_start = dict(etag_by_start or {})
        self.head_content_length = head_content_length
        self.head_status = head_status
        self.delay_by_start = dict(delay_by_start or {})
        self.head_calls: list[dict] = []
        self.get_calls: list[dict] = []
        self._lock = threading.Lock()

    def head(self, url, **kwargs):
        with self._lock:
            self.head_calls.append({"url": url, **kwargs})
        headers = {"ETag": self.etag, "Last-Modified": LM, "Accept-Ranges": "bytes"}
        if self.head_content_length:
            headers["Content-Length"] = str(len(self.body))
        return FakeResponse(self.head_status, headers=headers)

    def get(self, url, headers=None, **kwargs):
        headers = dict(headers or {})
        with self._lock:
            self.get_calls.append({"url": url, **kwargs, "headers": headers})
        if self.ignore_range or "Range" not in headers:
            return ok_response(self.body, etag=self.etag)
        start, end = _parse_range(headers["Range"])
        duration = self.delay_by_start.get(start, 0.0)
        if duration:
            time.sleep(duration)
        with self._lock:
            if (start, end) in self.fail_once:
                self.fail_once.discard((start, end))
                raise requests.exceptions.ConnectionError("reset simulado")
        chunk = self.body[start:end + 1]
        if self.flood_range == (start, end):
            chunk = chunk + b"EXTRA"
        return FakeResponse(
            206,
            headers={
                "Content-Length": str(len(chunk)),
                "Content-Range": f"bytes {start}-{end}/{len(self.body)}",
                "ETag": self.etag_by_start.get(start, self.etag),
                "Last-Modified": LM,
            },
            content=chunk,
        )


def _sem_temporarios(settings, competencia="202301"):
    pasta = settings.raw_dir / competencia[:4] / competencia[4:]
    return list(pasta.glob("*.part*")) if pasta.exists() else []


def test_download_concorrente_monta_na_ordem_correta(ambiente):
    settings, conn = ambiente
    # a 1ª faixa demora mais: a montagem precisa reordenar por offset, não por conclusão
    session = RangedSession(CORPO_GRANDE, delay_by_start={0: 0.2})
    result, _ = _run(
        settings, conn, session, concurrency=4, session_factory=lambda: session,
    )

    assert result.status == "downloaded"
    assert result.transfer_mode == "ranges"
    assert result.http_status == 206
    assert result.size_bytes == len(CORPO_GRANDE)
    assert result.sha256 == hashlib.sha256(CORPO_GRANDE).hexdigest()

    alvo = settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv"
    assert alvo.read_bytes() == CORPO_GRANDE
    assert _sem_temporarios(settings) == []
    # 4 faixas = 4 GETs com Range; nenhum GET sem Range
    assert len(session.get_calls) == 4
    assert all("Range" in call["headers"] for call in session.get_calls)

    row = registry.get_file_by_url(conn, URL_GRANDE)
    assert row["status"] == "downloaded"
    assert row["size_bytes"] == len(CORPO_GRANDE)


def test_download_concorrente_repete_apenas_a_faixa_que_falhou(ambiente):
    settings, conn = ambiente
    plan = downloader._range_plan(len(CORPO_GRANDE), 2)
    assert len(plan) == 2
    session = RangedSession(CORPO_GRANDE, fail_once={plan[1]})
    result, sleeps = _run(
        settings, conn, session, concurrency=2, attempts=3, session_factory=lambda: session,
    )

    assert result.status == "downloaded"
    assert result.sha256 == hashlib.sha256(CORPO_GRANDE).hexdigest()
    # 2 faixas + 1 retry da faixa que falhou
    assert len(session.get_calls) == 3
    assert len(sleeps) >= 1


def test_servidor_ignora_range_cai_para_sequencial(ambiente):
    settings, conn = ambiente
    session = RangedSession(CORPO_GRANDE, ignore_range=True)
    result, _ = _run(
        settings, conn, session, concurrency=2, session_factory=lambda: session,
    )

    assert result.status == "downloaded"
    assert result.transfer_mode == "sequential-fallback"
    assert "Range" in (result.note or "")
    assert result.sha256 == hashlib.sha256(CORPO_GRANDE).hexdigest()
    alvo = settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv"
    assert alvo.read_bytes() == CORPO_GRANDE
    assert _sem_temporarios(settings) == []


def test_sem_content_length_usa_sequencial(ambiente):
    settings, conn = ambiente
    session = RangedSession(CORPO_GRANDE, head_content_length=False)
    result, _ = _run(
        settings, conn, session, concurrency=4, session_factory=lambda: session,
    )

    assert result.status == "downloaded"
    assert result.transfer_mode == "sequential"
    assert "Content-Length" in (result.note or "")
    assert len(session.get_calls) == 1
    assert "Range" not in session.get_calls[0]["headers"]


def test_faixa_com_bytes_a_mais_falha_e_remove_temporarios(ambiente):
    settings, conn = ambiente
    plan = downloader._range_plan(len(CORPO_GRANDE), 2)
    session = RangedSession(CORPO_GRANDE, flood_range=plan[0])
    result, _ = _run(
        settings, conn, session, concurrency=2, attempts=2, session_factory=lambda: session,
    )

    assert result.status == "failed"
    assert "além do esperado" in (result.error or "")
    assert not (settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv").exists()
    assert _sem_temporarios(settings) == []
    row = registry.get_file_by_url(conn, URL_GRANDE)
    assert row["status"] == "failed"


def test_etag_divergente_entre_faixas_falha(ambiente):
    settings, conn = ambiente
    plan = downloader._range_plan(len(CORPO_GRANDE), 2)
    session = RangedSession(CORPO_GRANDE, etag_by_start={plan[1][0]: '"e2"'})
    result, _ = _run(
        settings, conn, session, concurrency=2, session_factory=lambda: session,
    )

    assert result.status == "failed"
    assert "ETag divergente" in (result.error or "")
    assert _sem_temporarios(settings) == []


def test_concorrencia_invalida_lanca_erro(ambiente):
    settings, conn = ambiente
    with pytest.raises(ValueError, match="concurrency"):
        downloader.download_one(
            conn, ENTRY_202301, settings, FakeSession(), concurrency=0,
        )


def test_update_competencias_repassa_concorrencia(ambiente):
    settings, conn = ambiente
    session = RangedSession(CORPO_GRANDE)
    results = downloader.update_competencias(
        conn, [ENTRY_202301], settings, session,
        competencias=["202301"], concurrency=2, sleep=lambda s: None,
        session_factory=lambda: session,
    )
    assert results[0].status == "downloaded"
    assert results[0].transfer_mode == "ranges"


class PorCompetenciaSession:
    """Sessão fake que falha em competências específicas e serve corpo grande nas demais."""

    def __init__(self, bodies: dict[str, bytes], falhar: set[str]):
        self.bodies = bodies
        self.falhar = falhar
        self.get_calls: list[dict] = []
        self._lock = threading.Lock()

    @staticmethod
    def _competencia(url: str) -> str:
        return url.rsplit("ArquivoTC", 1)[1][:6]

    def _checar(self, url):
        competencia = self._competencia(url)
        if competencia in self.falhar:
            raise requests.exceptions.ConnectionError("fonte instavel")

    def head(self, url, **kwargs):
        self._checar(url)
        body = self.bodies[self._competencia(url)]
        return FakeResponse(
            200,
            headers={"Content-Length": str(len(body)), "ETag": '"e1"', "Last-Modified": LM},
        )

    def get(self, url, headers=None, **kwargs):
        headers = dict(headers or {})
        with self._lock:
            self.get_calls.append({"url": url, "headers": headers})
        self._checar(url)
        body = self.bodies[self._competencia(url)]
        if "Range" not in headers:
            return ok_response(body, etag='"e1"')
        start, end = _parse_range(headers["Range"])
        return FakeResponse(
            206,
            headers={"Content-Length": str(end - start + 1), "ETag": '"e1"'},
            content=body[start:end + 1],
        )


def test_update_recua_para_uma_conexao_apos_falhas_de_rede(ambiente, caplog):
    settings, conn = ambiente
    caplog.set_level(logging.WARNING)
    entradas = [
        CatalogEntry(url=f"https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC{c}.csv",
                     competencia=c, display_name=f"{c}.csv")
        for c in ("202301", "202302", "202303")
    ]
    bodies = {"202301": b"", "202302": b"", "202303": CORPO_GRANDE}
    session = PorCompetenciaSession(bodies, falhar={"202301", "202302"})
    results = downloader.update_competencias(
        conn, entradas, settings, session,
        competencias=["202301", "202302", "202303"],
        concurrency=4, attempts=1, sleep=lambda s: None,
        session_factory=lambda: session,
    )

    assert [r.status for r in results] == ["failed", "failed", "downloaded"]
    # após 2 falhas de rede seguidas, o terceiro arquivo é sequencial (sem Range)
    do_terceiro = [c for c in session.get_calls if "202303" in c["url"]]
    assert do_terceiro and all("Range" not in c["headers"] for c in do_terceiro)
    assert results[2].transfer_mode == "sequential"
    # motivo e contagem ficam no log
    assert "Recuo D010" in caplog.text
    assert "2 falhas" in caplog.text


def test_range_plan_respeita_limites():
    # arquivo pequeno não é dividido
    assert downloader._range_plan(1024, 4) == [(0, 1023)]
    # cobertura contígua e sem sobreposição
    plan = downloader._range_plan(len(CORPO_GRANDE), 4)
    assert plan[0][0] == 0 and plan[-1][1] == len(CORPO_GRANDE) - 1
    for (_, end), (start, _) in itertools.pairwise(plan):
        assert start == end + 1
    # concorrência acima do teto é limitada
    assert len(downloader._range_plan(len(CORPO_GRANDE), 999)) <= downloader.MAX_CONCURRENCY


# ---------------------------------------------------------------------------
# Correções da revisão (itens 1, 3–6, 8–14)
# ---------------------------------------------------------------------------

def test_force_com_concorrencia_baixa_de_novo(ambiente):
    """Item 1: --force não pode cair no atalho de ETag igual."""
    settings, conn = ambiente
    primeira = RangedSession(CORPO_GRANDE)
    assert _run(
        settings, conn, primeira, concurrency=4, session_factory=lambda: primeira,
    )[0].status == "downloaded"

    segunda = RangedSession(CORPO_GRANDE)  # mesmo ETag/conteúdo
    result, _ = _run(
        settings, conn, segunda, concurrency=4, force=True,
        session_factory=lambda: segunda,
    )
    assert len(segunda.get_calls) == 4  # houve GET, não short-circuit
    assert result.bytes_downloaded == len(CORPO_GRANDE)
    assert result.status == "downloaded"


def test_raw_sem_registro_no_banco_versiona_anterior(ambiente):
    """Item 3: arquivo em disco sem linha no banco precisa ser versionado."""
    settings, conn = ambiente
    alvo = settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv"
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_bytes(CORPO_V1)
    assert registry.list_files(conn) == []

    session = FakeSession(
        head_script=[ok_response(b"", etag='"e2"')],
        get_script=[ok_response(CORPO_V2, etag='"e2"')],
    )
    result, _ = _run(settings, conn, session)

    assert result.status == "updated"
    assert alvo.read_bytes() == CORPO_V2
    versoes = list((alvo.parent / "versions").glob("ArquivoTC202301.*.csv"))
    assert len(versoes) == 1
    assert versoes[0].read_bytes() == CORPO_V1


class RedirectSession:
    def __init__(self, *, redirect_on: str, location: str):
        self.redirect_on = redirect_on
        self.location = location

    def head(self, url, **kwargs):
        if self.redirect_on == "head":
            return FakeResponse(302, headers={"Location": self.location})
        return ok_response(b"", etag='"e1"')

    def get(self, url, **kwargs):
        if self.redirect_on == "get":
            return FakeResponse(307, headers={"Location": self.location})
        return ok_response(CORPO_V1, etag='"e1"')


@pytest.mark.parametrize("redirect_on", ["head", "get"])
def test_redirect_para_dominio_fora_da_allowlist_falha(ambiente, redirect_on):
    """Item 4: redirect não pode furar a allowlist (HEAD nem GET)."""
    settings, conn = ambiente
    session = RedirectSession(
        redirect_on=redirect_on, location="https://evil.example.com/ArquivoTC202301.csv",
    )
    result, _ = _run(settings, conn, session)

    assert result.status == "failed"
    assert "não permitido" in (result.error or "")
    alvo = settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv"
    assert not alvo.exists()
    assert _sem_temporarios(settings) == []


def test_content_range_total_divergente_do_head_falha(tmp_path):
    """Item 5: HEAD menor que o arquivo real não pode truncar o download."""
    part = tmp_path / "ArquivoTC202301.csv.part"
    session = RangedSession(CORPO_GRANDE)  # Content-Range informa o total real

    with pytest.raises(downloader.DownloadError, match="Content-Range total"):
        downloader.download_ranges(
            URL_GRANDE, part,
            content_length=len(CORPO_GRANDE) // 2,  # HEAD "desatualizado"
            concurrency=2, etag='"e1"', last_modified=None,
            session_factory=lambda: session, sleep=lambda s: None,
        )
    assert not part.exists()
    assert list(tmp_path.glob("*.part*")) == []


def test_head_sem_etag_mas_get_com_etag_nao_falha(tmp_path):
    """Item 6: com If-Range baseado em Last-Modified, ETag do GET não é erro."""
    part = tmp_path / "ArquivoTC202301.csv.part"
    session = RangedSession(CORPO_GRANDE)

    outcome = downloader.download_ranges(
        URL_GRANDE, part,
        content_length=len(CORPO_GRANDE),
        concurrency=2, etag=None, last_modified=LM,
        session_factory=lambda: session, sleep=lambda s: None,
    )
    assert outcome is not None
    assert outcome.sha256 == hashlib.sha256(CORPO_GRANDE).hexdigest()
    assert outcome.last_modified == LM
    assert not list(tmp_path.glob("*.part.*"))  # faixas removidas; o .part montado fica


def test_get_sem_content_length_usa_total_do_head(ambiente):
    """Item 9: sem Content-Length no GET, vale o total do HEAD."""
    settings, conn = ambiente
    head = FakeResponse(200, headers={"Content-Length": "100", "ETag": '"e1"'})
    body = FakeResponse(200, headers={}, content=b"PARCELA;1\n" * 4)  # 40 bytes
    session = FakeSession(head_script=[head], get_script=[body])

    result, _ = _run(settings, conn, session)
    assert result.status == "failed"
    assert "Content-Length" in (result.error or "")
    assert not (settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv").exists()


def test_sem_validador_forte_nao_retoma(ambiente):
    """Item 10: sem ETag/Last-Modified não se retoma pedaço de outra entidade."""
    settings, conn = ambiente
    session = FakeSession(
        head_script=[FakeResponse(405)],  # sem HEAD → nenhum validador conhecido
        get_script=[
            FalhaNoMeioResponse(
                CORPO_V1[:10],
                requests.exceptions.ChunkedEncodingError("connection broken"),
                status_code=200,
                headers={"Content-Length": str(len(CORPO_V1))},  # sem ETag/LM
            ),
            ok_response(CORPO_V1),
        ],
    )
    result, _ = _run(settings, conn, session, attempts=3, backoff_base=0.0)

    assert result.status == "downloaded"
    assert "Range" not in session.get_calls[1]["headers"]
    assert result.sha256 == hashlib.sha256(CORPO_V1).hexdigest()


def test_corpo_html_recusado_mantem_arquivo_anterior(ambiente):
    """Item 11: HTML no lugar do CSV não pode substituir o arquivo bom."""
    settings, conn = ambiente
    session_ok = FakeSession(
        head_script=[ok_response(b"", etag='"e1"')],
        get_script=[ok_response(CORPO_V1, etag='"e1"')],
    )
    _run(settings, conn, session_ok)
    alvo = settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv"

    html = b"<html><body>Erro do servidor</body></html>"
    session_html = FakeSession(
        head_script=[ok_response(b"", etag='"e2"')],
        get_script=[
            FakeResponse(
                200,
                headers={
                    "Content-Length": str(len(html)),
                    "ETag": '"e2"',
                    "Content-Type": "text/html; charset=utf-8",
                },
                content=html,
            ),
        ],
    )
    result, _ = _run(settings, conn, session_html)

    assert result.status == "failed"
    assert "CSV" in (result.error or "")
    assert alvo.read_bytes() == CORPO_V1
    assert not (alvo.parent / "versions").exists()
    assert _sem_temporarios(settings) == []


def test_build_session_envia_accept_encoding_identity():
    """Item 12: sem compressão transparente, bytes == Content-Length."""
    session = downloader.build_session()
    assert session.headers["Accept-Encoding"] == "identity"


def test_orfao_part_removido_no_unchanged(ambiente):
    """Item 13: temporários de faixas órfãs são limpos mesmo sem download."""
    settings, conn = ambiente
    session_ok = FakeSession(
        head_script=[ok_response(b"", etag='"e1"')],
        get_script=[ok_response(CORPO_V1, etag='"e1"')],
    )
    _run(settings, conn, session_ok)
    alvo = settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv"
    orfao = alvo.with_name(alvo.name + ".part.3")
    orfao.write_bytes(b"lixo")

    session_check = FakeSession(head_script=[ok_response(b"", etag='"e1"')], get_script=[])
    result, _ = _run(settings, conn, session_check)

    assert result.status == "unchanged"
    assert not orfao.exists()
    assert _sem_temporarios(settings) == []


def test_historico_registra_tentativas_e_bytes_parciais(ambiente, monkeypatch):
    """Item 14: attempts e bytes parciais chegam ao histórico quando há colunas."""
    settings, conn = ambiente
    chamadas: dict = {}
    real = registry.finish_history

    def fake_finish(
        conn, history_id, *, finished_at=None, http_status=None, bytes_downloaded=0,
        error=None, attempts=None, bytes_partial=None,
    ):
        chamadas.update(attempts=attempts, bytes_partial=bytes_partial)
        return real(
            conn, history_id, finished_at=finished_at, http_status=http_status,
            bytes_downloaded=bytes_downloaded, error=error,
        )

    monkeypatch.setattr(registry, "finish_history", fake_finish)
    session = FakeSession(
        head_script=[ok_response(b"", etag='"e1"')],
        get_script=[
            FalhaNoMeioResponse(
                CORPO_V1[:20],
                requests.exceptions.ChunkedEncodingError("connection broken"),
                status_code=200,
                headers={"Content-Length": str(len(CORPO_V1)), "ETag": '"e1"'},
            ),
            requests.exceptions.ConnectionError("caiu"),
        ],
    )
    result, _ = _run(settings, conn, session, attempts=2, backoff_base=0.0)

    assert result.status == "failed"
    assert result.attempts == 2
    assert result.partial_bytes == 20
    assert chamadas == {"attempts": 2, "bytes_partial": 20}


def test_update_competencias_nao_aborta_com_url_invalida(ambiente):
    """Item 8: entrada fora da allowlist falha sozinha; as demais seguem."""
    settings, conn = ambiente
    evil = CatalogEntry(
        url="https://evil.example.com/repositorio/ArquivoTC202301.csv",
        competencia="202301", display_name="x.csv",
    )
    boa = CatalogEntry(url=URL_202302, competencia="202302", display_name="y.csv")
    session = FakeSession(
        head_script=[ok_response(b"", etag='"e1"')],
        get_script=[ok_response(CORPO_V1, etag='"e1"')],
    )
    results = downloader.update_competencias(
        conn, [evil, boa], settings, session,
        competencias=["202301", "202302"], sleep=lambda s: None,
    )
    assert results[0].status == "failed"
    assert "não permitido" in (results[0].error or "")
    assert results[1].status == "downloaded"


# ---------------------------------------------------------------------------
# CLI inspect: código de saída confiável (item 2)
# ---------------------------------------------------------------------------

def _cli_inspect(tmp_path, monkeypatch, conteudo: bytes) -> int:
    from riotransparencia.ingest import __main__ as cli

    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    conn = sqlite3.connect(tmp_path / "cli.sqlite3")
    conn.row_factory = sqlite3.Row
    registry.ensure_schema(conn)
    alvo = settings.raw_dir / "2023" / "01" / "ArquivoTC202301.csv"
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_bytes(conteudo)
    file_id = registry.upsert_file(conn, url=URL_202301, competencia="202301")
    registry.mark_file_collected(
        conn, file_id, status="downloaded",
        path="raw/2023/01/ArquivoTC202301.csv",
        sha256=downloader.sha256_file(alvo), size_bytes=alvo.stat().st_size,
    )
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(cli.registry, "connect", lambda: conn)
    return cli.main(["inspect", "--competencias", "202301"])


def test_cli_inspect_retorna_1_para_arquivo_ragged(tmp_path, monkeypatch, capsys):
    conteudo = (
        "NOME;MATRICULA;SIGLA\n"
        "PESSOA EXEMPLO;100001;UA1\n"
        "PESSOA EXEMPLO DOIS;100002\n"  # linha com 2 campos → ragged
    ).encode("cp1252")
    code = _cli_inspect(tmp_path, monkeypatch, conteudo)

    saida = capsys.readouterr().out
    assert code == 1
    assert "ATENÇÃO" in saida
    assert "reprovado" in saida


def test_cli_inspect_retorna_1_quando_inspecao_falha(tmp_path, monkeypatch, capsys):
    code = _cli_inspect(tmp_path, monkeypatch, b"")

    saida = capsys.readouterr().out
    assert code == 1
    assert "INSPEÇÃO FALHOU" in saida
    assert "reprovado" in saida
